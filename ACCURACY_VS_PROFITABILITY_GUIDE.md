# Training Accuracy vs. Profitability Guide

## Key Question: Can Low Accuracy Feeds Still Be Profitable?

**Short Answer: YES, but it depends on several factors.**

## Understanding the Relationship

### 1. **Training Accuracy ≠ Prediction Accuracy**

- **Training Accuracy**: Measured on historical data during model training (what you see in CSV)
- **Prediction Accuracy**: Actual accuracy on new, unseen data (what matters for profits)

These can differ significantly:
- **Overfitting**: High training accuracy (65%+) but poor prediction accuracy (50-52%)
- **Underfitting**: Low training accuracy (52-55%) but decent prediction accuracy (53-56%)
- **Generalization**: Model may perform better on real data than training data suggests

### 2. **Accuracy vs. Profitability**

Even with **50-55% accuracy**, you can make profits if:

#### ✅ **You Have an Edge**
- **Above 50%**: Any accuracy > 50% means you're better than random guessing
- **52-55% accuracy**: Can be very profitable with proper stake management
- **Example**: With 53% accuracy and proper staking, you can make consistent profits

#### ✅ **Dynamic Staking Adjusts Automatically**

The bot's dynamic staking system automatically adjusts stake amounts based on accuracy:

```python
# From dynamic_stake_calculator.py
if accuracy > 0.65:      # Excellent: 1.6x stake (65% - 50%) * 4.0 + 1.0
    multiplier = 1.0 + ((accuracy - 0.50) * 4.0)  # = 1.6x
elif accuracy > 0.55:    # Good: 1.15x stake
    multiplier = 1.0 + ((accuracy - 0.50) * 3.0)  # = 1.15x
elif accuracy > 0.52:    # Above breakeven: 1.04x stake
    multiplier = 1.0 + ((accuracy - 0.50) * 2.0)  # = 1.04x
elif accuracy >= 0.50:   # Breakeven: 1.0x stake (neutral)
    multiplier = 1.0
elif accuracy >= 0.48:   # Below breakeven: 0.96x stake (reduced)
    multiplier = max(0.5, accuracy * 2.0)  # = 0.96x
else:                    # Very poor: 0.1x stake (minimal)
    multiplier = 0.1
```

**What this means:**
- **High accuracy feeds (60%+)**: Stake **more** (1.4x-1.6x base stake)
- **Medium accuracy feeds (52-55%)**: Stake **slightly more** (1.04x-1.15x)
- **Low accuracy feeds (48-50%)**: Stake **less** (0.96x-1.0x)
- **Very low accuracy (<48%)**: Stake **minimal** (0.1x)

#### ✅ **Other Factors Matter Too**

The bot considers multiple factors beyond just accuracy:

1. **Confidence**: High confidence predictions get higher stakes
2. **Volatility**: Higher volatility = bigger potential payouts
3. **Recent Performance**: Recent wins increase stake amounts
4. **Market Conditions**: Data Farming rewards availability

### 3. **Real-World Examples**

#### Example 1: Low Accuracy But Profitable
```
Feed: binance DOGE/USDT c 5m
Training Accuracy: 52.5%
Actual Prediction Accuracy: 53.2%
Stake Multiplier: 1.05x (slightly above base)
Result: PROFITABLE ✅
Why: 
- Still above 50% (better than random)
- Dynamic staking reduces risk
- High volatility = bigger wins when correct
```

#### Example 2: High Accuracy But Less Profitable
```
Feed: binance BTC/USDT c 5m
Training Accuracy: 58.5%
Actual Prediction Accuracy: 57.8%
Stake Multiplier: 1.34x (higher stake)
Result: PROFITABLE ✅
Why:
- Higher accuracy = more consistent wins
- Higher stakes = bigger profits per win
- Lower volatility = more predictable
```

#### Example 3: Very Low Accuracy (Not Profitable)
```
Feed: binance TRX/USDT c 5m
Training Accuracy: 47.5%
Actual Prediction Accuracy: 48.1%
Stake Multiplier: 0.1x (minimal stake)
Result: SLIGHT LOSS ❌
Why:
- Below 50% = worse than random
- Bot automatically reduces stake to minimize losses
- Should consider removing this feed
```

## Feed Selection Strategy

### ✅ **Keep These Feeds**

1. **Accuracy ≥ 50%**: Any feed with 50%+ accuracy can be profitable
2. **Consistent Performance**: Feeds that maintain 50%+ across multiple training iterations
3. **Improving Trends**: Feeds where accuracy is increasing over time
4. **High Volatility + Decent Accuracy**: Even 51-52% accuracy can be very profitable if volatility is high

### ⚠️ **Monitor These Feeds**

1. **Accuracy 48-50%**: Borderline - monitor closely
   - If accuracy improves → keep
   - If accuracy degrades → remove
2. **Inconsistent Accuracy**: Large swings (45% → 55% → 48%)
   - May indicate unstable market conditions
   - Consider removing if pattern continues

### ❌ **Remove These Feeds**

1. **Accuracy < 48%**: Consistently below 50%
   - Bot will stake minimal amounts (0.1x)
   - Not worth the gas fees and risk
2. **Declining Trend**: Accuracy consistently decreasing
   - Example: 55% → 52% → 49% → 47%
   - Market conditions may have changed
3. **Very Low Volume**: Feeds with minimal trading activity
   - Harder to predict accurately
   - Less liquidity = higher risk

## Recommended Approach

### **Option 1: Run All Feeds (Recommended for Start)**

1. **Start with all feeds** (let the bot run for 1-2 weeks)
2. **Monitor the CSV file** (`logs/training_accuracy.csv`)
3. **Track actual profits** from each feed (check simulation results or mainnet logs)
4. **Remove feeds** that:
   - Have accuracy < 48% consistently
   - Show declining trends
   - Generate losses despite dynamic staking

**Advantages:**
- Bot automatically adjusts stakes (low accuracy = low stakes)
- You get real data on which feeds are profitable
- Some "low accuracy" feeds may surprise you with profits

### **Option 2: Selective Feed Selection**

If you want to be more conservative:

1. **Run simulation first** (`./run_bot.sh sim`)
2. **Check accuracy CSV** after simulation
3. **Select only feeds** with:
   - Training accuracy ≥ 52%
   - Consistent performance across iterations
   - Positive profit in simulation

**Advantages:**
- Lower risk
- Focus on best-performing feeds
- Less gas fees (fewer predictions)

**Disadvantages:**
- May miss profitable feeds with 50-52% accuracy
- Less diversification
- Simulation accuracy may not match mainnet

## Key Metrics to Monitor

### 1. **Training Accuracy** (from CSV)
- Track trends over time
- Look for consistency
- Identify improving/degrading feeds

### 2. **Actual Prediction Accuracy** (from logs/simulation)
- Compare to training accuracy
- Check for overfitting (high training, low prediction)
- Monitor actual performance

### 3. **Profitability** (from logs/simulation)
- **Most important metric**: Are you making money?
- Some feeds may have lower accuracy but higher profits (due to volatility)
- Track profit per feed if possible

### 4. **Stake Multipliers** (from logs)
- Check if dynamic staking is working
- Low accuracy feeds should have low multipliers
- High accuracy feeds should have high multipliers

## Example Decision Matrix

| Training Accuracy | Dynamic Stake | Recommendation | Action |
|------------------|---------------|----------------|--------|
| ≥ 60% | 1.4x - 1.6x | Excellent | ✅ Keep, consider increasing base stake |
| 55-60% | 1.15x - 1.34x | Good | ✅ Keep |
| 52-55% | 1.04x - 1.15x | Decent | ✅ Keep, monitor |
| 50-52% | 1.0x - 1.04x | Breakeven | ⚠️ Keep if profitable, monitor closely |
| 48-50% | 0.96x - 1.0x | Below breakeven | ⚠️ Monitor, remove if not profitable |
| < 48% | 0.1x | Poor | ❌ Remove |

## Conclusion

### **You DON'T need to select only high accuracy feeds**

**Reasons:**
1. **Dynamic staking protects you**: Low accuracy feeds get minimal stakes automatically
2. **50%+ can be profitable**: Even 51-52% accuracy can generate profits
3. **Training ≠ Prediction**: Training accuracy may not reflect real performance
4. **Other factors matter**: Volatility, confidence, and market conditions affect profitability

### **Recommended Strategy:**

1. **Start with all feeds** (let dynamic staking do its job)
2. **Monitor CSV file** for accuracy trends
3. **Track actual profits** per feed
4. **Remove only consistently poor performers** (< 48% accuracy, negative profits)

The bot is designed to handle mixed accuracy feeds automatically. Low accuracy feeds will stake less, high accuracy feeds will stake more. This diversification can actually be beneficial!

## Next Steps

1. **Run the bot** with all feeds for 1-2 weeks
2. **Check `logs/training_accuracy.csv`** regularly
3. **Monitor actual profits** from logs/simulation
4. **Make data-driven decisions** based on real performance, not just training accuracy

