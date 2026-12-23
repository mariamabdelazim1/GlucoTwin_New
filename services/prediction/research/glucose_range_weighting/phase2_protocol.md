# Phase 2 protocol

Reuse the Phase 1 development and validation windows, A0 checkpoint, known-input and deployment proxies, optimizer, learning-rate scheduler, history features, solver, and metrics. Load development and validation rows through the same research-only dataset verifier. All training configurations start from A0.

Bucket development windows by actual glucose at the 60-minute endpoint. Low is below 70 mg/dL, high is above 180 mg/dL, and intermediate values include both boundaries. Shuffled per-range streams reset each epoch and reshuffle on exhaustion. Each batch, including the short final batch, uses largest-remainder rounding of target percentages. The epoch preserves the original 36,499 draws, batch sizes and 18 optimizer updates. Repetition may occur for an oversampled stratum after its pool is exhausted. Each sampler uses a fixed seed and epoch for reproducible resume. The training labels used to bucket windows are separate from the model's inputs.

| Sampling mix | Low | Normal | High | Paired controls |
|---|---:|---:|---:|---|
| S1 | 15% | 70% | 15% | A1 for S1, W1 for W1+S1 |
| S2 | 20% | 60% | 20% | A1 for S2, W1 for W1+S2 |

S1 and S2 keep A1's effective loss weights (1, 1, 2). The combinations retain W1's (1.25, 1, 3). Sampled arms run for exactly as many epochs and updates as their same-seed paired controls, with the same 15-epoch ceiling. Phase 1 controls have different realized budgets because they used early stopping. The sampled arms use the control's stopping epoch and retain the original validation-based best checkpoint rule, including the 0.01 mg/dL minimum improvement. The two additional W1 verification runs follow the Phase 1 training and early-stopping protocol.

Report all trained configurations at seeds 42, 123 and 2026, with one frozen A0 evaluation. Rank by mean pooled known-input 60-minute balanced MAE. Report Phase 1 guardrails per seed against A0 and the corresponding A1, and use the same limits as a supplementary deployment check. Compare paired deltas for S1/S2 versus A1 and W1+S1/W1+S2 versus W1. Summarize between-seed variation with sample standard deviations. Patient-level results describe the same six validation patients across seeds.
