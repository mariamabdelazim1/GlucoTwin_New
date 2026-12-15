# Phase 7.1 — Time-varying parameter robustness and model selection

## Decision

**Retain P2_fixed as the Phase 8 research baseline.** No temporal candidate
produced a positive robust development score. V2/R2 was the least-worst locked
development candidate, but failed the predeclared development robustness checks
and the exposed-validation 48-hour threshold. V3's stronger validation result did
not reproduce on development data, did not beat randomized clock controls there,
and its apparent validation hypoglycemia benefit was concentrated in child#003.

Phase 8 was not executed.

## Preserved setup and integrity

The frozen A0 checkpoint, four GRU inputs, seven outputs, physiological equations,
bounds, six-hour replay, Q1 alignment and corrected P2 calibration were unchanged.
The research-only dataset-hash override remained limited to the dataset file hash.
The frozen checkpoint SHA-256 remained
`0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`.

Development selection used 17 patients, 136 forecast origins and 131 open-loop
episodes in five deterministic patient-disjoint folds (4/4/3/3/3). Profiles used
only history ending at or before each origin. Validation reused exactly the Phase 7
benchmark: six patients, 288 origins and 42 open-loop episodes. No test patients or
future CGM updates were loaded. The validation set was previously exposed and is
not independent confirmation.

## Locked development selection

The score was fixed before evaluation as 30% deployment 120-minute, 30% open-loop
24-hour, 30% open-loop 48-hour and 10% known-input 120-minute relative improvement
over P2_fixed. Higher is better.

| Rank | Family/config | Fold-macro score | Patient-macro score | Patients improved | Minimum LOO score |
|---:|---|---:|---:|---:|---:|
| 1 | V2/R2 | -0.00102 | -0.00111 | 9/17 | -0.00156 |
| 2 | V2/R1 | -0.00169 | -0.00190 | 9/17 | -0.00316 |
| 3 | V1/R2 | -0.01175 | -0.01293 | 11/17 | -0.01844 |
| 4 | V1/R1 | -0.02158 | -0.02324 | 9/17 | -0.03153 |
| 5 | V3/R2 | -0.02273 | -0.02467 | 9/17 | -0.03216 |
| 6 | V3/R1 | -0.03026 | -0.03183 | 10/17 | -0.04124 |

For locked V2/R2, mean relative changes versus P2_fixed were -0.302% at deployment
120 minutes, +0.002% at open-loop 24 hours, -0.010% at open-loop 48 hours and
-0.175% at known-input 120 minutes. Only 52.9% of patients improved. The 17
leave-one-patient-out scores were not all positive, so the result was not
patient-robust.

Aligned V2/R2 scored -0.00111 versus randomized-clock scores ranging from -0.00048
to +0.00045 and lost all five comparisons. V3/R2 scored -0.02467 versus randomized
scores from -0.02073 to -0.01227 and also lost all five. This is evidence against a
stable circadian mechanism on development data.

## Stability, conditions and events

For V2/R2, the second seven-day period changed EGP blocks by mean absolute 0.0267
(median 0.0205; maximum patient mean 0.0668); mean profile correlation was 0.207.
For V3/R2, SI changed by mean absolute 0.0620 with mean correlation 0.252, and EGP
changed by 0.0411 with mean correlation 0.242. Correlations included strong negative
values. Neither family saturated bounds, but V3 profiles were not stable across
periods.

On development data V3 changed deployment MAE from 15.102 to 14.784 mg/dL
overnight and 24.888 to 24.881 fasting, but worsened post-meal MAE from 17.563 to
18.155. At deployment 120 minutes, P2_fixed hypoglycemia precision/recall/F1 were
0.632/0.667/0.649; V3 was 0.667/0.667/0.667, representing one fewer false positive
and no additional true positives. Child#002 recall worsened while child#007 recall
improved.

## Previously exposed validation summary

| Model | Known 120 MAE | Deployment 120 MAE | Open 24 h MAE | Open 48 h MAE |
|---|---:|---:|---:|---:|
| P2_fixed | 23.945 | 31.009 | 39.954 | 43.309 |
| V1 | 23.034 | 30.100 | 38.978 | 42.239 |
| V2 | 23.595 | 30.500 | 38.916 | 42.445 |
| V3 | 22.597 | 29.552 | 38.125 | 41.538 |

V3 had the best point estimate on all four primary validation metrics. Its paired
patient-level bootstrap differences versus P2_fixed were -1.457 mg/dL at deployment
120 minutes (95% CI -3.719 to -0.024), -1.829 at open-loop 24 hours (-4.608 to
+0.550), and -1.772 at open-loop 48 hours (-4.496 to +0.420). The two open-loop
intervals cross zero.

The locked V2 candidate cleared deployment 120 minutes (+0.509 mg/dL) and open-loop
24 hours (+1.038), but missed the 48-hour requirement (+0.864 versus required
+1.000). Its positive validation gains were overly concentrated: child#003 supplied
the dominant patient score, violating the maximum 50% contribution rule. Although
aligned V2 and V3 each beat all five randomized-clock controls on validation, that
conflicts with the development controls and cannot override development selection.

V3 raised pooled validation hypoglycemia precision/recall/F1 from
0.111/0.067/0.083 to 0.500/0.533/0.516. Seven of its eight true positives were from
child#003. The remaining true positive was child#010 and was already detected by
P2_fixed; no adult or adolescent gained a true positive. Therefore the improvement
did not generalize beyond child#003.

## Explicit answers

1. **Is V3 consistently better than P2_fixed?** No. It was worse under the locked
   development score in both R1 and R2, despite better exposed-validation point
   estimates.
2. **Does V3 outperform V1 and V2?** On all four exposed-validation primary point
   estimates, yes; on the development composite, no.
3. **Does the hypoglycemia improvement generalize beyond child#003?** No. The only
   other V3 true positive was an event P2_fixed already detected.
4. **Are V3 temporal profiles stable across seven-day periods?** No. Period-to-period
   changes were material and correlations were weak and sometimes negative.
5. **Which model should enter Phase 8?** P2_fixed. No temporal configuration met the
   robustness and acceptance requirements.

## Reproducibility and acceptance

All eight selection regression tests passed. Artifact validation checks the six
candidate runs, fold isolation, chronology, random controls, second-period profiles,
checkpoint hash, override scope, validation exposure label and final decision.
Compact source tables are in `results/`; caches are excluded from version control.
The overall Phase 7.1 acceptance decision is **fail**, so no temporal model is
promoted.
