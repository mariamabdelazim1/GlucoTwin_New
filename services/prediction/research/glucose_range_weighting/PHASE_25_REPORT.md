# Phase 25 — Circadian insulin sensitivity personalization

## Frozen research design

Phase 12 and Phase 19.5 observed that every eligible logged bolus response in development was co-announced with a meal. The earlier adaptive insulin corrections therefore used robust gastric assumptions, and the Phase 19.6 retest showed poor transfer and scarce activation. Phase 13's meal time-of-day context also showed limited gains. Phase 21's frozen F5+S3 and Phase 24's R6 confidence gate are the starting point here. This phase investigates clock-specific predictive insulin sensitivity on the established frozen physiological pipeline.

The original A0, C4, S3, H2, F5+S3 and R6 paths are frozen. F4+S3 is retained as a historical reference. The F5 checkpoints for seeds 42, 123 and 2026, C4 tmax_g personalization, S3 EKF, repeated Q1 alignment, and Phase 15 residual and Phase 24 R6 output increments retain their existing configurations. The exact Phase 22 reference cache is reused. Only reconstructed F5+C4+S3 si1, si2 and si3 parameters can change in a sensitivity simulation. At each origin an estimated clock-dependent log multiplier is held fixed within the original replay and 120-minute forecast, as in the original parameterization. D3's sinusoidal profile is continuous across clock time at successive origins. There is no change to Hovorka equations, insulin absorption time, gastric parameters, GRU, production model or dose optimizers. After a changed replay and frozen S3 filter, the original residual correction and the exact previously computed R6 increments are retained. Invalid paths fall back to frozen R6 in both modes.

The 17 development patients (36,499 windows) and six validation patients (10,881 windows) are the original Padova splits. Pretrained A0 and F4/F5 have prior training exposure to development patients, and previous phases repeatedly assessed the validation cohort. The patient-disjoint folds separate population-profile training and held development evaluation only. Patient-specific calibration on a held patient uses that patient's strictly earlier completed observations, as it would at deployment. Testing patients were excluded. The existing dataset mismatch remains exploratory: expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`, available original Padova `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`. Production integrity checks remain unchanged.

## Time-of-day and insulin response audit

Clock time is taken from the dataset's recorded timestamps. Four six-hour periods are overnight 00:00–05:59, morning 06:00–11:59, afternoon 12:00–17:59, evening 18:00–23:59. Development R6 60-minute error differs by period, alongside large differences in scheduled meal/bolus exposure, historical IOB/COB and CGM trend. Future-logged events in this table are retrospective cohort descriptors. They are never an activation indicator.

| Period | Windows | New meal % | New bolus % | Mean bolus IOB U | Mean basal IOB U | Mean COB80 g | Slope mg/dL/min | Known MAE | Proxy MAE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| overnight | 9129 | 0.00 | 0.00 | 0.24 | 1.60 | 6.70 | -0.099 | 11.93 | 11.93 |
| morning | 9129 | 44.32 | 45.17 | 1.38 | 1.60 | 17.11 | 0.105 | 11.52 | 13.39 |
| afternoon | 9129 | 46.68 | 47.49 | 2.35 | 1.60 | 30.56 | -0.008 | 12.44 | 14.42 |
| evening | 9112 | 33.40 | 34.10 | 2.33 | 1.60 | 30.86 | -0.073 | 13.48 | 15.14 |

All clean calibration windows have zero new logged carbohydrate/bolus throughout the completed 120-minute response, stable basal, more than 180 minutes since last meal, COB80 below 8 g and sufficient basal IOB. A stricter robustness subset requires more than 240 minutes since meal, COB80 below 2 g and bolus IOB below 0.2 U. Eligible treatment recorded after an origin is used solely to qualify that response once completed. All current-origin exposure gates use only historical indicators. This removes overt co-announcements and much overlapping meal exposure, though residual absorption, basal response, glucose metabolism and CGM noise remain possible explanations. There were zero isolated new bolus responses meeting the meal-free rule in development. The response evidence is primarily basal exposure.

For each eligible response and seed, exact frozen-model counterfactual replays perturb each sensitivity by ±0.08 in log units and the common proportional vector [1, 0.75, 0.55] by ±0.08. S3 is rerun with the perturbed parameters. Local derivatives at 30/60/120 minutes with weights 0.20/0.45/0.35 provide a regularized sensitivity response score, based on clipped retrospective residuals. The paired common-factor probes additionally measure actual changes in weighted MAE. The three frozen seeds are averaged for calibration. Positive probe gain means the adjusted historical forecast improved. These are predictive response estimates; the dataset does not supply direct measurements of physiological insulin sensitivity.

| Cohort | Period | Clean n | Strict n | Clean effective log preference | Strict effective log preference | +probe MAE gain | −probe MAE gain |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Development | overnight | 5999 | 4049 | 0.085 | 0.073 | 0.167 | -0.407 |
| Development | morning | 1079 | 1079 | -0.094 | -0.094 | -0.342 | 0.095 |
| Development | afternoon | 341 | 0 | 0.041 | — | 0.090 | -0.551 |
| Development | evening | 319 | 0 | 0.114 | — | 0.595 | -1.038 |
| Validation | overnight | 1783 | 1220 | -0.210 | -0.199 | -0.777 | 0.540 |
| Validation | morning | 300 | 300 | -0.144 | -0.144 | -0.486 | 0.245 |
| Validation | afternoon | 102 | 0 | -0.154 | — | -1.184 | 0.783 |
| Validation | evening | 84 | 0 | -0.153 | — | -1.070 | 0.503 |

All 7,738 development clean responses and 2,269 validation clean responses produced feasible exact probe trajectories, with no S3 filter fallbacks in either response screen. On development, the clean and stricter overnight scores support a positive effective sensitivity shift, and morning supports a negative shift. However there are no more-stringently meal-free afternoon or evening responses. The stricter overnight preference subsequently changes from +0.073 in development to −0.199 in validation. The sign reversal and the highly clock-linked absence of meals overnight undermine an interpretation as stable physiological circadian insulin sensitivity. Even the clean scores can reflect patient/systematic model bias and prior scheduled exposure.

## Development selection and bounds

Population profiles fit a small ridge response regression with patient offsets and nuisance terms for observed glucose, recent slope, basal/bolus IOB and COB. The common clock term is centered over the full day, then bounded to ±0.10 in log units (about −9.5%/+10.5%). Only periods with at least 40 clean and 20 strict responses across at least four patients and consistent directional evidence are retained. The original insulin-parameter bounds are then re-applied after scaling. The common multiplier proportions are [1, 0.75, 0.55] for si1/si2/si3, reusing the earlier conservative sensitivity proportions. An origin-only exposure gate attenuates recent meal/insulin overlap, and falls to zero at an origin-known meal. This limits extrapolation of basal-response evidence into post-meal excursions.

| Variant | Intervention |
| --- | --- |
| P25-D1 | Population four-period clock profile, tested at strengths 0.4 and 0.8 |
| P25-D2 | Same-patient 90-day completed period profile relative to own all-hours level, with shrinkage, strengths 0.4/0.8 |
| P25-D3 | Population continuous 24-hour sine/cosine, with joint support/robustness gate and strength 0.4/0.8 |
| P25-D4 | Same-patient rolling circular time kernel using completed 28- or 56-day history at strength 0.5 |
| P25-D5 | Independent three-parameter circadian regression gated on local identifiability and robustness, strengths 0.4/0.8 |
| P25-D6 | D4 with prequential same-direction exact-probe confidence gate and frozen R6 fallback, 28/56 days |
| P25-D7 | Blend of strongest complementary population and patient-specific development profiles |

The personalized profiles use contextual adjustment, minimum six local and 20 total completed-response observations, and shrinkage n/(n+12). Rolling windows use actual response completion timestamp (origin+120 minutes) and include only the same patient, with a bounded clock-distance kernel for D4/D6. D6 additionally requires at least four earlier same-direction completed gains, mean positive gain and positive-gain fraction ≥0.55, scaled by support and historical gain. The direction evidence uses exact prior ±0.08 probe gain and scales it by the size of the earlier origin-specific proposal. It is a conservative proxy for the efficacy of the continuously adjusted profile. Insufficient evidence gives zero log shift and exact frozen R6 fallback. Circadian activation and personalization use only forecast-time information. The known-input diagnostic retains its existing recorded-future-therapy controls.

Independent D5 coefficients are allowed only if both clean and stricter normalized sensitivity Gram matrices have smallest eigenvalue ≥0.04 and condition number ≤50 with adequate response counts and per-component directional agreement. This gauges local forecast response identifiability. It cannot identify true physiology from CGM alone.

| Period | Clean responses | Strict responses | D1 supported log profile | D5 clean condition | D5 strict condition | D5 accepted |
| --- | --- | --- | --- | --- | --- | --- |
| overnight | 5999 | 4049 | 0.0377 | 31.73 | 64.01 | False |
| morning | 1079 | 1079 | -0.0750 | 106.07 | 106.07 | False |
| afternoon | 341 | 0 | 0.0000 | 62.71 | — | False |
| evening | 319 | 0 | 0.0000 | 59.30 | — | False |

The adjusted D1 overnight/morning signs were consistent across all three fit-patient folds and the full development fit. Afternoon/evening population adjustments were withheld. D3's continuous profile was disabled at all folds and on full development because stringent support was missing for half the clock. D5 had an identifiable overnight profile in one development fit fold, but failed the joint identifiability/support/robustness conditions in the full development fit, so locked D5 has zero changes. Both variants were evaluated with their designed fallback. No unidentifiable full-development coefficient was imposed on validation.

Every development configuration was evaluated by exact changed-parameter replay and S3 filtering on the three held patient folds, with population coefficients fitted on the other two folds. Personal profiles continue to respect completion-time causality. Ranking first minimizes existing risk-margin misses vs R6 (including a 0.75 pp EGP-increase margin from Phase 19.5), then strict objective misses and prioritizes low/high accuracy gains, 60-minute and rapid-change MAE and full-trajectory MAE. The selected population coefficients were refitted on development, and all configurations were committed before opening validation at `8bca937`. No parameters were selected using validation outcomes.

| Variant | Settings | Margin misses | Strict misses | Mean low/high gain pp | Δ60 MAE | Active % |
| --- | --- | --- | --- | --- | --- | --- |
| P25-D6 | {'days': 56, 'strength': 0.5} | 0.00 | 1.67 | 0.14 | -0.0113 | 26.64 |
| P25-D3 | {'strength': 0.4} | 0.00 | 2.00 | 0.00 | 0.0000 | 0.00 |
| P25-D4 | {'days': 28, 'strength': 0.5} | 0.00 | 2.06 | 0.23 | -0.0174 | 48.16 |
| P25-D7 | {'components': ['P25-D5', 'P25-D6'], 'population_fraction': 0.25} | 0.00 | 2.22 | 0.13 | -0.0094 | 29.91 |
| P25-D5 | {'strength': 0.4} | 0.00 | 2.78 | 0.14 | -0.0030 | 8.34 |
| P25-D2 | {'days': 90, 'strength': 0.4} | 0.00 | 3.00 | 0.18 | -0.0196 | 66.09 |
| P25-D1 | {'strength': 0.4} | 0.00 | 4.17 | 0.09 | -0.0108 | 46.48 |

D6 (56-day profile, strength 0.5) was the development recommendation. D7 selected D5+D6 with a 25% population share. Because the final full-development D5 profile was entirely disabled, the locked D7 is effectively a 0.75-weighted D6 adjustment at validation. That is the intended consequence of the identifiability fallback. All original reference trajectories, endpoint and peak metrics reproduced their previous results.

## Matched validation

MAE is in mg/dL; accuracy is strict absolute error <22 mg/dL for actual low (<70) and normal (70–180) and <30 mg/dL for high (>180). Numbers are means over three matched seeds, with sample SD for variable paths. The CSVs retain all range-specific MAE, balanced error, recall, accuracy, signed bias and per-patient metrics.

### Known inputs, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.785 | 75.47 | 84.97 | 59.48 | 82.94 |
| C4 | 12.437 | 86.04 | 87.26 | 66.80 | 85.79 |
| S3 | 12.300 | 86.79 | 87.65 | 67.19 | 86.19 |
| H2 | 12.300 | 86.79 | 87.65 | 67.19 | 86.19 |
| F4+S3 | 12.244 ± 0.057 | 86.42 ± 0.38 | 87.50 ± 0.13 | 68.93 ± 0.49 | 86.17 ± 0.11 |
| F5+S3 | 12.255 ± 0.048 | 86.42 ± 0.38 | 87.50 ± 0.07 | 68.89 ± 0.73 | 86.16 ± 0.09 |
| P24-R6 | 12.150 ± 0.046 | 86.42 ± 0.38 | 87.67 ± 0.05 | 69.50 ± 0.64 | 86.36 ± 0.06 |
| P25-D1 | 12.159 ± 0.046 | 86.54 ± 0.44 | 87.61 ± 0.01 | 69.50 ± 0.64 | 86.31 ± 0.04 |
| P25-D2 | 12.148 ± 0.047 | 86.42 ± 0.38 | 87.69 ± 0.05 | 69.37 ± 0.64 | 86.37 ± 0.03 |
| P25-D3 | 12.150 ± 0.046 | 86.42 ± 0.38 | 87.67 ± 0.05 | 69.50 ± 0.64 | 86.36 ± 0.06 |
| P25-D4 | 12.144 ± 0.047 | 86.42 ± 0.38 | 87.69 ± 0.04 | 69.50 ± 0.64 | 86.38 ± 0.05 |
| P25-D5 | 12.150 ± 0.046 | 86.42 ± 0.38 | 87.67 ± 0.05 | 69.50 ± 0.64 | 86.36 ± 0.06 |
| P25-D6 | 12.147 ± 0.047 | 86.42 ± 0.38 | 87.68 ± 0.06 | 69.50 ± 0.64 | 86.37 ± 0.07 |
| P25-D7 | 12.148 ± 0.047 | 86.42 ± 0.38 | 87.68 ± 0.06 | 69.50 ± 0.64 | 86.37 ± 0.06 |

### Known inputs, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % | Path MAE |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 17.860 | 62.35 | 75.15 | 46.55 | 72.53 | 16.654 |
| C4 | 16.148 | 73.33 | 77.36 | 54.02 | 75.37 | 15.186 |
| S3 | 16.038 | 74.51 | 77.73 | 54.81 | 75.79 | 15.073 |
| H2 | 16.148 | 73.33 | 77.36 | 54.02 | 75.37 | 15.515 |
| F4+S3 | 15.978 ± 0.120 | 75.16 ± 0.60 | 77.56 ± 0.31 | 56.06 ± 0.49 | 75.76 ± 0.26 | 15.053 ± 0.084 |
| F5+S3 | 15.979 ± 0.099 | 74.90 ± 0.68 | 77.54 ± 0.28 | 56.21 ± 0.35 | 75.74 ± 0.24 | 15.034 ± 0.069 |
| P24-R6 | 15.904 ± 0.098 | 76.08 ± 0.68 | 77.68 ± 0.29 | 56.44 ± 0.46 | 75.92 ± 0.25 | 14.986 ± 0.068 |
| P25-D1 | 15.912 ± 0.099 | 76.21 ± 0.45 | 77.64 ± 0.24 | 56.59 ± 0.40 | 75.90 ± 0.20 | 15.001 ± 0.070 |
| P25-D2 | 15.890 ± 0.098 | 76.08 ± 0.68 | 77.73 ± 0.20 | 56.10 ± 0.57 | 75.94 ± 0.17 | 14.972 ± 0.069 |
| P25-D3 | 15.904 ± 0.098 | 76.08 ± 0.68 | 77.68 ± 0.29 | 56.44 ± 0.46 | 75.92 ± 0.25 | 14.986 ± 0.068 |
| P25-D4 | 15.892 ± 0.098 | 76.08 ± 0.68 | 77.70 ± 0.23 | 56.10 ± 0.57 | 75.91 ± 0.19 | 14.974 ± 0.069 |
| P25-D5 | 15.904 ± 0.098 | 76.08 ± 0.68 | 77.68 ± 0.29 | 56.44 ± 0.46 | 75.92 ± 0.25 | 14.986 ± 0.068 |
| P25-D6 | 15.898 ± 0.099 | 76.08 ± 0.68 | 77.70 ± 0.27 | 56.40 ± 0.45 | 75.94 ± 0.24 | 14.980 ± 0.069 |
| P25-D7 | 15.900 ± 0.099 | 76.08 ± 0.68 | 77.70 ± 0.26 | 56.40 ± 0.45 | 75.93 ± 0.23 | 14.981 ± 0.068 |

### Known inputs, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 22.800 | 44.32 | 60.87 | 40.23 | 59.01 |
| C4 | 21.400 | 60.23 | 63.05 | 53.52 | 62.31 |
| S3 | 21.326 | 60.98 | 63.22 | 53.52 | 62.49 |
| H2 | 22.800 | 44.32 | 60.87 | 40.23 | 59.01 |
| F4+S3 | 21.378 ± 0.069 | 62.25 ± 0.22 | 63.21 ± 0.37 | 56.29 ± 0.27 | 62.70 ± 0.35 |
| F5+S3 | 21.293 ± 0.047 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P24-R6 | 21.293 ± 0.047 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P25-D1 | 21.327 ± 0.052 | 62.37 ± 0.22 | 63.22 ± 0.29 | 56.73 ± 0.60 | 62.74 ± 0.26 |
| P25-D2 | 21.265 ± 0.049 | 62.37 ± 0.22 | 63.50 ± 0.33 | 56.38 ± 0.69 | 62.97 ± 0.31 |
| P25-D3 | 21.293 ± 0.047 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P25-D4 | 21.278 ± 0.049 | 61.74 ± 0.38 | 63.51 ± 0.28 | 56.08 ± 0.72 | 62.94 ± 0.25 |
| P25-D5 | 21.293 ± 0.047 | 62.12 | 63.42 ± 0.28 | 56.47 ± 0.74 | 62.90 ± 0.27 |
| P25-D6 | 21.281 ± 0.048 | 62.12 | 63.47 ± 0.29 | 56.47 ± 0.74 | 62.94 ± 0.28 |
| P25-D7 | 21.284 ± 0.048 | 62.12 | 63.47 ± 0.29 | 56.47 ± 0.74 | 62.94 ± 0.28 |

### Deployment proxy, 30 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 13.835 | 76.23 | 84.84 | 59.35 | 82.84 |
| C4 | 12.458 | 86.04 | 87.13 | 66.67 | 85.66 |
| S3 | 12.326 | 87.17 | 87.52 | 67.06 | 86.08 |
| H2 | 12.326 | 87.17 | 87.52 | 67.06 | 86.08 |
| F4+S3 | 12.261 ± 0.044 | 86.79 ± 0.38 | 87.37 ± 0.09 | 68.80 ± 0.49 | 86.05 ± 0.09 |
| F5+S3 | 12.270 ± 0.038 | 86.79 ± 0.38 | 87.39 ± 0.06 | 68.76 ± 0.73 | 86.06 ± 0.09 |
| P24-R6 | 12.166 ± 0.037 | 86.79 ± 0.38 | 87.55 ± 0.04 | 69.37 ± 0.64 | 86.25 ± 0.07 |
| P25-D1 | 12.172 ± 0.037 | 86.92 ± 0.44 | 87.50 ± 0.02 | 69.37 ± 0.64 | 86.21 ± 0.05 |
| P25-D2 | 12.164 ± 0.037 | 86.79 ± 0.38 | 87.56 ± 0.01 | 69.24 ± 0.64 | 86.25 ± 0.04 |
| P25-D3 | 12.166 ± 0.037 | 86.79 ± 0.38 | 87.55 ± 0.04 | 69.37 ± 0.64 | 86.25 ± 0.07 |
| P25-D4 | 12.161 ± 0.037 | 86.79 ± 0.38 | 87.57 ± 0.03 | 69.37 ± 0.64 | 86.27 ± 0.05 |
| P25-D5 | 12.166 ± 0.037 | 86.79 ± 0.38 | 87.55 ± 0.04 | 69.37 ± 0.64 | 86.25 ± 0.07 |
| P25-D6 | 12.163 ± 0.037 | 86.79 ± 0.38 | 87.57 ± 0.05 | 69.37 ± 0.64 | 86.27 ± 0.07 |
| P25-D7 | 12.164 ± 0.037 | 86.79 ± 0.38 | 87.56 ± 0.05 | 69.37 ± 0.64 | 86.27 ± 0.07 |

### Deployment proxy, 60 minutes

| Model | MAE | Low % | Normal % | High % | Overall % | Path MAE |
| --- | --- | --- | --- | --- | --- | --- |
| A0 | 19.974 | 63.14 | 71.50 | 41.45 | 68.86 | 19.247 |
| C4 | 18.372 | 74.90 | 73.63 | 46.77 | 71.48 | 17.843 |
| S3 | 18.277 | 76.08 | 74.00 | 47.45 | 71.90 | 17.751 |
| H2 | 18.372 | 74.90 | 73.63 | 46.77 | 71.48 | 18.146 |
| F4+S3 | 18.203 ± 0.076 | 76.73 ± 0.60 | 73.84 ± 0.23 | 48.89 ± 0.13 | 71.88 ± 0.21 | 17.697 ± 0.022 |
| F5+S3 | 18.191 ± 0.063 | 76.47 ± 0.68 | 73.84 ± 0.21 | 49.11 ± 0.35 | 71.90 ± 0.20 | 17.664 ± 0.015 |
| P24-R6 | 18.122 ± 0.062 | 77.65 ± 0.68 | 74.00 ± 0.22 | 49.38 ± 0.41 | 72.09 ± 0.20 | 17.618 ± 0.015 |
| P25-D1 | 18.121 ± 0.063 | 77.78 ± 0.45 | 73.98 ± 0.15 | 49.38 ± 0.41 | 72.07 ± 0.13 | 17.609 ± 0.015 |
| P25-D2 | 18.108 ± 0.062 | 77.65 ± 0.68 | 74.04 ± 0.13 | 49.38 ± 0.41 | 72.12 ± 0.13 | 17.606 ± 0.015 |
| P25-D3 | 18.122 ± 0.062 | 77.65 ± 0.68 | 74.00 ± 0.22 | 49.38 ± 0.41 | 72.09 ± 0.20 | 17.618 ± 0.015 |
| P25-D4 | 18.106 ± 0.062 | 77.65 ± 0.68 | 74.03 ± 0.16 | 49.38 ± 0.41 | 72.11 ± 0.15 | 17.602 ± 0.015 |
| P25-D5 | 18.122 ± 0.062 | 77.65 ± 0.68 | 74.00 ± 0.22 | 49.38 ± 0.41 | 72.09 ± 0.20 | 17.618 ± 0.015 |
| P25-D6 | 18.115 ± 0.063 | 77.65 ± 0.68 | 74.02 ± 0.18 | 49.38 ± 0.41 | 72.10 ± 0.17 | 17.610 ± 0.015 |
| P25-D7 | 18.117 ± 0.062 | 77.65 ± 0.68 | 74.01 ± 0.19 | 49.38 ± 0.41 | 72.10 ± 0.17 | 17.612 ± 0.015 |

### Deployment proxy, 120 minutes

| Model | MAE | Low % | Normal % | High % | Overall % |
| --- | --- | --- | --- | --- | --- |
| A0 | 29.207 | 44.32 | 53.98 | 13.28 | 50.87 |
| C4 | 27.881 | 60.98 | 56.96 | 17.58 | 54.28 |
| S3 | 27.864 | 61.74 | 56.94 | 17.71 | 54.29 |
| H2 | 29.207 | 44.32 | 53.98 | 13.28 | 50.87 |
| F4+S3 | 27.833 ± 0.242 | 63.01 ± 0.22 | 57.05 ± 0.82 | 18.45 ± 0.20 | 54.47 ± 0.72 |
| F5+S3 | 27.706 ± 0.202 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P24-R6 | 27.706 ± 0.202 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P25-D1 | 27.656 ± 0.199 | 63.13 ± 0.22 | 57.47 ± 0.70 | 18.53 ± 0.40 | 54.86 ± 0.61 |
| P25-D2 | 27.683 ± 0.199 | 63.13 ± 0.22 | 57.51 ± 0.64 | 18.53 ± 0.40 | 54.89 ± 0.55 |
| P25-D3 | 27.706 ± 0.202 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P25-D4 | 27.673 ± 0.200 | 62.50 ± 0.38 | 57.61 ± 0.66 | 18.53 ± 0.40 | 54.97 ± 0.57 |
| P25-D5 | 27.706 ± 0.202 | 62.88 | 57.44 ± 0.69 | 18.53 ± 0.40 | 54.83 ± 0.61 |
| P25-D6 | 27.687 ± 0.200 | 62.88 | 57.51 ± 0.71 | 18.53 ± 0.40 | 54.89 ± 0.62 |
| P25-D7 | 27.692 ± 0.201 | 62.88 | 57.49 ± 0.70 | 18.53 ± 0.40 | 54.88 ± 0.62 |

## Percentage-point and detection changes

Accuracy changes are low / normal / high / overall percentage points. MAE deltas are in mg/dL; negative is improvement. The CSVs include all three horizons and per-patient deltas.

### Known inputs, 60 minutes

| Model | Reference | Δ MAE | Δ low / normal / high / all (pp) |
| --- | --- | --- | --- |
| P25-D1 | P24-R6 | +0.008 | +0.13 / -0.04 / +0.15 / -0.02 |
| P25-D1 | F5+S3 | -0.067 | +1.31 / +0.11 / +0.38 / +0.16 |
| P25-D2 | P24-R6 | -0.013 | +0.00 / +0.05 / -0.34 / +0.02 |
| P25-D2 | F5+S3 | -0.089 | +1.18 / +0.20 / -0.11 / +0.20 |
| P25-D3 | P24-R6 | +0.000 | +0.00 / +0.00 / +0.00 / +0.00 |
| P25-D3 | F5+S3 | -0.076 | +1.18 / +0.14 / +0.23 / +0.17 |
| P25-D4 | P24-R6 | -0.012 | +0.00 / +0.02 / -0.34 / -0.01 |
| P25-D4 | F5+S3 | -0.088 | +1.18 / +0.17 / -0.11 / +0.17 |
| P25-D5 | P24-R6 | +0.000 | +0.00 / +0.00 / +0.00 / +0.00 |
| P25-D5 | F5+S3 | -0.076 | +1.18 / +0.14 / +0.23 / +0.17 |
| P25-D6 | P24-R6 | -0.006 | +0.00 / +0.02 / -0.04 / +0.02 |
| P25-D6 | F5+S3 | -0.081 | +1.18 / +0.17 / +0.19 / +0.19 |
| P25-D7 | P24-R6 | -0.004 | +0.00 / +0.02 / -0.04 / +0.01 |
| P25-D7 | F5+S3 | -0.080 | +1.18 / +0.16 / +0.19 / +0.19 |

| Model | Low recall % | High recall % | False low / high | Missed low / high |
| --- | --- | --- | --- | --- |
| A0 | 25.10 | 39.52 | 34.0 / 269.0 | 191.0 / 534.0 |
| C4 | 37.65 | 60.59 | 58.0 / 280.0 | 159.0 / 348.0 |
| S3 | 40.78 | 60.59 | 65.0 / 294.0 | 151.0 / 348.0 |
| H2 | 37.65 | 60.59 | 58.0 / 280.0 | 159.0 / 348.0 |
| F4+S3 | 41.70 ± 1.13 | 64.10 ± 0.91 | 65.7 / 322.3 | 148.7 / 317.0 |
| F5+S3 | 42.35 ± 0.68 | 64.29 ± 0.77 | 64.3 / 328.3 | 147.0 / 315.3 |
| P24-R6 | 42.61 ± 0.45 | 64.59 ± 0.83 | 67.7 / 329.0 | 146.3 / 312.7 |
| P25-D1 | 43.01 ± 0.23 | 64.70 ± 0.73 | 68.3 / 331.3 | 145.3 / 311.7 |
| P25-D2 | 42.22 ± 0.23 | 64.29 ± 0.77 | 66.7 / 327.0 | 147.3 / 315.3 |
| P25-D3 | 42.61 ± 0.45 | 64.59 ± 0.83 | 67.7 / 329.0 | 146.3 / 312.7 |
| P25-D4 | 41.83 ± 0.23 | 64.33 ± 0.71 | 68.0 / 328.0 | 148.3 / 315.0 |
| P25-D5 | 42.61 ± 0.45 | 64.59 ± 0.83 | 67.7 / 329.0 | 146.3 / 312.7 |
| P25-D6 | 42.48 ± 0.60 | 64.59 ± 0.75 | 67.7 / 329.3 | 146.7 / 312.7 |
| P25-D7 | 42.61 ± 0.45 | 64.63 ± 0.77 | 67.7 / 329.3 | 146.3 / 312.3 |

### Deployment proxy, 60 minutes

| Model | Reference | Δ MAE | Δ low / normal / high / all (pp) |
| --- | --- | --- | --- |
| P25-D1 | P24-R6 | -0.001 | +0.13 / -0.02 / +0.00 / -0.02 |
| P25-D1 | F5+S3 | -0.070 | +1.31 / +0.13 / +0.26 / +0.17 |
| P25-D2 | P24-R6 | -0.014 | +0.00 / +0.04 / +0.00 / +0.03 |
| P25-D2 | F5+S3 | -0.084 | +1.18 / +0.19 / +0.26 / +0.22 |
| P25-D3 | P24-R6 | +0.000 | +0.00 / +0.00 / +0.00 / +0.00 |
| P25-D3 | F5+S3 | -0.070 | +1.18 / +0.15 / +0.26 / +0.19 |
| P25-D4 | P24-R6 | -0.016 | +0.00 / +0.03 / +0.00 / +0.02 |
| P25-D4 | F5+S3 | -0.086 | +1.18 / +0.18 / +0.26 / +0.21 |
| P25-D5 | P24-R6 | +0.000 | +0.00 / +0.00 / +0.00 / +0.00 |
| P25-D5 | F5+S3 | -0.070 | +1.18 / +0.15 / +0.26 / +0.19 |
| P25-D6 | P24-R6 | -0.007 | +0.00 / +0.02 / +0.00 / +0.02 |
| P25-D6 | F5+S3 | -0.076 | +1.18 / +0.17 / +0.26 / +0.21 |
| P25-D7 | P24-R6 | -0.005 | +0.00 / +0.01 / +0.00 / +0.01 |
| P25-D7 | F5+S3 | -0.074 | +1.18 / +0.17 / +0.26 / +0.20 |

| Model | Low recall % | High recall % | False low / high | Missed low / high |
| --- | --- | --- | --- | --- |
| A0 | 25.49 | 37.37 | 46.0 / 245.0 | 190.0 / 553.0 |
| C4 | 38.43 | 54.36 | 76.0 / 250.0 | 157.0 / 403.0 |
| S3 | 41.96 | 54.47 | 84.0 / 263.0 | 148.0 / 402.0 |
| H2 | 38.43 | 54.36 | 76.0 / 250.0 | 157.0 / 403.0 |
| F4+S3 | 42.61 ± 0.91 | 57.04 ± 0.80 | 86.0 / 289.3 | 146.3 / 379.3 |
| F5+S3 | 43.27 ± 0.60 | 57.19 ± 0.60 | 84.3 / 295.3 | 144.7 / 378.0 |
| P24-R6 | 43.40 ± 0.45 | 57.49 ± 0.66 | 87.7 / 296.0 | 144.3 / 375.3 |
| P25-D1 | 43.79 ± 0.23 | 57.53 ± 0.60 | 88.3 / 296.7 | 143.3 / 375.0 |
| P25-D2 | 43.01 ± 0.23 | 57.49 ± 0.66 | 86.7 / 294.3 | 145.3 / 375.3 |
| P25-D3 | 43.40 ± 0.45 | 57.49 ± 0.66 | 87.7 / 296.0 | 144.3 / 375.3 |
| P25-D4 | 42.61 ± 0.23 | 57.49 ± 0.66 | 88.0 / 295.3 | 146.3 / 375.3 |
| P25-D5 | 43.40 ± 0.45 | 57.49 ± 0.66 | 87.7 / 296.0 | 144.3 / 375.3 |
| P25-D6 | 43.27 ± 0.60 | 57.49 ± 0.66 | 87.7 / 296.0 | 144.7 / 375.3 |
| P25-D7 | 43.40 ± 0.45 | 57.49 ± 0.66 | 87.7 / 296.0 | 144.3 / 375.3 |

## Validation by clock time

Each table cell is 60-minute MAE / overall accuracy (%). The time-of-day CSV also includes low, normal and high accuracy, MAE, recall, false alarms, misses and counts at all three horizons. Groups without observations of a range cannot establish that range's accuracy.

### Known inputs

| Model | overnight | morning | afternoon | evening |
| --- | --- | --- | --- | --- |
| A0 | 15.498 / 74.99% | 16.190 / 77.47% | 19.516 / 70.38% | 20.241 / 67.27% |
| C4 | 14.442 / 78.44% | 14.367 / 80.71% | 17.324 / 73.43% | 18.464 / 68.89% |
| S3 | 14.212 / 79.14% | 14.401 / 80.67% | 17.214 / 73.80% | 18.330 / 69.55% |
| H2 | 14.442 / 78.44% | 14.367 / 80.71% | 17.324 / 73.43% | 18.464 / 68.89% |
| F4+S3 | 14.291 / 79.05% | 14.360 / 80.60% | 17.035 / 73.91% | 18.231 / 69.45% |
| F5+S3 | 14.248 / 79.14% | 14.372 / 80.61% | 17.059 / 73.87% | 18.244 / 69.34% |
| P24-R6 | 14.228 / 79.32% | 14.308 / 80.80% | 16.963 / 73.92% | 18.122 / 69.61% |
| P25-D1 | 14.265 / 79.17% | 14.303 / 80.89% | 16.963 / 73.92% | 18.122 / 69.61% |
| P25-D2 | 14.237 / 79.30% | 14.271 / 80.93% | 16.962 / 73.91% | 18.097 / 69.61% |
| P25-D3 | 14.228 / 79.32% | 14.308 / 80.80% | 16.963 / 73.92% | 18.122 / 69.61% |
| P25-D4 | 14.198 / 79.34% | 14.290 / 80.79% | 16.965 / 73.91% | 18.119 / 69.60% |
| P25-D5 | 14.228 / 79.32% | 14.308 / 80.80% | 16.963 / 73.92% | 18.122 / 69.61% |
| P25-D6 | 14.209 / 79.40% | 14.305 / 80.80% | 16.962 / 73.92% | 18.122 / 69.61% |
| P25-D7 | 14.214 / 79.40% | 14.306 / 80.78% | 16.962 / 73.92% | 18.122 / 69.61% |

Low / high accuracy (%), with — indicating no range observations.

| Model | overnight | morning | afternoon | evening |
| --- | --- | --- | --- | --- |
| P24-R6 | 77.35 / 0.00 | 0.00 / 61.70 | 100.00 / 59.02 | 85.71 / 48.72 |
| P25-D1 | 77.53 / 0.00 | 0.00 / 62.18 | 100.00 / 59.02 | 85.71 / 48.72 |
| P25-D2 | 77.35 / 0.00 | 0.00 / 60.61 | 100.00 / 59.02 | 85.71 / 48.72 |
| P25-D4 | 77.35 / 0.00 | 0.00 / 60.61 | 100.00 / 59.02 | 85.71 / 48.72 |
| P25-D6 | 77.35 / 0.00 | 0.00 / 61.58 | 100.00 / 59.02 | 85.71 / 48.72 |

### Deployment proxy

| Model | overnight | morning | afternoon | evening |
| --- | --- | --- | --- | --- |
| A0 | 15.498 / 74.99% | 18.444 / 72.66% | 22.256 / 66.04% | 23.707 / 61.75% |
| C4 | 14.442 / 78.44% | 16.783 / 75.23% | 20.253 / 68.87% | 22.019 / 63.37% |
| S3 | 14.212 / 79.14% | 16.815 / 75.30% | 20.167 / 69.06% | 21.924 / 64.06% |
| H2 | 14.442 / 78.44% | 16.783 / 75.23% | 20.253 / 68.87% | 22.019 / 63.37% |
| F4+S3 | 14.291 / 79.05% | 16.695 / 75.29% | 19.998 / 69.23% | 21.837 / 63.94% |
| F5+S3 | 14.248 / 79.14% | 16.703 / 75.35% | 20.004 / 69.10% | 21.821 / 63.98% |
| P24-R6 | 14.228 / 79.32% | 16.645 / 75.52% | 19.921 / 69.20% | 21.703 / 64.27% |
| P25-D1 | 14.265 / 79.17% | 16.605 / 75.62% | 19.921 / 69.20% | 21.703 / 64.27% |
| P25-D2 | 14.237 / 79.30% | 16.588 / 75.74% | 19.928 / 69.17% | 21.688 / 64.25% |
| P25-D3 | 14.228 / 79.32% | 16.645 / 75.52% | 19.921 / 69.20% | 21.703 / 64.27% |
| P25-D4 | 14.198 / 79.34% | 16.610 / 75.62% | 19.924 / 69.19% | 21.701 / 64.27% |
| P25-D5 | 14.228 / 79.32% | 16.645 / 75.52% | 19.921 / 69.20% | 21.703 / 64.27% |
| P25-D6 | 14.209 / 79.40% | 16.639 / 75.52% | 19.921 / 69.20% | 21.703 / 64.27% |
| P25-D7 | 14.214 / 79.40% | 16.640 / 75.50% | 19.921 / 69.20% | 21.703 / 64.27% |

Low / high accuracy (%), with — indicating no range observations.

| Model | overnight | morning | afternoon | evening |
| --- | --- | --- | --- | --- |
| P24-R6 | 77.35 / 0.00 | 0.00 / 52.12 | 100.00 / 51.18 | 92.86 / 45.34 |
| P25-D1 | 77.53 / 0.00 | 0.00 / 52.12 | 100.00 / 51.18 | 92.86 / 45.34 |
| P25-D2 | 77.35 / 0.00 | 0.00 / 52.12 | 100.00 / 51.18 | 92.86 / 45.34 |
| P25-D4 | 77.35 / 0.00 | 0.00 / 52.12 | 100.00 / 51.18 | 92.86 / 45.34 |
| P25-D6 | 77.35 / 0.00 | 0.00 / 52.12 | 100.00 / 51.18 | 92.86 / 45.34 |

## Rapid changes, peak timing and physiology

Rapid rise/fall and normal-to-range transitions are defined from the realized targets solely for retrospective diagnostics. Each table cell is 60-minute MAE / signed bias. Peak timing uses the original 979 single early-meal validation-window cohort. Negative EGP describes the actual adjusted physiological trajectories, preserving prior R6 flags for exact fallbacks.

### Known inputs

| Model | Rapid rise | Rapid fall | Normal→high | Normal→low | Peak delay min | Peak MAE | Negative EGP windows % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 50.28 / -47.46 | 28.69 / +23.50 | 47.69 / -44.56 | 22.25 / +22.15 | 15.00 | 29.58 | 11.231 |
| C4 | 36.92 / -34.47 | 24.05 / +18.18 | 34.73 / -31.92 | 17.38 / +16.89 | 15.00 | 24.93 | 11.231 |
| S3 | 37.15 / -34.86 | 24.50 / +19.41 | 34.81 / -32.10 | 16.68 / +16.12 | 15.00 | 24.91 | 11.231 |
| H2 | 36.92 / -34.47 | 24.05 / +18.18 | 34.73 / -31.92 | 17.38 / +16.89 | 10.00 | 27.80 | 11.231 |
| F4+S3 | 35.76 / -32.90 | 24.60 / +20.01 | 33.30 / -29.94 | 16.46 / +15.90 | 15.00 | 24.57 | 12.912 |
| F5+S3 | 35.64 / -32.81 | 24.80 / +20.43 | 33.20 / -29.82 | 16.49 / +15.95 | 15.00 | 24.46 | 6.298 |
| P24-R6 | 35.41 / -32.56 | 24.16 / +19.56 | 32.98 / -29.52 | 16.12 / +15.52 | 15.00 | 24.45 | 6.298 |
| P25-D1 | 35.36 / -32.50 | 24.22 / +19.63 | 32.91 / -29.44 | 15.99 / +15.38 | 15.00 | 24.54 | 6.298 |
| P25-D2 | 35.41 / -32.57 | 24.11 / +19.51 | 32.98 / -29.53 | 16.24 / +15.64 | 15.00 | 24.47 | 6.289 |
| P25-D3 | 35.41 / -32.56 | 24.16 / +19.56 | 32.98 / -29.52 | 16.12 / +15.52 | 15.00 | 24.45 | 6.298 |
| P25-D4 | 35.45 / -32.60 | 24.11 / +19.50 | 33.02 / -29.56 | 16.18 / +15.59 | 15.00 | 24.62 | 6.298 |
| P25-D5 | 35.41 / -32.56 | 24.16 / +19.56 | 32.98 / -29.52 | 16.12 / +15.52 | 15.00 | 24.45 | 6.298 |
| P25-D6 | 35.42 / -32.56 | 24.16 / +19.56 | 32.98 / -29.52 | 16.14 / +15.53 | 15.00 | 24.47 | 6.298 |
| P25-D7 | 35.42 / -32.56 | 24.16 / +19.56 | 32.98 / -29.52 | 16.13 / +15.53 | 15.00 | 24.46 | 6.298 |

### Deployment proxy

| Model | Rapid rise | Rapid fall | Normal→high | Normal→low | Peak delay min | Peak MAE | Negative EGP windows % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 63.18 / -60.72 | 28.63 / +23.42 | 57.89 / -54.68 | 22.05 / +21.94 | 20.00 | 70.63 | 9.558 |
| C4 | 52.63 / -50.49 | 23.99 / +18.03 | 46.86 / -44.09 | 17.10 / +16.60 | -10.00 | 68.25 | 9.558 |
| S3 | 52.89 / -50.88 | 24.43 / +19.27 | 46.94 / -44.27 | 16.39 / +15.83 | -10.00 | 68.37 | 9.558 |
| H2 | 52.63 / -50.49 | 23.99 / +18.03 | 46.86 / -44.09 | 17.10 / +16.60 | -20.00 | 69.16 | 9.558 |
| F4+S3 | 51.54 / -49.05 | 24.54 / +19.85 | 45.51 / -42.22 | 16.17 / +15.60 | -10.00 | 67.93 | 10.887 |
| F5+S3 | 51.42 / -48.95 | 24.73 / +20.27 | 45.40 / -42.10 | 16.19 / +15.65 | -10.00 | 67.87 | 5.223 |
| P24-R6 | 51.20 / -48.69 | 24.09 / +19.39 | 45.18 / -41.80 | 15.83 / +15.22 | -10.00 | 67.88 | 5.223 |
| P25-D1 | 51.17 / -48.67 | 24.16 / +19.46 | 45.14 / -41.76 | 15.70 / +15.08 | -10.00 | 67.69 | 5.223 |
| P25-D2 | 51.21 / -48.70 | 24.05 / +19.35 | 45.19 / -41.81 | 15.94 / +15.34 | -11.67 | 67.87 | 5.223 |
| P25-D3 | 51.20 / -48.69 | 24.09 / +19.39 | 45.18 / -41.80 | 15.83 / +15.22 | -10.00 | 67.88 | 5.223 |
| P25-D4 | 51.22 / -48.71 | 24.04 / +19.34 | 45.20 / -41.82 | 15.89 / +15.29 | -11.67 | 67.85 | 5.223 |
| P25-D5 | 51.20 / -48.69 | 24.09 / +19.39 | 45.18 / -41.80 | 15.83 / +15.22 | -10.00 | 67.88 | 5.223 |
| P25-D6 | 51.20 / -48.69 | 24.09 / +19.39 | 45.18 / -41.79 | 15.84 / +15.24 | -10.83 | 67.87 | 5.223 |
| P25-D7 | 51.20 / -48.69 | 24.09 / +19.39 | 45.18 / -41.79 | 15.84 / +15.23 | -10.83 | 67.87 | 5.223 |

The frozen reference median known-input meal peak delay of 15 minutes is unchanged in every circadian candidate. No reference or candidate generated nonpositive or nonfinite glucose. All completed response probes and candidate simulations passed the frozen parameter bounds and repeated-origin Q1 checks; no numerical or S3 filter fallback was required. The inherited EGP advantage of frozen F5+S3/R6 persists. Only D2 changes the known-input negative-EGP window rate slightly, from approximately 6.298% to 6.289%. The proxy remains 5.223% for every candidate.

## Activation, parameter distributions and patient results

Activation is an actual nonzero bounded parameter shift after clipping to the original parameter bounds. One log vector is chosen per origin from historical information and applied across seeds to each seed's own GRU parameters. Activation is shared across forecast modes; separate per-patient period and parameter data are saved. For mean absolute log changes the displayed unit is 100 × log change, approximately percentage change for these small values.

| Model | Activated % | overnight % | morning % | afternoon % | evening % | Mean abs log si1 ×100 | si2 ×100 | si3 ×100 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P25-D1 | 46.48 | 100.00 | 85.78 | 0.00 | 0.00 | 0.695 | 0.521 | 0.382 |
| P25-D2 | 61.24 | 94.49 | 75.41 | 46.09 | 28.90 | 0.620 | 0.465 | 0.341 |
| P25-D3 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 | 0.000 | 0.000 |
| P25-D4 | 47.80 | 94.09 | 79.90 | 9.00 | 8.10 | 0.453 | 0.340 | 0.249 |
| P25-D5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 | 0.000 | 0.000 |
| P25-D6 | 22.30 | 45.94 | 36.05 | 2.46 | 4.71 | 0.080 | 0.060 | 0.044 |
| P25-D7 | 22.30 | 45.94 | 36.05 | 2.46 | 4.71 | 0.060 | 0.045 | 0.033 |

The locked D6 profile activated 22.30% of validation windows, with most activation overnight or morning. Its average absolute si1 shift across all origins is only about 0.080%. D2 activates 61.24% at broader support, still with small average changes. D3 and D5 exactly fall back to R6 on all validation windows. Each active physiological prediction was regenerated from the same original five-minute replay, frozen gastric factor, S3 filter and R6 output increment. Local caches of reconstructed physiological data and exact paired response statistics are hash-verified and excluded from version control.

Candidate replay runtime for the complete 10,881-window cohort and all three seeds, in seconds (reference reconstruction and probes timed separately).

| experiment | seconds | windows | filter_fallback_windows_across_seeds |
| --- | --- | --- | --- |
| P25-D1 | 3.169 | 10881 | 0 |
| P25-D2 | 4.256 | 10881 | 0 |
| P25-D3 | 0.001 | 10881 | 0 |
| P25-D4 | 3.258 | 10881 | 0 |
| P25-D5 | 0.001 | 10881 | 0 |
| P25-D6 | 1.541 | 10881 | 0 |
| P25-D7 | 1.561 | 10881 | 0 |

Development exact response probes took 40.50 seconds and validation probes took 11.38 seconds.

### Known inputs, per-patient 60-minute MAE and change vs R6

| patient_id | R6 MAE | P25-D1 | P25-D2 | P25-D3 | P25-D4 | P25-D5 | P25-D6 | P25-D7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 13.434 | -0.008 | -0.024 | 0.0 | -0.021 | 0.0 | -0.002 | -0.001 |
| adolescent#006 | 16.258 | 0.03 | -0.012 | 0.0 | -0.025 | 0.0 | -0.025 | -0.019 |
| adult#003 | 16.436 | 0.029 | 0.0 | 0.0 | 0.015 | 0.0 | -0.001 | -0.001 |
| adult#010 | 13.558 | -0.032 | -0.012 | 0.0 | -0.021 | 0.0 | -0.0 | -0.0 |
| child#003 | 32.179 | 0.018 | -0.015 | 0.0 | -0.041 | 0.0 | -0.006 | -0.005 |
| child#010 | 18.725 | 0.021 | -0.019 | 0.0 | -0.007 | 0.0 | 0.001 | 0.0 |

### Deployment proxy, per-patient 60-minute MAE and change vs R6

| patient_id | R6 MAE | P25-D1 | P25-D2 | P25-D3 | P25-D4 | P25-D5 | P25-D6 | P25-D7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adolescent#003 | 14.746 | -0.02 | -0.016 | 0.0 | -0.032 | 0.0 | -0.004 | -0.003 |
| adolescent#006 | 18.089 | 0.021 | -0.008 | 0.0 | -0.016 | 0.0 | -0.025 | -0.019 |
| adult#003 | 18.251 | 0.016 | -0.01 | 0.0 | 0.009 | 0.0 | -0.002 | -0.002 |
| adult#010 | 16.103 | -0.046 | -0.016 | 0.0 | -0.028 | 0.0 | -0.001 | -0.001 |
| child#003 | 32.733 | 0.005 | -0.015 | 0.0 | -0.037 | 0.0 | -0.006 | -0.005 |
| child#010 | 22.428 | 0.024 | -0.021 | 0.0 | -0.012 | 0.0 | 0.0 | 0.0 |

## Acceptance and recommendation

Every variant passed all three original acceptance and low-detection recovery checks in both modes against the archived A0/A1 guardrails. No variant passed the full stricter objective versus R6 or F5+S3 in any seed: none simultaneously increased low and high accuracy, preserved normal/recall/false-alarm performance, preserved 120-minute results and avoided increased negative EGP. The separate strict checks and individual failing fields are stored by seed and scenario.

**D2 has the best known-input 60-minute MAE of the new variants (15.890 vs 15.904 for R6)** and D4 has the best deployment-proxy MAE (18.106 vs 18.122). These changes are only about 0.01–0.02 mg/dL. D2's known-input high accuracy drops 0.34 pp and low accuracy is unchanged. It reduces false-low and false-high counts slightly but low/high recall also decrease. D4's proxy accuracy changes are similarly small and low recall declines. D1 is the only candidate showing a small simultaneous known-input low/high accuracy gain (+0.13/+0.15 pp), while its normal accuracy declines 0.04 pp, MAE increases 0.008 mg/dL and false highs increase by 2.33 on average. The development-selected D6 is conservative but delivers only 0.006 mg/dL known-input MAE improvement and no simultaneous low/high gain. D7's additional component is disabled by identifiability, and its metrics are practically equivalent to D6.

The strict clean-response overnight effective log preference is positive on development and strongly negative on validation. Scheduled treatment patterns create substantially different available response populations across clock periods. The observed differences support time-of-day prediction-bias analysis and conservative historical gating, but provide insufficient evidence that a stable circadian insulin sensitivity parameter has been identified. Separate si1/si2/si3 re-estimation fails the full-development robustness and identifiability conditions. The rapid-rise underprediction, rapid-fall overprediction and 15-minute known-input peak delay remain substantially unresolved.

**Recommendation:** retain Phase 24 R6 on F5+S3 as the primary research reference, and retain A0 in production. The observed D2/D4 MAE reductions are too small and inconsistent with detection/range objectives to justify adopting circadian personalization. D6 provides the most conservative research mechanism if more independent meal-free or independently perturbed insulin responses become available. Future selection should require independent patient evidence of reliable phase-specific response and improved low/high accuracy without additional false alerts.

## Reproduction and results

Run `python run_phase25.py develop` from the research directory with the original local model/checkpoint assets and Phase 22 caches, commit the resulting validation lock, then run `python run_phase25.py validate`. The actual sensitivity replays, reference verification, response chronology, confidence fallback, parameter bounds and identifiability checks were covered by the completed evaluations and test suite. All 279 automated research and prediction tests passed. No dataset, generated checkpoint or large forecast cache was committed.

- [Protocol](phase25_plan.json), [locked configuration](phase25/validation_lock.json), [validation audit](phase25/validation_audit.json)
- [Time and response audit](phase25/development_time_audit.csv), [population/identifiability diagnostics](phase25/development_population_diagnostics.json), [response-probe audit](phase25/development_probe_audit.json), [folds](phase25/development_folds.csv), [development screen](phase25/development_screen.csv), [ranking](phase25/development_ranking.csv)
- [Validation metrics and patient results](phase25/validation_metrics.csv), [mean/SD](phase25/validation_mean_sd.csv), [equal-patient results](phase25/validation_equal_patient.csv), [paired changes](phase25/validation_changes.csv), [aggregated paired changes](phase25/validation_change_mean_sd.csv)
- [Clock-period metrics](phase25/validation_time_of_day.csv), [validation response audit](phase25/validation_time_audit.csv), [rapid-change and transition cohorts](phase25/validation_cohorts.csv), [peaks](phase25/validation_peaks.csv), [activation](phase25/validation_activation.csv), [parameter distributions](phase25/validation_parameters.csv), [physiological validity](phase25/validation_physiology.csv), [runtime](phase25/validation_runtime.csv)
- [Original guardrails](phase25/validation_guardrails.csv), [strict objective](phase25/validation_strict.csv)
