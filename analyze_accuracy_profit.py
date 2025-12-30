#!/usr/bin/env python3
"""
Analyze the relationship between model accuracy and profit per epoch.
Estimates what accuracy is needed to achieve 9 OCEAN per epoch.
"""

import pandas as pd
import numpy as np
from scipy import stats
import sys

# Constants
EPOCHS_PER_RUN = 50  # Based on MULTISIM_ANALYSIS.md: test_n=50
TARGET_PROFIT_PER_EPOCH = 9.0  # OCEAN tokens per epoch

def analyze_csv(csv_path):
    """Analyze the CSV file and calculate profit per epoch."""
    print(f"Reading {csv_path}...")
    df = pd.read_csv(csv_path)
    
    # Clean up column names (remove extra spaces)
    df.columns = df.columns.str.strip()
    
    # Filter out empty rows
    df = df[df['run_number'].notna()]
    
    # Calculate profit per epoch
    df['profit_per_epoch'] = df['pdr_profit_OCEAN'] / EPOCHS_PER_RUN
    
    # Extract accuracy
    df['accuracy'] = df['acc_est']
    
    # Filter out negative profits for regression (they might be outliers)
    df_positive = df[df['profit_per_epoch'] > 0].copy()
    
    print("\n" + "="*80)
    print("DATA SUMMARY")
    print("="*80)
    print(f"\nTotal runs: {len(df)}")
    print(f"Runs with positive profit: {len(df_positive)}")
    print(f"Runs with negative profit: {len(df[df['profit_per_epoch'] < 0])}")
    
    print("\n" + "-"*80)
    print("PROFIT PER EPOCH ANALYSIS")
    print("-"*80)
    print(f"\nCurrent profit per epoch:")
    print(f"  Mean:   {df['profit_per_epoch'].mean():.4f} OCEAN")
    print(f"  Median: {df['profit_per_epoch'].median():.4f} OCEAN")
    print(f"  Min:    {df['profit_per_epoch'].min():.4f} OCEAN")
    print(f"  Max:    {df['profit_per_epoch'].max():.4f} OCEAN")
    print(f"  Std:    {df['profit_per_epoch'].std():.4f} OCEAN")
    
    print(f"\nTarget profit per epoch: {TARGET_PROFIT_PER_EPOCH} OCEAN")
    print(f"Current best: {df['profit_per_epoch'].max():.4f} OCEAN ({df['profit_per_epoch'].max()/TARGET_PROFIT_PER_EPOCH*100:.1f}% of target)")
    
    print("\n" + "-"*80)
    print("ACCURACY ANALYSIS")
    print("-"*80)
    print(f"\nAccuracy statistics:")
    print(f"  Mean:   {df['accuracy'].mean():.4f} ({df['accuracy'].mean()*100:.2f}%)")
    print(f"  Median: {df['accuracy'].median():.4f} ({df['accuracy'].median()*100:.2f}%)")
    print(f"  Min:    {df['accuracy'].min():.4f} ({df['accuracy'].min()*100:.2f}%)")
    print(f"  Max:    {df['accuracy'].max():.4f} ({df['accuracy'].max()*100:.2f}%)")
    
    print("\n" + "-"*80)
    print("ACCURACY vs PROFIT PER EPOCH")
    print("-"*80)
    print("\nRun-by-run breakdown:")
    print(f"{'Run':<6} {'Accuracy':<12} {'Profit/Epoch':<15} {'Total Profit':<15}")
    print("-" * 60)
    for _, row in df.iterrows():
        print(f"{int(row['run_number']):<6} {row['accuracy']:<12.4f} {row['profit_per_epoch']:<15.4f} {row['pdr_profit_OCEAN']:<15.4f}")
    
    # Linear regression on positive profits
    if len(df_positive) >= 2:
        print("\n" + "-"*80)
        print("LINEAR REGRESSION ANALYSIS (Positive Profits Only)")
        print("-"*80)
        
        X = df_positive['accuracy'].values
        y = df_positive['profit_per_epoch'].values
        
        slope, intercept, r_value, p_value, std_err = stats.linregress(X, y)
        
        print(f"\nLinear fit: profit_per_epoch = {slope:.4f} * accuracy + {intercept:.4f}")
        print(f"R-squared: {r_value**2:.4f}")
        print(f"P-value: {p_value:.4f}")
        print(f"Standard error: {std_err:.4f}")
        
        # Estimate accuracy needed for target profit
        if slope > 0:
            required_accuracy = (TARGET_PROFIT_PER_EPOCH - intercept) / slope
            print(f"\n{'='*80}")
            print(f"ESTIMATED ACCURACY NEEDED FOR {TARGET_PROFIT_PER_EPOCH} OCEAN/EPOCH")
            print(f"{'='*80}")
            print(f"\nBased on linear regression:")
            print(f"  Required accuracy: {required_accuracy:.4f} ({required_accuracy*100:.2f}%)")
            print(f"  Current best accuracy: {df['accuracy'].max():.4f} ({df['accuracy'].max()*100:.2f}%)")
            print(f"  Accuracy gap: {required_accuracy - df['accuracy'].max():.4f} ({(required_accuracy - df['accuracy'].max())*100:.2f} percentage points)")
            
            # Check if achievable
            if required_accuracy > 1.0:
                print(f"\n⚠️  WARNING: Required accuracy ({required_accuracy*100:.2f}%) exceeds 100%!")
                print(f"   This suggests the linear model may not be appropriate, or")
                print(f"   other factors (stake size, competition, etc.) are limiting profits.")
            elif required_accuracy > 0.70:
                print(f"\n⚠️  WARNING: Required accuracy ({required_accuracy*100:.2f}%) is very high!")
                print(f"   This may be difficult to achieve. Consider:")
                print(f"   - Improving model architecture")
                print(f"   - Better feature engineering")
                print(f"   - Increasing stake amounts (if allowed)")
            else:
                print(f"\n✅ This accuracy level ({required_accuracy*100:.2f}%) is achievable!")
        else:
            print("\n⚠️  WARNING: Negative slope detected. Profit may not scale linearly with accuracy.")
    
    # Polynomial regression (more flexible)
    if len(df_positive) >= 3:
        print("\n" + "-"*80)
        print("POLYNOMIAL REGRESSION ANALYSIS (Degree 2)")
        print("-"*80)
        
        X = df_positive['accuracy'].values
        y = df_positive['profit_per_epoch'].values
        
        # Fit polynomial
        coeffs = np.polyfit(X, y, 2)
        poly = np.poly1d(coeffs)
        
        # Calculate R-squared
        y_pred = poly(X)
        ss_res = np.sum((y - y_pred) ** 2)
        ss_tot = np.sum((y - np.mean(y)) ** 2)
        r_squared = 1 - (ss_res / ss_tot)
        
        print(f"\nPolynomial fit: profit = {coeffs[0]:.4f}*acc² + {coeffs[1]:.4f}*acc + {coeffs[2]:.4f}")
        print(f"R-squared: {r_squared:.4f}")
        
        # Solve for target profit: ax² + bx + c = target
        # Rearranged: ax² + bx + (c - target) = 0
        a, b, c = coeffs
        target_c = c - TARGET_PROFIT_PER_EPOCH
        
        # Quadratic formula: x = (-b ± sqrt(b² - 4ac)) / 2a
        discriminant = b**2 - 4*a*target_c
        if discriminant >= 0:
            sqrt_disc = np.sqrt(discriminant)
            sol1 = (-b + sqrt_disc) / (2*a)
            sol2 = (-b - sqrt_disc) / (2*a)
            
            # Choose the solution in valid range [0, 1]
            valid_solutions = [s for s in [sol1, sol2] if 0 <= s <= 1]
            if valid_solutions:
                required_accuracy_poly = min(valid_solutions)  # Take the lower one
                print(f"\nBased on polynomial regression:")
                print(f"  Required accuracy: {required_accuracy_poly:.4f} ({required_accuracy_poly*100:.2f}%)")
    
    # Simple extrapolation from best run
    print("\n" + "-"*80)
    print("SIMPLE EXTRAPOLATION FROM BEST RUN")
    print("-"*80)
    best_run = df.loc[df['profit_per_epoch'].idxmax()]
    best_accuracy = best_run['accuracy']
    best_profit = best_run['profit_per_epoch']
    
    # Assume linear scaling from best run
    if best_profit > 0:
        scaling_factor = TARGET_PROFIT_PER_EPOCH / best_profit
        # If profit scales linearly with accuracy above 50%, and we assume
        # profit = k * (accuracy - 0.5) for accuracy > 0.5
        # Then: new_profit = k * (new_accuracy - 0.5)
        #       old_profit = k * (old_accuracy - 0.5)
        #       new_profit / old_profit = (new_accuracy - 0.5) / (old_accuracy - 0.5)
        #       new_accuracy = 0.5 + (new_profit / old_profit) * (old_accuracy - 0.5)
        
        if best_accuracy > 0.5:
            required_accuracy_extrap = 0.5 + scaling_factor * (best_accuracy - 0.5)
            print(f"\nBest run: accuracy={best_accuracy:.4f}, profit={best_profit:.4f} OCEAN/epoch")
            print(f"Scaling factor needed: {scaling_factor:.2f}x")
            print(f"Estimated required accuracy (linear extrapolation): {required_accuracy_extrap:.4f} ({required_accuracy_extrap*100:.2f}%)")
        else:
            print(f"\nBest run accuracy ({best_accuracy:.4f}) is below 50%, cannot extrapolate linearly.")
    
    print("\n" + "="*80)
    print("RECOMMENDATIONS")
    print("="*80)
    print(f"""
1. Current Performance:
   - Best accuracy achieved: {df['accuracy'].max():.4f} ({df['accuracy'].max()*100:.2f}%)
   - Best profit per epoch: {df['profit_per_epoch'].max():.4f} OCEAN
   - Target: {TARGET_PROFIT_PER_EPOCH} OCEAN per epoch

2. To reach {TARGET_PROFIT_PER_EPOCH} OCEAN per epoch, you likely need:
   - Accuracy: ~{df['accuracy'].max() + 0.05:.2f} - {df['accuracy'].max() + 0.15:.2f} (rough estimate)
   - This is a {((TARGET_PROFIT_PER_EPOCH / df['profit_per_epoch'].max()) - 1)*100:.1f}% increase in profit

3. Factors affecting profit (beyond accuracy):
   - Stake amounts (dynamic staking multiplies based on accuracy)
   - Competition (others' stake and accuracy)
   - Revenue per epoch (fixed amount distributed)
   - Market conditions

4. Next steps:
   - Continue hyperparameter optimization
   - Focus on runs with accuracy > {df['accuracy'].quantile(0.75):.2f}
   - Consider increasing base stake if accuracy improvements plateau
   - Monitor if profit scales linearly with accuracy or plateaus
""")

if __name__ == "__main__":
    csv_path = sys.argv[1] if len(sys.argv) > 1 else "logs/multisim_metrics_1764350926021.csv"
    analyze_csv(csv_path)
