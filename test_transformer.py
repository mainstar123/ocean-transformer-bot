#!/usr/bin/env python3
"""
Test script to verify Transformer configuration and training accuracy logging.
Modified to support hyperparameter tuning with command line arguments.
"""

import os
import sys
from pathlib import Path

# Set PYTHONPATH for local packages BEFORE any other imports
local_packages_path = str(Path(__file__).parent / 'local_packages')
sys.path.insert(0, local_packages_path)
os.environ['PYTHONPATH'] = local_packages_path

import argparse
import numpy as np
import pandas as pd

# Add the backend to path
sys.path.insert(0, str(Path(__file__).parent / 'pdr_backend'))

from pdr_backend.aimodel.keras_wrapper import TransformerClassifierWrapper
from pdr_backend.technical_indicators.get_indicator import get_ta_indicator

def test_transformer_training(config_path=None, epochs=10, batch_size=512,
                             learning_rate=0.001, transformer_layers=2,
                             transformer_heads=4, transformer_hidden=128,
                             transformer_dropout_rate=0.1, autoregressive_n=500,
                             label_smoothing=0.0, focal_loss=False,
                             focal_loss_alpha=0.25, focal_loss_gamma=2.0):
    """Test Transformer training with configurable parameters"""

    print("🧪 TESTING TRANSFORMER CONFIGURATION")
    print("=" * 50)
    print(f"Config: layers={transformer_layers}, heads={transformer_heads}, hidden={transformer_hidden}")
    print(f"Training: epochs={epochs}, batch_size={batch_size}, lr={learning_rate}")
    print(f"Data: autoregressive_n={autoregressive_n}, dropout={transformer_dropout_rate}")

    # Create synthetic data similar to what the bot uses
    np.random.seed(42)
    n_samples = 1000  # Smaller dataset for faster tuning
    sequence_length = autoregressive_n  # Use configured sequence length
    n_features_per_timestep = 8  # 8 TA indicators

    # Generate synthetic OHLCV data
    close_prices = np.random.uniform(100, 200, n_samples + sequence_length)
    high_prices = close_prices * np.random.uniform(1.001, 1.02, n_samples + sequence_length)
    low_prices = close_prices * np.random.uniform(0.98, 0.999, n_samples + sequence_length)
    open_prices = close_prices * np.random.uniform(0.995, 1.005, n_samples + sequence_length)
    volumes = np.random.uniform(1000, 10000, n_samples + sequence_length)

    # Create DataFrame
    df = pd.DataFrame({
        'timestamp': range(n_samples + sequence_length),
        'open': open_prices,
        'high': high_prices,
        'low': low_prices,
        'close': close_prices,
        'volume': volumes
    })

    # Calculate technical indicators
    indicators = ['rsi', 'macd', 'bbands', 'stoch', 'willr', 'cci', 'mfi', 'obv']
    ta_features = []

    print(f"📊 Calculating {len(indicators)} technical indicators...")

    for indicator_name in indicators:
        indicator_class = get_ta_indicator(indicator_name)
        if indicator_class:
            indicator = indicator_class(df, 'open', 'high', 'low', 'close', 'volume')
            feature = indicator.calculate()
            if feature is not None:
                ta_features.append(feature.values)
                print(f"  ✓ {indicator_name}: {len(feature)} samples")
            else:
                print(f"  ❌ {indicator_name}: failed to calculate")
        else:
            print(f"  ❌ {indicator_name}: indicator class not found")

    # Stack features
    if ta_features:
        X_features = np.column_stack(ta_features)
        print(f"  📈 Feature matrix shape: {X_features.shape}")

        # Create sequences: for each position i, create a sequence of length sequence_length
        # ending at position i, with 8 features per timestep
        n_sequences = len(X_features) - sequence_length
        X_sequences = []

        for i in range(n_sequences):
            # Get sequence from i to i+sequence_length
            sequence = X_features[i:i+sequence_length]  # Shape: (sequence_length, 8)
            X_sequences.append(sequence)

        X = np.array(X_sequences)  # Shape: (n_sequences, sequence_length, 8)
        print(f"  📈 Sequence matrix shape: {X.shape}")

        # Create target (next price movement: 1 if up, 0 if down)
        # Target is whether price goes up at position i+sequence_length
        target_prices = close_prices[sequence_length:sequence_length+n_sequences]
        current_prices = close_prices[sequence_length-1:sequence_length+n_sequences-1]
        y = (target_prices > current_prices).astype(int)

        print(f"  🎯 Training sequences: {len(X)}, Target distribution: {np.bincount(y)}")

        print(f"  🎯 Training samples: {len(X)}, Target distribution: {np.bincount(y)}")

        # Create Transformer model with configurable parameters
        print("\n🤖 CREATING TRANSFORMER MODEL")
        print("-" * 30)

        transformer = TransformerClassifierWrapper(
            sequence_length=sequence_length,
            epochs=epochs,
            batch_size=batch_size,
            verbose=1,
            random_state=42,
            transformer_layers=transformer_layers,
            transformer_heads=transformer_heads,
            transformer_hidden=transformer_hidden,
            dropout_rate=transformer_dropout_rate,
            learning_rate=learning_rate,
            use_mixed_precision=True,
            label_smoothing=label_smoothing,
            focal_loss=focal_loss,
            focal_loss_alpha=focal_loss_alpha,
            focal_loss_gamma=focal_loss_gamma
        )

        print("🚀 STARTING TRAINING...")
        print("-" * 30)

        # Train the model
        transformer.fit(X, y)

        # Check final accuracy
        if hasattr(transformer, 'training_accuracy_') and transformer.training_accuracy_ is not None:
            accuracy = transformer.training_accuracy_
            print("\n✅ TRAINING COMPLETED!")
            print(f"Final Training Accuracy: {accuracy:.4f} ({accuracy*100:.1f}%)")
            print(f"Improvement vs Random (50%): +{(accuracy-0.5)*100:.1f}%")

            if accuracy > 0.55:
                print("🎉 SUCCESS: Transformer showing good performance!")
            elif accuracy > 0.52:
                print("👍 DECENT: Better than random, room for improvement")
            else:
                print("⚠️  POOR: Needs hyperparameter tuning")
        else:
            print("❌ ERROR: No training accuracy recorded")
            return False

        print("\n📊 MODEL VALIDATION")
        print("-" * 30)

        # Test predictions
        y_pred = transformer.predict(X[:100])  # Test on small subset
        y_proba = transformer.predict_proba(X[:100])

        print(f"Predictions shape: {y_pred.shape}")
        print(f"Probabilities shape: {y_proba.shape}")
        print(f"Prediction distribution: {np.bincount(y_pred.astype(int))}")

        return True

    else:
        print("❌ ERROR: No technical indicators calculated")
        return False

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Test Transformer training with hyperparameters')
    parser.add_argument('--config', type=str, help='Path to config YAML file')
    parser.add_argument('--epochs', type=int, default=10, help='Number of training epochs')
    parser.add_argument('--batch_size', type=int, default=512, help='Batch size for training')
    parser.add_argument('--learning_rate', type=float, default=0.001, help='Learning rate')
    parser.add_argument('--transformer_layers', type=int, default=2, help='Number of transformer layers')
    parser.add_argument('--transformer_heads', type=int, default=4, help='Number of attention heads')
    parser.add_argument('--transformer_hidden', type=int, default=128, help='Hidden dimension size')
    parser.add_argument('--transformer_dropout_rate', type=float, default=0.1, help='Dropout rate')
    parser.add_argument('--autoregressive_n', type=int, default=500, help='Sequence length')
    parser.add_argument('--label_smoothing', type=float, default=0.0, help='Label smoothing factor')
    parser.add_argument('--focal_loss', type=bool, default=False, help='Whether to use focal loss')
    parser.add_argument('--focal_loss_alpha', type=float, default=0.25, help='Focal loss alpha parameter')
    parser.add_argument('--focal_loss_gamma', type=float, default=2.0, help='Focal loss gamma parameter')

    args = parser.parse_args()

    # If config file provided, load hyperparameters from it
    if args.config and Path(args.config).exists():
        import yaml
        with open(args.config, 'r') as f:
            config = yaml.safe_load(f)

        # Override args with config values if they exist
        aimodel_ss = config.get('predictoor_ss', {}).get('aimodel_ss', {})
        aimodel_data_ss = config.get('predictoor_ss', {}).get('aimodel_data_ss', {})

        args.transformer_layers = aimodel_ss.get('transformer_layers', args.transformer_layers)
        args.transformer_heads = aimodel_ss.get('transformer_heads', args.transformer_heads)
        args.transformer_hidden = aimodel_ss.get('transformer_hidden', args.transformer_hidden)
        args.transformer_dropout_rate = aimodel_ss.get('transformer_dropout_rate', args.transformer_dropout_rate)
        args.autoregressive_n = aimodel_data_ss.get('autoregressive_n', args.autoregressive_n)

        print(f"Loaded config from {args.config}")

    success = test_transformer_training(
        config_path=args.config,
        epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.learning_rate,
        transformer_layers=args.transformer_layers,
        transformer_heads=args.transformer_heads,
        transformer_hidden=args.transformer_hidden,
        transformer_dropout_rate=args.transformer_dropout_rate,
        autoregressive_n=args.autoregressive_n,
        label_smoothing=args.label_smoothing,
        focal_loss=args.focal_loss,
        focal_loss_alpha=args.focal_loss_alpha,
        focal_loss_gamma=args.focal_loss_gamma
    )
    sys.exit(0 if success else 1)
