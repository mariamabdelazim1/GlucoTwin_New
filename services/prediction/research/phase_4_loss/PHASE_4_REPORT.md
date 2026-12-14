# Phase 4 report — multi-horizon and hypoglycemia-weighted loss

## Decision

**Retain the original A0 architecture and checkpoint.** None of L1–L5 achieved the predeclared +0.05 absolute deployment hypoglycemia recall/F1 improvement. L2/L4/L5 raised 120-minute recall by only about 0.02 versus A1, concentrated in one eligible patient, while increasing overall error or false alerts. L1 improved long-term accuracy modestly but did not improve the primary hypoglycemia objective. Phase 5 should use `services/prediction/baseline/model.pt`, SHA-256 `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`. No Phase 4 checkpoint is promoted.

These are engineering results on six simulator validation patients, not clinical safety evidence.

## Integrity, corrections, and loss audit

All models retain the original 47,111-parameter, two-layer 64-unit GRU with `(batch,97,4)` input and seven independently bounded physiological outputs. Time features, shared sensitivity, residual heads, new physiological regularizers, calibration, UKF, and time-varying parameters were excluded. The production checkpoint, dataset, equations, hard bounds, preprocessing, state initialization, Q1 alignment, and bolus/basal optimizers were not changed.

Phase 4 calculates `F1 = 2TP/(2TP+FP+FN)` directly. F1 and precision are zero when positives exist but none are detected; NaN is reserved for genuinely undefined denominators. Eleven A0 patient/horizon/scenario hypoglycemia cells were affected by the old no-detection handling. Pooled old/new formulas agree to `1.1e-16` wherever both were defined. Patient-macro results average count-derived patient metrics over eligible patients and report eligible counts separately.

Numerical rank is now the count of relative singular values above `1e-2` (and separately `1e-3`). Entropy effective rank is `exp(H(p))`, where `p` is normalized squared singular-value energy. The full trajectory Jacobian and Phase 1/2 normalization are used consistently.

The inherited objective is equal-weight normalized MSE and SmoothL1 over all 24 five-minute targets plus `1e-4 mean(log(theta/nominal)^2)`. It has uniform time-step weighting; no clinical-horizon weights existed. Gradients traverse the differentiable Hovorka RK4 simulator with five substeps per five minutes. Inner-training targets below 70 mg/dL comprise 12.88%, versus 81.34% in 70–180 mg/dL, so low targets are a clear minority. Zero-weight equivalence error was 0.0; every new component had finite, nonzero gradients; reload error was 0.0.

## Development screening and training

The patient-disjoint development split used 1,664 inner-training and 512 inner-selection windows. Moderate coefficients were screened before validation. Locked configurations were:

| Model | Loss modification | Selected weight |
|---|---|---:|
| A1 | Original objective | — |
| L1 | Normalized 30/60/90/120-minute endpoint emphasis | 1.0 |
| L2 | Smooth low/severe-low target weighting | 0.25; normalizer 1.06413 |
| L3 | Smooth dangerous-overprediction penalty | 0.25 |
| L4 | L1 + L2 | selected components above |
| L5 | L1 + L2 + L3 | selected components above |

The common 4/8/12/20-epoch search selected four epochs: mean development-selection base losses were 0.078885, 0.080747, 0.081705, and 0.088720. Final models used paired seeds 42/123/456, AdamW at `2.5e-4`, weight decay `1e-5`, batch 256, and gradient clipping 1.0. Screening plus final training took 999.7 seconds; the 18 final runs took 385.1 seconds. No training or simulation failed. A representative batch took 2.294 seconds on CPU versus 5.032 seconds on MPS, so one-thread CPU was used.

## Forecast accuracy

Patient-macro endpoint MAE, mean across seeds (mg/dL):

### Known future inputs

| Model | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|
| A0 | 15.009 | 19.420 | 26.965 | 36.322 |
| A1 | 14.920 | 19.290 | 26.688 | 35.881 |
| L1 | 14.970 | 19.350 | 26.634 | 35.708 |
| L2 | 14.977 | 19.388 | 26.899 | 36.180 |
| L3 | 14.961 | 19.361 | 26.847 | 36.090 |
| L4 | 15.027 | 19.452 | 26.864 | 36.052 |
| L5 | 15.047 | 19.503 | 26.994 | 36.279 |

### Deployment no-new-events

| Model | 30 min | 60 min | 120 min | 240 min |
|---|---:|---:|---:|---:|
| A0 | 14.837 | 21.335 | 32.823 | 44.655 |
| A1 | 14.742 | 21.166 | 32.502 | 44.577 |
| L1 | 14.784 | 21.209 | 32.373 | 44.286 |
| L2 | 14.788 | 21.273 | 32.722 | 44.936 |
| L3 | 14.774 | 21.244 | 32.668 | 44.848 |
| L4 | 14.831 | 21.321 | 32.619 | 44.718 |
| L5 | 14.850 | 21.385 | 32.802 | 45.105 |

L1 has the best 120/240-minute accuracy, but its improvements over A1 are only 0.129/0.291 mg/dL in deployment and it does not improve hypoglycemia detection.

## Open-loop performance

Patient-macro trajectory MAE:

| Model | 12 h | 24 h | 48 h |
|---|---:|---:|---:|
| A0 | 36.406 | 44.344 | 47.392 |
| A1 | 36.362 | 43.957 | 46.897 |
| L1 | 36.119 | 43.625 | 46.582 |
| L2 | 36.467 | 44.021 | 46.894 |
| L3 | 36.435 | 43.993 | 46.878 |
| L4 | 36.296 | 43.776 | 46.667 |
| L5 | 36.486 | 43.945 | 46.789 |

L1 improves A1 by 0.332 mg/dL at 24 hours and 0.315 mg/dL at 48 hours, below the 1 mg/dL practical threshold. Its patient-bootstrap intervals exclude zero, but this is a secondary result on six patients.

## Hypoglycemia, hyperglycemia, and duration events

Pooled deployment hypoglycemia classification:

| Model | 30m P/R/F1 | 60m P/R/F1 | 120m P/R/F1 |
|---|---|---|---|
| A0 | .846/.386/.530 | .556/.182/.274 | .238/.089/.130 |
| A1 | .854/.415/.558 | .556/.182/.274 | .257/.119/.162 |
| L1 | .854/.415/.558 | .556/.182/.274 | .251/.119/.161 |
| L2 | .811/.404/.539 | .571/.194/.290 | .283/.143/.190 |
| L3 | .843/.409/.551 | .571/.194/.290 | .267/.131/.176 |
| L4 | .805/.386/.522 | .571/.194/.290 | .270/.143/.187 |
| L5 | .788/.392/.523 | .586/.206/.305 | .264/.143/.185 |

L2 gives the best 120-minute F1, but recall improves only +0.024 and patient-level improvement versus A1 is confined to one eligible patient. L5's best 60-minute F1 gain is +0.031. Neither meets +0.05. At deployment 120 minutes, hyperglycemia precision/recall/F1 is .202/.057/.089 for A1, .195/.057/.088 for L2, and .189/.054/.084 for L4/L5; low weighting does not improve high-glucose detection.

Duration events require 15 continuous minutes below threshold, 30-minute separation, and one-to-one matching when predicted onset is 60 minutes before through 30 minutes after actual onset. Forecast windows do not overlap. A0/A1/L2 event recall is 0.387/0.393/0.399; L2 false alerts are 0.101 per evaluated patient-day versus A1's 0.081. The median matched onset lead is zero minutes. L2's patient-cluster recall gain over A1 is only 0.003, with 95% CI `[0.000, 0.008]`. Coverage consists of sampled two-hour windows, not continuous calendar monitoring.

## Parameters and identifiability

Mean adjacent absolute log-parameter change is 0.10737 (A0), 0.10226 (A1), 0.10188 (L1), 0.10327 (L2), 0.10288 (L3/L4), and 0.10325 (L5). No model saturates bounds or collapses parameters.

At 48 hours every model has numerical rank seven. Entropy effective rank ranges from 2.008 (A1) to 2.031 (L5). A0/A1/L2/L5 condition numbers are 40.97/43.02/42.43/41.92 and maximum VIFs are 176.44/188.37/183.44/180.28. These small changes do not constitute meaningful identifiability improvement. Simulator response checks remain finite and directionally consistent.

## Statistical interpretation and limitations

Against A1, L2 changes deployment 120-minute MAE by +0.220 mg/dL (95% patient-bootstrap CI `[+0.013,+0.460]`), hypoglycemia recall by +0.020 (`[0,+0.059]`), and F1 by +0.013 (`[0,+0.038]`). It increases duration false alerts by 0.020/patient-day (`[0.003,0.046]`). L4/L5 show similar small recall gains with more false alerts and no accuracy advantage. L1 improves four of six patients at deployment 120 minutes and five of six at 24/48 hours, but gives zero hypoglycemia gain.

Only six previously exposed simulator validation patients are available; low events are sparse and patient eligibility varies by horizon. Windows overlap within patients, so patient-cluster bootstrap—not windows or seeds—is used. Duration coverage is sampled rather than continuous. Smooth loss weights were screened over a deliberately moderate grid; other coefficients might behave differently. The original fine-tuning source remains unavailable. An initial smoke-test invocation inherited the Phase 0.5 full-dataset integrity reader; it did not train or evaluate on test patients, and the Phase 4 loader was corrected before finalization to predicate-push down development/validation only (`test_rows_loaded=false`). No result validates clinical safety, treatment counterfactuals, or real-world alert performance.

## Final status

All work is isolated under `services/prediction/research/phase_4_loss/`. Validation used 1,425 forecast origins and 48 open-loop episodes; no test patient was trained on or evaluated. Phase 4 was executed from `e84bcb8`; its compact artifacts were subsequently committed and pushed to `onboarding-redesign` at the user's request. Git-ignored checkpoints, caches, figures, and logs remain local.
