#!/usr/bin/env python3
"""
Monitor and manage the hyperparameter tuning process running in the background.
"""

import os
import sys
import time
from pathlib import Path
from collections import OrderedDict

# Set PYTHONPATH for local packages
local_packages_path = str(Path.cwd() / 'local_packages')
sys.path.insert(0, local_packages_path)

import psutil
import pandas as pd
from datetime import datetime, timedelta

def check_tuning_status():
    """Check if the tuning process is still running"""

    pid_file = Path('tuning.pid')
    if not pid_file.exists():
        print("❌ No tuning process found (no PID file)")
        return None

    try:
        with open(pid_file, 'r') as f:
            pid = int(f.read().strip())

        if psutil.pid_exists(pid):
            process = psutil.Process(pid)
            cpu_percent = process.cpu_percent()
            memory_mb = process.memory_info().rss / 1024 / 1024
            runtime = datetime.now() - datetime.fromtimestamp(process.create_time())

            print("✅ TUNING PROCESS ACTIVE")
            print(f"   PID: {pid}")
            print(".1f")
            print(".1f")
            print(f"   Runtime: {runtime}")
            return pid
        else:
            print("❌ Tuning process has finished or died")
            print("   (PID file exists but process not found)")
            return None

    except Exception as e:
        print(f"❌ Error checking process: {e}")
        return None

def show_tuning_progress():
    """Show current tuning progress and results"""

    print("\n📊 TUNING PROGRESS")
    print("=" * 40)

    # Check if results file exists
    results_file = Path('tuning_results.csv')
    if results_file.exists():
        try:
            results_df = pd.read_csv(results_file)
            total_experiments = len(results_df)
            best_score = results_df['mean_test_score'].max()
            best_params = results_df.loc[results_df['mean_test_score'].idxmax()]

            print(f"   Completed experiments: {total_experiments}/25")
            print(".4f")
            print(".1f")

            # Show current best configuration
            print("\n🏆 CURRENT BEST CONFIG:")
            params = eval(best_params['params'])
            for key, value in params.items():
                print(f"   {key}: {value}")

        except Exception as e:
            print(f"   Error reading results: {e}")
    else:
        print("   No results file found yet")

    # Show recent log entries
    log_file = Path('tuning.log')
    if log_file.exists():
        print("\n📝 RECENT LOG ENTRIES:")
        try:
            with open(log_file, 'r') as f:
                lines = f.readlines()
                # Show last 5 lines
                for line in lines[-5:]:
                    print(f"   {line.strip()}")
        except Exception as e:
            print(f"   Error reading log: {e}")

def stop_tuning():
    """Stop the tuning process gracefully"""

    pid_file = Path('tuning.pid')
    if not pid_file.exists():
        print("❌ No tuning process found to stop")
        return False

    try:
        with open(pid_file, 'r') as f:
            pid = int(f.read().strip())

        if psutil.pid_exists(pid):
            process = psutil.Process(pid)
            process.terminate()

            # Wait for process to terminate
            try:
                process.wait(timeout=10)
                print("✅ Tuning process stopped successfully")
            except psutil.TimeoutExpired:
                process.kill()
                print("⚠️  Tuning process force-killed after timeout")

            # Clean up PID file
            pid_file.unlink()
            return True
        else:
            print("❌ Process not found (already stopped?)")
            pid_file.unlink()
            return False

    except Exception as e:
        print(f"❌ Error stopping process: {e}")
        return False

def show_eta():
    """Show estimated time remaining"""

    results_file = Path('tuning_results.csv')
    if not results_file.exists():
        print("⏰ ETA: Cannot estimate (no results yet)")
        return

    try:
        results_df = pd.read_csv(results_file)
        completed = len(results_df)

        if completed < 2:
            print("⏰ ETA: Cannot estimate (need more data)")
            return

        # Get start time from log
        log_file = Path('tuning.log')
        start_time = None
        if log_file.exists():
            with open(log_file, 'r') as f:
                first_line = f.readline()
                if first_line:
                    # Parse timestamp from log line
                    try:
                        timestamp_str = first_line.split(' - ')[0]
                        start_time = datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S,%f')
                    except:
                        pass

        if start_time:
            elapsed = datetime.now() - start_time
            avg_time_per_experiment = elapsed / completed
            remaining_experiments = 25 - completed
            eta = avg_time_per_experiment * remaining_experiments

            print("⏰ ESTIMATED TIME REMAINING:")
            print(f"   Completed: {completed}/25 experiments")
            print(f"   Avg time per experiment: {avg_time_per_experiment}")
            print(f"   ETA: {eta}")
            print(f"   Expected completion: {datetime.now() + eta}")
        else:
            print("⏰ ETA: Cannot estimate (no timing data)")

    except Exception as e:
        print(f"⏰ ETA: Error calculating ({e})")

def main():
    """Main monitoring interface"""

    if len(sys.argv) > 1:
        command = sys.argv[1].lower()

        if command == 'stop':
            stop_tuning()
            return
        elif command == 'status':
            check_tuning_status()
            show_tuning_progress()
            show_eta()
            return
        elif command == 'progress':
            show_tuning_progress()
            return
        elif command == 'eta':
            show_eta()
            return
        else:
            print("❌ Unknown command. Use: status, progress, eta, stop")
            return

    # Default: show status
    print("🎯 HYPERPARAMETER TUNING MONITOR")
    print("=" * 40)

    pid = check_tuning_status()
    if pid:
        show_tuning_progress()
        print()
        show_eta()

    print("\n📋 MONITORING COMMANDS:")
    print("   python3 tuning_monitor.py status    # Full status report")
    print("   python3 tuning_monitor.py progress  # Show current results")
    print("   python3 tuning_monitor.py eta       # Show time remaining")
    print("   python3 tuning_monitor.py stop      # Stop tuning process")

    print("\n📁 OUTPUT FILES:")
    print("   tuning.log           # Detailed log")
    print("   tuning_output.log    # Process output")
    print("   tuning_results.csv   # Experiment results")
    print("   best_config.yaml     # Best configuration")
    print("   validation_results.csv # Full validation results")

if __name__ == "__main__":
    main()
