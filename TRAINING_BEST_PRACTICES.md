# Best Practices for Training 10+ Feeds & Higher Accuracy

## Table of Contents
1. [Training Strategy](#training-strategy)
2. [Model Configuration](#model-configuration)
3. [Data Quality](#data-quality)
4. [Training Timing](#training-timing)
5. [Resource Management](#resource-management)
6. [Accuracy Optimization](#accuracy-optimization)
7. [Monitoring & Evaluation](#monitoring--evaluation)

---

## 1. Training Strategy

### Sequential vs Parallel Training

**Current Implementation: Sequential (Recommended)**
- ✅ **Sequential training** (one feed at a time) is currently implemented
- ✅ Prevents GPU memory issues
- ✅ Easier to debug and monitor
- ✅ More stable for production

**Why NOT parallel:**
- ❌ GPU memory constraints (RTX 3090: 24GB shared across all feeds)
- ❌ Risk of OOM errors
- ❌ Harder to track which feed failed

### Training Order Best Practices

```yaml
# Recommended: Train high-priority feeds first
Priority order:
1. High-volume feeds (BTC, ETH) - most important
2. Medium-volume feeds (BNB, SOL)
3. Lower-volume feeds (others)
```

### Training Frequency

```yaml
# Current: train_every_n_epochs: 10
# For 5m candles: 10 epochs = 50 minutes
# For 1h candles: 10 epochs = 10 hours

Best practices:
- 5m feeds: train_every_n_epochs: 10-12 (retrain every 50-60 min)
- 1h feeds: train_every_n_epochs: 10-24 (retrain every 10-24 hours)
- More frequent = better adaptation, but slower
- Less frequent = faster, but may miss market changes
```

---

## 2. Model Configuration

### Optimal Hyperparameters (Based on Your Setup)

```yaml
aimodel_ss:
  approach: ClassifCNNLSTM  # ✅ Best for time series
  
  # Data configuration
  max_n_train: 6000-10000   # ✅ More data = better (if available)
  autoregressive_n: 250-300 # ✅ Longer sequences capture more patterns
  
  # CNN-LSTM hyperparameters (optimized for RTX 3090)
  cnn_lstm_epochs: 50-100   # ✅ More epochs = better (if not overfitting)
  cnn_lstm_batch_size: 256-512  # ✅ Larger = faster (GPU dependent)
  cnn_lstm_cnn_filters: [16, 32] or [32, 64]  # ✅ Start small, increase if needed
  cnn_lstm_n_cnn_layers: 2-3  # ✅ 2 is optimal, 3 if complex patterns
  cnn_lstm_lstm_units: 64-128  # ✅ 64 is good, 128 for complex patterns
  cnn_lstm_n_lstm_layers: 2    # ✅ 2 is optimal
  cnn_lstm_dropout_rate: 0.2-0.3  # ✅ Prevent overfitting
  cnn_lstm_learning_rate: 0.0001-0.001  # ✅ Lower = more stable
  
  # Advanced settings
  mixed_precision: true  # ✅ 2x speed on RTX 3090
  weight_recent: 10x_5x  # ✅ Weight recent data more (crypto changes fast)
  balance_classes: None  # ✅ Let model handle imbalance naturally
```

### Hyperparameter Tuning Strategy

1. **Start with conservative values** (current config is good)
2. **Increase complexity gradually:**
   - If accuracy < 55%: Increase `lstm_units` to 128
   - If accuracy < 60%: Add more CNN filters [32, 64, 128]
   - If overfitting: Increase `dropout_rate` to 0.3
3. **Monitor training loss:**
   - Loss should decrease steadily
   - If loss plateaus: Increase learning rate slightly
   - If loss oscillates: Decrease learning rate

---

## 3. Data Quality

### Data Requirements

```yaml
# Minimum data needed
lake_ss:
  st_timestr: 450 days ago  # ✅ Enough for max_n_train=6000 + buffer
  # For autoregressive_n=250, need at least:
  # 6000 (training) + 250 (sequence) + 100 (buffer) = 6350 candles
  # 5m: 6350 * 5min = ~22 days minimum
  # 1h: 6350 hours = ~265 days minimum
```

### Data Quality Checks

1. **Check for missing data:**
   ```python
   # Look for warnings in logs:
   # "Training data has no variation" = bad data
   # "constant prices detected" = need more data
   ```

2. **Ensure sufficient variation:**
   - Price movements should have realistic volatility
   - Avoid periods with constant prices
   - Use `transform: RelDiff` (relative differences) for better normalization

3. **Feature engineering:**
   ```yaml
   ta_features: ["rsi", "macd"]  # ✅ Good starting point
   # Can add more:
   # - ["rsi", "macd", "bbands"]  # Bollinger Bands
   # - ["rsi", "macd", "ema"]     # Exponential Moving Average
   # - ["rsi", "macd", "stoch"]   # Stochastic Oscillator
   ```

---

## 4. Training Timing

### When to Train

**Current Pattern (Recommended):**
```
Iteration 1:  Train all feeds → return (no prediction)
Iteration 2-10: Predict only (use cached models)
Iteration 11: Train all feeds → return (no prediction)
Iteration 12-20: Predict only
...and so on
```

**Why this works:**
- ✅ Training and prediction are separated
- ✅ Models are ready before predictions
- ✅ No race conditions
- ✅ Matches mainnet behavior

### Training Window

```yaml
# Train when NOT in prediction window
# Prediction window: last 180 seconds before epoch end
# Training takes 3-6 minutes per feed
# So train at least 5 minutes before prediction window opens
```

---

## 5. Resource Management

### GPU Memory Management

**For RTX 3090 (24GB VRAM):**

```yaml
# Current settings (good):
cnn_lstm_batch_size: 256  # Auto-adjusted to 512 for small models
mixed_precision: true     # Uses float16 = 2x memory efficiency

# If running out of memory:
# 1. Reduce batch_size to 128
# 2. Reduce lstm_units to 32
# 3. Reduce cnn_filters to [8, 16]
```

### Training Time Estimates

```
Per feed training time (RTX 3090):
- 50 epochs: ~1-2 minutes
- 100 epochs: ~2-4 minutes

For 10 feeds:
- Sequential: 10-20 minutes total
- This is acceptable for train_every_n_epochs: 10
```

### CPU vs GPU

```yaml
# Always use GPU if available
# CPU training is 10-20x slower
# Check logs: "GPU available: 1 device(s)" = good
```

---

## 6. Accuracy Optimization

### Target Accuracy Levels

```
Baseline (random): 50%
Acceptable: 52-55%
Good: 55-60%
Excellent: 60-65%
Exceptional: 65%+
```

### Strategies to Improve Accuracy

#### 1. **Increase Training Data**
```yaml
max_n_train: 6000 → 8000 → 10000
# More data = better generalization
# But diminishing returns after 10000
```

#### 2. **Longer Sequences**
```yaml
autoregressive_n: 250 → 300 → 500
# Longer sequences capture more patterns
# But slower training and more memory
```

#### 3. **More Features**
```yaml
ta_features: ["rsi", "macd"] → ["rsi", "macd", "bbands", "ema"]
# More features = more information
# But risk of overfitting
```

#### 4. **Ensemble Methods** (Future)
- Train multiple models with different hyperparameters
- Average predictions for better accuracy
- Currently not implemented, but could add

#### 5. **Feature Selection**
```yaml
# Use feature importance to select best features
calc_imps: true  # ✅ Already enabled
# Review feature importance logs
# Remove low-importance features
```

#### 6. **Data Augmentation**
```yaml
# Already implemented: weight_recent: 10x_5x
# Weights recent data more heavily
# Crypto markets change fast, so this helps
```

### Common Issues & Fixes

| Issue | Symptom | Solution |
|-------|---------|----------|
| Overfitting | High train acc, low test acc | Increase dropout_rate, reduce model size |
| Underfitting | Low train acc, low test acc | Increase model size, more epochs |
| Stuck at 50% | Loss = 0.693, acc = 0.5 | Check data quality, normalize inputs |
| Memory errors | OOM during training | Reduce batch_size, use mixed_precision |
| Slow training | >5 min per feed | Use GPU, increase batch_size |

---

## 7. Monitoring & Evaluation

### Key Metrics to Monitor

1. **Training Metrics:**
   ```
   - Loss: Should decrease (target: <0.65)
   - Accuracy: Should increase (target: >55%)
   - Precision: Should be >0.5
   - Recall: Should be >0.5
   ```

2. **Prediction Metrics:**
   ```
   - Model accuracy: Track over time
   - Profit/loss: Track cumulative profit
   - Win rate: Track correct predictions
   ```

3. **System Metrics:**
   ```
   - Training time per feed
   - GPU utilization
   - Memory usage
   ```

### Logging Best Practices

```python
# Current logs show:
# - Training start/completion per feed
# - Model accuracy
# - Loss values
# - Class distribution

# Monitor for:
# - "Training data has only one class" = BAD
# - "constant prices detected" = BAD
# - Loss stuck at 0.693 = BAD (model not learning)
# - Accuracy >55% = GOOD
```

### Evaluation Strategy

1. **Backtesting:**
   - Use simulation mode to test strategies
   - Run multisim to find optimal hyperparameters
   - Compare different configurations

2. **Live Monitoring:**
   - Track accuracy over time
   - Monitor profit/loss
   - Adjust hyperparameters if accuracy drops

3. **A/B Testing:**
   - Test different hyperparameters
   - Compare results
   - Keep best configuration

---

## 8. Recommended Configuration for 10+ Feeds

### Production-Ready Config

```yaml
aimodel_data_ss:
  max_n_train: 8000        # More data for better accuracy
  autoregressive_n: 300    # Longer sequences
  transform: RelDiff       # Better normalization

aimodel_ss:
  approach: ClassifCNNLSTM
  train_every_n_epochs: 10  # Retrain every 50 min (5m feeds)
  
  # Optimized for accuracy
  cnn_lstm_epochs: 75      # More epochs for better learning
  cnn_lstm_batch_size: 256 # Good balance
  cnn_lstm_cnn_filters: [32, 64]  # More filters
  cnn_lstm_n_cnn_layers: 2
  cnn_lstm_lstm_units: 128  # More units for complex patterns
  cnn_lstm_n_lstm_layers: 2
  cnn_lstm_dropout_rate: 0.25  # Slightly higher to prevent overfitting
  cnn_lstm_learning_rate: 0.0001
  
  mixed_precision: true
  weight_recent: 10x_5x
  calc_imps: true
```

### Performance vs Accuracy Trade-offs

| Setting | Performance | Accuracy | Recommendation |
|---------|-------------|----------|----------------|
| epochs: 50 | Fast | Good | Start here |
| epochs: 75 | Medium | Better | Recommended |
| epochs: 100 | Slow | Best | If accuracy <60% |
| lstm_units: 64 | Fast | Good | Start here |
| lstm_units: 128 | Medium | Better | Recommended |
| max_n_train: 6000 | Fast | Good | Start here |
| max_n_train: 8000 | Medium | Better | Recommended |
| max_n_train: 10000 | Slow | Best | If data available |

---

## 9. Troubleshooting Checklist

### If Accuracy is Low (<55%):

- [ ] Check data quality (no constant prices)
- [ ] Increase `max_n_train` to 8000-10000
- [ ] Increase `autoregressive_n` to 300
- [ ] Increase `lstm_units` to 128
- [ ] Add more TA features
- [ ] Check for class imbalance (should be ~50/50)
- [ ] Verify normalization is working (mean≈0, std≈1)

### If Training is Slow:

- [ ] Ensure GPU is being used
- [ ] Enable `mixed_precision: true`
- [ ] Increase `batch_size` to 512
- [ ] Reduce `epochs` if acceptable
- [ ] Check GPU utilization (should be >80%)

### If Memory Errors:

- [ ] Reduce `batch_size` to 128
- [ ] Enable `mixed_precision: true`
- [ ] Reduce `lstm_units` to 64
- [ ] Reduce `cnn_filters` to [16, 32]
- [ ] Train feeds sequentially (already done)

---

## 10. Quick Reference

### Optimal Settings Summary

```yaml
# For 10+ feeds, high accuracy:
max_n_train: 8000
autoregressive_n: 300
epochs: 75
batch_size: 256-512
lstm_units: 128
cnn_filters: [32, 64]
dropout: 0.25
learning_rate: 0.0001
train_every_n_epochs: 10
mixed_precision: true
```

### Expected Performance

- **Training time:** 1.5-3 min per feed (RTX 3090)
- **Total for 10 feeds:** 15-30 minutes
- **Accuracy target:** 55-65%
- **Memory usage:** 8-12GB VRAM per feed

---

## Conclusion

The current implementation is well-optimized. For 10+ feeds:

1. ✅ **Sequential training** is correct (prevents memory issues)
2. ✅ **Current hyperparameters** are good starting point
3. ✅ **Training frequency** (every 10 epochs) is reasonable
4. ✅ **GPU usage** with mixed precision is optimal

**To improve accuracy:**
- Increase `max_n_train` to 8000-10000
- Increase `autoregressive_n` to 300
- Increase `lstm_units` to 128
- Add more TA features
- Monitor and adjust based on results

**To improve speed:**
- Already using GPU with mixed precision ✅
- Batch size auto-optimization ✅
- Sequential training prevents OOM ✅

The key is **monitoring and iterative improvement** based on your specific data and market conditions.

