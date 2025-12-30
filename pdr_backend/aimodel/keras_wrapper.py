"""
Keras model wrapper for sklearn compatibility.
Makes Keras/TensorFlow models work with the existing Aimodel infrastructure.
"""
import logging
from typing import Optional

import numpy as np
from enforce_typing import enforce_types
from sklearn.base import BaseEstimator, ClassifierMixin

logger = logging.getLogger("keras_wrapper")

try:
    import tensorflow as tf
    from tensorflow import keras
    from tensorflow.keras import layers
    from tensorflow.keras import mixed_precision
    TENSORFLOW_AVAILABLE = True
    
    # Configure GPU for optimal performance
    gpus = tf.config.list_physical_devices('GPU')
    if gpus:
        try:
            # Enable memory growth to prevent TensorFlow from allocating all GPU memory at once
            for gpu in gpus:
                tf.config.experimental.set_memory_growth(gpu, True)
            
            # Enable XLA JIT compilation for faster execution on GPU
            # This compiles operations into optimized GPU kernels
            tf.config.optimizer.set_jit(True)
            
            logger.info(f"GPU optimization enabled: {len(gpus)} GPU(s) detected with XLA JIT")
        except RuntimeError as e:
            # Memory growth must be set before GPUs are initialized
            logger.warning(f"Could not configure GPU: {e}")
except ImportError:
    TENSORFLOW_AVAILABLE = False
    logger.warning("TensorFlow not available. CNN-GRU models will not work.")


@enforce_types
class CNNLSTMClassifierWrapper(BaseEstimator, ClassifierMixin):
    """
    Specialized wrapper for CNN-LSTM models that handles sequence reshaping.
    Works with the existing framework's 2D input format.
    """
    
    def __init__(self, sequence_length=None, epochs=50, batch_size=32, 
                 verbose=0, random_state=None, cnn_filters=None, 
                 n_cnn_layers=2, lstm_units=64, n_lstm_layers=2,
                 dropout_rate=0.3, learning_rate=0.001,
                 use_mixed_precision: bool = False):
        """
        @arguments
          sequence_length -- length of input sequences (default: None, will infer from input)
                            Should equal autoregressive_n from config
          epochs -- number of training epochs
          batch_size -- batch size for training
          verbose -- verbosity level (0=silent, 1=progress)
          random_state -- random seed for reproducibility
          cnn_filters -- list of filter sizes for CNN layers
          n_cnn_layers -- number of CNN layers (default: 2, recommended: 1-3)
          lstm_units -- number of LSTM units
          n_lstm_layers -- number of LSTM layers (default: 2, recommended: 1-2)
          dropout_rate -- dropout rate
          learning_rate -- learning rate for optimizer
        """
        if not TENSORFLOW_AVAILABLE:
            raise ImportError("TensorFlow is required for CNN-LSTM models. Install with: pip install tensorflow")
        
        self.sequence_length = sequence_length  # None means infer from input
        self.epochs = epochs
        self.batch_size = batch_size
        self.verbose = verbose
        self.random_state = random_state
        self.cnn_filters = cnn_filters or [32, 64]
        self.n_cnn_layers = n_cnn_layers
        self.lstm_units = lstm_units
        self.n_lstm_layers = n_lstm_layers
        self.dropout_rate = dropout_rate
        self.learning_rate = learning_rate
        self.use_mixed_precision = use_mixed_precision
        self.model_ = None
        self.n_features_ = None
        self.n_classes_ = None
        self.classes_ = None
        self.features_per_timestep_ = None
        self.training_accuracy_ = None  # Store final training accuracy
        
        # Set random seeds for reproducibility
        if random_state is not None:
            tf.random.set_seed(random_state)
            np.random.seed(random_state)

        if self.use_mixed_precision:
            desired_policy = "mixed_float16"
            current_policy = mixed_precision.global_policy().name
            if current_policy != desired_policy:
                mixed_precision.set_global_policy(desired_policy)
                logger.info("Mixed precision policy set to %s", desired_policy)
            else:
                logger.info("Mixed precision policy already %s", desired_policy)
    
    def _reshape_to_sequences(self, X):
        """
        Reshape 2D input [n_samples, n_features] to 3D sequences [n_samples, sequence_length, features_per_timestep].
        
        The framework provides flattened time-lagged features from autoregressive_n.
        Features are ordered as: [feature1_t-n, feature1_t-(n-1), ..., feature1_t-1, 
                                   feature2_t-n, feature2_t-(n-1), ..., feature2_t-1, ...]
        
        We reshape assuming features are grouped by feature type, then by time.
        If sequence_length is None, we infer it by trying common autoregressive_n values.
        """
        n_samples, n_features = X.shape
        
        # If sequence_length not set, it should have been provided from config (autoregressive_n)
        # If still None, we cannot proceed - this is a configuration error
        if self.sequence_length is None:
            raise ValueError(
                f"sequence_length must be set (should equal autoregressive_n from config). "
                f"n_features={n_features}. Please ensure autoregressive_n is passed to CNNLSTMClassifierWrapper."
            )
        
        # Try to infer structure: if n_features is divisible by sequence_length,
        # assume features_per_timestep = n_features / sequence_length
        if n_features % self.sequence_length == 0:
            # Perfect division: features are likely organized as (sequence_length, features_per_timestep)
            features_per_timestep = n_features // self.sequence_length
            X_reshaped = X.reshape(n_samples, self.sequence_length, features_per_timestep)
            return X_reshaped, self.sequence_length, features_per_timestep
        
        # If n_features < sequence_length, use all features as sequence
        # Each feature becomes a timestep with 1 value
        if n_features < self.sequence_length:
            # Pad to sequence_length
            padding = np.zeros((n_samples, self.sequence_length - n_features), dtype=X.dtype)
            X_padded = np.hstack([X, padding])
            return X_padded.reshape(n_samples, self.sequence_length, 1), self.sequence_length, 1
        
        # If n_features > sequence_length but not divisible, try to find best fit
        # Use sequence_length and calculate features_per_timestep
        features_per_timestep = n_features // self.sequence_length
        if features_per_timestep == 0:
            features_per_timestep = 1
        
        # Calculate how many features we can use
        n_usable = self.sequence_length * features_per_timestep
        
        if n_usable < n_features:
            # Truncate to fit
            X_truncated = X[:, :n_usable]
            X_reshaped = X_truncated.reshape(n_samples, self.sequence_length, features_per_timestep)
        else:
            # Pad to fit
            padding = np.zeros((n_samples, n_usable - n_features), dtype=X.dtype)
            X_padded = np.hstack([X, padding])
            X_reshaped = X_padded.reshape(n_samples, self.sequence_length, features_per_timestep)
        
        return X_reshaped, self.sequence_length, features_per_timestep
    
    def fit(self, X, y):
        """
        Train the CNN-LSTM model.
        
        @arguments
          X -- 2d array [n_samples, n_features]
          y -- 1d array [n_samples] with class labels (0, 1, ...)
        """
        if not TENSORFLOW_AVAILABLE:
            raise ImportError("TensorFlow is required")
        
        logger.info("CNN-LSTM: Starting model.fit() - Training begins now...")
        X = np.asarray(X, dtype=np.float32)
        
        # Convert labels to proper format (handle boolean True/False -> 0/1)
        y_original = y
        if y.dtype == bool or (hasattr(y, 'dtype') and y.dtype == 'bool'):
            y = y.astype(np.int32)
        else:
            y = np.asarray(y, dtype=np.int32)
        
        # Ensure labels are 0/1 for binary classification
        unique_labels = np.unique(y)
        if len(unique_labels) == 2:
            if not np.array_equal(unique_labels, [0, 1]):
                # Map labels to 0/1 if they're not already
                label_map = {unique_labels[0]: 0, unique_labels[1]: 1}
                y = np.array([label_map[label] for label in y], dtype=np.int32)
        
        # Log label distribution for debugging
        unique_labels = np.unique(y)
        label_counts = {label: np.sum(y == label) for label in unique_labels}
        logger.info(f"CNN-LSTM: Label distribution: {label_counts}")
        logger.info(f"CNN-LSTM: Classes: {unique_labels}, n_classes: {len(unique_labels)}")
        
        if len(unique_labels) == 1:
            logger.warning(
                f"CNN-LSTM: Only one class found in labels: {unique_labels[0]}. "
                "Model will not learn properly. Check your data preprocessing."
            )
        
        self.n_features_ = X.shape[1]
        self.classes_ = unique_labels
        self.n_classes_ = len(unique_labels)
        
        # Normalize input data (critical for neural networks)
        # Use simple standardization: (x - mean) / std
        X_mean = np.mean(X, axis=0, keepdims=True)
        X_std = np.std(X, axis=0, keepdims=True)
        # Avoid division by zero
        X_std = np.where(X_std == 0, 1.0, X_std)
        X = (X - X_mean) / X_std
        self.X_mean_ = X_mean
        self.X_std_ = X_std
        logger.info(f"CNN-LSTM: Normalized input data (mean={np.mean(X_mean):.4f}, std={np.mean(X_std):.4f})")
        
        # Reshape to sequences
        logger.info(f"CNN-LSTM: Starting data preprocessing. Input shape: {X.shape}, samples: {len(X)}")
        X_reshaped, seq_len, features_per_timestep = self._reshape_to_sequences(X)
        self.features_per_timestep_ = features_per_timestep
        self.actual_sequence_length_ = seq_len
        
        # Log the reshaping for debugging
        logger.info(f"CNN-LSTM: Reshaped input from {X.shape} to {X_reshaped.shape}")
        logger.info(
            "CNN-LSTM: sequence_length=%s, features_per_timestep=%s",
            seq_len,
            features_per_timestep,
        )
        if self.use_mixed_precision:
            logger.info(
                "CNN-LSTM: Mixed precision policy active (%s)",
                mixed_precision.global_policy().name,
            )
        
        # Build model with correct shape parameters
        logger.info(f"CNN-LSTM: Building model...")
        self.model_ = build_cnn_lstm_model(
            sequence_length=seq_len,
            features_per_timestep=features_per_timestep,
            n_classes=self.n_classes_,
            cnn_filters=self.cnn_filters,
            n_cnn_layers=self.n_cnn_layers,
            lstm_units=self.lstm_units,
            n_lstm_layers=self.n_lstm_layers,
            dropout_rate=self.dropout_rate,
            learning_rate=self.learning_rate,
            use_mixed_precision=self.use_mixed_precision
        )
        logger.info(f"CNN-LSTM: Model built successfully. Preparing dataset...")
        
        # Ensure model runs on GPU if available
        gpus = tf.config.list_physical_devices('GPU')
        
        # Calculate optimal batch size for RTX 3090
        # For small models (250x3 input), we can use much larger batches
        base_batch_size = min(self.batch_size, len(X_reshaped))
        
        # Auto-optimize batch size for RTX 3090 (24GB VRAM)
        # RTX 3090 has 24GB VRAM - can handle much larger batches for small models
        if gpus and len(X_reshaped) > 0:
            # Estimate memory per sample: sequence_length * features_per_timestep * 4 bytes (float32)
            estimated_memory_per_sample = seq_len * features_per_timestep * 4  # bytes
            
            # For very small models (< 10KB per sample), use much larger batches
            # RTX 3090 can easily handle 2048-4096 batch size for these models
            if estimated_memory_per_sample < 10000:  # Small model (< 10KB per sample)
                # Use much larger batch size for maximum GPU utilization
                # RTX 3090 (24GB VRAM) can handle 2048-4096 for small models (250x3 = ~3KB per sample)
                # With parallel training (3 feeds), each uses ~8GB, so 4096 batch is safe
                optimal_batch_size = min(
                    max(base_batch_size * 16, 2048),  # At least 16x base, minimum 2048
                    4096,  # Increased cap to 4096 for RTX 3090 (24GB VRAM) - maximum GPU utilization
                    len(X_reshaped)  # Don't exceed dataset size
                )
                
                if optimal_batch_size > base_batch_size:
                    logger.info(
                        f"Auto-increasing batch_size from {base_batch_size} to {optimal_batch_size} "
                        f"for maximum GPU utilization (model: {seq_len}x{features_per_timestep}, "
                        f"~{estimated_memory_per_sample} bytes/sample, RTX 3090: 24GB VRAM)"
                    )
                    batch_size = optimal_batch_size
                else:
                    batch_size = base_batch_size
            else:
                batch_size = base_batch_size
        else:
            batch_size = base_batch_size
        
        if gpus:
            logger.info(f"GPU available: {len(gpus)} device(s). Model will use GPU for training.")
            logger.info(f"Training with batch_size={batch_size}, epochs={self.epochs}, samples={len(X_reshaped)}")
        else:
            logger.warning("No GPU detected. Training will use CPU (much slower).")
        
        # Calculate class weights for imbalanced data
        class_weights = None
        if self.n_classes_ == 2:
            n_class_0 = np.sum(y == 0)
            n_class_1 = np.sum(y == 1)
            total = len(y)
            if n_class_0 > 0 and n_class_1 > 0:
                # Balance class weights: weight = total / (n_classes * count)
                weight_0 = total / (2.0 * n_class_0)
                weight_1 = total / (2.0 * n_class_1)
                class_weights = {0: weight_0, 1: weight_1}
                logger.info(
                    f"CNN-LSTM: Class weights - Class 0: {weight_0:.4f} (n={n_class_0}), "
                    f"Class 1: {weight_1:.4f} (n={n_class_1})"
                )
        
        # Early stopping and learning rate reduction
        # Reduced patience for faster training (RTX 3090 optimization)
        callbacks = [
            keras.callbacks.EarlyStopping(
                monitor='loss',
                patience=5,  # Reduced from 10 to 5 for faster training
                restore_best_weights=True,
                verbose=0  # Reduce verbosity for speed
            ),
            keras.callbacks.ReduceLROnPlateau(
                monitor='loss',
                factor=0.5,
                patience=3,  # Reduced from 5 to 3 for faster training
                min_lr=max(0.0001, self.learning_rate * 0.01),  # At least 1% of initial LR
                verbose=0  # Reduce verbosity for speed
            )
        ]
        
        # Optimize for GPU: Use tf.data.Dataset with aggressive prefetching
        # This prevents GPU from waiting for CPU data preparation
        logger.info(f"Creating TensorFlow dataset with batch_size={batch_size}...")
        
        # Convert to TensorFlow tensors (ensures GPU compatibility)
        # Use float32 for mixed precision (will be cast to float16 on GPU)
        X_tensor = tf.constant(X_reshaped, dtype=tf.float32)
        y_tensor = tf.constant(y, dtype=tf.int32)
        
        # Create TensorFlow dataset with optimizations
        # IMPORTANT: Order matters for performance!
        dataset = tf.data.Dataset.from_tensor_slices((X_tensor, y_tensor))
        
        # OPTIMIZED PIPELINE ORDER FOR MAXIMUM GPU UTILIZATION (RTX 3090):
        # 1. Cache first (if dataset is small) - speeds up subsequent operations
        # Cache before shuffle/batch for maximum benefit
        if len(X_reshaped) < 10000:
            dataset = dataset.cache()
            logger.info("Dataset cached for faster training (small dataset)")
        
        # 2. Shuffle with optimal buffer size (match dataset size, not oversized)
        # Shuffle buffer should match dataset size for optimal performance
        shuffle_buffer = min(len(X_reshaped), 10000)  # Reduced from 50k - match dataset size
        dataset = dataset.shuffle(
            buffer_size=shuffle_buffer, 
            reshuffle_each_iteration=True,
            seed=self.random_state if self.random_state is not None else None
        )
        
        # 3. Batch with drop_remainder=True for consistent batch sizes
        # This ensures all batches are the same size, maximizing GPU utilization
        # The last incomplete batch is dropped (minimal data loss, huge performance gain)
        dataset = dataset.batch(batch_size, drop_remainder=True)
        
        # 4. Repeat dataset for multiple epochs (fixes "ran out of data" warning)
        # This ensures dataset doesn't run out during training
        dataset = dataset.repeat()
        
        # 5. Parallel data loading (use multiple CPU threads)
        # This keeps GPU fed with data while it's processing
        dataset = dataset.map(
            lambda x, y: (x, y),
            num_parallel_calls=tf.data.AUTOTUNE,  # Use all available CPU cores
            deterministic=False  # Allow non-deterministic ordering for speed
        )
        
        # 6. Prefetch to device (GPU) - CRITICAL for GPU utilization
        # This keeps GPU fed with data while it's processing previous batch
        gpus = tf.config.list_physical_devices('GPU')
        if gpus:
            # Use AUTOTUNE for optimal prefetch buffer size
            # This automatically adjusts based on GPU processing speed
            dataset = dataset.prefetch(buffer_size=tf.data.AUTOTUNE)
            
            # Prefetch directly to GPU device - eliminates CPU->GPU transfer bottleneck
            # This is the KEY optimization for RTX 3090
            try:
                dataset = dataset.apply(
                    tf.data.experimental.prefetch_to_device(
                        '/GPU:0',
                        buffer_size=tf.data.AUTOTUNE
                    )
                )
                logger.info("Using prefetch_to_device for optimal GPU utilization")
            except (AttributeError, tf.errors.NotFoundError):
                # Fallback to regular prefetch if not available
                logger.info("Using standard prefetch (prefetch_to_device not available)")
        
        # Train model with optimized dataset
        # Explicitly use GPU strategy if available
        gpus = tf.config.list_physical_devices('GPU')
        if gpus:
            import time
            logger.info(f"Starting training on GPU:0 with {len(X_reshaped)} samples, batch_size={batch_size}")
            logger.info(f"Training for {self.epochs} epochs, {len(X_reshaped)} samples")
            logger.info(f"Total batches per epoch: {len(X_reshaped) // batch_size + (1 if len(X_reshaped) % batch_size else 0)}")
            start_time = time.time()
            
            # Add custom callback to log progress
            class TrainingProgressCallback(keras.callbacks.Callback):
                def on_epoch_begin(self, epoch, logs=None):
                    logger.info(f"Epoch {epoch+1}/{self.params['epochs']} starting...")
                
                def on_epoch_end(self, epoch, logs=None):
                    elapsed = time.time() - start_time
                    loss = logs.get('loss', 'N/A')
                    logger.info(f"Epoch {epoch+1}/{self.params['epochs']} completed in {elapsed/(epoch+1):.2f}s avg - loss: {loss}")
            
            callbacks_with_progress = callbacks + [TrainingProgressCallback()]
            
            # Use GPU for training with optimized settings
            with tf.device('/GPU:0'):
                logger.info("Calling model.fit() now...")
                # Calculate steps_per_epoch based on dataset size
                # drop_remainder=True means we drop the last incomplete batch
                # Keras will automatically repeat the dataset for each epoch
                steps_per_epoch = len(X_reshaped) // batch_size
                
                if steps_per_epoch == 0:
                    raise ValueError(
                        f"Batch size {batch_size} is larger than dataset size {len(X_reshaped)}. "
                        f"Reduce batch_size or increase dataset size."
                    )
                
                logger.info(
                    f"Training configuration: {steps_per_epoch} steps/epoch × {self.epochs} epochs = {steps_per_epoch * self.epochs} total steps, "
                    f"{batch_size} samples/batch, {len(X_reshaped)} total samples. "
                    f"Expected progress: Each epoch will show {steps_per_epoch}/{steps_per_epoch} steps."
                )
                
                # Configure TensorFlow for better GPU utilization
                # Enable XLA JIT compilation for faster execution
                tf.config.optimizer.set_jit(True)  # Enable XLA
                
                # Reduce verbose output for faster training (verbose=2 shows only epoch-level info)
                # verbose=1 is slow due to per-batch logging, verbose=2 is much faster
                verbose_level = 2 if self.verbose > 0 else 0
                
                # Train model and capture history to extract final accuracy
                history = self.model_.fit(
                    dataset,
                    epochs=self.epochs,
                    steps_per_epoch=steps_per_epoch,  # Required when using repeat()
                    verbose=verbose_level,  # Use verbose=2 for faster training (epoch-level only)
                    callbacks=callbacks_with_progress,
                    class_weight=class_weights,  # Handle class imbalance
                    # Disable validation to speed up training (we're doing classification)
                    validation_data=None,
                    validation_steps=None
                )
                
                # Extract final training accuracy from history
                # History contains metrics per epoch, get the last epoch's accuracy
                if hasattr(history, 'history') and 'accuracy' in history.history:
                    final_accuracy = history.history['accuracy'][-1]  # Last epoch's accuracy
                    self.training_accuracy_ = final_accuracy
                    logger.info(f"Training accuracy (final epoch): {final_accuracy:.4f} ({final_accuracy*100:.2f}%)")
                else:
                    self.training_accuracy_ = None
                    logger.warning("Could not extract training accuracy from model history")
            elapsed_time = time.time() - start_time
            logger.info(f"Training completed on GPU in {elapsed_time/60:.2f} minutes ({elapsed_time:.1f} seconds)")
        else:
            logger.warning("Training on CPU (no GPU available)")
            # Fallback to CPU
            steps_per_epoch = len(X_reshaped) // batch_size
            if steps_per_epoch == 0:
                raise ValueError(
                    f"Batch size {batch_size} is larger than dataset size {len(X_reshaped)}. "
                    f"Reduce batch_size or increase dataset size."
                )
            # Train model and capture history to extract final accuracy
            history = self.model_.fit(
                dataset,
                epochs=self.epochs,
                steps_per_epoch=steps_per_epoch,
                verbose=self.verbose,
                callbacks=callbacks,
                class_weight=class_weights  # Handle class imbalance
            )
            
            # Extract final training accuracy from history
            if hasattr(history, 'history') and 'accuracy' in history.history:
                final_accuracy = history.history['accuracy'][-1]  # Last epoch's accuracy
                self.training_accuracy_ = final_accuracy
                logger.info(f"Training accuracy (final epoch): {final_accuracy:.4f} ({final_accuracy*100:.2f}%)")
            else:
                self.training_accuracy_ = None
                logger.warning("Could not extract training accuracy from model history")
        
        return self
    
    def predict(self, X):
        """
        Predict class labels.
        
        @arguments
          X -- 2d array [n_samples, n_features]
        
        @return
          y_pred -- 1d array [n_samples] with predicted class labels
        """
        if self.model_ is None:
            raise ValueError("Model must be fitted before prediction")
        
        X = np.asarray(X, dtype=np.float32)
        
        # Normalize using stored mean and std from training
        if hasattr(self, 'X_mean_') and hasattr(self, 'X_std_'):
            X = (X - self.X_mean_) / self.X_std_
        
        X_reshaped, _, _ = self._reshape_to_sequences(X)
        
        y_proba = self.model_.predict(X_reshaped, verbose=0)
        
        # Handle binary classification
        if self.n_classes_ == 2:
            y_pred = (y_proba.flatten() > 0.5).astype(int)
        else:
            y_pred = np.argmax(y_proba, axis=1)
        
        return y_pred
    
    def predict_proba(self, X):
        """
        Predict class probabilities.
        
        @arguments
          X -- 2d array [n_samples, n_features]
        
        @return
          y_proba -- 2d array [n_samples, n_classes] with class probabilities
        """
        if self.model_ is None:
            raise ValueError("Model must be fitted before prediction")
        
        X = np.asarray(X, dtype=np.float32)
        
        # Normalize using stored mean and std from training
        if hasattr(self, 'X_mean_') and hasattr(self, 'X_std_'):
            X = (X - self.X_mean_) / self.X_std_
        
        X_reshaped, _, _ = self._reshape_to_sequences(X)
        
        y_proba = self.model_.predict(X_reshaped, verbose=0)
        
        # Handle binary classification (sigmoid output is 1D or 2D with 1 column)
        if self.n_classes_ == 2:
            if y_proba.ndim == 1:
                # Convert [p] to [[1-p, p]]
                y_proba = np.column_stack([1 - y_proba, y_proba])
            elif y_proba.shape[1] == 1:
                # Convert [[p]] to [[1-p, p]]
                y_proba = np.column_stack([1 - y_proba.flatten(), y_proba.flatten()])
        
        return y_proba


@enforce_types
class KerasClassifierWrapper(BaseEstimator, ClassifierMixin):
    """
    Wrapper to make Keras models sklearn-compatible.
    Implements fit(), predict(), and predict_proba() methods.
    """
    
    def __init__(self, model_builder, epochs=50, batch_size=32, verbose=0, random_state=None):
        """
        @arguments
          model_builder -- function that takes (n_features, n_classes) and returns a Keras model
          epochs -- number of training epochs
          batch_size -- batch size for training
          verbose -- verbosity level (0=silent, 1=progress)
          random_state -- random seed for reproducibility
        """
        if not TENSORFLOW_AVAILABLE:
            raise ImportError("TensorFlow is required for CNN-GRU models. Install with: pip install tensorflow")
        
        self.model_builder = model_builder
        self.epochs = epochs
        self.batch_size = batch_size
        self.verbose = verbose
        self.random_state = random_state
        self.model_ = None
        self.n_features_ = None
        self.n_classes_ = None
        self.classes_ = None  # Required by sklearn's CalibratedClassifierCV
        
        # Set random seeds for reproducibility
        if random_state is not None:
            tf.random.set_seed(random_state)
            np.random.seed(random_state)
    
    def fit(self, X, y):
        """
        Train the Keras model.
        
        @arguments
          X -- 2d array [n_samples, n_features]
          y -- 1d array [n_samples] with class labels (0, 1, ...)
        """
        if not TENSORFLOW_AVAILABLE:
            raise ImportError("TensorFlow is required")
        
        X = np.asarray(X, dtype=np.float32)
        y = np.asarray(y, dtype=np.int32)
        
        self.n_features_ = X.shape[1]
        self.classes_ = np.unique(y)  # Store unique class labels (required by sklearn)
        self.n_classes_ = len(self.classes_)
        
        # Reshape X for CNN input: (n_samples, timesteps, features)
        # For time series, we treat each feature as a timestep
        # If autoregressive_n is used, features are already time-ordered
        # We'll reshape to (n_samples, n_features, 1) for 1D CNN
        X_reshaped = X.reshape(X.shape[0], X.shape[1], 1)
        
        # Build model
        self.model_ = self.model_builder(X.shape[1], self.n_classes_)
        
        # Compile model
        if self.n_classes_ == 2:
            # Binary classification
            loss = 'binary_crossentropy'
        else:
            # Multi-class classification
            loss = 'sparse_categorical_crossentropy'
        
        self.model_.compile(
            optimizer=keras.optimizers.Adam(learning_rate=0.001),
            loss=loss,
            metrics=['accuracy']
        )
        
        # Early stopping to prevent overfitting
        early_stopping = keras.callbacks.EarlyStopping(
            monitor='loss',
            patience=10,
            restore_best_weights=True,
            verbose=0
        )
        
        # Train model
        self.model_.fit(
            X_reshaped,
            y,
            epochs=self.epochs,
            batch_size=min(self.batch_size, len(X)),
            verbose=self.verbose,
            callbacks=[early_stopping],
            shuffle=True
        )
        
        return self
    
    def predict(self, X):
        """
        Predict class labels.
        
        @arguments
          X -- 2d array [n_samples, n_features]
        
        @return
          y_pred -- 1d array [n_samples] with predicted class labels
        """
        if self.model_ is None:
            raise ValueError("Model must be fitted before prediction")
        
        X = np.asarray(X, dtype=np.float32)
        X_reshaped = X.reshape(X.shape[0], X.shape[1], 1)
        
        y_proba = self.model_.predict(X_reshaped, verbose=0)
        y_pred = np.argmax(y_proba, axis=1)
        
        return y_pred
    
    def predict_proba(self, X):
        """
        Predict class probabilities.
        
        @arguments
          X -- 2d array [n_samples, n_features]
        
        @return
          y_proba -- 2d array [n_samples, n_classes] with class probabilities
        """
        if self.model_ is None:
            raise ValueError("Model must be fitted before prediction")
        
        X = np.asarray(X, dtype=np.float32)
        X_reshaped = X.reshape(X.shape[0], X.shape[1], 1)
        
        y_proba = self.model_.predict(X_reshaped, verbose=0)
        
        # Handle binary classification (sigmoid output is 1D, need to convert to 2D)
        if self.n_classes_ == 2 and y_proba.ndim == 1:
            # Convert [p] to [[1-p, p]]
            y_proba = np.column_stack([1 - y_proba, y_proba])
        elif self.n_classes_ == 2 and y_proba.shape[1] == 1:
            # Convert [[p]] to [[1-p, p]]
            y_proba = np.column_stack([1 - y_proba.flatten(), y_proba.flatten()])
        
        return y_proba


def build_cnn_gru_model(n_features: int, n_classes: int) -> keras.Model:
    """
    Build CNN-GRU hybrid model for time series classification.
    
    Architecture:
    1. 1D CNN layers for feature extraction
    2. GRU layers for temporal pattern recognition
    3. Dense layers for classification
    
    @arguments
      n_features -- number of input features (timesteps)
      n_classes -- number of output classes
    
    @return
      model -- compiled Keras model
    """
    if not TENSORFLOW_AVAILABLE:
        raise ImportError("TensorFlow is required")
    
    inputs = keras.Input(shape=(n_features, 1))
    
    # CNN layers for feature extraction
    x = layers.Conv1D(filters=64, kernel_size=3, activation='relu', padding='same')(inputs)
    x = layers.BatchNormalization()(x)
    x = layers.Conv1D(filters=64, kernel_size=3, activation='relu', padding='same')(x)
    x = layers.MaxPooling1D(pool_size=2)(x)
    x = layers.Dropout(0.2)(x)
    
    x = layers.Conv1D(filters=128, kernel_size=3, activation='relu', padding='same')(x)
    x = layers.BatchNormalization()(x)
    x = layers.MaxPooling1D(pool_size=2)(x)
    x = layers.Dropout(0.2)(x)
    
    # Reshape for GRU (remove feature dimension)
    x = layers.Reshape((x.shape[1], x.shape[2]))(x)
    
    # GRU layers for temporal patterns
    x = layers.GRU(128, return_sequences=True, dropout=0.2, recurrent_dropout=0.2)(x)
    x = layers.GRU(64, return_sequences=False, dropout=0.2, recurrent_dropout=0.2)(x)
    
    # Dense layers for classification
    x = layers.Dense(64, activation='relu')(x)
    x = layers.Dropout(0.3)(x)
    x = layers.Dense(32, activation='relu')(x)
    
    # Output layer
    if n_classes == 2:
        outputs = layers.Dense(1, activation='sigmoid')(x)
    else:
        outputs = layers.Dense(n_classes, activation='softmax')(x)
    
    model = keras.Model(inputs=inputs, outputs=outputs)
    
    return model


def build_lstm_model(n_features: int, n_classes: int) -> keras.Model:
    """
    Build LSTM model for time series classification.
    
    @arguments
      n_features -- number of input features (timesteps)
      n_classes -- number of output classes
    
    @return
      model -- compiled Keras model
    """
    if not TENSORFLOW_AVAILABLE:
        raise ImportError("TensorFlow is required")
    
    inputs = keras.Input(shape=(n_features, 1))
    
    # LSTM layers
    x = layers.LSTM(128, return_sequences=True, dropout=0.2, recurrent_dropout=0.2)(inputs)
    x = layers.LSTM(64, return_sequences=False, dropout=0.2, recurrent_dropout=0.2)(x)
    
    # Dense layers
    x = layers.Dense(64, activation='relu')(x)
    x = layers.Dropout(0.3)(x)
    x = layers.Dense(32, activation='relu')(x)
    
    # Output layer
    if n_classes == 2:
        outputs = layers.Dense(1, activation='sigmoid')(x)
    else:
        outputs = layers.Dense(n_classes, activation='softmax')(x)
    
    model = keras.Model(inputs=inputs, outputs=outputs)
    
    return model


def build_cnn_lstm_model(
    sequence_length: int,
    features_per_timestep: int,
    n_classes: int,
                         cnn_filters: list = None,
                         n_cnn_layers: int = 2,
                         lstm_units: int = 64,
                         n_lstm_layers: int = 2,
                         dropout_rate: float = 0.3,
    learning_rate: float = 0.001,
    use_mixed_precision: bool = False,
) -> keras.Model:
    """
    Build CNN-LSTM hybrid model for time series classification.
    
    Architecture based on optimal hyperparameters:
    - Conv1D layers (32-64 filters) for feature extraction
    - LSTM layers (50-128 units) for temporal modeling
    - Dense layers for binary up/down prediction
    
    @arguments
      sequence_length -- length of input sequences (timesteps)
      features_per_timestep -- number of features per timestep
      n_classes -- number of output classes
      cnn_filters -- list of filter sizes for CNN layers (default: [32, 64])
      n_cnn_layers -- number of CNN layers (default: 2, recommended: 1-3)
      lstm_units -- number of LSTM units (default: 64)
      n_lstm_layers -- number of LSTM layers (default: 2, recommended: 1-2)
      dropout_rate -- dropout rate (default: 0.3)
      learning_rate -- learning rate for Adam optimizer (default: 0.001)
    
    @return
      model -- compiled Keras model
    """
    if not TENSORFLOW_AVAILABLE:
        raise ImportError("TensorFlow is required")
    
    if cnn_filters is None:
        cnn_filters = [32, 64]
    
    # Ensure we have enough filter values for the number of CNN layers
    # If not enough, repeat the last filter value
    if len(cnn_filters) < n_cnn_layers:
        cnn_filters = cnn_filters + [cnn_filters[-1]] * (n_cnn_layers - len(cnn_filters))
    # Use only the number of filters we need
    cnn_filters = cnn_filters[:n_cnn_layers]
    
    # Input shape: (sequence_length, features_per_timestep)
    inputs = keras.Input(shape=(sequence_length, features_per_timestep))
    x = inputs
    current_seq_length = sequence_length
    
    # CNN layers for feature extraction (dynamic number of layers)
    for i in range(n_cnn_layers):
        x = layers.Conv1D(
            filters=cnn_filters[i], 
            kernel_size=min(3, current_seq_length),  # Don't use kernel_size larger than sequence
            activation='relu', 
            padding='same'
        )(x)
        x = layers.BatchNormalization()(x)
        # Only pool if sequence length is sufficient (after pooling, need at least 1)
        if current_seq_length >= 2:
            x = layers.MaxPooling1D(pool_size=2)(x)
            current_seq_length = current_seq_length // 2
        x = layers.Dropout(0.2)(x)
    
    # LSTM layers for temporal modeling (dynamic number of layers)
    for i in range(n_lstm_layers):
        # Last LSTM layer doesn't return sequences
        return_sequences = (i < n_lstm_layers - 1)
        # Gradually reduce units in later layers
        units = lstm_units if i == 0 else lstm_units // (2 ** i)
        x = layers.LSTM(
            units, 
            return_sequences=return_sequences,
            dropout=0.2, 
            recurrent_dropout=0.2
        )(x)
    
    # Dense output layers
    x = layers.Dense(64, activation='relu')(x)
    x = layers.Dropout(dropout_rate)(x)
    x = layers.Dense(32, activation='relu')(x)
    x = layers.Dropout(dropout_rate)(x)
    
    # Binary classification output (up/down)
    if n_classes == 2:
        outputs = layers.Dense(1, activation='sigmoid', dtype='float32')(x)
    else:
        outputs = layers.Dense(n_classes, activation='softmax', dtype='float32')(x)
    
    model = keras.Model(inputs=inputs, outputs=outputs)
    
    # Compile with Adam optimizer
    if n_classes == 2:
        loss = 'binary_crossentropy'
        # Use explicit precision/recall metrics with threshold for binary classification
        # This ensures they work correctly with sigmoid output
        from tensorflow.keras.metrics import Precision, Recall, BinaryAccuracy
        metrics = [
            BinaryAccuracy(name='accuracy'),
            Precision(thresholds=0.5, name='precision'),
            Recall(thresholds=0.5, name='recall')
        ]
    else:
        loss = 'sparse_categorical_crossentropy'
        metrics = ['accuracy']
    
    optimizer = keras.optimizers.Adam(learning_rate=learning_rate)
    if use_mixed_precision:
        optimizer = mixed_precision.LossScaleOptimizer(optimizer)
    
    model.compile(
        optimizer=optimizer,
        loss=loss,
        metrics=metrics
    )
    
    return model

