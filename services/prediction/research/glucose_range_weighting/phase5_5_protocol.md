# Phase 5.5 protocol

The shared research loader verifies the frozen checkpoint and the authorized exploratory dataset hash. It reads development and validation rows. A separate validation audit enumerates eligible origins from raw row coverage and verifies patient IDs, origins, histories, targets and future inputs. Every evaluation is bound to the resulting ordered hashes. A0 uses the frozen application checkpoint. Revised objectives are evaluated alongside saved A1, T4 and P3 checkpoints on those same windows.

R1–R6 independently start from the initialization used for P3. The initialization loads A0 weights into P3's 289-token history encoder. The original four features, duration-weighted readout, bounds and five-minute physiological replay are retained. AdamW, the natural shuffled loader, T4's 15-, 30- and 60-minute trajectory term and coefficient, physiological prior and first-hour selection metric are identical to P3. Seeds 42, 123 and 2026 have 198, 252 and 216 optimizer updates respectively. Only the selected epoch can vary.

| Variant | Low point weight | Normal point weight | High point weight | Additional change |
|---|---:|---:|---:|---|
| R1 | 1.25 | 1 | 2 | |
| R2 | 1.5 | 1 | 2 | |
| R3 | 2 | 1 | 2 | |
| R4 | 1 | 1 | 2 | Double a point's weight if actual is below 70 and prediction exceeds actual |
| R5 | 1 | 1 | 2 | Add a one-sided falling-step penalty |
| R6 | 1 | 1 | 1.5 | |

The pointwise loss is normalized by the sum of the applied weights. R5 examines consecutive five-minute changes, including the observed origin. It selects actual falls of at least 3 mg/dL per step and penalizes only the positive part of predicted change minus actual change. The penalty is Huber loss with delta 1, averaged over selected steps. Changes are scaled by the RMS of selected declines across development windows. The coefficient gives the auxiliary loss 20% of the original pointwise loss at P3 initialization on 2,048 evenly spaced development windows. Both values are frozen in [the calibration](phase5_5_calibration.json).

Use the existing model-selection guardrails in both modes. The additional 60-minute recovery check compares recall directly with A0 and allows at most a one-percentage-point absolute increase in the false-low rate, matching the existing margin. Known-input accuracy targets are 62.35% low, 75% normal and 52% high. Rank by the number of seed and mode checks that pass both original and recovery criteria, followed by low-detection passes, achieved known-input mean accuracy targets and lower known-input 60-minute balanced MAE.
