# Phase 19.4 — GRU physiological parameter estimation

## Design

Phase 19.1 found 17.99 mg/dL of retrospective trajectory-MAE headroom when all seven parameters were fit to future glucose on the enriched validation sample. Those fits can absorb state and input errors, so they do not identify the true parameters. Phase 19.2 selected C4 and retained a 15-minute known-input median peak delay. Phase 19.3's S3 had small pooled gains over C4, with more false alerts and no shorter delay. C4 remains the primary comparator in this phase.

All training used the original Padova development cohort and announcement-based input convention. For selection, each model was retrained from nominal physiology with a freshly initialized GRU on the fit patients in each of three archived disjoint folds. The held-out patients contributed no normalization statistics, optimizer updates, learning-rate changes or checkpoint selection. A0's trained weights were excluded from these fits because A0 had already seen development patients. Each candidate used seeds 42, 123 and 2026, natural batches of up to 2,048 and five fixed epochs. The update counts were 60, 60 and 65 per seed across the three folds and 90 per seed for each full-development fit. The checkpoint was always the final scheduled update.

The reconstructed A1 objective is the mean of equal-weight normalized squared and Smooth L1 point losses, with a double weight for high targets and a log-parameter prior weighted by 0.0001. The exact original fine-tuning source remains unavailable. AdamW, gradient clipping, seven parameter bounds and repeated Q1 alignment were reused. The short fixed budget matches the minimum Phase 1 epoch count and keeps comparisons matched. It does not establish what longer training would achieve.

| Model | Change from the matched retraining control |
| --- | --- |
| P0 | Original GRU, four encoder inputs and reconstructed objective |
| P1 | Backward CGM velocity and acceleration at 5- and 15-minute intervals |
| P2 | Separate bolus and basal IOB proxies, using a 55-minute two-stage retention kernel |
| P3 | COB proxies using 40- and 80-minute retention kernels over announced grams |
| P4 | Separate heads for insulin sensitivity, absorption timing and glucose metabolism |
| P5 | Add a penalty of 0.5 × mean squared negative EGP fraction and a weight-1 penalty for sub-1 mg/dL forecast values |
| P6 | Combine one feature group with one architecture or objective change selected on held-patient development forecasts |

The original four channels, 15-minute token layout and separate origin token were retained. Extra channels use only observations available at their token boundary and are normalized with fit-patient windows. IOB and COB are effective retention proxies over six hours. Basal IOB uses completed delivery intervals. COB uses announcements even when consumption is recorded separately. The grouped head retains the same recurrent encoder and an aggregate hidden width of 64. P5 reads X3 from the original differentiable RK4 replay. Its EGP fraction penalizes X3 above one without rewarding a reduction in basal EGP0 alone.

Selection used raw forecasts because the frozen C4 and P15-G5 corrections depend on A0's previously trained estimates. P6 was trained from the same cold start after its components were selected. The validation run used the six original validation patients, the same 10,881 windows and both frozen Phase 19.3 modes. Only the original Padova development and validation splits were opened.

For each new encoder, the personalized arm multiplies its tmax_g by the frozen origin-specific C4/A0 ratio and applies the existing bounds. It then applies the same frozen P15-G5 residual increment calculated from the original A0+G2 completed deployment ledger. This leaves the other six new parameters intact. It does not refit the personalization or residual rules to the new GRUs. For the selected candidate, the S3 comparison changes the replay state with the frozen EKF settings and uses the same candidate parameters, C4 multiplier and residual increment. If a new encoder induces an invalid EKF replay, that window keeps its unfiltered forecast and the fallback is counted. Nonpositive simulator outputs are reported as validity failures.

The research-only dataset hash override remains in force. The checkpoint expected SHA-256 `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, and the local parquet SHA-256 is `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. Production model files, the physiological equations, integrity checks and dose optimizers were preserved.

## Development selection

P6 combines P1 and P5. The pairing was committed at `5e8b26a` after all 54 standalone held-patient fits had completed. P1 had the fewest risk-margin misses among feature arms (0.94 per fold, seed and mode comparison). The alternative IOB arm P2 improved mean low/high accuracy by 3.31 percentage points and 60-minute MAE by 1.22 mg/dL versus P0 across those comparisons. It crossed 2.17 risk margins per comparison, including the normal-accuracy margin in eight of 18 comparisons and the false-low and false-high margins in seven and six, respectively. P5 crossed fewer risk margins than grouped heads and was selected as the complementary change. This ranking is development evidence. The matched validation runs measure transfer.

The development ranking retained P1 as the best noncontrol arm under the prespecified safeguards. P6 averaged 1.33 risk-margin misses per comparison versus P1's 0.94. All 84 fits completed. The 21 full-development checkpoints and the P1+S3 comparison were locked at commit `6e239d8` before opening validation. Frozen A0, P15-G5, C4 and S3 reproduced their Phase 19.3 results.

## Matched validation results

P2 (IOB) produced the strongest reduction in 60- and 120-minute overall MAE and the largest gain in overall accuracy among the retrained variants in both modes. C4 retained substantially better overall and normal-range accuracy. The higher pooled known-input high accuracy of several new models came with substantially more false high alerts and poorer rapid-fall performance.

MAE is in mg/dL. Accuracy uses strict absolute error below 22 mg/dL when targets are low (<70) or normal (70–180), and below 30 mg/dL when high (>180). Values are means over three trained seeds. MAE is shown with sample SD when there are three seeds. A0, P15-G5, C4 and S3 are frozen single references.

### Known inputs

| Model | 30m MAE | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m high % | 120m overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 17.86 | 62.35 | 75.15 | 46.55 | 72.53 | 22.80 | 40.23 | 59.01 | 16.65 |
| P15-G5 | 12.61 | 16.41 | 73.33 | 77.07 | 53.00 | 75.03 | 21.57 | 52.47 | 61.95 | 15.38 |
| C4 | 12.44 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 21.40 | 53.52 | 62.31 | 15.19 |
| S3 | 12.30 | 16.04 | 74.51 | 77.73 | 54.81 | 75.79 | 21.33 | 53.52 | 62.49 | 15.07 |
| P0 | 15.86 | 23.20 ± 0.48 | 68.50 | 58.55 | 61.53 | 59.03 | 33.69 ± 0.60 | 53.26 | 41.05 | 22.23 |
| P1 | 15.86 | 23.27 ± 0.49 | 68.63 | 58.73 | 59.31 | 59.01 | 33.85 ± 0.65 | 52.39 | 40.90 | 22.30 |
| P1+S3 | 15.60 | 22.94 ± 0.47 | 70.72 | 59.40 | 58.81 | 59.61 | 33.52 ± 0.62 | 52.26 | 41.17 | 21.99 |
| P2 | 15.12 | 21.85 ± 0.46 | 70.72 | 61.72 | 59.72 | 61.77 | 31.26 ± 0.31 | 41.06 | 44.78 | 20.92 |
| P3 | 15.85 | 23.18 ± 0.46 | 68.89 | 58.63 | 61.23 | 59.08 | 33.63 ± 0.54 | 52.91 | 41.17 | 22.22 |
| P4 | 16.33 | 24.14 ± 0.13 | 61.18 | 55.46 | 50.85 | 55.22 | 35.75 ± 0.26 | 42.23 | 35.46 | 23.29 |
| P5 | 15.94 | 23.32 ± 0.40 | 68.63 | 58.51 | 60.74 | 58.93 | 34.02 ± 0.46 | 54.73 | 40.72 | 22.35 |
| P6 | 15.93 | 23.35 ± 0.35 | 67.71 | 58.73 | 59.15 | 58.97 | 34.11 ± 0.39 | 54.08 | 40.81 | 22.38 |

### Deployment proxy

| Model | 30m MAE | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m high % | 120m overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 19.97 | 63.14 | 71.50 | 41.45 | 68.86 | 29.21 | 13.28 | 50.87 | 19.25 |
| P15-G5 | 12.63 | 18.63 | 74.90 | 73.36 | 45.41 | 71.12 | 28.03 | 16.93 | 53.87 | 18.03 |
| C4 | 12.46 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 27.88 | 17.58 | 54.28 | 17.84 |
| S3 | 12.33 | 18.28 | 76.08 | 74.00 | 47.45 | 71.90 | 27.86 | 17.71 | 54.29 | 17.75 |
| P0 | 15.90 | 25.78 ± 0.45 | 70.46 | 54.98 | 48.74 | 54.84 | 39.85 ± 0.43 | 17.40 | 35.02 | 25.04 |
| P1 | 15.90 | 25.82 ± 0.44 | 70.59 | 55.16 | 46.92 | 54.85 | 39.97 ± 0.45 | 17.19 | 35.00 | 25.09 |
| P1+S3 | 15.64 | 25.50 ± 0.43 | 72.68 | 55.83 | 46.32 | 55.45 | 39.71 ± 0.42 | 16.97 | 35.28 | 24.80 |
| P2 | 15.11 | 24.35 ± 0.42 | 72.81 | 58.32 | 47.34 | 57.76 | 37.14 ± 0.15 | 12.63 | 39.31 | 23.59 |
| P3 | 15.88 | 25.75 ± 0.42 | 70.85 | 55.07 | 48.36 | 54.89 | 39.77 ± 0.38 | 17.53 | 35.14 | 25.01 |
| P4 | 16.33 | 26.55 ± 0.17 | 63.14 | 52.29 | 38.66 | 51.44 | 41.48 ± 0.44 | 14.71 | 30.31 | 25.89 |
| P5 | 15.99 | 25.91 ± 0.36 | 70.59 | 54.89 | 48.62 | 54.75 | 40.33 ± 0.28 | 17.58 | 34.65 | 25.22 |
| P6 | 15.98 | 25.91 ± 0.29 | 69.67 | 55.15 | 47.19 | 54.85 | 40.37 ± 0.19 | 17.32 | 34.80 | 25.22 |

### What changed versus P0

Each cell gives the 60-minute change in MAE (mg/dL) and high accuracy (percentage points). Raw and personalized comparisons use their corresponding P0 reference.

| Model | Known raw | Known personalized | Proxy raw | Proxy personalized |
| --- | --- | --- | --- | --- |
| P1 | +0.01 / -1.51 | +0.06 / -2.23 | -0.02 / -1.36 | +0.04 / -1.81 |
| P1+S3 | — | -0.27 / -2.72 | — | -0.28 / -2.42 |
| P2 | -1.41 / +0.83 | -1.35 / -1.81 | -1.48 / +0.49 | -1.44 / -1.40 |
| P3 | -0.04 / +0.38 | -0.03 / -0.30 | -0.03 / +0.08 | -0.03 / -0.38 |
| P4 | +1.11 / -9.89 | +0.93 / -10.68 | +0.96 / -9.59 | +0.77 / -10.08 |
| P5 | +0.14 / -1.09 | +0.12 / -0.79 | +0.14 / -0.76 | +0.13 / -0.11 |
| P6 | +0.12 / -1.70 | +0.15 / -2.38 | +0.09 / -1.13 | +0.13 / -1.55 |

### P2 and the frozen references

| Forecast mode | Reference | Δ MAE | Δ low pp | Δ normal pp | Δ high pp | Δ overall pp | Δ low recall pp | Δ high recall pp | Δ false highs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Known inputs | P0 | -1.35 | +2.22 | +3.16 | -1.81 | +2.74 | -1.18 | +0.68 | -123.33 |
| Known inputs | C4 | +5.71 | -2.61 | -15.64 | +5.70 | -13.60 | +0.78 | +15.70 | +795.33 |
| Known inputs | S3 | +5.82 | -3.79 | -16.01 | +4.91 | -14.03 | -2.35 | +15.70 | +781.33 |
| Deployment proxy | P0 | -1.44 | +2.35 | +3.34 | -1.40 | +2.93 | -1.18 | +0.57 | -125.33 |
| Deployment proxy | C4 | +5.97 | -2.09 | -15.32 | +0.57 | -13.72 | +0.92 | +11.02 | +751.00 |
| Deployment proxy | S3 | +6.07 | -3.27 | -15.69 | -0.11 | -14.13 | -2.61 | +10.91 | +738.00 |

P2's raw 60-minute MAE improved by 1.41 mg/dL with known inputs and 1.48 mg/dL in the proxy versus P0. Raw low, normal and high error-threshold accuracy also improved, while low and high recall declined. The frozen personalized pipeline retained the MAE, low and normal accuracy gains, and high error-threshold accuracy fell versus P0. Against C4, P2 raised known-input high accuracy by 5.70 pp while adding about 795 false high alerts per seed and losing 15.64 pp in normal accuracy. The high-range gain alone does not establish better detection.

P2 improved pipeline 60-minute MAE in all six patients versus P0 in both modes. Only child#003 improved versus C4. The 60-minute known-input P2 MAE was 21.85 ± 0.46 mg/dL and its high accuracy was 59.72 ± 1.02%. The corresponding deployment values were 24.35 ± 0.42 mg/dL and 47.34 ± 0.74%. Complete patient, equal-patient and seed-level results are linked below.

Adding S3 to the locked P1 variant improved 60-minute MAE by 0.33 mg/dL with known inputs and 0.32 in the proxy, and low accuracy by 2.09 pp in either mode. It prevented about 33 false high alerts per seed in both modes. Its high accuracy declined by 0.49 and 0.60 pp, respectively. The filter had zero fallbacks. P3's small differences left performance close to P0. P4 worsened accuracy and MAE, and P6 retained the physiology penalty's lower negative EGP and added no material forecasting gain.

### Rapid changes and meal peaks

At 60 minutes, P2 improved both rapid-fall MAE and normal-to-low transition MAE versus P0. C4 remained substantially better on rapid falls. P2 gave up some of P0's rapid-rise and normal-to-high gains, even though it improved pooled error.

| 60m cohort | Known C4 | Known P0 | Known P2 | Proxy C4 | Proxy P0 | Proxy P2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rapid rise | 36.92 | 26.24 | 29.67 | 52.63 | 46.35 | 49.56 |
| Rapid fall | 24.05 | 62.08 | 49.64 | 23.99 | 61.86 | 49.40 |
| Normal → high | 34.73 | 25.66 | 28.59 | 46.86 | 41.34 | 44.13 |
| Normal → low | 17.38 | 21.24 | 19.45 | 17.10 | 20.79 | 18.95 |

Across the roughly 366 per-seed common interior peaks for P2 and C4 with known inputs, median signed delay moved from 15 to five minutes. Mean absolute delay increased by 0.29 minutes on that same subset, so the earlier median did not improve absolute timing error against C4. Across all 979 early-meal windows, peak magnitude MAE was 30.19 mg/dL for P2 and 24.93 for C4. In the proxy, P2 increased absolute timing error by 2.48 minutes on common interior peaks. The scored meal windows are defined retrospectively, and future meals are withheld from the proxy.

At 120 minutes, P2 improved overall MAE by 2.43 mg/dL with known inputs and 2.72 in the proxy versus P0. It lost 12.20 and 4.77 pp of high accuracy, respectively. Longer-horizon overall improvement and high-range accuracy therefore diverged.

### Physiological validity and runtime

All final validation forecasts were finite and positive. Every estimated parameter stayed within its original bound. No parameter fell in the outer 5% on either side of its log interval for any model and seed. These diagnostics establish numerical behavior. Without independent physiological measurements, forecast gains cannot establish that the recovered parameters are more accurate.

| Model | Known negative EGP windows % | Proxy negative EGP windows % | Known-input core inference ms/window |
| --- | ---: | ---: | ---: |
| C4 | 11.23 | 9.56 | 0.101 |
| S3 | 11.23 | 9.56 | 0.268 |
| P0 | 10.95 | 8.62 | 0.103 |
| P1 | 10.85 | 8.53 | 0.107 |
| P1+S3 | 10.85 | 8.53 | 0.272 |
| P2 | 11.31 | 8.40 | 0.117 |
| P3 | 10.74 | 8.38 | 0.119 |
| P4 | 18.82 | 14.61 | 0.104 |
| P5 | 6.84 | 5.51 | 0.105 |
| P6 | 6.81 | 5.46 | 0.107 |

P5 reduced negative EGP windows by 4.11 pp with known inputs and 3.12 pp in the proxy versus P0, with a small MAE cost. Mean per-seed median si3 fell from 0.02287 to 0.02135 and median tmax_i rose from 96.82 to 100.10 minutes. These changes are consistent with less modeled EGP suppression under the penalty. Boundary-level EGP, all seven parameter distributions and rapid-change cohorts are in the CSVs. Runtime is steady-state CPU batch time on Apple M5, including feature construction, GRU inference, replay and rollout. Compilation, the shared historical calibration and residual ledger are excluded. The timing repeat preserved every forecast metric and guardrail result byte for byte.

### Acceptance

**Original guardrails.** All raw and personalized retraining variants passed 0 of 6 seed and mode comparisons. For P2, normal and overall MAE, the 30- and 120-minute and trajectory limits, and false-high rates drove failure in every personalized comparison. The frozen references reproduced their archived results.

**Stricter objective.** No new variant jointly improved both low and high accuracy, preserved detection, normal and 120-minute performance, and kept physiological validity relative to its matched comparator. The CSV reports each check separately versus P0, C4 and S3. For P1+S3 it also reports the direct comparison with P1.

## Recommendation

Keep C4 as the research baseline and A0 in production. IOB is the feature contribution worth pursuing under a longer, patient-disjoint training budget. The physiological penalty is a promising way to reduce negative EGP, with its forecast cost measured separately. Velocity, COB, grouped heads and the combined recipe provide no clear case for promotion from this matched study. S3 improves parts of P1's error profile, but the resulting model still falls well short of C4. The short cold-start budget limits conclusions about fully trained encoders.

## Reproduction and files

The local research checkpoints are in `outputs/phase19_4/checkpoints/`, separated by training scope. Run `python evaluate_phase19_4.py` with the locked checkpoints and local assets. The committed development plan and `train_phase19_4.py` expose the `fit`, `combine` and `lock` stages to reproduce selection in a separate worktree. All 231 research and prediction tests passed.

- [Training runs and checkpoint hashes](phase19_4/training_runs.csv), [development ranking](phase19_4/development_ranking.csv), [combination lock](phase19_4/combination_lock.json), [validation lock](phase19_4/validation_lock.json) and [validation provenance](phase19_4/validation_audit.json)
- [All 30-, 60- and 120-minute metrics by seed and patient](phase19_4/validation_metrics.csv), [mean and SD](phase19_4/validation_mean_sd.csv), [equal-patient results](phase19_4/validation_equal_patient.csv) and [paired metric changes](phase19_4/validation_changes.csv)
- [Rapid changes and transitions](phase19_4/validation_cohorts.csv), [peak diagnostics](phase19_4/validation_peaks.csv) and [common-interior peak comparisons](phase19_4/validation_paired_peaks.csv)
- [Parameter distributions](phase19_4/validation_parameters.csv), [EGP and other validity results](phase19_4/validation_physiology.csv), [runtime](phase19_4/validation_runtime.csv), [original guardrails](phase19_4/validation_guardrails.csv) and [strict objective](phase19_4/validation_strict.csv)
