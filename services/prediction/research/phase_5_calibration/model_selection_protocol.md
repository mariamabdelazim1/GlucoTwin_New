# Predeclared Phase 5 model-selection protocol

Saved before Phase 5 validation outcomes are evaluated.

- A0 is the frozen production checkpoint. Every calibrated model freezes all GRU weights and preserves four inputs, seven outputs, state replay, bounds, and Q1 alignment.
- Hyperparameters are selected using only the four patient-disjoint inner-development selection patients. Each calibration target ends at or before its evaluation origin.
- Stage 1 screens P1–P4 using 24-hour, 3-day, 7-day, and 14-day histories and correction penalties `lambda_c ∈ {0.01,0.1,1.0}` with `lambda_p=0.001`; P4 requires `lambda_c>=0.1`. P5 screens the same windows. Stage 2 compares frozen initial correction against rolling 24-hour recalibration for the selected configuration of each family.
- Bounded Adam calibration uses learning rate 0.05, at most 30 iterations, gradient clipping 5, correction bounds ±log(2), five-step relative-loss convergence tolerance `1e-5`, and A0 fallback for insufficient history, nonfinite gradients, or failed optimization.
- Screening prioritizes deployment 120-minute MAE, rejects mean bias deterioration below -2 mg/dL, and uses shorter windows/simpler parameter sets to break practical ties within 0.25 mg/dL.
- Final validation uses origins eligible for every selected window, recalculates A0 on exactly those origins, and preserves identical episodes across candidates.
- Practical thresholds: meaningful deployment 120-minute improvement `>=0.5 mg/dL`; meaningful 24/48-hour improvement `>=1.0 mg/dL`; reject 30/60-minute deterioration `>=0.5 mg/dL`, hypoglycemia precision/F1 deterioration `>=0.05`, false-alert increase `>=0.25` per evaluated patient-day, calibration failure `>5%`, or material bound saturation/instability.
- Patient-cluster bootstrap uses 10,000 draws and treats six patients—not overlapping windows, calibrations, or episodes—as independent units.
- Test rows are never loaded. If evidence is inconclusive, retain A0.
