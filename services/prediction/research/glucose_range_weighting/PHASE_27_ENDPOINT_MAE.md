# Phase 27 — Deployment-proxy endpoint MAE at five horizons

Frozen A0 and Phase 24 R6 were replayed using the exact Phase 27 testing adapter. All 12,882 windows (2,147 per patient) from the six original Padova testing patients match the archived patient, origin, history, deployment-input and target identities. No saved Phase 27 per-window testing forecasts were present, so the original frozen components were rerun. No model was trained, tuned or changed. Only deployment-proxy metrics are evaluated: no new meals or boluses after the origin, origin-known events retained, and basal held at its origin value. Historical personalization uses only completed responses and the R6 confidence gate sees the origin-causal proxy trajectory. This is an exploratory supplementary retest on previously exposed patients.

| Horizon | A0 MAE (mg/dL) | R6 mean ± SD (mg/dL) | MAE reduction (mg/dL) | Improvement |
|---|---:|---:|---:|---:|
| 5 min | 3.085 | 2.605 ± 0.020 | 0.480 | 15.551% |
| 30 min | 12.429 | 11.474 ± 0.006 | 0.955 | 7.684% |
| 60 min | 17.562 | 16.757 ± 0.027 | 0.805 | 4.581% |
| 90 min | 21.708 | 21.434 ± 0.043 | 0.274 | 1.260% |
| 120 min | 25.216 | 25.269 ± 0.036 | -0.053 | -0.210% |

MAE is computed at the single future boundary (indices 0, 5, 11, 17 and 23). R6 is the mean of the three per-seed endpoint MAEs; SD is the sample standard deviation (seeds 42, 123 and 2026). A0 is deterministic. Reduction is A0 minus mean R6 MAE, and percentage improvement divides this difference by unrounded A0 MAE. A negative reduction indicates higher R6 error.

The existing 30-, 60- and 120-minute MAEs reproduce for both models, all three seeds, pooled and each patient. Maximum absolute archived difference is 3.5527137e-15 mg/dL. At 60 minutes, A0 rounds to 17.56 and R6 to 16.76 mg/dL. At 120 minutes, A0 rounds to 25.22 mg/dL. No discrepancy required changing the protocol.

The authorized research-only dataset SHA-256 mismatch is unchanged (expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, actual `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`). Production integrity checks and optimizers remain untouched.

Reproduce with `python phase27_endpoint_mae.py` from the research directory. See [comparison CSV](phase27/deployment_endpoint_mae.csv), [per-seed and per-patient measurements](phase27/deployment_endpoint_mae_by_seed_patient.csv), and [verification audit](phase27/deployment_endpoint_mae_audit.json).

All 28 relevant automated tests passed, including endpoint indexing, frozen Phase 27 selection, S3 filtering, F5 and R6 corrections.
