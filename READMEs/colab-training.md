# Training on Google Colab

This guide shows you how to run training/simulation on Google Colab with free GPU access, which is much faster than CPU training.

## Quick Start

1. **Open the Colab Notebook:**
   - Open `colab_setup.ipynb` in Google Colab
   - Or create a new notebook and copy the cells from `colab_setup.ipynb`

2. **Enable GPU:**
   - Go to: **Runtime → Change runtime type → GPU (T4)**
   - This gives you free GPU access for faster training

3. **Run the Setup Cells:**
   - The notebook will automatically:
     - Clone the repository
     - Install dependencies
     - Set up the environment

4. **Upload Your Config:**
   - Upload your `my_ppss.yaml` file when prompted
   - The notebook will place it in the correct location

5. **Run Simulation:**
   - Execute the simulation cell
   - Training will use GPU automatically if available

6. **Download Results:**
   - The notebook will create zip files with logs and state
   - Download them to your local machine

## Benefits of Colab

- **Free GPU Access:** T4 GPU for faster CNN-GRU training
- **No Local Setup:** Everything runs in the cloud
- **Easy Sharing:** Share notebooks with others
- **Persistent Storage:** Save results to Google Drive (optional)

## Important Notes

### For Simulation Only:
- `PRIVATE_KEY` is **not required** for simulation
- Simulation runs offline with historical data

### For Mainnet/Testnet:
- You'll need to set `PRIVATE_KEY` environment variable
- **⚠️ Never share your private key!** Use Colab's secrets feature:
  ```python
  from google.colab import userdata
  os.environ['PRIVATE_KEY'] = userdata.get('PRIVATE_KEY')
  ```

### Data Storage:
- Colab sessions are temporary (12 hours max)
- Download results before session ends
- Or mount Google Drive for persistent storage:
  ```python
  from google.colab import drive
  drive.mount('/content/drive')
  # Then copy files to /content/drive/MyDrive/
  ```

## Customizing for Your Needs

### Quick Test Run:
Modify `my_ppss.yaml` before uploading:
```yaml
sim_ss:
  test_n: 10  # Only 10 epochs for quick test

predictoor_ss:
  aimodel_ss:
    train_every_n_epochs: 5  # Train every 5 epochs
```

### Full Training Run:
Use your normal config with:
```yaml
sim_ss:
  test_n: 500  # Full simulation

predictoor_ss:
  aimodel_ss:
    train_every_n_epochs: 10  # Train every 10 epochs
```

### Using Google Drive for Data:
```python
# Mount Google Drive
from google.colab import drive
drive.mount('/content/drive')

# Copy your config
!cp /content/drive/MyDrive/my_ppss.yaml .

# Run simulation
!python pdr sim my_ppss.yaml

# Save results back to Drive
!cp -r logs /content/drive/MyDrive/pdr_results/
!cp -r sim_state /content/drive/MyDrive/pdr_results/
```

## Troubleshooting

### GPU Not Available:
- Check: Runtime → Change runtime type → GPU
- Wait a few minutes if GPU quota is full
- Try again later (Colab has usage limits)

### Out of Memory:
- Reduce `max_n_train` in your config
- Reduce `test_n` for shorter simulations
- Use a smaller model (e.g., switch from CNN-GRU to Linear)

### Session Disconnected:
- Colab disconnects after ~90 minutes of inactivity
- Keep the browser tab active
- Or use Colab Pro for longer sessions

### Import Errors:
- Make sure you ran all setup cells
- Restart runtime: Runtime → Restart runtime
- Re-run setup cells

## Next Steps

After training in Colab:
1. Download the results (logs and sim_state)
2. Copy them to your local machine
3. Run the dashboard locally to visualize:
   ```bash
   ./run_dashboard.sh sim
   ```

## Alternative: Local Training with GPU

If you have a local GPU:
1. Install CUDA and cuDNN
2. Install TensorFlow with GPU support
3. Run training locally:
   ```bash
   ./run_bot.sh sim
   ```

See [predictoor.md](predictoor.md) for local setup instructions.

