#!/usr/bin/env python3
"""
Test the improved Transformer with Phase 1 enhancements
"""

import os
import sys
from pathlib import Path

# Set PYTHONPATH for local packages
local_packages_path = str(Path.cwd() / 'local_packages')
sys.path.insert(0, local_packages_path)

import numpy as np
import pandas as pd
from pdr_backend.aimodel.keras_wrapper import TransformerClassifierWrapper

def test_improved_transformer():
    """Test the improved transformer with better architecture"""

    print("🧪 TESTING IMPROVED TRANSFORMER")
    print("=" * 40)

    # Create synthetic data
    np.random.seed(42)
    n_samples = 500
    sequence_length = 300
    n_features = sequence_length * 8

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

    # Simple technical indicators
    from ta.trend import SMAIndicator
    from ta.momentum import RSIIndicator

    features = []
    try:
        sma = SMAIndicator(df['close'], window=14)
        if sma.sma_indicator() is not None:
            features.append(sma.sma_indicator().fillna(0).values)

        rsi = RSIIndicator(df['close'], window=14)
        if rsi.rsi() is not None:
            features.append(rsi.rsi().fillna(50).values)
    except:
        pass

    # Add dummy features
    while len(features) < 8:
        features.append(np.random.normal(0, 1, len(df)))

    X_features = np.column_stack(features)

    # Create sequences
    n_sequences = len(X_features) - sequence_length
    X_sequences = []

    for i in range(n_sequences):
        sequence = X_features[i:i+sequence_length]
        X_sequences.append(sequence)

    X = np.array(X_sequences)
    print(f"Created sequences: {X.shape}")

    # Create target
    target_prices = close_prices[sequence_length:sequence_length+n_sequences]
    current_prices = close_prices[sequence_length-1:sequence_length+n_sequences-1]
    y = (target_prices > current_prices).astype(int)

    print(f"Training samples: {len(X)}, Target distribution: {np.bincount(y)}")

    # Test improved transformer with focal loss
    print("\n🤖 TESTING IMPROVED TRANSFORMER WITH FOCAL LOSS")
    print("Features: GELU activation, Focal Loss, Label smoothing, Early stopping, Layer normalization")

    transformer = TransformerClassifierWrapper(
        sequence_length=sequence_length,
        epochs=10,  # Short for testing
        batch_size=64,
        verbose=1,
        random_state=42,
        transformer_layers=4,
        transformer_heads=6,
        transformer_hidden=128,
        dropout_rate=0.116,
        learning_rate=0.003,
        use_mixed_precision=False,
        label_smoothing=0.1,  # Add label smoothing
        focal_loss=True,      # Enable focal loss
        focal_loss_alpha=0.25,
        focal_loss_gamma=2.0
    )

    print("🚀 STARTING TRAINING...")
    transformer.fit(X, y)

    # Check final accuracy
    if hasattr(transformer, 'training_accuracy_') and transformer.training_accuracy_ is not None:
        accuracy = transformer.training_accuracy_
        print(".4f")
        print(".1f")
        print(".1f")

        if accuracy > 0.55:
            print("✅ SUCCESS: Improved transformer working!")
            return True
        elif accuracy > 0.52:
            print("👍 GOOD: Better than baseline")
            return True
        else:
            print("⚠️  NEEDS MORE WORK: Still below target")
            return False
    else:
        print("❌ ERROR: No accuracy recorded")
        return False

if __name__ == "__main__":
    success = test_improved_transformer()
    sys.exit(0 if success else 1)