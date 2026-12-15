# Phase 8 — Final forecasting, counterfactual and optimizer validation

## Final decision

**P2_fixed does not generalize consistently enough to replace A0. Retain A0 as
the default/reference model.** P2_fixed may remain a research-only secondary
candidate: it improved known-input forecasts, slightly reduced recorded-input
open-loop drift, and improved independent-simulator absolute counterfactual MAE,
but worsened the deployment-style 120-minute endpoint, improved only three of six
test patients on the primary composite, and failed the locked acceptance criteria.

This is simulated research evidence, not clinical validation or a safety claim.
The testing split was already exposed for A0 reporting in Phase 0.5, so Phase 8
is a locked confirmation comparison rather than a first untouched test.

## Locked protocol and integrity

The protocol, metrics, scenario ranges and acceptance rules were saved before
loading the authorized six testing patients. The original checkpoint SHA-256 is
`0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`;
the available dataset SHA-256 is
`21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017`.
The research override remained limited to that dataset-file hash mismatch.

A0 and P2_fixed used identical eligible origins. P2_fixed used only the initial
seven-day history, 28 episodes, 30 Adam updates at 0.05, `lambda_c=1`,
`lambda_p=0.001`, and corrections to `tmax_i`, `tmax_g`, and `egp0`. Every
calibration target ended no later than its origin; corrections were never applied
retroactively. There was no future CGM input, recalibration, state reset or GRU
refresh. All six calibrations and every prediction were finite, loss
recomputation was exact within tolerance, and bound saturation was zero.

The test benchmark contained 12,366 matched forecast origins (2,061 per patient)
and 144 post-calibration 48-hour episodes (24 per patient). Precalibration Phase
0.5 windows were excluded. Forecast inference took approximately 6 seconds per
model/scenario; open-loop inference took about 1 second per model. Mean patient
calibration time was 8.83 seconds.

## Phase 8A — Final forecasting

### Endpoint forecasting

Patient-macro MAE is shown below. Negative changes favor P2_fixed.

| Scenario/horizon | A0 MAE | P2_fixed MAE | P2 − A0 | Paired patient 95% CI |
|---|---:|---:|---:|---:|
| Known 30 min | 12.602 | 12.296 | -0.306 | -0.735 to -0.049 |
| Known 60 min | 15.752 | 15.106 | -0.646 | -1.518 to -0.098 |
| Known 120 min | 18.869 | 18.294 | -0.575 | -1.021 to -0.187 |
| Known 240 min | 26.014 | 25.632 | -0.381 | -1.430 to +0.663 |
| Deployment 30 min | 12.426 | 12.106 | -0.320 | -0.796 to -0.043 |
| Deployment 60 min | 17.562 | 17.010 | -0.551 | -1.273 to +0.024 |
| Deployment 120 min | 25.249 | 25.471 | **+0.222** | -0.273 to +0.843 |
| Deployment 240 min | 35.362 | 35.672 | **+0.310** | -0.487 to +1.204 |

At known-input 120 minutes, personalization improved MAE by 0.575 mg/dL
(3.05%) and five of six patients improved. At deployment 120 minutes it worsened
MAE by 0.222 mg/dL (0.88%); three improved and three worsened. P2_fixed also
increased deployment underprediction bias from -10.73 to -12.89 mg/dL.

Persistence was stronger at 5 minutes (2.25 mg/dL) but much worse by 120 minutes
(36.69 mg/dL). The unlocked linear trend baseline was unstable over long horizons
(73.85 mg/dL at 120 minutes); it was context only and never a candidate.

### Open-loop drift

| Horizon | A0 trajectory MAE | P2_fixed trajectory MAE | Improvement | 95% CI for P2 − A0 |
|---:|---:|---:|---:|---:|
| 2 h | 16.234 | 16.243 | -0.008 | — |
| 4 h | 17.631 | 17.205 | 0.426 | — |
| 6 h | 17.955 | 17.370 | 0.585 | — |
| 12 h | 24.296 | 23.757 | 0.540 | — |
| 24 h | 30.527 | 30.101 | 0.426 (1.40%) | -2.034 to +1.273 |
| 48 h | 32.889 | 32.543 | 0.345 (1.05%) | -2.042 to +1.451 |

Personalization reduced mean 24- and 48-hour drift, but not by the predeclared
1 mg/dL threshold, and both confidence intervals cross zero. Three patients
improved and three worsened at each horizon. Long-horizon bias became more
negative: -5.88 versus -3.60 mg/dL at 24 hours and -5.36 versus -3.22 at 48.

### Patient consistency

| Patient | Deployment 120 Δ | Open 24 h Δ | Open 48 h Δ | Composite |
|---|---:|---:|---:|---:|
| adolescent#008 | +0.423 | -2.749 | -2.359 | +0.0285 |
| adolescent#009 | -0.471 | -0.926 | -0.747 | +0.0268 |
| adult#001 | -0.228 | +0.493 | +0.413 | -0.0025 |
| adult#002 | -0.406 | +0.515 | +0.215 | -0.0036 |
| child#001 | +1.543 | +3.125 | +3.625 | -0.1099 |
| child#006 | +0.474 | -3.015 | -3.220 | +0.0609 |

Only 3/6 patients improved. Mean composite score was approximately zero
(`+0.00003`), the largest patient supplied 52.4% of positive gain, and four of
six leave-one-patient-out scores were nonpositive. The clearest deterioration
was child#001.

### Glucose events

At deployment 120 minutes, pooled hypoglycemia recall rose from 0.220 to 0.240,
but precision fell from 0.204 to 0.187 and F1 was essentially unchanged
(0.212 to 0.211). For new-onset hypoglycemia, recall improved from 0.185 to
0.228 and F1 from 0.193 to 0.215. Persistent-low recall worsened from 0.411 to
0.308. Duration-event recall rose from 0.294 to 0.337, while false alerts rose
from 0.515 to 0.628 per patient-day. Thus P2_fixed detects more new low events
but does not provide an overall hypoglycemia detection improvement.

### Population context

P2_fixed absolute deployment-120/open-24/open-48 MAE was
23.61/34.50/37.37 on development, 31.01/39.95/43.31 on validation, and
25.47/30.10/32.54 on testing. These are different patient populations and
origin sets, so the levels are descriptive, not paired cross-population tests.
The committed Phase 5.1 validation rows were reproduced exactly from their
source artifacts and were not used to alter Phase 8.

## Phase 8B — Independent counterfactual validation

The original `simglucose 0.2.11` UVA/Padova 2008 generator, patient parameters,
meal schedules, seeds, pump, sensor and copied internal states were available.
The independent factual branch reproduced all 1,440 patient-minutes exactly
(240 minutes × six patients), so the counterfactual gate passed.

Eleven locked scenarios per patient were evaluated: factual plus basal ±20%,
bolus ±25%, carbohydrate ±25%, meal timing ±60 minutes, and matched combined
meal/bolus ±25%. Each alternative preserved its initial state, noise seed and
unrelated inputs. The Hovorka predictor was never used as reference truth.

| Metric across 66 patient/scenarios | A0 | P2_fixed | Change |
|---|---:|---:|---:|
| Absolute trajectory MAE | 18.776 | 16.803 | -1.974 (-10.5%) |
| Absolute trajectory RMSE | 22.569 | 20.114 | -2.454 |
| Response-change MAE | 4.708 | 4.570 | -0.138 (-2.9%) |
| Response-change RMSE | 6.927 | 6.635 | -0.292 |
| Endpoint direction accuracy | 85.0% | 85.0% | 0 pp |
| Hypoglycemia scenario accuracy | 95.5% | 100.0% | +4.5 pp |
| Hyperglycemia scenario accuracy | 78.8% | 74.2% | -4.5 pp |

Four of six patients improved in absolute trajectory MAE; paired improvement was
1.974 mg/dL with 95% CI -5.283 to +1.179 for P2 − A0. Response-change MAE
improved in only three of six patients; its CI was -0.729 to +0.392. Meal-timing
changes were hardest (roughly 12–18 mg/dL response MAE). Therefore P2_fixed is
more accurate in absolute counterfactual trajectories on average, but treatment
response accuracy is only marginally better and not robust enough to claim
reliable counterfactual prediction.

## Phase 8C — Existing optimizer evaluation: blocked

No O1/O2 treatment outcomes were generated and no dosing recommendations were
created.

- **Basal optimizer:** blocked because the existing package ends at candidate
  generation, simulation diagnostics and reliability gates; it has no frozen
  final scoring/ranking/selection implementation. Creating one would modify or
  invent optimizer behavior.
- **Bolus optimizer:** blocked because the existing optimizer selects candidates
  inside the Hovorka predictor and requires a Hovorka `DecisionSnapshot`. There
  is no unchanged, validated adapter that applies its selected A0/P2_fixed actions
  to matched independent UVA/Padova snapshots. Treating its own Hovorka outcome
  as ground truth is prohibited.

Required follow-up is a separately frozen cross-simulator execution harness,
including state/time/event mapping, failure/fallback behavior, and a final basal
selection policy. Until then it is unknown whether lower forecast MAE improves
basal or bolus optimizer outcomes.

## Acceptance, limitations and recommendation

P2_fixed failed deployment-120, open-24, open-48, patient-consistency,
gain-concentration and LOO criteria. It passed short-horizon guardrails, event
guardrails, calibration reliability, bound and numerical checks. Overall final
acceptance is **fail**.

Limitations include six simulated patients, overlapping forecast windows,
previous A0 test exposure, a simulator-to-simulator domain, sparse/imbalanced
events, one counterfactual origin per patient, and blocked optimizer outcomes.
Before production integration, independent unexposed validation, real-world
external validation, prospective leakage-safe operation, calibrated uncertainty,
clinical workflow and safety evaluation, production hash compatibility, and
independent optimizer outcome validation all remain unverified.

## Explicit answers

1. **Does P2_fixed generalize?** Not consistently; performance is mixed and the
   final acceptance criteria fail.
2. **How much does it improve forecasting?** Known-input 120-minute MAE improves
   0.575 mg/dL (3.05%); deployment 120-minute MAE worsens 0.222 mg/dL (0.88%).
3. **Does it reduce 24/48-hour drift?** Yes by 0.426/0.345 mg/dL, but below the
   practical threshold and with confidence intervals crossing zero.
4. **Does it improve hypoglycemia detection?** New-onset recall improves, but
   pooled precision falls, F1 is unchanged, persistent-low recall worsens and
   false alerts increase; overall, no.
5. **Does it accurately predict counterfactual responses?** Absolute trajectories
   improve, but response-change MAE improves only 0.138 mg/dL with unchanged 85%
   direction accuracy; reliable response accuracy remains unconfirmed.
6. **Does it improve basal optimizer outcomes?** Unverified; Phase 8C basal is blocked.
7. **Does it improve bolus optimizer outcomes?** Unverified; Phase 8C bolus is blocked.
8. **Which model should be retained?** A0 as default/reference; P2_fixed only as a
   secondary research model.
9. **What remains before production?** Independent and real-world validation,
   uncertainty and safety evaluation, production compatibility, and a validated
   cross-simulator optimizer study.

Regression tests pass 12/12 and artifact validation passes 18/18.
