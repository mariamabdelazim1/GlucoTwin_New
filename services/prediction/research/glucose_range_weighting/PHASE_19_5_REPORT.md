# Phase 19.5 — Insulin dynamics and sensitivity correction

## Design and prior evidence

This phase uses the frozen A0 GRU, the Phase 19.2 C4 carbohydrate personalization, and the Phase 19.3 S3 EKF. Phase 12's insulin timing personalization gave mixed gains with added false lows. Its 4,820 eligible development boluses all coincided with announced meals. The Phase 19.1 oracle showed that shorter tmax_i could reduce rapid-fall overprediction while worsening rapid-rise underprediction. Phase 19.2 retained a 15-minute CGM peak delay with C4. Phase 19.3 found small gains from S3 at the cost of extra false alerts and showed that CGM alone weakly identifies hidden insulin states. Phase 19.4 identified IOB as a useful historical feature within its retraining budget, while the physiological loss reduced negative EGP. Those results motivated insulin-exposure-dependent adjustments and a separate EGP-aware candidate without retraining.

The new I1–I6 labels refer to Phase 19.5. Phase 12's I1 already used historical completed responses; this phase reuses its eligibility and confidence framework and extends it to timing and sensitivity on C4. The static rules apply origin-specific changes rather than repeating the global timing perturbations previously evaluated as retrospective sensitivity probes.

Each candidate adjusts tmax_i and/or si1, si2, si3 after frozen parameter estimation. The other three parameters stay fixed. Changes are clipped to the existing parameter bounds. Every corrected parameter vector is replayed over the original 72 completed five-minute intervals with repeated Q1 alignment, and the new forecast receives the exact frozen P15-G5 correction evaluated on the original A0+G2 ledger. I6 also reruns the frozen S3 EKF on the adjusted parameter vector, preserving its Q1 boundary conditions, update cadence and state envelopes. I6-noEKF evaluates the same correction without the state filter.

Origin context uses the past six hours of logged boluses including the origin announcement, weighted by a two-stage 90-minute insulin retention proxy. The scaled exposure saturates at 2 U, so it limits the changes when little insulin remains. A recent-meal exposure index uses the previous 90 minutes of announced carbs, with a 60-minute exponential decay and a 45 g scale. Rise/fall weights use the observed 15-minute glucose slope, excluding the deadband of 0.35 mg/dL/min. The context proxies are effective model inputs. They are not measured active insulin or gastric mass.

For the historical arms, the Phase 12 eligibility rules require a logged bolus of at least 1 U, complete five-minute history and 120-minute response, no other announced meal in the preceding 120 minutes, no prior bolus in 180 minutes, stable basal delivery, a residual bolus proxy below 35% of the new bolus, and no additional meal or bolus during the response. A meal at the origin can accompany the bolus. Only responses that finish by the forecast origin contribute to the patient-specific correction. The C4 estimate used in historical scoring is recomputed at each historical bolus origin using only completed earlier meals.

The adaptive grid compares proportional timing or sensitivity factors under three gastric assumptions (C4's tmax_g and 0.85×/1.15× C4 within its bounds). Its score is the worst paired change in weighted MAE across those three assumptions, with a quadratic log-factor penalty. Historical evidence must be available at the time of the earlier episode and demonstrate past improvement before the later origin can use it. At least four completed qualifying gains, agreement and positive mean gain determine a confidence-weighted strength. Recent meals attenuate both exposure-linked static corrections and adaptive corrections. Because eligible insulin responses almost always include carbohydrates, these are effective predictive adjustments rather than measurements of true insulin sensitivity.

The development screen evaluated 36 recipes across three archived patient-disjoint folds, 17 development patients and 36,499 matched windows in both modes. A0 had prior training exposure to the development patients. Selection minimized mean risk-margin failures (including EGP deterioration) and then prioritized mean low/high accuracy gain at 60 minutes, followed by MAE at 60 and 120 minutes. This compares frozen configurations on disjoint patient groups to select one common recipe per family. It is not a blind out-of-fold test of the already trained A0. The selected recipes and development evidence were committed at `912070f` before opening validation.

| Model | Locked correction |
| --- | --- |
| I1 | Shorten tmax_i by up to exp(−0.10) on observed falls with active bolus exposure and meal attenuation. |
| I2 | Adjust si1 and si2 by up to log factors ±0.10 and ±0.08, respectively, increasing during falls and decreasing during rises. si3 remains unchanged. |
| I3 | I1 timing plus a log reduction up to −0.12 in si3 when replay X3 approaches or exceeds one. |
| I4 | Use a 28-day patient-specific timing profile with a correction-strength cap of 0.60. |
| I5 | Use a 14-day patient-specific sensitivity profile with strength cap 0.35. Relative log changes of si1, si2 and si3 use weights 1, 0.75 and 0.55. |
| I6 | Combine I4 and I5 with frozen S3, with a matched no-EKF ablation. |

Validation uses the same six patients and 10,881 windows as Phases 19.2–19.4. Deployment forecasts retain only the origin-known meal and bolus and the existing scheduled basal convention. Recorded future inputs are used only in the separately labeled known-input mode and retrospective outcome diagnostics. The six testing patients stayed unopened. No GRU, production model, physiological equation or dose optimizer changed.

The research-only dataset hash override remains in force. The checkpoint expected parquet SHA-256 `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, and the original Padova file used here has SHA-256 `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. The strict production integrity check remains intact.

## Matched validation results

I6 had the lowest pooled 60-minute MAE and highest overall accuracy in both forecast modes. I2 had the highest 60-minute high-range accuracy, with worse 120-minute performance and more false highs. I4 had the lowest 120-minute overall MAE in both modes. All six new candidates cleared the original guardrails and low detection recovery in all six seed and mode comparisons against the frozen A0 and A1 controls. The new candidates and their principal references are deterministic. Three archived A1 seeds enter the original guardrail comparisons.

MAE is in mg/dL. Accuracy is percent based on strict absolute errors below 22 mg/dL for low (<70) and normal (70–180), and below 30 mg/dL for high (>180). The validation set contains 255 low, 9,743 normal and 883 high targets at 60 minutes.

### Known inputs

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m high % | 120m overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 82.94 | 17.86 | 62.35 | 75.15 | 46.55 | 72.53 | 22.80 | 40.23 | 59.01 | 16.65 |
| P15-G5 | 12.61 | 85.67 | 16.41 | 73.33 | 77.07 | 53.00 | 75.03 | 21.57 | 52.47 | 61.95 | 15.38 |
| C4 | 12.44 | 85.79 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 21.40 | 53.52 | 62.31 | 15.19 |
| S3 | 12.30 | 86.19 | 16.04 | 74.51 | 77.73 | 54.81 | 75.79 | 21.33 | 53.52 | 62.49 | 15.07 |
| I1 | 12.36 | 85.95 | 16.07 | 72.55 | 77.60 | 53.68 | 75.54 | 21.49 | 53.39 | 62.03 | 15.17 |
| I2 | 12.29 | 86.13 | 16.03 | 74.12 | 77.64 | 55.95 | 75.79 | 21.73 | 52.73 | 61.46 | 15.19 |
| I3 | 12.40 | 85.81 | 16.14 | 71.76 | 77.25 | 53.79 | 75.21 | 21.36 | 53.52 | 62.33 | 15.17 |
| I4 | 12.25 | 86.21 | 15.85 | 73.33 | 77.91 | 54.47 | 75.90 | 21.15 | 53.78 | 62.69 | 14.94 |
| I5 | 12.40 | 85.78 | 16.12 | 72.94 | 77.26 | 54.59 | 75.31 | 21.48 | 54.17 | 61.98 | 15.18 |
| I6-noEKF | 12.23 | 86.24 | 15.84 | 72.94 | 77.75 | 54.93 | 75.78 | 21.27 | 54.17 | 62.26 | 14.96 |
| I6 | 12.11 | 86.53 | 15.76 | 74.51 | 78.26 | 55.38 | 76.32 | 21.19 | 54.17 | 62.39 | 14.86 |

### Deployment proxy

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m high % | 120m overall % | Trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 82.84 | 19.97 | 63.14 | 71.50 | 41.45 | 68.86 | 29.21 | 13.28 | 50.87 | 19.25 |
| P15-G5 | 12.63 | 85.55 | 18.63 | 74.90 | 73.36 | 45.41 | 71.12 | 28.03 | 16.93 | 53.87 | 18.03 |
| C4 | 12.46 | 85.66 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 27.88 | 17.58 | 54.28 | 17.84 |
| S3 | 12.33 | 86.08 | 18.28 | 76.08 | 74.00 | 47.45 | 71.90 | 27.86 | 17.71 | 54.29 | 17.75 |
| I1 | 12.38 | 85.83 | 18.30 | 74.12 | 73.84 | 46.43 | 71.62 | 27.96 | 17.58 | 53.99 | 17.82 |
| I2 | 12.31 | 86.00 | 18.26 | 75.69 | 73.87 | 48.58 | 71.86 | 28.20 | 17.32 | 53.44 | 17.85 |
| I3 | 12.42 | 85.69 | 18.36 | 73.33 | 73.49 | 46.55 | 71.30 | 27.80 | 17.58 | 54.30 | 17.82 |
| I4 | 12.27 | 86.08 | 18.07 | 74.90 | 74.21 | 47.23 | 72.03 | 27.65 | 17.71 | 54.53 | 17.60 |
| I5 | 12.43 | 85.66 | 18.34 | 74.51 | 73.55 | 47.34 | 71.45 | 27.99 | 17.84 | 53.94 | 17.84 |
| I6-noEKF | 12.25 | 86.10 | 18.06 | 74.51 | 74.06 | 47.68 | 71.93 | 27.79 | 17.84 | 54.14 | 17.62 |
| I6 | 12.14 | 86.43 | 18.00 | 76.08 | 74.54 | 48.13 | 72.43 | 27.76 | 17.97 | 54.18 | 17.54 |

### Changes versus C4 at 60 minutes

Each range change is in percentage points. Negative MAE change indicates improvement.


| Model | Known Δ MAE | Δ low | Δ normal | Δ high | Δ overall | Proxy Δ MAE | Δ low | Δ normal | Δ high | Δ overall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S3 | -0.11 | +1.18 | +0.37 | +0.79 | +0.42 | -0.09 | +1.18 | +0.37 | +0.68 | +0.41 |
| I1 | -0.07 | -0.78 | +0.25 | -0.34 | +0.17 | -0.07 | -0.78 | +0.21 | -0.34 | +0.14 |
| I2 | -0.12 | +0.78 | +0.28 | +1.93 | +0.42 | -0.12 | +0.78 | +0.24 | +1.81 | +0.38 |
| I3 | -0.01 | -1.57 | -0.11 | -0.23 | -0.16 | -0.01 | -1.57 | -0.14 | -0.23 | -0.18 |
| I4 | -0.30 | +0.00 | +0.55 | +0.45 | +0.53 | -0.30 | +0.00 | +0.57 | +0.45 | +0.55 |
| I5 | -0.03 | -0.39 | -0.10 | +0.57 | -0.06 | -0.03 | -0.39 | -0.08 | +0.57 | -0.04 |
| I6-noEKF | -0.31 | -0.39 | +0.39 | +0.91 | +0.41 | -0.31 | -0.39 | +0.43 | +0.91 | +0.45 |
| I6 | -0.39 | +1.18 | +0.90 | +1.36 | +0.95 | -0.37 | +1.18 | +0.90 | +1.36 | +0.95 |

### Before and after the frozen residual correction

Each cell contains 60-minute MAE change and high-accuracy change (pp) relative to the corresponding raw or corrected C4. I6 uses S3 as the corresponding reference.

| Model | Known raw | Known corrected | Proxy raw | Proxy corrected |
| --- | --- | --- | --- | --- |
| I1 | -0.086 / -0.11 | -0.074 / -0.34 | -0.086 / -0.11 | -0.073 / -0.34 |
| I2 | -0.204 / +1.25 | -0.122 / +1.93 | -0.197 / +1.13 | -0.115 / +1.81 |
| I3 | -0.023 / +0.00 | -0.008 / -0.23 | -0.026 / +0.00 | -0.012 / -0.23 |
| I4 | -0.283 / +0.23 | -0.298 / +0.45 | -0.286 / +0.23 | -0.299 / +0.45 |
| I5 | -0.024 / +0.45 | -0.032 / +0.57 | -0.024 / +0.45 | -0.032 / +0.57 |
| I6-noEKF | -0.283 / +0.79 | -0.306 / +0.91 | -0.286 / +0.79 | -0.307 / +0.91 |
| I6 | -0.261 / +0.45 | -0.277 / +0.57 | -0.264 / +0.45 | -0.277 / +0.68 |

### Detection and transitions

| Mode | Model | Low recall % | False / missed lows | High recall % | False / missed highs |
| --- | --- | --- | --- | --- | --- |
| Known inputs | C4 | 37.65 | 58 / 159 | 60.59 | 280 / 348 |
| Known inputs | S3 | 40.78 | 65 / 151 | 60.59 | 294 / 348 |
| Known inputs | I2 | 38.04 | 58 / 158 | 62.51 | 313 / 331 |
| Known inputs | I4 | 38.04 | 59 / 158 | 60.70 | 248 / 347 |
| Known inputs | I6 | 40.78 | 65 / 151 | 60.82 | 263 / 346 |
| Deployment proxy | C4 | 38.43 | 76 / 157 | 54.36 | 250 / 403 |
| Deployment proxy | S3 | 41.96 | 84 / 148 | 54.47 | 263 / 402 |
| Deployment proxy | I2 | 38.82 | 76 / 156 | 56.29 | 284 / 386 |
| Deployment proxy | I4 | 38.82 | 78 / 156 | 54.47 | 219 / 402 |
| Deployment proxy | I6 | 41.96 | 84 / 148 | 54.70 | 233 / 400 |

Matched 60-minute cohort MAE.

| Condition | Known C4 | Known I4 | Known I6 | Proxy C4 | Proxy I4 | Proxy I6 |
| --- | --- | --- | --- | --- | --- | --- |
| Rapid rise | 36.92 | 36.81 | 36.84 | 52.63 | 52.51 | 52.55 |
| Rapid fall | 24.05 | 23.04 | 23.70 | 23.99 | 22.98 | 23.64 |
| Normal → high | 34.73 | 34.69 | 34.62 | 46.86 | 46.80 | 46.71 |
| Normal → low | 17.38 | 17.22 | 16.68 | 17.10 | 16.93 | 16.39 |

I6 improves the 60-minute MAE of C4 by 0.39 mg/dL with known inputs and 0.37 mg/dL in deployment. All four accuracy measures improve. Relative to S3, I6 preserves low accuracy and low recall in both modes, improves high accuracy by 0.57 and 0.68 pp, and reduces false high alerts by 31 and 30. Relative to C4, I6 generates seven and eight additional false low alerts while missing eight and nine fewer lows. I6 improves 60-minute MAE in five of six patients versus C4 in both modes. The equal-patient MAE improvements are 0.32 mg/dL and 0.30 mg/dL, while equal-patient high accuracy falls by about 0.73 pp in each mode. The pooled high gain is therefore sensitive to patient mix.

I4 improves 60-minute MAE in all six patients versus C4 and reduces rapid-fall MAE by 1.01 mg/dL with either input mode. I4 also improves overall accuracy at 120 minutes by 0.38 pp for known inputs and 0.25 pp in deployment. It preserves pooled 60-minute low accuracy. I5 alone yields smaller gains, with a decline in low accuracy and a modest increase in 120-minute MAE. Adding S3 to the identical I4+I5 correction improves known and deployment 60-minute MAE by 0.08 and 0.06 mg/dL and low accuracy by 1.57 pp in both modes. The EKF also adds seven false lows and 14–15 false highs.

On common interior meal-peak pairs I6 reduces mean absolute peak-delay error versus S3 by 0.71 minutes with known inputs and 0.48 in the proxy. I4 improves the same measure versus C4 by 0.61 and 0.36 minutes. Median signed known-input CGM peak delay remains 15 minutes in every arm. I6 worsens 120-minute rapid-fall MAE versus C4 by 1.63 mg/dL known and 1.71 mg/dL in the proxy. These findings do not support a resolution of the persistent timing error.

## Physiological validity and historical coverage

All 4,820 eligible development and 1,355 validation historical bolus responses were co-announced with meals. There were zero invalid historical calibration grid scores. The confidence gate, recorded-therapy controls and robust gastric assumptions reduce the ambiguity but cannot uniquely identify the insulin response from CGM. No new forecast inputs use the subsequent response.

| Model | Changed validation windows | Known negative EGP windows % | Proxy negative EGP windows % |
| --- | ---: | ---: | ---: |
| C4 | — | 11.23 | 9.56 |
| S3 | — | 11.23 | 9.56 |
| I1 | 3,096 | 11.72 | 10.04 |
| I2 | 5,439 | 11.23 | 9.56 |
| I3 | 4,389 | 8.64 | 7.01 |
| I4 | 5,228 | 12.07 | 10.30 |
| I5 | 2,532 | 11.41 | 9.72 |
| I6 | 5,433 | 12.25 | 10.43 |

All parameter estimates remained in the original bounds. All glucose paths were finite and positive, and all hidden states were nonnegative at origin and forecast boundaries. The I6 EKF had zero fallbacks. I4 reduced median tmax_i from 108.97 to 104.90 minutes and mean timing by 1.56% across all origins. I6 additionally increased mean si1, si2 and si3 by 0.28%, 0.21% and 0.15%, respectively. I3 reduced negative EGP prevalence by 2.59 pp with known inputs and 2.55 pp in deployment. Its 60-minute low accuracy declined by 1.57 pp in both modes relative to C4. I6 increased negative EGP prevalence by 1.02 and 0.87 pp. These are important physiological trade-offs.

## Acceptance and recommendation

All six candidates pass the original guardrails across all three frozen A1 seeds and both modes. None passes the stricter joint objective against C4 or S3. I6 passes the individual 60-minute low/high accuracy, normal accuracy, recall and MAE checks versus C4, but adds false lows and increases negative EGP. Its 120-minute overall accuracy declines slightly in the deployment proxy. I4's more favorable long-horizon performance comes with stable 60-minute low accuracy and a modest increase in negative EGP and false lows.

Retain C4 as the primary research baseline and A0 in production. I6 is the strongest 60-minute research candidate under this locked comparison. I4 is the simpler timing-only candidate, with the strongest 120-minute MAE and broadest patient-level improvement versus C4. Independent-patient assessment of both is warranted before any model promotion. The EGP results and lack of independent insulin-response measurements argue for assessing EGP validity and response identifiability before making larger sensitivity changes. Future-event uncertainty remains a separate limitation.

## Reproduction and saved results

Run `python run_phase19_5.py validate` with the committed development lock and local research assets. To reproduce selection, use plan commit `4249c60` in a separate worktree with the same assets and run `python run_phase19_5.py develop`.

All 236 research and prediction tests passed, including bounds, origin-only exposures, overlap attenuation, completion timestamps, gastric-confounding rejection and confidence fallback tests. A0, P15-G5, C4 and S3 reproduced their archived validation metrics.

- [Locked settings](phase19_5/validation_lock.json), [development screen](phase19_5/development_screen.csv), [ranking](phase19_5/development_ranking.csv), [development eligibility](phase19_5/development_eligibility.csv)
- [All horizon, range, detection and patient metrics](phase19_5/validation_metrics.csv), [equal-patient summaries](phase19_5/validation_equal_patient.csv), [paired changes](phase19_5/validation_changes.csv)
- [Transitions and trajectory cohorts](phase19_5/validation_cohorts.csv), [peak metrics](phase19_5/validation_peaks.csv), [common peak timing](phase19_5/validation_paired_peaks.csv), [insulin action timing](phase19_5/validation_insulin_timing.csv)
- [Parameters](phase19_5/validation_parameters.csv), [physiology](phase19_5/validation_physiology.csv), [application counts](phase19_5/validation_activity.csv), [validation eligibility](phase19_5/validation_eligibility.csv)
- [Original guardrails](phase19_5/validation_guardrails.csv), [strict objective](phase19_5/validation_strict_objective.csv), [evaluation audit](phase19_5/validation_audit.json)
