# Phase 20 — Horizon-specific forecasting without retraining

## Configuration and evaluation

Phase 19.6 found S3 to have the lowest 30-minute and whole-trajectory MAE, C4 to have the best 60-minute high accuracy and deployment MAE, and A0 to have the best 120-minute MAE and overall accuracy. The requested endpoint mapping uses S3 at 30 minutes, C4 at 60 and A0 at 120 in both modes. This mapping uses previously disclosed exploratory testing results. Retesting the same six patients with that mapping is exploratory, even when the new blending settings are selected solely on development.

| Variant | Definition |
| --- | --- |
| H1 | Select the exact three source endpoints and linearly interpolate between observed origin and the three endpoints for a complete continuous 24-step trajectory. |
| H2 | Use S3 through 30 minutes, interpolate weights linearly from S3 to C4 between 30 and 60 minutes, then C4 to A0 between 60 and 120 minutes. |
| H3 | Use the same anchors with cubic smoothstep interpolation of the weights, selected on development. |

H2 and H3 weight the frozen source predictions at the same forecast timestamp, using nonnegative weights summing to one. These two outputs stay within the range of the component predictions at every time. That prevents an amplitude overshoot from the blend. H3 also makes the blend-weight derivatives zero at the knots. H1 supplies exact endpoint forecasts and a continuous piecewise-linear interpolation, but its intermediate trajectory can omit physiological excursions. All paths start at the observed origin. The resulting fused CGM trajectories are prediction-layer constructs. They have no single physiological state or dose-optimization interpretation.

The original three patient-disjoint development folds contained 17 patients and 36,499 windows. The H3 cubic, quintic and cosine alternatives were compared by equal fold/mode mean 24-step MAE plus five times acceleration MAE. This fixed criterion selected cubic smoothstep, and the lower score of H2 among the complete-path blend alternatives gives the development recommendation. A0 already had training exposure to the development patients. The program lock and this ranking were committed at `8a3c907` before either evaluation cohort was loaded.

| Recipe | Development trajectory MAE | Acceleration MAE | Selection score | Fraction of points outside source envelope |
| --- | ---: | ---: | ---: | ---: |
| Linear (H2) | 12.451 | 0.09426 | 12.922 | 0.00% |
| Cubic (H3) | 12.456 | 0.09426 | 12.927 | 0.00% |
| Half cosine | 12.456 | 0.09426 | 12.927 | 0.00% |
| Quintic | 12.459 | 0.09430 | 12.930 | 0.00% |
| Selected endpoints (H1) | 12.491 | 0.09395 | 12.961 | 42.72% |

Both evaluation cohorts use identical matched windows within each cohort and the same original 24-step simulator forecasts. No model was retrained or optimized. Deployment forecasts use origin-known events, origin-held basal and strictly historical completed-response personalization. The known-input comparison additionally supplies recorded future therapy to the source simulators. Blending is independent of future targets and therapy. All four frozen references must reproduce their archived Phase 19.3 validation and Phase 19.6 testing results. Test histories, origins, future inputs and targets are checked against the original verified identity.

The authorized research-only dataset SHA-256 exception remains unchanged. The expected SHA-256 is `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d` and the actual dataset SHA-256 is `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. Production models, physiological equations, integrity checks and dose optimizers were preserved.

## Availability of unseen UVA/Padova virtual patients

The installed simglucose 0.2.11 physiology table contains 30 unique parameter rows. This matches the publicly documented 30-subject Python simulator cohort. All 30 were registered in the original local baseline generation manifest. A0's registry contains 29 because child#008 was originally assigned to development and its run terminated below 10 mg/dL during settling, resulting in zero exported usable rows. It has already been simulated and diagnosed under the previous protocol. There are **zero verified unexposed native subjects** in the installed subset. A new scenario, sensor seed or treatment history for a known row cannot establish patient independence. [simglucose project](https://github.com/jxx123/simglucose)

The larger official UVA/Padova S2017 simulator describes 300 virtual subjects, distributed equally among adults, adolescents and children, generated using a population parameter distribution. The academic simulator has a MATLAB-based interface and a documented Python/REST wrapper. The distributor link listed in the API documentation was inaccessible during this audit, and no license or additional official patient parameterizations were available locally. Access to a larger official cohort would require obtaining the academic simulator through its authorized provider, verifying identities and parameter fingerprints against all previously exposed physiology rows, and reserving disjoint subjects before simulation. [S2017 simulator paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC5851236/) · [Academic API documentation](https://github.com/NeuroDiab/UVAPadovaAPI)

There is also a local population generator in the sibling Padova SBI project. The code chooses from 17 previously exposed development templates and perturbs six physiological fields (BW, Vg, Vi, kabs, Vmx and p2u). This can create new parameter vectors and is useful for synthetic sensitivity studies, but these vectors inherit much of the known template physiology and are sampled from a locally chosen perturbation prior. They do not establish independent native UVA/Padova patient provenance. No new cohort was generated, obtained or evaluated in Phase 20. The [availability audit](phase20/unseen_patient_audit.json) records the original parameter-table hash and exclusion metadata.

## Results

All four frozen references reproduced their archived metrics on both evaluation cohorts. The three candidates produce exactly the same values at 30, 60 and 120 minutes, so their endpoint accuracy and detection metrics are identical. Intermediate forecasts differ. MAE is in mg/dL. Accuracy is percent using absolute error strictly below 22 mg/dL for low (<70) and normal (70–180) and below 30 mg/dL for high (>180).

### Validation — 10,881 matched windows

**Known inputs**

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m overall % | Full trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.78 | 82.94 | 17.86 | 62.35 | 75.15 | 46.55 | 72.53 | 22.80 | 59.01 | 16.654 |
| P15-G5 | 12.61 | 85.67 | 16.41 | 73.33 | 77.07 | 53.00 | 75.03 | 21.57 | 61.95 | 15.381 |
| C4 | 12.44 | 85.79 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 21.40 | 62.31 | 15.186 |
| S3 | 12.30 | 86.19 | 16.04 | 74.51 | 77.73 | 54.81 | 75.79 | 21.33 | 62.49 | 15.073 |
| H1 | 12.30 | 86.19 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 22.80 | 59.01 | 15.566 |
| H2 | 12.30 | 86.19 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 22.80 | 59.01 | 15.515 |
| H3 | 12.30 | 86.19 | 16.15 | 73.33 | 77.36 | 54.02 | 75.37 | 22.80 | 59.01 | 15.523 |

**Deployment proxy**

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m overall % | Full trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 13.84 | 82.84 | 19.97 | 63.14 | 71.50 | 41.45 | 68.86 | 29.21 | 50.87 | 19.247 |
| P15-G5 | 12.63 | 85.55 | 18.63 | 74.90 | 73.36 | 45.41 | 71.12 | 28.03 | 53.87 | 18.033 |
| C4 | 12.46 | 85.66 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 27.88 | 54.28 | 17.843 |
| S3 | 12.33 | 86.08 | 18.28 | 76.08 | 74.00 | 47.45 | 71.90 | 27.86 | 54.29 | 17.751 |
| H1 | 12.33 | 86.08 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 29.21 | 50.87 | 18.058 |
| H2 | 12.33 | 86.08 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 29.21 | 50.87 | 18.146 |
| H3 | 12.33 | 86.08 | 18.37 | 74.90 | 73.63 | 46.77 | 71.48 | 29.21 | 50.87 | 18.153 |

### Testing — 12,882 matched windows

**Known inputs**

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m overall % | Full trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 12.60 | 85.99 | 15.74 | 69.71 | 79.27 | 62.04 | 77.12 | 18.85 | 67.54 | 14.477 |
| P15-G5 | 11.94 | 87.14 | 15.24 | 73.91 | 79.57 | 68.28 | 78.19 | 19.10 | 66.23 | 14.132 |
| C4 | 11.80 | 87.49 | 15.00 | 74.47 | 79.71 | 71.57 | 78.65 | 19.19 | 65.85 | 14.020 |
| S3 | 11.75 | 87.75 | 15.00 | 75.04 | 79.78 | 71.08 | 78.70 | 19.09 | 66.13 | 13.970 |
| H1 | 11.75 | 87.75 | 15.00 | 74.47 | 79.71 | 71.57 | 78.65 | 18.85 | 67.54 | 14.280 |
| H2 | 11.75 | 87.75 | 15.00 | 74.47 | 79.71 | 71.57 | 78.65 | 18.85 | 67.54 | 13.945 |
| H3 | 11.75 | 87.75 | 15.00 | 74.47 | 79.71 | 71.57 | 78.65 | 18.85 | 67.54 | 13.947 |

**Deployment proxy**

| Model | 30m MAE | 30m overall % | 60m MAE | 60m low % | 60m normal % | 60m high % | 60m overall % | 120m MAE | 120m overall % | Full trajectory MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 12.43 | 86.36 | 17.56 | 71.11 | 76.86 | 53.16 | 74.31 | 25.22 | 60.53 | 16.872 |
| P15-G5 | 11.78 | 87.69 | 17.12 | 75.46 | 77.13 | 58.09 | 75.24 | 25.27 | 59.66 | 16.516 |
| C4 | 11.63 | 88.03 | 16.89 | 76.02 | 77.26 | 61.30 | 75.69 | 25.40 | 59.25 | 16.413 |
| S3 | 11.59 | 88.26 | 16.91 | 76.44 | 77.28 | 60.97 | 75.69 | 25.36 | 59.46 | 16.389 |
| H1 | 11.59 | 88.26 | 16.89 | 76.02 | 77.26 | 61.30 | 75.69 | 25.22 | 60.53 | 16.372 |
| H2 | 11.59 | 88.26 | 16.89 | 76.02 | 77.26 | 61.30 | 75.69 | 25.22 | 60.53 | 16.359 |
| H3 | 11.59 | 88.26 | 16.89 | 76.02 | 77.26 | 61.30 | 75.69 | 25.22 | 60.53 | 16.361 |

### Combined endpoint accuracy improvements versus A0

| Cohort | Mode | Horizon | Δ MAE | Δ low pp | Δ normal pp | Δ high pp | Δ overall pp |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Validation | Known inputs | 30 | -1.49 | +11.32 | +2.68 | +7.71 | +3.24 |
| Validation | Known inputs | 60 | -1.71 | +10.98 | +2.21 | +7.47 | +2.84 |
| Validation | Known inputs | 120 | +0.00 | +0.00 | +0.00 | +0.00 | +0.00 |
| Validation | Deployment proxy | 30 | -1.51 | +10.94 | +2.68 | +7.71 | +3.23 |
| Validation | Deployment proxy | 60 | -1.60 | +11.76 | +2.13 | +5.32 | +2.62 |
| Validation | Deployment proxy | 120 | +0.00 | +0.00 | +0.00 | +0.00 | +0.00 |
| Testing | Known inputs | 30 | -0.85 | +2.34 | +1.06 | +8.56 | +1.76 |
| Testing | Known inputs | 60 | -0.74 | +4.77 | +0.44 | +9.53 | +1.54 |
| Testing | Known inputs | 120 | +0.00 | +0.00 | +0.00 | +0.00 | +0.00 |
| Testing | Deployment proxy | 30 | -0.84 | +2.48 | +1.21 | +8.56 | +1.90 |
| Testing | Deployment proxy | 60 | -0.67 | +4.91 | +0.40 | +8.13 | +1.38 |
| Testing | Deployment proxy | 120 | +0.00 | +0.00 | +0.00 | +0.00 | +0.00 |

All 120-minute differences are zero by construction. The CSVs contain the full range-specific endpoint metrics and paired changes versus both references, including all patients.

### Detection at 60 minutes

**Validation**

| Mode | Model | Low recall % | False / missed low | High recall % | False / missed high |
| --- | --- | --- | --- | --- | --- |
| Known inputs | A0 | 25.10 | 34 / 191 | 39.52 | 269 / 534 |
| Known inputs | P15-G5 | 37.65 | 58 / 159 | 58.10 | 305 / 370 |
| Known inputs | C4 | 37.65 | 58 / 159 | 60.59 | 280 / 348 |
| Deployment proxy | A0 | 25.49 | 46 / 190 | 37.37 | 245 / 553 |
| Deployment proxy | P15-G5 | 38.43 | 76 / 157 | 51.87 | 277 / 425 |
| Deployment proxy | C4 | 38.43 | 76 / 157 | 54.36 | 250 / 403 |

**Testing**

| Mode | Model | Low recall % | False / missed low | High recall % | False / missed high |
| --- | --- | --- | --- | --- | --- |
| Known inputs | A0 | 37.03 | 332 / 449 | 56.45 | 313 / 530 |
| Known inputs | P15-G5 | 40.81 | 358 / 422 | 63.85 | 327 / 440 |
| Known inputs | C4 | 40.81 | 363 / 422 | 68.36 | 334 / 385 |
| Deployment proxy | A0 | 37.73 | 385 / 444 | 49.88 | 243 / 610 |
| Deployment proxy | P15-G5 | 42.08 | 424 / 413 | 55.63 | 260 / 540 |
| Deployment proxy | C4 | 42.08 | 429 / 413 | 59.98 | 267 / 487 |

C4's detection counts are exactly the combined models' counts at 60 minutes. On testing the known-input combination predicts 27 fewer missed lows and 145 fewer missed highs than A0, with 31 additional false lows and 21 additional false highs. The proxy misses 31 fewer lows and 123 fewer highs, with 44 and 24 additional false lows and highs.

### Per-patient results

**Validation, known inputs**

| Patient | A0 | P15-G5 | C4 / H1–H3 | S3 |
| --- | --- | --- | --- | --- |
| adolescent#003 | 13.55 | 13.43 | 13.49 | 13.44 |
| adolescent#006 | 16.78 | 16.50 | 16.29 | 16.16 |
| adult#003 | 17.76 | 16.32 | 16.38 | 16.37 |
| adult#010 | 14.01 | 14.07 | 14.07 | 13.69 |
| child#003 | 31.99 | 31.39 | 31.33 | 31.40 |
| child#010 | 26.24 | 20.70 | 19.47 | 19.48 |

**Validation, deployment proxy**

| Patient | A0 | P15-G5 | C4 / H1–H3 | S3 |
| --- | --- | --- | --- | --- |
| adolescent#003 | 14.82 | 14.75 | 14.81 | 14.80 |
| adolescent#006 | 18.80 | 18.34 | 18.13 | 18.01 |
| adult#003 | 19.82 | 18.20 | 18.26 | 18.25 |
| adult#010 | 16.53 | 16.60 | 16.60 | 16.24 |
| child#003 | 32.55 | 32.17 | 32.10 | 32.21 |
| child#010 | 29.04 | 24.35 | 23.13 | 23.15 |

**Testing, known inputs**

| Patient | A0 | P15-G5 | C4 / H1–H3 | S3 |
| --- | --- | --- | --- | --- |
| adolescent#008 | 16.24 | 16.20 | 16.33 | 16.18 |
| adolescent#009 | 12.48 | 12.41 | 12.37 | 12.20 |
| adult#001 | 13.19 | 12.52 | 12.43 | 12.44 |
| adult#002 | 11.79 | 11.90 | 11.92 | 11.76 |
| child#001 | 18.02 | 18.35 | 18.05 | 18.16 |
| child#006 | 22.73 | 20.10 | 18.93 | 19.23 |

**Testing, deployment proxy**

| Patient | A0 | P15-G5 | C4 / H1–H3 | S3 |
| --- | --- | --- | --- | --- |
| adolescent#008 | 17.65 | 17.68 | 17.81 | 17.72 |
| adolescent#009 | 14.36 | 14.35 | 14.30 | 14.19 |
| adult#001 | 14.45 | 13.46 | 13.37 | 13.39 |
| adult#002 | 11.65 | 11.78 | 11.80 | 11.67 |
| child#001 | 22.30 | 22.56 | 22.30 | 22.42 |
| child#006 | 24.96 | 22.89 | 21.73 | 22.04 |

H2 improved 60-minute MAE in five of six validation patients in both modes, compared with three of six testing patients with known inputs and four of six in deployment. C4/H2 improved 60-minute MAE versus P15-G5 in four of six patients in each cohort and mode.

### Smoothness and trajectory comparison

The large-step diagnostic uses the locked development 99.9th-percentile actual five-minute increment of 25.55 mg/dL. Seam curvature is the mean absolute acceleration across the step on either side of the 60-minute knot, in mg/dL/min².

| Cohort | Mode | Model | Trajectory MAE | Velocity MAE | Acceleration MAE | Large-step windows | Points outside envelope % | 60m seam curvature |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Validation | Known inputs | S3 | 15.073 | 0.6280 | 0.1008 | 5 | 0.00 | 0.0137 |
| Validation | Known inputs | H1 | 15.566 | 0.6397 | 0.1012 | 0 | 38.24 | 0.0612 |
| Validation | Known inputs | H2 | 15.515 | 0.6301 | 0.1007 | 5 | 0.00 | 0.0256 |
| Validation | Known inputs | H3 | 15.523 | 0.6307 | 0.1007 | 5 | 0.00 | 0.0163 |
| Validation | Deployment proxy | S3 | 17.751 | 0.6608 | 0.1008 | 4 | 0.00 | 0.0117 |
| Validation | Deployment proxy | H1 | 18.058 | 0.6620 | 0.1010 | 0 | 31.10 | 0.0450 |
| Validation | Deployment proxy | H2 | 18.146 | 0.6629 | 0.1008 | 4 | 0.00 | 0.0235 |
| Validation | Deployment proxy | H3 | 18.153 | 0.6633 | 0.1008 | 4 | 0.00 | 0.0144 |
| Testing | Known inputs | S3 | 13.970 | 0.6231 | 0.1028 | 21 | 0.00 | 0.0163 |
| Testing | Known inputs | H1 | 14.280 | 0.6344 | 0.1029 | 1 | 42.23 | 0.0657 |
| Testing | Known inputs | H2 | 13.945 | 0.6211 | 0.1028 | 21 | 0.00 | 0.0250 |
| Testing | Known inputs | H3 | 13.947 | 0.6215 | 0.1028 | 21 | 0.00 | 0.0181 |
| Testing | Deployment proxy | S3 | 16.389 | 0.6548 | 0.1027 | 15 | 0.00 | 0.0135 |
| Testing | Deployment proxy | H1 | 16.372 | 0.6546 | 0.1026 | 1 | 36.32 | 0.0431 |
| Testing | Deployment proxy | H2 | 16.359 | 0.6533 | 0.1027 | 15 | 0.00 | 0.0220 |
| Testing | Deployment proxy | H3 | 16.361 | 0.6537 | 0.1027 | 15 | 0.00 | 0.0153 |


H1 is a continuous endpoint interpolation but omits intermediate excursions. It has a point outside the source envelope in 10,072/10,881 validation windows and 12,282/12,882 testing windows with known inputs. It is therefore useful as an endpoint benchmark but a weaker representation of a complete trajectory.

H2 and H3 produce continuous paths with exact anchor predictions and no extra level overshoots. On testing, H2 has the same number of large-step windows as S3, 21 known-input and 15 proxy windows. H3 reduces the 60-minute seam curvature versus H2 from 0.0250 to 0.0181 mg/dL/min² with known inputs and from 0.0220 to 0.0153 with the proxy. The nonlinearity removes abrupt changes in the weight derivatives but cannot guarantee that the finite-difference velocity stays within the source rate envelope. The additional rate-envelope diagnostic counts even arbitrarily small excess beyond the source rates. The full CSVs include those counts and maximum five-minute steps.

H2 has the lowest development trajectory score and retains the lowest full-trajectory MAE among all models on testing (13.945 known and 16.359 proxy). H3 is within 0.003 mg/dL in testing trajectory MAE and shows smoother knot transitions. On validation, S3 remains better overall in both modes (15.073 known, 17.751 proxy versus H2's 15.515 and 18.146). This occurs because the A0 120-minute anchor was preferred on the previously observed testing cohort and is weaker on validation. It limits the evidence for the combined mapping as a general improvement. All three variants preserve the 120-minute A0 endpoint exactly even when S3 would have given a more accurate forecast.

## Physiological validity and guardrails

Every output is finite and positive. All contributing Hovorka simulations have positive glucose and nonnegative hidden states at origin and forecast boundaries. The underlying source simulations share insulin dynamics, and their negative-EGP counts are identical. Validation has 1,222 known-input and 1,040 proxy windows with negative EGP, and testing has 1,612 and 1,302, respectively. These counts describe inherited source physiology, not an independently integrated blended state. No blended path is used for insulin dosing.

All three horizon combinations pass all six original acceptance and low-recovery guardrail comparisons per cohort against the archived three A1 seeds and both forecast modes. None meets the extended stricter objective versus A0 or P15-G5. The 60-minute false alerts increase versus A0 in both cohorts. At 120 minutes, the models inherit A0's exact detection performance and accuracy rather than adding an independent physiological improvement.

## Recommendation

**H2 is the development-selected combined configuration** under the locked trajectory and acceleration score and gives the strongest exploratory testing full-trajectory MAE. H3 is an alternative with the same endpoint performance, nearly identical trajectory MAE and smoother transitions at the blend knots. H1 is suitable for the three endpoint displays but its interpolated full path often falls outside the source envelope.

Keep A0 in production and retain C4/S3 and H2 for independent-patient evaluation. The endpoint mapping is already influenced by prior testing outcomes, and it did not beat S3 on the full validation trajectory. The official larger Padova cohort is the most appropriate route to verify whether these horizon-specific gains generalize without using an external dataset or changing the frozen models.

## Reproduction and saved tables

Run `python run_phase20.py evaluate` with the committed lock and local research assets. The development stage `python run_phase20.py develop` reproduces the selection tables and blend settings in a separate worktree at the protocol commit; the development recommendation follows the lowest score of H2 and the selected H3. All 250 automated research and prediction tests passed.

- [Protocol](phase20_protocol.md), [lock](phase20/evaluation_lock.json), [development screening](phase20/development_screen.csv), [ranking](phase20/development_ranking.csv), [unseen-patient audit](phase20/unseen_patient_audit.json)
- [Validation metrics](phase20/validation_metrics.csv), [testing metrics](phase20/testing_metrics.csv), [validation equal-patient](phase20/validation_equal_patient.csv), [testing equal-patient](phase20/testing_equal_patient.csv)
- [Validation paired changes](phase20/validation_changes.csv), [testing paired changes](phase20/testing_changes.csv), [validation trajectory smoothness](phase20/validation_smoothness.csv), [testing trajectory smoothness](phase20/testing_smoothness.csv)
- [Validation cohorts](phase20/validation_cohorts.csv), [testing cohorts](phase20/testing_cohorts.csv), [validation physiology](phase20/validation_physiology.csv), [testing physiology](phase20/testing_physiology.csv)
- [Validation guardrails](phase20/validation_guardrails.csv), [testing guardrails](phase20/testing_guardrails.csv), [validation strict objective](phase20/validation_strict_objective.csv), [testing strict objective](phase20/testing_strict_objective.csv)
- [Validation audit](phase20/validation_audit.json), [testing audit](phase20/testing_audit.json)
