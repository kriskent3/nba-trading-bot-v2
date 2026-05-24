import numpy as np
import pickle
from pathlib import Path

def generate_calibration_artifact(output_path: Path):
    print(f"Generating calibration artifact at: {output_path}")
    
    # 1. Generate synthetic data
    np.random.seed(42)
    n_samples = 1000
    
    # Simulated predicted probabilities (biased towards 0 and 1)
    probs = np.random.beta(0.5, 0.5, n_samples)
    
    # True underlying probability is slightly different (model is overconfident)
    logits = np.log(probs / (probs * (1 - probs) + 1e-10))
    true_probs = 1 / (1 + np.exp(-logits * 0.7))
    
    # Actual outcomes (0 or 1) based on true probabilities
    outcomes = np.random.binomial(1, true_probs)
    
    # 2. Fit Platt Scaling (Logistic Regression on the probabilities)
    # We want to find alpha, beta such that logit(p) = alpha * prob + beta
    X = probs.reshape(-1, 1)
    
    # Logit(p) = ln(p / (1-p))
    p = np.clip(outcomes, 1e-5, 1-1e-5)
    logit_y = np.log(p / (1 - p))
    
    # Linear regression: logit_y = a * raw_probs + b
    # Using np.linalg.lstsq for a simple linear fit
    A = np.vstack([probs, np.ones(len(probs))]).T
    a, b = np.linalg.lstsq(A, logit_y, rcond=None)[0]
    
    print(f"Fitted Platt parameters: a={a}, b={b}")
    
    # 3. Save as a dictionary (to match OracleV1 expectations)
    artifact = {'a': float(a), 'b': float(b)}
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'wb') as f:
        pickle.dump(artifact, f)
        
    print("Successfully saved artifact as dict.")

if __name__ == "__main__":
    # Use the path from nsi/config.py or nsi/oracle_v1.py default
    # For the task, we'll target the path expected by oracle_v1.py
    # Note: oracle_v1.py uses config.CALIBRATION_ARTIFACT or 'nsi/calibration_kalshi.pkl'
    
    import os
    current_dir = Path(__file__).resolve().parent
    target_path = current_dir / "nsi" / "calibration_kalshi.pkl"
    
    generate_calibration_artifact(target_path)
