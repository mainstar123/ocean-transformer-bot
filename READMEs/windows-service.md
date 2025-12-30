# Running Predictoor Bot on Windows

**This guide shows you how to run your Predictoor bot on Windows, either as a background process or as a Windows service.**

## Options

You have three options for running the bot on Windows:

1. **Windows Service (Recommended for 24/7)** - Runs as a system service, auto-starts on boot
2. **Background Window** - Simple background process in a separate window
3. **Command Line** - Run directly in your current terminal

## Option 1: Windows Service (24/7 Operation)

### Prerequisites

- Windows 10/11 or Windows Server
- Administrator privileges
- NSSM (Non-Sucking Service Manager) - will be downloaded automatically

### Quick Setup

1. **Run the setup script as Administrator:**
   ```cmd
   # Right-click and "Run as administrator"
   setup_windows_service.bat mainnet
   ```

   Or for testnet:
   ```cmd
   setup_windows_service.bat testnet
   ```

2. **The script will:**
   - Download and install NSSM automatically (if needed)
   - Create a Windows service named `PredictoorBot`
   - Configure auto-start on boot
   - Set up logging to `logs\bot_stdout.log` and `logs\bot_stderr.log`

### Manage the Service

Use the management script:

```cmd
# Start the bot
manage_windows_service.bat start

# Stop the bot
manage_windows_service.bat stop

# Restart the bot
manage_windows_service.bat restart

# Check status
manage_windows_service.bat status

# View logs
manage_windows_service.bat logs

# View log file (live)
manage_windows_service.bat logfile

# Remove the service (requires admin)
manage_windows_service.bat remove
```

### Using Windows Services Manager

You can also use the built-in Windows Services Manager:

1. Press `Win + R`, type `services.msc`, press Enter
2. Find "Ocean Predictoor Bot" in the list
3. Right-click to Start/Stop/Restart
4. Double-click to configure (startup type, recovery options, etc.)

### Manual Service Commands

```cmd
# Start service
net start PredictoorBot

# Stop service
net stop PredictoorBot

# Check status
sc query PredictoorBot

# View service details
sc qc PredictoorBot
```

## Option 2: Background Window (Simple)

For a quick background process without service setup:

```cmd
# Run in background window
run_bot_background.bat mainnet

# Or for testnet
run_bot_background.bat testnet

# Or for simulation
run_bot_background.bat sim
```

This will:
- Open a new window with the bot running
- Keep running until you close the window
- Simple and easy to use

**Note:** This won't auto-start on boot. The bot stops when you close the window or log out.

## Option 3: Command Line (Direct)

Run directly in your current terminal:

```cmd
# Activate virtual environment
venv\Scripts\activate.bat

# Load environment (if needed)
# Edit pdr_config.env or set PRIVATE_KEY manually
set PRIVATE_KEY=0xYOUR_PRIVATE_KEY

# Run the bot
pdr predictoor my_ppss.yaml sapphire-mainnet
```

**Note:** The bot will stop when you close the terminal or press Ctrl+C.

## Configuration

### Environment Variables

Create `pdr_config.env` in your project root:

```bash
PRIVATE_KEY=0xYOUR_PRIVATE_KEY_HERE
WALLET_ADDRESS=0xYOUR_WALLET_ADDRESS_HERE
```

The Windows service will automatically load these variables.

### Logs

Logs are stored in:
- `logs\bot_stdout.log` - Standard output
- `logs\bot_stderr.log` - Standard error

View logs:
```cmd
# View last 50 lines
manage_windows_service.bat logs

# View live (like tail -f)
manage_windows_service.bat logfile

# Or manually
type logs\bot_stdout.log
```

## Troubleshooting

### Service Won't Start

1. **Check if running as Administrator:**
   - Right-click the script → "Run as administrator"

2. **Check service status:**
   ```cmd
   sc query PredictoorBot
   ```

3. **Check error logs:**
   ```cmd
   type logs\bot_stderr.log
   ```

4. **Test manually first:**
   ```cmd
   venv\Scripts\activate.bat
   pdr predictoor my_ppss.yaml sapphire-mainnet
   ```

### Service Keeps Stopping

1. **Check error logs:**
   ```cmd
   type logs\bot_stderr.log
   ```

2. **Common issues:**
   - Missing `PRIVATE_KEY` in environment
   - Network connectivity issues
   - Invalid configuration in `my_ppss.yaml`
   - Insufficient balance (OCEAN/ROSE)

3. **Check Windows Event Viewer:**
   - Press `Win + X` → Event Viewer
   - Windows Logs → Application
   - Look for errors related to PredictoorBot

### Permission Issues

If you see permission errors:

1. **Run as Administrator:**
   - Right-click script → "Run as administrator"

2. **Check file permissions:**
   - Right-click `logs` folder → Properties → Security
   - Ensure your user has Full Control

### NSSM Not Found

The setup script will automatically download NSSM. If it fails:

1. **Manual download:**
   - Visit: https://nssm.cc/download
   - Download the latest release
   - Extract `nssm.exe` to your project directory

2. **Or add to PATH:**
   - Extract NSSM to a folder (e.g., `C:\Tools\nssm`)
   - Add to System PATH environment variable

## Auto-Start on Boot

The Windows service is configured to auto-start on boot by default. To verify:

1. Open Services Manager (`services.msc`)
2. Find "Ocean Predictoor Bot"
3. Check "Startup type" should be "Automatic"

To disable auto-start:
```cmd
sc config PredictoorBot start= demand
```

To enable auto-start:
```cmd
sc config PredictoorBot start= auto
```

## Comparison: Service vs Background vs Command Line

| Feature | Windows Service | Background Window | Command Line |
|---------|----------------|-------------------|--------------|
| Auto-start on boot | ✅ Yes | ❌ No | ❌ No |
| Survives logout | ✅ Yes | ❌ No | ❌ No |
| Auto-restart on crash | ✅ Yes (configurable) | ❌ No | ❌ No |
| Easy to stop | ⚠️ Requires admin | ✅ Close window | ✅ Ctrl+C |
| Setup complexity | ⚠️ Medium | ✅ Easy | ✅ Very Easy |
| Best for | Production 24/7 | Testing | Development |

## Best Practices

1. **Use Windows Service for Production:**
   - Runs 24/7 without user login
   - Auto-restarts on crashes
   - Professional setup

2. **Use Background Window for Testing:**
   - Quick and easy
   - Easy to monitor
   - Good for development

3. **Secure Your Private Key:**
   - Store in `pdr_config.env` (not in code)
   - Set file permissions (right-click → Properties → Security)
   - Never commit to git

4. **Monitor Regularly:**
   - Check logs daily
   - Monitor bot performance
   - Watch for errors

5. **Keep Computer Running:**
   - For 24/7 operation, ensure Windows doesn't sleep
   - Settings → System → Power & Sleep
   - Set "When plugged in, PC goes to sleep: Never"

## Related Documentation

- [Real-Time Service Guide (Linux)](realtime-service.md) - For Linux/VPS setup
- [Predictoor Bot Guide](predictoor.md) - Bot configuration
- [VPS Setup Guide](vps.md) - Running on a VPS

---

**Your bot is now running on Windows! 🚀**

