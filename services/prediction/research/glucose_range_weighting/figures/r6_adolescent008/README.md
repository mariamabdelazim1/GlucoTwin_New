# Frozen R6 three-day forecast for adolescent#008

The graphs show January 2, 2027 00:00 through January 5, 2027 00:00 in the original Padova `model_ready_5min.parquet` dataset (testing patient previously evaluated in Phase 27). This is an exploratory patient visualization using frozen models and the existing research-only dataset hash override. No production settings or checkpoints were changed.

## Results

| Forecast | Scored observations | MAE (mg/dL) |
|---|---:|---:|
| Original A0, 72-hour continuous simulation | 864 | 50.27513 |
| Frozen R6 initialization, 72-hour continuous simulation | 864 | 55.98000 |
| Frozen R6, rolling 60-minute known-input forecast | 853 | 13.93504 |
| Continuous R6 simulation, restricted to rolling target timestamps | 853 | 56.64915 |

The A0 replay reproduces the screenshot's 50.28 mg/dL at the displayed precision. The same patient, timestamp boundaries, 70 kg body weight, 289 historical observations including the boundary, native last-six-hour replay, recorded basal/bolus/carbohydrate inputs, five-minute simulation intervals and all 864 post-origin targets are used for both continuous simulations. A0 uses its native replay, while R6 retains the frozen S3 initialization. The screenshot does not supply a checkpoint or dataset digest, so exact provenance of the historical image cannot be independently established. The underlying calculation matches its reported value using the current frozen A0 checkpoint and authorized original Padova dataset. R6's continuous simulation MAE increases by 5.70487 mg/dL (11.35%). It remains much more accurate in its intended rolling short-horizon use on this patient.

## Continuous simulation

- The frozen Phase 21 F5 seed-42 GRU with IOB and COB inputs is evaluated exactly once, on the initial 24-hour history. Its seven estimated physiological parameters are held fixed for all 864 steps.
- S3 (Q2 and gut compartment EKF) uses the frozen six-hour replay with repeated Q1 alignment before the forecast origin. Afterwards the Hovorka state evolves continuously under the recorded therapy inputs. No future CGM or state re-alignment is applied. There were zero S3 fallbacks and zero negative-EGP steps.
- The inherited gastric personalization (G2/C4) requires previously completed meals with their own historical model windows. The dataset starts at January 1 00:00 and the first valid forecast origin is January 2 00:00, so there is no completed calibration evidence at initialization. The frozen algorithm gives a multiplier of 1. No later personalization can be applied while holding all seven parameters fixed.
- P15-G5 requires completed historical two-hour forecasts. The initial origin has zero available residual support and therefore an exactly zero offset. No observed residual updates are made during the free run.
- The R6 confidence gate is evaluated once using the initial history and origin-causal deployment-proxy path. Its original 24-point correction is applied only to the displayed first 120 minutes, with zero offset at +120. In this particular origin the gate yields a zero increment at every step. No learned correction is extrapolated beyond its trained horizon, and the physical states never receive prediction-layer offsets. The rest of the trace is the uninterrupted physiological trajectory initialized by the frozen R6 stack.

## Rolling forecast

The sliding forecast origins are spaced five minutes apart to provide a point at each dataset target timestamp. Each origin independently evaluates the frozen F5 checkpoint, prepares the causal gastric and P15-G5 residual history, replays the observed past with frozen S3 and applies the original R6 gate. The orange line uses the +60-minute endpoint and recorded future controls. The actual future glucose is used only for evaluation and for historical calibration after the completed response has become observable. The historical correction ledger uses the same five-minute origin cadence in this visualization, compared with the two-hour origin spacing used in the archived Phase 27 aggregate study; the frozen rules, support thresholds and coefficients are preserved. This is a different origin sampling protocol from the archived aggregate results.

There is no 24-hour history for origins before January 2 00:00. The first valid rolling target is January 2 01:00 and the last is January 5 00:00. The blue CGM line includes the whole three-day span; orange begins at the first valid target. The rolling MAE is calculated on all 853 available +60-minute endpoints, and the continuous MAE excludes the shared initial observation. The matched 853-point continuous MAE is also provided for a fair direct comparison.

## Reproduce

From `services/prediction/research/glucose_range_weighting/`, run `python plot_r6_three_day.py` in the existing research Python environment with local Padova data and the archived Phase 21 checkpoints. The script verifies the frozen checkpoint SHA-256 values and locked Phase 24 configuration, checks the exact timestamps and initial personalization fallback, reproduces the A0 value, and verifies the initial free-running trajectory against the first rolling forecast. See [`evaluation.json`](evaluation.json) for full precision results, frozen parameter values and provenance.

- [Continuous PNG](r6_free_run.png) · [PDF](r6_free_run.pdf)
- [Rolling PNG](r6_rolling_60m.png) · [PDF](r6_rolling_60m.pdf)

Both PNG files are 5400 × 1920 pixels (300 dpi). The PDFs are vector figures suitable for printing.
