# Concurrent Bots Operation Guide

## Architecture Overview

The prediction and trading bots operate as **separate processes** that integrate via the blockchain:

```
┌─────────────────┐         ┌──────────────┐         ┌─────────────────┐
│ Predictoor Bot  │────────▶│  Blockchain  │────────▶│  Trading Bot    │
│ (ML Predictions)│         │  (Subgraph)  │         │  (Executes)     │
└─────────────────┘         └──────────────┘         └─────────────────┘
     │                            │                          │
     │ Submits predictions        │                          │
     │                            │                          │
     ▼                            ▼                          ▼
  Smart Contracts            Subgraph Index              Exchange Trades
```

**No Direct Communication**: Bots coordinate through decentralized blockchain feeds.

## Current Configuration

### Predictoor Bot (predictoor-bot.service)
- **Feed**: Binance BTC/USDT 5m (10 feeds)
- **Stake**: 15 OCEAN base (dynamic staking enabled)
- **Model**: CNN-LSTM with Run #3 hyperparameters (62.5% accuracy)
- **Contract**: `0xC735300f76Ef2713dEc6c13a8083B5fd0F76FCce` (your deployed)
- **Logs**: `logs/bot_stdout.log`

### Trading Bot (trader-bot.service)
- **Feed**: Binance BTC/USDT 5m (matches predictoor)
- **Confidence Threshold**: 0.06 (6%)
- **Position Size**: 0.05 BTC (~$4,400 per trade)
- **Stop Loss**: 2.5%
- **Take Profit**: 10%
- **Logs**: `logs/trader_stdout.log`

## Setup Commands

```bash
# 1. Setup trader service
sudo ./setup_trader_service.sh

# 2. Start both services
sudo systemctl start predictoor-bot
sudo systemctl start trader-bot

# 3. Enable auto-start on boot
sudo systemctl enable predictoor-bot
sudo systemctl enable trader-bot

# 4. Check status
sudo systemctl status predictoor-bot
sudo systemctl status trader-bot
```

## Monitoring

### View Logs
```bash
# Predictoor bot (predictions)
tail -f logs/bot_stdout.log | grep -E "Submitting|Tx submitted|payout"

# Trading bot (trades)
tail -f logs/trader_stdout.log | grep -E "prediction|Trade|Position"

# Both bots
tail -f logs/bot_stdout.log logs/trader_stdout.log
```

### Check Service Status
```bash
# Quick status check
systemctl is-active predictoor-bot trader-bot

# Detailed status
sudo systemctl status predictoor-bot trader-bot
```

## Expected Behavior

### Predictoor Bot Flow
1. Trains model every 5 epochs (~25 minutes)
2. Submits predictions 180s before epoch end
3. Claims payouts when available
4. Wallet manager transfers excess OCEAN

### Trading Bot Flow
1. Queries blockchain for new predictions
2. Filters by confidence threshold (0.06)
3. Opens positions when criteria met
4. Closes positions in next epoch

### Integration
- Trading bot reads predictions submitted by predictoor bot
- Both bots use same feed (Binance BTC/USDT 5m)
- No direct communication - fully decentralized

## Resource Requirements

- **CPU**: Prediction bot intensive during training (2-5 min), trader lightweight
- **Memory**: 2GB+ RAM for concurrent operation
- **Storage**: Shared `lake_data/` for historical feeds
- **ROSE**: 50+ tokens for gas fees (both bots)
- **OCEAN**: 200-300 for staking (predictoor bot)
- **USD**: $5,000-10,000 for trading positions

## Troubleshooting

### Service Won't Start
```bash
# Check logs
sudo journalctl -xeu predictoor-bot
sudo journalctl -xeu trader-bot

# Check if process already running
ps aux | grep -E "predictoor|trader" | grep -v grep
```

### No Trades Executing
- Check if predictions are being submitted (predictoor bot logs)
- Verify confidence threshold (0.06 = 6%)
- Check ROSE balance for gas fees
- Verify exchange connection (Binance API)

### High Gas Usage
- Both bots use ROSE tokens
- Maintain 50+ ROSE balance
- Monitor gas consumption in logs

## Profit Optimization

Based on your 58.10% accuracy:
- **Prediction Bot**: ~+2.88 OCEAN per epoch (18 stake × 0.16 return)
- **Trading Bot**: ~$80-120 weekly (scaled from your $57.85 performance)
- **Combined**: ~$1,240-1,280 weekly potential

## Risk Management

- Never exceed 5% account per trade
- Monitor funding rates for perps
- Weekly performance reviews
- Adjust parameters based on market conditions
