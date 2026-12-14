#!/usr/bin/env python3
"""Validate the parameter analysis tables produced by locked evaluation."""
from common import *
def main():
    required=["parameter_distributions.csv","parameter_correlations.csv","parameter_stability.csv","shared_si_analysis.csv"]
    for name in required:
        frame=pd.read_csv(RESULTS/name)
        if frame.empty:raise RuntimeError(f"Empty analysis: {name}")
        print(name,len(frame))
if __name__=="__main__":main()
