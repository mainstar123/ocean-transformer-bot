# Parallel Training Optimization for RTX 3090

## Problem
- Training 10 feeds sequentially takes ~20 minutes (2 min per feed × 10 feeds)
- GPU utilization is low during sequential training
- RTX 3090 (24GB VRAM) is underutilized

## Solution: Parallel Feed Training

### Implementation
1. **Parallel Training**: Train 3 feeds simultaneously using `ThreadPoolExecutor`
2. **Increased Batch Size**: Auto-increase batch size from 256 → 4096 (was 2048)
3. **Reduced Epochs**: Reduced from 30 → 20 (early stopping happens at ~12 anyway)
4. **Thread-Safe Model Storage**: Added locks for concurrent model storage

### Expected Performance Improvement

**Before (Sequential):**
- 10 feeds × 2 minutes = **20 minutes total**

**After (Parallel, 3 workers):**
- 10 feeds ÷ 3 workers = ~4 batches
- 4 batches × 2 minutes = **~8 minutes total**
- **~60% faster** (2.5x speedup)

### GPU Memory Management

RTX 3090 has 24GB VRAM:
- Each small model (250×3 features) uses ~3-4GB during training
- 3 models in parallel = ~9-12GB total
- Leaves ~12GB headroom for safety

### Configuration

**Batch Size Optimization:**
- Auto-increases from base (256) to 4096 for small models
- Formula: `min(max(base * 16, 2048), 4096, dataset_size)`
- For 6016 samples: batch_size = 4096 (2 batches per epoch)

**Epochs:**
- Reduced from 30 → 20
- Early stopping typically triggers at epoch ~12
- Saves ~40% training time per feed

**Parallel Workers:**
- Default: 3 workers (can be adjusted based on GPU memory)
- Each worker trains one feed simultaneously
- ThreadPoolExecutor handles thread management

### Thread Safety

- Added `_models_lock` for thread-safe model storage
- Models are stored atomically after training completes
- Prevents race conditions when multiple threads finish simultaneously

### GPU Utilization

**Before:**
- GPU utilization: ~30-50% (sequential training)
- GPU memory: ~3-4GB (single model)

**After:**
- GPU utilization: ~80-95% (parallel training)
- GPU memory: ~9-12GB (3 models)
- **Much better GPU utilization!**

## Usage

No configuration changes needed - parallel training is automatic!

The bot will:
1. Detect GPU availability
2. Train 3 feeds in parallel automatically
3. Use maximum batch size (4096) for small models
4. Complete training in ~8 minutes instead of 20 minutes

## Monitoring

Watch the logs for:
- "Starting parallel feed training..." - indicates parallel mode
- "✓ Completed training feed X/Y" - shows progress
- GPU utilization should be 80-95% during training

## Troubleshooting

**If you see OOM (Out of Memory) errors:**
- Reduce `max_parallel_workers` from 3 to 2 in `predictoor_agent.py`
- Or reduce batch size cap from 4096 to 2048 in `keras_wrapper.py`

**If training is still slow:**
- Check GPU utilization with `nvidia-smi` - should be 80-95%
- Verify batch size is being increased (check logs for "Auto-increasing batch_size")
- Check if early stopping is working (should stop at epoch ~12)

## Performance Metrics

Expected improvements:
- **Training time**: 20 min → 8 min (60% faster)
- **GPU utilization**: 30-50% → 80-95% (2x better)
- **Throughput**: 0.5 feeds/min → 1.25 feeds/min (2.5x faster)

