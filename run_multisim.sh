#!/bin/bash

echo "================================"
echo "Ocean Predictoor Multisim Runner"
echo "CNN-LSTM Hyperparameter Optimization"
echo "================================"
echo ""

# Activate virtual environment
echo "Activating virtual environment..."
if [ -f "venv/Scripts/activate" ]; then
    source venv/Scripts/activate  # Windows Git Bash
elif [ -f "venv/bin/activate" ]; then
    source venv/bin/activate  # Linux/Mac
else
    echo "Warning: Virtual environment not found. Continuing anyway..."
fi

# Load environment variables (if exists)
if [ -f "pdr_config.env" ]; then
    echo "Loading environment variables..."
    source pdr_config.env
fi

# Add pdr to PATH
export PATH=$PATH:.

echo "✓ Environment ready"
echo ""
echo "Starting multisim optimization..."
echo "This will test 6,561 different CNN-LSTM configurations to find the best one."
echo ""
echo "Parameters being tested (first 8, ordered by importance):"
echo "  1. Learning Rate: 0.0001, 0.001, 0.01 (3 values)"
echo "  2. Sequence Length (autoregressive_n): 2, 3, 4 (3 values)"
echo "  3. Training Data Size (max_n_train): 2000, 3000, 4000 (3 values)"
echo "  4. LSTM Units: 64, 128, 256 (3 values)"
echo "  5. Epochs: 50, 80, 100 (3 values)"
echo "  6. Dropout Rate: 0.2, 0.3, 0.5 (3 values)"
echo "  7. CNN Filters: [16,32], [32,64], [64,128] (3 values)"
echo "  8. Batch Size: 32, 64, 128 (3 values)"
echo ""
echo "Total combinations: 3^8 = 6,561 simulation runs"
echo ""
echo "Each simulation:"
echo "  - Runs 150 epochs (test_n)"
echo "  - Retrains every 10 epochs (default train_every_n_epochs)"
echo "  - Total retraining events per run: 15"
echo ""
echo "Expected time: Very long (days/weeks depending on hardware)"
echo "  - Each training event takes significant time (CNN-LSTM on CPU)"
echo "  - Consider running on GPU or reducing parameter ranges for faster results"
echo ""
echo "Press Ctrl+C to cancel at any time."
echo ""
sleep 5

# Run multisim
echo "Starting multisim with my_ppss.yaml..."
pdr multisim my_ppss.yaml sapphire-mainnet

echo ""
echo "================================"
echo "Multisim Complete!"
echo "================================"
echo ""
echo "Check the results CSV file to find the best configuration."
echo "The winning config will have the highest accuracy and best performance metrics."
echo ""
echo "Results file: multisim_metrics_<timestamp>.csv"
