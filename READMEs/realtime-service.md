# Running Predictoor Bot as a Real-Time Service

**This guide shows you how to run your Predictoor bot 24/7 as a systemd service on a VPS or Linux server.**

## Overview

Running the bot as a systemd service provides:
- ✅ **24/7 operation** - Bot runs continuously, even when you disconnect
- ✅ **Auto-restart** - Automatically restarts if the bot crashes
- ✅ **Auto-start on boot** - Starts automatically after server reboot
- ✅ **Centralized logging** - All logs in one place for easy monitoring
- ✅ **Production-ready** - Standard Linux service management

## Prerequisites

- Linux server (Ubuntu 20.04+ recommended) or VPS
- Root/sudo access
- Bot already configured with `my_ppss.yaml`
- Virtual environment set up (`venv/` directory exists)
- `pdr_config.env` file with your `PRIVATE_KEY` (optional but recommended)

## Quick Start

### Step 1: Setup the Service

On your VPS/server, navigate to your project directory and run:

```bash
cd pdr-backend
sudo ./setup_systemd_service.sh mainnet
```

Or for testnet:

```bash
sudo ./setup_systemd_service.sh testnet
```

This will:
- Create the systemd service file
- Enable auto-start on boot
- Configure logging directories
- Optionally start the service immediately

### Sim & Multisim Services

You can create dedicated services for the simulator or multisim sweeps using the same helper script:

```bash
# One-off simulator
sudo ./setup_systemd_service.sh sim

# Multisim sweeps
sudo ./setup_systemd_service.sh multisim
```

To remove a service that you no longer need:

```bash
sudo ./setup_systemd_service.sh remove sim        # removes predictoor-bot-sim
sudo ./setup_systemd_service.sh remove multisim   # removes predictoor-bot-multisim
```

Each mode writes to its own log files under `logs/` (e.g. `sim_stdout.log`, `multisim_stdout.log`).

### Step 2: Manage the Service

Use the management script for easy control:

```bash
# Start the bot
sudo ./manage_bot_service.sh start

# Stop the bot
sudo ./manage_bot_service.sh stop

# Restart the bot
sudo ./manage_bot_service.sh restart

# Check status
sudo ./manage_bot_service.sh status

# View live logs
sudo ./manage_bot_service.sh logs

# View log file
./manage_bot_service.sh logfile
```

### Step 3: Remove or Recreate a Service

Need to delete a unit (stop/disable/remove) or rebuild it with a fresh config? Use the same setup script with `remove` plus the mode:

```bash
# Remove the multisim service completely
sudo ./setup_systemd_service.sh remove multisim

# Recreate it afterwards if needed
sudo ./setup_systemd_service.sh multisim
```

This removes the `/etc/systemd/system/predictoor-bot-<mode>.service` file, disables the unit, and cleans up the dedicated log files so you can install again without leftovers.

For the sim/multisim services you can use the helper log follower:

```bash
# View simulator logs (stdout & stderr)
./view_logs.sh sim

# View multisim logs
./view_logs.sh multisim

# Watch both streams together
./view_logs.sh both
```

## Manual Setup (Alternative)

If you prefer to set up manually or customize the service:

### 1. Create Service File

```bash
sudo nano /etc/systemd/system/predictoor-bot.service
```

Add this content (adjust paths and user as needed):

```ini
[Unit]
Description=Ocean Predictoor Bot (sapphire-mainnet)
After=network.target

[Service]
Type=simple
User=your_username
Group=your_username
WorkingDirectory=/home/your_username/pdr-backend
Environment="PATH=/home/your_username/pdr-backend/venv/bin:/usr/bin"
Environment="HOME=/home/your_username"
EnvironmentFile=/home/your_username/pdr-backend/pdr_config.env

# Run the bot
ExecStart=/home/your_username/pdr-backend/venv/bin/pdr predictoor /home/your_username/pdr-backend/my_ppss.yaml sapphire-mainnet

# Restart policy
Restart=always
RestartSec=10

# Logging
StandardOutput=append:/home/your_username/pdr-backend/logs/bot_stdout.log
StandardError=append:/home/your_username/pdr-backend/logs/bot_stderr.log

[Install]
WantedBy=multi-user.target
```

### 2. Reload and Enable

```bash
# Reload systemd
sudo systemctl daemon-reload

# Enable auto-start on boot
sudo systemctl enable predictoor-bot

# Start the service
sudo systemctl start predictoor-bot
```

## Service Management Commands

### Using systemctl (Standard Linux)

```bash
# Start the service
sudo systemctl start predictoor-bot

# Stop the service
sudo systemctl stop predictoor-bot

# Restart the service
sudo systemctl restart predictoor-bot

# Check status
sudo systemctl status predictoor-bot

# Enable auto-start on boot
sudo systemctl enable predictoor-bot

# Disable auto-start on boot
sudo systemctl disable predictoor-bot

# View logs (live)
sudo journalctl -u predictoor-bot -f

# View logs (last 100 lines)
sudo journalctl -u predictoor-bot -n 100

# View logs since today
sudo journalctl -u predictoor-bot --since today
```

### Using Management Script

```bash
# All commands (some require sudo)
./manage_bot_service.sh start
./manage_bot_service.sh stop
./manage_bot_service.sh restart
./manage_bot_service.sh status
./manage_bot_service.sh logs
./manage_bot_service.sh logfile
./manage_bot_service.sh enable
./manage_bot_service.sh disable
```

## Monitoring

### Check if Bot is Running

```bash
# Quick status check
sudo systemctl is-active predictoor-bot

# Detailed status
sudo systemctl status predictoor-bot
```

### View Logs

**Option 1: Systemd journal (recommended)**
```bash
# Live logs (follow mode)
sudo journalctl -u predictoor-bot -f

# Last 50 lines
sudo journalctl -u predictoor-bot -n 50

# Logs from last hour
sudo journalctl -u predictoor-bot --since "1 hour ago"
```

**Option 2: Log files**
```bash
# Standard output
tail -f logs/bot_stdout.log

# Standard error
tail -f logs/bot_stderr.log

# Both at once
tail -f logs/bot_*.log
```

### Monitor Resource Usage

```bash
# CPU and memory usage
sudo systemctl status predictoor-bot

# Detailed process info
ps aux | grep predictoor

# System resource monitor
htop
```

## Troubleshooting

### Bot Not Starting

1. **Check service status:**
   ```bash
   sudo systemctl status predictoor-bot
   ```

2. **Check logs for errors:**
   ```bash
   sudo journalctl -u predictoor-bot -n 50
   ```

3. **Verify paths are correct:**
   - Check that `venv/bin/pdr` exists
   - Check that `my_ppss.yaml` exists
   - Check that `pdr_config.env` exists (if using EnvironmentFile)

4. **Test manually:**
   ```bash
   source venv/bin/activate
   pdr predictoor my_ppss.yaml sapphire-mainnet
   ```

### Bot Keeps Restarting

If the bot crashes and restarts repeatedly:

1. **Check error logs:**
   ```bash
   sudo journalctl -u predictoor-bot -n 100 | grep -i error
   ```

2. **Check stderr log:**
   ```bash
   tail -f logs/bot_stderr.log
   ```

3. **Common issues:**
   - Missing `PRIVATE_KEY` in environment
   - Network connectivity issues (subgraph timeout)
   - Insufficient balance (OCEAN/ROSE)
   - Invalid configuration in `my_ppss.yaml`

### Bot Not Auto-Starting on Boot

1. **Verify service is enabled:**
   ```bash
   sudo systemctl is-enabled predictoor-bot
   ```

2. **Re-enable if needed:**
   ```bash
   sudo systemctl enable predictoor-bot
   ```

3. **Check service file:**
   ```bash
   sudo systemctl cat predictoor-bot
   ```

### Permission Issues

If you see permission errors:

1. **Check file ownership:**
   ```bash
   ls -la logs/
   ```

2. **Fix ownership:**
   ```bash
   sudo chown -R your_username:your_username logs/
   sudo chown -R your_username:your_username venv/
   ```

## Configuration

### Environment Variables

The service can load environment variables from `pdr_config.env`:

```bash
# pdr_config.env
export PRIVATE_KEY=0xYOUR_PRIVATE_KEY_HERE
export WALLET_ADDRESS=0xYOUR_WALLET_ADDRESS_HERE
```

Make sure the file has correct permissions:
```bash
chmod 600 pdr_config.env
```

### Service Customization

Edit the service file to customize:

```bash
sudo systemctl edit --full predictoor-bot
```

Common customizations:

**Change restart delay:**
```ini
RestartSec=30  # Wait 30 seconds before restart
```

**Add environment variables:**
```ini
Environment="CUSTOM_VAR=value"
```

**Limit resources:**
```ini
MemoryLimit=2G
CPUQuota=50%
```

**Change user:**
```ini
User=different_user
Group=different_group
```

## Best Practices

### 1. Use a VPS for Production

- **US-based VPS** recommended for Binance API access
- Minimum specs: 2GB RAM, 2 CPU cores
- Ubuntu 22.04 LTS recommended

### 2. Secure Your Private Key

- Store `PRIVATE_KEY` in `pdr_config.env` (not in code)
- Set file permissions: `chmod 600 pdr_config.env`
- Never commit private keys to git

### 3. Monitor Regularly

- Set up log rotation to prevent disk space issues
- Check logs daily for errors
- Monitor bot performance and accuracy

### 4. Backup Configuration

- Backup `my_ppss.yaml` regularly
- Keep a copy of your service file
- Document any custom configurations

### 5. Update Safely

When updating the bot:

```bash
# Stop the service
sudo systemctl stop predictoor-bot

# Update code
git pull
source venv/bin/activate
pip install -r requirements.txt

# Test manually first
pdr predictoor my_ppss.yaml sapphire-mainnet

# If successful, restart service
sudo systemctl start predictoor-bot
```

## Log Rotation

To prevent log files from growing too large, set up log rotation:

```bash
sudo nano /etc/logrotate.d/predictoor-bot
```

Add:

```
/home/your_username/pdr-backend/logs/*.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    notifempty
    create 0640 your_username your_username
}
```

## Multiple Bots

To run multiple bots (e.g., mainnet and testnet), create separate service files:

- `predictoor-bot-mainnet.service`
- `predictoor-bot-testnet.service`

Use different service names and adjust the `ExecStart` command accordingly.

## Related Documentation

- [VPS Setup Guide](vps.md) - Setting up a VPS for development
- [Remote Bot Guide](remotebot.md) - Running bots remotely
- [Predictoor Bot Guide](predictoor.md) - Bot configuration and usage
- [Lake and ETL](lake-and-etl.md) - Data fetching and management

## Support

If you encounter issues:

1. Check the logs first: `sudo journalctl -u predictoor-bot -n 100`
2. Verify your configuration in `my_ppss.yaml`
3. Test the bot manually to isolate the issue
4. Check [Predictoor documentation](predictoor.md) for configuration help

---

**Your bot is now running 24/7! 🚀**

