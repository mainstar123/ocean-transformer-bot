# Best Parameters from Multisim Run #5

## 🏆 Performance Summary

**Run Number**: 5  
**Accuracy**: 60.47% (acc_est: 0.6047)  
**F1 Score**: 0.8558  
**Precision**: 0.9583  
**Recall**: 0.7876  
**Profit**: **110.52 OCEAN** (Best profit so far!)  
**Trader Profit**: 0.86 USD

---

## 📊 Parameters (Extracted from CSV)

| Parameter | Value | Location in YAML |
|-----------|-------|------------------|
| `cnn_lstm_learning_rate` | **0.01** | `predictoor_ss.aimodel_ss.cnn_lstm_learning_rate` |
| `autoregressive_n` | **220** | `predictoor_ss.aimodel_data_ss.autoregressive_n` |
| `max_n_train` | **4000** | `predictoor_ss.aimodel_data_ss.max_n_train` |
| `cnn_lstm_lstm_units` | **64** | `predictoor_ss.aimodel_ss.cnn_lstm_lstm_units` |
| `cnn_lstm_epochs` | **50** | `predictoor_ss.aimodel_ss.cnn_lstm_epochs` |
| `cnn_lstm_dropout_rate` | **0.2** | `predictoor_ss.aimodel_ss.cnn_lstm_dropout_rate` |
| `cnn_lstm_cnn_filters` | **[32, 64]** | `predictoor_ss.aimodel_ss.cnn_lstm_cnn_filters` |
| `cnn_lstm_batch_size` | **64** | `predictoor_ss.aimodel_ss.cnn_lstm_batch_size` |
| `train_every_n_epochs` | **8** | `predictoor_ss.aimodel_ss.train_every_n_epochs` |

---

## 🔧 YAML Configuration

Update these sections in `my_ppss.yaml`:

```yaml
predictoor_ss:
  aimodel_data_ss:
    max_n_train: 4000  # Changed from 6000
    autoregressive_n: 220  # Changed from 250
  
  aimodel_ss:
    train_every_n_epochs: 8  # Changed from 10
    cnn_lstm_epochs: 50  # Changed from 20
    cnn_lstm_batch_size: 64  # Changed from 256
    cnn_lstm_cnn_filters: [32, 64]  # Changed from [16, 32]
    cnn_lstm_lstm_units: 64  # No change
    cnn_lstm_dropout_rate: 0.2  # No change
    cnn_lstm_learning_rate: 0.01  # Changed from 0.0001
```

---

## ✅ Why These Parameters Work Well

1. **Learning Rate 0.01**: Higher learning rate allows faster convergence
2. **Autoregressive_n 220**: Good balance between context and training speed
3. **Max_n_train 4000**: Sufficient data without overfitting
4. **Epochs 50**: More training for better model convergence
5. **CNN Filters [32, 64]**: Larger filters capture more complex patterns
6. **Train Every 8 Epochs**: Frequent retraining keeps model fresh
7. **Batch Size 64**: Good balance (will auto-increase on GPU)

---

## 🚀 Next Steps

1. Update `my_ppss.yaml` with these parameters
2. Run simulation to verify performance
3. Compare results with previous configuration

