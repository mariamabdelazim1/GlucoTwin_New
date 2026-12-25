# Phase 10 — independent evaluation of frozen G2

**Keep A0 in production and keep G2 research-only.**

Evaluated 28 independent patients and 3,983 matched windows per mode from AZT1D (8 patients, 1,073 windows), HUPA-UCM (20 patients, 2,910 windows). A0 used its single frozen checkpoint. R3, G0 and G2 used seeds 42, 123 and 2026. A1 was evaluated for the existing guardrails.

## Independent accuracy and MAE

MAE is in mg/dL. Accuracy is in percent and uses the frozen strict <22 mg/dL low/normal and <30 mg/dL high thresholds. Tables are pooled across windows and averaged across seeds. CSVs include sample SD across seeds.

### Known inputs

**30 minutes**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 19.07 | 80.63 |    77.07 |  57.88 |     72.71 |
| R3      | 19.05 | 83    |    76.72 |  58.44 |     72.75 |
| G0      | 18.94 | 83    |    76.81 |  58.86 |     72.91 |
| G2      | 18.97 | 83    |    76.78 |  58.82 |     72.88 |

**60 minutes**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 29.28 | 58.56 |    60    |  32.86 |     53.68 |
| R3      | 29.34 | 68.77 |    60.02 |  32.06 |     54.08 |
| G0      | 29.17 | 68.62 |    60.21 |  31.73 |     54.13 |
| G2      | 29.22 | 68.77 |    60.08 |  32.24 |     54.16 |

**120 minutes**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 43.23 | 37.45 |    44.54 |  15.21 |     37.28 |
| R3      | 43.4  | 50.48 |    44.5  |  13.12 |     37.56 |
| G0      | 43.14 | 50.21 |    44.38 |  12.98 |     37.43 |
| G2      | 43.23 | 50.21 |    44.47 |  13.23 |     37.55 |

### Deployment proxy

**30 minutes**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 19.12 | 80.63 |    76.96 |  57.25 |     72.48 |
| R3      | 19.13 | 83    |    76.51 |  58.19 |     72.54 |
| G0      | 19.02 | 83    |    76.64 |  58.61 |     72.73 |
| G2      | 19.05 | 83    |    76.55 |  58.47 |     72.64 |

**60 minutes**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 29.44 | 60.81 |    60.07 |  31.88 |     53.63 |
| R3      | 29.56 | 70.12 |    59.92 |  31.4  |     53.93 |
| G0      | 29.44 | 69.97 |    60.12 |  31.37 |     54.05 |
| G2      | 29.48 | 70.12 |    59.82 |  31.66 |     53.92 |

**120 minutes**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 43    | 39.92 |    46.25 |  11.43 |     37.76 |
| R3      | 43.85 | 53.09 |    45.83 |  10.03 |     37.94 |
| G0      | 43.76 | 52.81 |    45.67 |  10.07 |     37.82 |
| G2      | 43.82 | 52.81 |    45.73 |   9.92 |     37.83 |

## 60-minute paired changes and generalization

Accuracy changes are percentage points. Negative MAE change is favorable.

### Known inputs

| G2 compared with   |   Δ MAE |   Low |   Normal |   High |   Overall |
|:-------------------|--------:|------:|---------:|-------:|----------:|
| A0                 |   -0.06 | 10.21 |     0.08 |  -0.62 |      0.49 |
| G0                 |    0.04 |  0.15 |    -0.13 |   0.51 |      0.03 |
| G0 on validation   |   -0.39 |  4.58 |     0.37 |   3.89 |      0.76 |

| Model   |   Validation MAE |   Independent MAE |   Validation accuracy (%) |   Independent accuracy (%) |   Δ overall (pp) |
|:--------|-----------------:|------------------:|--------------------------:|---------------------------:|-----------------:|
| A0      |            17.86 |             29.28 |                     72.53 |                      53.68 |           -18.85 |
| R3      |            17.15 |             29.34 |                     73.48 |                      54.08 |           -19.4  |
| G0      |            16.5  |             29.17 |                     74.59 |                      54.13 |           -20.46 |
| G2      |            16.12 |             29.22 |                     75.34 |                      54.16 |           -21.18 |

**Independent equal-weight patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 32.28 | 35.7  |    56.34 |  35.61 |     52.4  |
| G0      | 32.21 | 44.64 |    56.79 |  28.67 |     50.99 |
| G2      | 32.27 | 44.66 |    56.56 |  28.89 |     50.96 |
| R3      | 32.44 | 44.66 |    56.94 |  28.69 |     51.12 |

### Deployment proxy

| G2 compared with   |   Δ MAE |   Low |   Normal |   High |   Overall |
|:-------------------|--------:|------:|---------:|-------:|----------:|
| A0                 |    0.05 |  9.31 |    -0.25 |  -0.22 |      0.29 |
| G0                 |    0.05 |  0.15 |    -0.29 |   0.29 |     -0.13 |
| G0 on validation   |   -0.28 |  4.97 |     0.32 |   2.76 |      0.63 |

| Model   |   Validation MAE |   Independent MAE |   Validation accuracy (%) |   Independent accuracy (%) |   Δ overall (pp) |
|:--------|-----------------:|------------------:|--------------------------:|---------------------------:|-----------------:|
| A0      |            19.97 |             29.44 |                     68.86 |                      53.63 |           -15.24 |
| R3      |            19.17 |             29.56 |                     69.84 |                      53.93 |           -15.91 |
| G0      |            18.59 |             29.44 |                     71.01 |                      54.05 |           -16.95 |
| G2      |            18.31 |             29.48 |                     71.64 |                      53.92 |           -17.71 |

**Independent equal-weight patients**

| Model   |   MAE |   Low |   Normal |   High |   Overall |
|:--------|------:|------:|---------:|-------:|----------:|
| A0      | 32.37 | 36.37 |    57.19 |  33.86 |     52.63 |
| G0      | 32.47 | 45.06 |    57.22 |  27.87 |     51.04 |
| G2      | 32.54 | 45.08 |    56.78 |  27.84 |     50.8  |
| R3      | 32.65 | 45.08 |    57.4  |  27.57 |     51.08 |

Patient-macro results give equal weight to each patient with support in the reported glucose range. Leave-one-patient-out uses the frozen predictions and omits each patient in turn.

- Known inputs. G2 versus G0 changed equal-weight balanced accuracy by +0.01 pp. The equal-weight overall change ranged from -0.07 to +0.07 pp after omissions among 28 patients.
- Deployment proxy. G2 versus G0 changed equal-weight balanced accuracy by -0.15 pp. The equal-weight overall change ranged from -0.29 to -0.16 pp after omissions among 28 patients.

G2's validation gain over G0 fell from +0.76 to +0.03 pp in pooled known-input accuracy. Under the matched deployment proxy, the difference went from +0.63 to −0.13 pp. Independent known-input high accuracy remained 0.62 pp below A0, despite a 10.21 pp improvement in low accuracy. The independent known-input 60-minute endpoint had 222 low, 2,845 normal and 916 high windows. The patient-macro overall accuracy and deployment omissions show that pooled window gains alone would overstate the result.

## Detection, validity and guardrails

**Known inputs at 60 minutes**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            34.68 |       71    |       145    |             48.91 |       138    |        468    |
| R3      |            44.89 |      120    |       122.33 |             49.05 |       119.67 |        466.67 |
| G0      |            45.65 |      121.67 |       120.67 |             49.16 |       111.33 |        465.67 |
| G2      |            44.44 |      121.33 |       123.33 |             49.13 |       116    |        466    |

**Deployment proxy at 60 minutes**

| Model   |   Low recall (%) |   False low |   Missed low |   High recall (%) |   False high |   Missed high |
|:--------|-----------------:|------------:|-------------:|------------------:|-------------:|--------------:|
| A0      |            35.14 |       75    |       144    |             47.6  |       119    |        480    |
| R3      |            45.8  |      125.67 |       120.33 |             47.85 |       105.67 |        477.67 |
| G0      |            46.55 |      126.67 |       118.67 |             47.96 |        96    |        476.67 |
| G2      |            45.35 |      127    |       121.33 |             47.93 |       101.67 |        477    |

| Mode             | Model   |   Negative EGP windows (%) |   Negative EGP timesteps (%) |   Invalid windows |
|:-----------------|:--------|---------------------------:|-----------------------------:|------------------:|
| Known inputs     | A0      |                       7.61 |                         4.4  |                 0 |
| Deployment proxy | A0      |                       5.67 |                         3.86 |                 0 |
| Known inputs     | R3      |                       5.21 |                         3.37 |                 0 |
| Known inputs     | G0      |                       5.21 |                         3.37 |                 0 |
| Known inputs     | G2      |                       5.21 |                         3.37 |                 0 |
| Deployment proxy | R3      |                       4.25 |                         3.05 |                 0 |
| Deployment proxy | G0      |                       4.25 |                         3.05 |                 0 |
| Deployment proxy | G2      |                       4.25 |                         3.05 |                 0 |

| Model   |   Original passes / 6 |   Low recovery passes / 6 |   Combined passes / 6 |
|:--------|----------------------:|--------------------------:|----------------------:|
| R3      |                     0 |                         0 |                     0 |
| G0      |                     0 |                         0 |                     0 |
| G2      |                     0 |                         0 |                     0 |

G2 passed the combined guardrails in 0/6 seed/mode pairs versus 6/6 on matched validation. All three independent seeds met the low target. The normal, high and overall targets were missed in all three seeds. It applied a correction in 3,395 of 11,949 seed-windows (28.41%). Negative EGP occurred in 1,130 G2 seed/mode windows. Negative EGP counts matched R3 and G0 window by window because the correction changed only gastric timing.

The low false-alarm guardrail failed in every seed and mode. The high-accuracy, high-MAE and 120-minute MAE checks also failed in some pairs. The higher low recall came with about 50 additional false low alarms per seed in each mode.

## Interpretation and reproducibility

The independent archive contains recorded clinical events and gaps. Eligibility requires observed contiguous CGM and basal, so these results describe the eligible windows from this convenience sample. The archived timestamps are assumed to be the availability times for CGM and origin treatment. The strictly causal proxy uses origin-held basal in both cohorts. The re-evaluated known-input validation metrics reproduce Phase 9. Seed SD measures variation across frozen R3 fits and does not quantify population uncertainty.

The Padova source still differs from the checkpoint's expected hash. Standard integrity verification rejected it, and the existing exact-pair research override was used for the validation comparison. The independent clinical archive was hashed separately. Prior reserved Padova exposure and the clinical archive eligibility are recorded in the [locked protocol](phase10_protocol.md). Reserved testing rows were excluded. All 182 prediction and glucose-range research tests passed.

Keep any further work focused on an independently collected, prospectively timed cohort with verified therapy availability and a physiological validity review before using personalization beyond research.

[Cohort flow](phase10/cohort_flow.csv) · [Pooled mean and SD](phase10/forecast_mean_sd.csv) · [Per-patient metrics](phase10/patient_mean_sd.csv) · [Per-patient changes](phase10/paired_patient_mean_sd.csv) · [Source results](phase10/source_mean_sd.csv) · [Leave-one-out](phase10/leave_one_patient_out_changes.csv) · [Validation comparison](phase10/validation_vs_independent.csv) · [Acceptance](phase10/acceptance_by_seed.csv) · [Provenance](phase10/provenance.json)
