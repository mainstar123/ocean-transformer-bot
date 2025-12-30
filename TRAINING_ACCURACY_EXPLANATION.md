# Why Training Accuracies Differ by Feed

## Overview

Each feed (e.g., "binance BTC/USDT c 5m", "binance ETH/USDT c 5m") has its own trained model, and these models achieve different accuracies. This is **expected and normal** behavior.

## Why Accuracies Differ

### 1. **Different Market Characteristics**
Each cryptocurrency pair has unique market dynamics:
- **Volatility**: BTC may be more stable than smaller altcoins
- **Liquidity**: Major pairs (BTC, ETH) have higher liquidity than smaller pairs
- **Market cycles**: Different coins may be in different phases of their market cycles
- **Correlation**: Some pairs move together (e.g., BTC and ETH), others are more independent

### 2. **Different Data Patterns**
- **Price ranges**: BTC trades at ~$60k-70k, while smaller coins trade at much lower prices
- **Volume patterns**: Trading volume varies significantly between pairs
- **Trend strength**: Some pairs have stronger trends, others are more random
- **Noise levels**: Some markets are "noisier" (harder to predict) than others

### 3. **Model Training Differences**
Even with the same hyperparameters, each model:
- Trains on **different historical data** (each feed's own price history)
- Learns **different patterns** specific to that asset
- May converge to **different local minima** during training
- Has **different class distributions** (imbalance between up/down predictions)

### 4. **Data Quality**
- **Data completeness**: Some feeds may have more complete historical data
- **Outliers**: Different feeds have different outlier patterns
- **Missing values**: Some feeds may have more gaps in historical data

## Example: Why BTC vs ETH Accuracies Differ

```
BTC/USDT: 58.5% accuracy
ETH/USDT: 56.2% accuracy
```

**Possible reasons:**
1. **BTC is more predictable**: As the dominant cryptocurrency, BTC often leads market movements and has more predictable patterns
2. **ETH has more volatility**: ETH may have more sudden price movements (DeFi events, upgrades) that are harder to predict
3. **Different correlation patterns**: ETH may be more correlated with other assets, making it harder to predict independently
4. **Training data differences**: The historical data for BTC vs ETH may have different characteristics

## What This Means

### ✅ **This is Normal**
- Different accuracies per feed are **expected**
- It's not a bug or error
- Each model is learning patterns specific to its asset

### 📊 **What to Monitor**
1. **Consistency**: Does a feed consistently achieve similar accuracy across training iterations?
2. **Trends**: Is accuracy improving or degrading over time?
3. **Outliers**: Are there feeds with unusually high or low accuracy?
4. **Profitability**: Higher accuracy doesn't always mean higher profit (consider stake amounts, market conditions)

### 🎯 **Optimization Opportunities**
If you want to improve accuracy for specific feeds:
1. **Hyperparameter tuning**: Adjust `cnn_lstm_epochs`, `cnn_lstm_batch_size`, etc. per feed
2. **Feature engineering**: Add more technical indicators or external data
3. **Data preprocessing**: Adjust `max_n_train`, `autoregressive_n` per feed
4. **Model architecture**: Try different CNN/LSTM configurations per feed

## CSV Logging

The bot now logs training accuracy to `logs/training_accuracy.csv`:
- **Columns**: Feed names (e.g., "binance BTC/USDT c 5m")
- **Rows**: Training iteration numbers (1, 11, 21, etc.)
- **Cells**: Accuracy values (0.0-1.0) for that feed at that training iteration

This allows you to:
- Track accuracy trends over time per feed
- Compare accuracies across feeds
- Identify which feeds are performing best/worst
- Make data-driven decisions about which feeds to focus on

## Example CSV Output

```csv
training_iter,binance BTC/USDT c 5m,binance ETH/USDT c 5m,binance BNB/USDT c 5m
1,0.585000,0.562000,0.551000
11,0.592000,0.568000,0.549000
21,0.588000,0.571000,0.554000
```

## Conclusion

**Different accuracies per feed are normal and expected.** Each feed represents a different asset with unique market characteristics, and the model learns patterns specific to that asset. Use the CSV logging to track trends and identify optimization opportunities.

