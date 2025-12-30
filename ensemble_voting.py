#!/usr/bin/env python3
"""
Ensemble Voting System for Improved Accuracy
Combines multiple Transformer models with different configurations
"""

import numpy as np
from typing import List, Dict, Any
from pdr_backend.aimodel.keras_wrapper import TransformerClassifierWrapper

class EnsembleVoting:
    """Ensemble voting system using multiple Transformer models"""

    def __init__(self, n_models: int = 3):
        self.n_models = n_models
        self.models = []
        self.model_configs = []

    def _get_model_configs(self) -> List[Dict[str, Any]]:
        """Get different model configurations for ensemble"""
        configs = [
            # Model 1: Balanced configuration
            {
                'transformer_layers': 3,
                'transformer_heads': 6,
                'transformer_hidden': 128,
                'dropout_rate': 0.1,
                'learning_rate': 0.001,
                'label_smoothing': 0.1,
                'focal_loss': True,
                'focal_loss_alpha': 0.25,
                'focal_loss_gamma': 2.0
            },
            # Model 2: Deeper network
            {
                'transformer_layers': 4,
                'transformer_heads': 8,
                'transformer_hidden': 192,
                'dropout_rate': 0.15,
                'learning_rate': 0.0008,
                'label_smoothing': 0.05,
                'focal_loss': False,
                'focal_loss_alpha': 0.25,
                'focal_loss_gamma': 2.0
            },
            # Model 3: Wider network
            {
                'transformer_layers': 2,
                'transformer_heads': 12,
                'transformer_hidden': 256,
                'dropout_rate': 0.2,
                'learning_rate': 0.002,
                'label_smoothing': 0.15,
                'focal_loss': True,
                'focal_loss_alpha': 0.3,
                'focal_loss_gamma': 1.5
            }
        ]

        return configs[:self.n_models]

    def fit(self, X: np.ndarray, y: np.ndarray, epochs: int = 50, batch_size: int = 64):
        """Train ensemble of models"""
        print(f"🏗️  BUILDING ENSEMBLE: {self.n_models} models")

        configs = self._get_model_configs()

        for i, config in enumerate(configs):
            print(f"\n🤖 TRAINING MODEL {i+1}/{self.n_models}")
            print(f"Config: layers={config['transformer_layers']}, heads={config['transformer_heads']}, hidden={config['transformer_hidden']}")

            model = TransformerClassifierWrapper(
                sequence_length=None,  # Will be inferred
                epochs=epochs,
                batch_size=batch_size,
                verbose=1,
                random_state=42 + i,  # Different seed for each model
                **config
            )

            model.fit(X, y)
            self.models.append(model)
            self.model_configs.append(config)

            # Store training accuracy
            accuracy = getattr(model, 'training_accuracy_', 0.5)
            print(".4f")

        print(f"\n✅ ENSEMBLE TRAINING COMPLETE: {len(self.models)} models ready")

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Predict probabilities using ensemble voting"""
        if not self.models:
            raise ValueError("Ensemble not trained. Call fit() first.")

        # Get predictions from all models
        all_predictions = []
        for model in self.models:
            try:
                pred = model.predict_proba(X)
                all_predictions.append(pred)
            except:
                # If prediction fails, skip this model
                continue

        if not all_predictions:
            raise ValueError("All models failed to predict")

        # Average predictions across all models
        ensemble_pred = np.mean(all_predictions, axis=0)

        return ensemble_pred

    def predict(self, X: np.ndarray) -> np.ndarray:
        """Predict classes using ensemble voting"""
        proba = self.predict_proba(X)
        return (proba[:, 1] > 0.5).astype(int)

    def get_ensemble_accuracy(self, X: np.ndarray, y: np.ndarray) -> float:
        """Calculate ensemble accuracy"""
        predictions = self.predict(X)
        accuracy = np.mean(predictions == y)
        return accuracy

def test_ensemble():
    """Test the ensemble system"""
    print("🧪 TESTING ENSEMBLE VOTING SYSTEM")
    print("=" * 40)

    # Create simple test data
    np.random.seed(42)
    n_samples = 200
    sequence_length = 100
    n_features = sequence_length * 4

    # Generate simple synthetic data
    X = np.random.normal(0, 1, (n_samples, sequence_length, 4))
    y = np.random.randint(0, 2, n_samples)

    print(f"Test data: {X.shape}, Target distribution: {np.bincount(y)}")

    # Test ensemble
    ensemble = EnsembleVoting(n_models=2)  # Use 2 models for faster testing

    print("\n🚀 TRAINING ENSEMBLE...")
    ensemble.fit(X, y, epochs=5, batch_size=32)

    # Test predictions
    print("\n🔮 TESTING PREDICTIONS...")
    predictions = ensemble.predict(X)
    accuracy = ensemble.get_ensemble_accuracy(X, y)

    print(".4f")
    print(".1f")

    if accuracy > 0.55:
        print("✅ SUCCESS: Ensemble working well!")
        return True
    else:
        print("⚠️  ENSEMBLE NEEDS TUNING")
        return False

if __name__ == "__main__":
    import sys
    success = test_ensemble()
    sys.exit(0 if success else 1)
