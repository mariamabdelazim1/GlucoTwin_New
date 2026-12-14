# Locked model-selection protocol

This protocol was written to `results/locked_selection.json` before Phase 2 validation evaluation.

- Development patients only are used for training, references, information matrices, architecture screening, regularization-strength selection, and epoch-budget selection.
- Four patient-disjoint development patients form the inner selection fold; the remaining 13 form its training fold.
- The small logarithmic search is `1e-4`, `1e-3`, and `1e-2` for population, weak-direction, and residual penalties.
- The primary outcomes are patient-macro 120-minute known-input forecast MAE and patient-macro 24/48-hour open-loop trajectory MAE.
- An engineering-only non-inferiority guide is 1 mg/dL at 120 minutes and 2 mg/dL at 24/48 hours. It is not a clinical threshold.
- Shortlisted A1, B2, C, and D1 use seeds 42, 123, and 456. Required additional controls use seed 42.
- Results are averaged across seeds; a candidate is not selected using its best seed.
- A candidate is flagged for short-horizon degradation, low-glucose deterioration, invalid simulations, saturation, personalization collapse, seed instability, or improvement concentrated in one patient.
- When trade-offs are genuinely comparable, the simpler model is preferred. If evidence is not convincing, A0 remains unchanged.
- The six validation patients are opened once after locking. They were exposed during the original checkpoint selection and are therefore confirmatory but not completely unseen.
- Test patients remain unused throughout Phase 2.
