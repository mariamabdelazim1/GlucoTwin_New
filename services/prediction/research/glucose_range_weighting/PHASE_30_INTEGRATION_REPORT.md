# Phase 30 — R6 seed 123 integration

## Outcome

Frozen Phase 24 R6 seed 123 is the default model at the private rolling forecast service. Website and mobile forecasts share the existing authenticated patient API and display the model identity reported by the service. The original A0 checkpoint remains available for explicit configuration rollback and numerical fallback. The existing dose optimizer, basal optimizer, dosing application behavior and physiological equations retain their original implementation. R6 dose optimization is available as an explicit offline simulation entry point.

The integrated runtime reproduced Phase 29 on both original test populations, and the packaged R6 recorded and optimized bolus arms reproduced Phase 29 across 3,949 episodes. R6 remains experimentally evaluated on previously exposed Padova virtual patients. The bolus outcomes are model-self-simulated and do not establish independent clinical safety or benefit.

## Checkpoint and frozen implementation

The original 200,592-byte `F5_seed123_best.pt` was located in the full-development Phase 21 checkpoint directory. Its SHA-256 is:

```
2565a0fee59e6b4ded313dbbab63630fe7c47bf401b3e08744ef7476915138a9
```

The value matches the Phase 21 validation lock and Phase 29 selection lock. The exact bytes are versioned in Git at `services/prediction/r6_assets/F5_seed123_best.pt`. Direct Git storage is reasonable for this single 196 KiB model. No other research checkpoint or dataset is added. The protected A0 digest remains `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`.

The runtime validates the pinned inference asset manifest, frozen rule files, original A0 solver source, both checkpoints, F5 factory/normalization signature and strictly loaded state dictionary before use. R6 must load successfully at server startup. An asset mismatch requires fixing the deployment or an explicit A0 rollback. No hidden substitution is made.

| Component | Integration |
| --- | --- |
| F5 GRU | Original A0-derived two-layer 64-unit encoder with bolus/basal IOB and two COB channels, using saved F5 weights and development-only feature normalization. |
| G2 gastric timing | Released completed meal responses and historical prediction gain from the frozen 14-day adaptive rule. |
| C4 | 28-day meal-size-matched timing profiles with frozen blend and parameter bounds. |
| S3 | Damped Q2, D1 and D2 constrained EKF during six-hour replay; repeats Q1 alignment and falls back to aligned replay on filter failure. |
| R4 and P15-G5 | Seven-day trend-matched completed A0+G2 residuals and original low/trend gates with released feedback. |
| P24-R6 | Frozen seed-123 F5+S3 readout plus Phase 24 confidence-gated velocity correction. Zero R6 increment at 120 minutes. |
| A0 | Original unchanged protected weights, solver and adapter; also the reference for historical personalization. |

The inference service imports the verified inference kernels and locked constants from the existing research implementation. It does not load the research dataset, seed-42/2026 checkpoints, research training outputs, archived forecasts or patient-specific files. No retraining or recalibration was performed.

## Application contracts and data isolation

The Node API still derives the patient identity from the authenticated account. All CGM, confirmed basal, eaten meals and delivered bolus queries use that patient's identifier within the existing read-only repeatable-read transaction. The latest reading must be within five minutes, and the current 24 hours of CGM and confirmed basal remain mandatory. The API forms a contiguous history suffix of up to 51 days for personalization. Older gaps shorten the eligible suffix; absent or insufficient historical evidence uses the archived neutral G2/C4 and residual fallback. The 51-day cap covers the nested prior periods and the original 24-hour initialization. A two-hour historical ledger cadence is aligned to UTC slots; each rolling forecast uses the newest observed 24 hours at its own origin.

The service receives only the aligned inputs and origin timestamp, without the patient identifier. Encoders keep announced carbohydrates, and the live physiological simulator uses confirmed consumed carbohydrates, preserving the service's existing distinction. For retrospective Phase 29 parity we use the research protocol's original announced-carbohydrate inputs. Live prediction never receives future CGM, new meals, or new boluses. An observed origin event is retained under the existing deployment definition, and basal is held. Older meal responses and residual predictions contribute only when their 120-minute response has completed by the current origin. The historical ledger is reconstructed from currently recorded completed observations; back-entered records are not a guarantee of exact historical availability at their original issue time.

The existing public API route `POST /api/prediction/glucose`, point timestamps, assumptions and warnings remain compatible. Additive model/checkpoint identity fields are returned. The API accepts only the verified A0 or R6 checkpoint/version pair, stores it in the existing predictions table, and tracks extended input by row count and SHA-256 digest so repeated requests use the correct provenance. All model state is local to the request. No schema migration is required. The website has a live forecast action and chart controlled by the existing backend feature flag. Explicitly labeled static demo charts remain available. Mobile retains its forecast action and now displays actual model identity and warnings.

If complete 24-hour inputs are unavailable, the existing 422 eligibility response is preserved because A0 requires the same history. A numerical R6 failure may use verified A0 and includes an explicit fallback reason. The Python service logs each actual model identity, fallback and latency without patient identifiers.

## Forecast verification

Only the authorized original Padova research dataset was used. Phase 29's original cohort identity was recomputed and matched all origin/history/input/target/proxy digests. The six testing patients had 12,882 original matched windows, of which 12,870 have complete six-hour targets. Phase 30 tests both populations with the deployment proxy. The reported target metrics refer to the common 12,870-window cohort.

| Horizon | Phase 29 R6 MAE (mg/dL) | Integrated R6 MAE (mg/dL) |
| --- | ---: | ---: |
| 5 min | 2.588 | 2.588 |
| 30 min | 11.465 | 11.465 |
| 60 min | 16.739 | 16.739 |
| 90 min | 21.391 | 21.391 |
| 120 min | 25.234 | 25.234 |

| 60-minute actual glucose range | Phase 29 accuracy | Integrated accuracy |
| --- | ---: | ---: |
| Low | 74.33% | 74.33% |
| Normal | 77.51% | 77.51% |
| High | 62.50% | 62.50% |
| Overall | 75.91% | 75.91% |

All 50 unrounded endpoint MAE/accuracy comparisons (two populations, five horizons, five metrics) pass the existing numeric tolerance. The largest absolute difference is 4.87e−8; threshold accuracy counts agree. There were zero S3 fallbacks. An additional actual live-model path check at 24 origins across the six test patients processed only history truncated at each origin, including 24-hour and maximum 51-day histories. Maximum absolute prediction difference versus the matched batch path was 0.000153 mg/dL, well within the existing 0.003 mg/dL solver parity tolerance.

MAE means endpoint mean absolute error in mg/dL. Accuracy uses strict absolute error <22 mg/dL for actual glucose below 70 and from 70–180, or <30 mg/dL for actual glucose above 180.

Results and cohort digests are in [forecast parity](phase30/forecast_parity.csv), [forecast audit](phase30/forecast_audit.json) and [truncated live-origin parity](phase30/live_path_parity.csv).

## R6 bolus simulation

The opt-in `r6_bolus_simulation.py` uses the packaged model and reconstructs the frozen recorded-only personalization evidence at the original patient-day starts, including every meal-size category and trend residual category. It calls the original Phase 28.1 episode runner with the model-specific physiological outcome. The original 41 doses from 0 to 20 U by 0.5 U, zero insulin penalty, triggers, original score and feasibility, held-basal candidates, consumption assumptions, refresh schedule and 240-minute horizon remain intact. The frozen optimizer policy SHA-256 is `922771c2d9b096deeee19b9f0017929da2a98132809f4e46b7827d28a036d901`.

Each outcome arm advances solely on its own simulated glucose and applied doses after initialization. The historical patient ledger is fixed at the recorded episode origin. R4/G5 and R6 offsets are used only on candidate readouts through 120 minutes; the subsequent 125–240-minute predictions use the unmodified physical trajectory. No hypothetical dose is fed to the patient evidence ledger.

| Optimized R6 seed 123 | Phase 29 | Integrated |
| --- | ---: | ---: |
| TIR 70–180 mg/dL | 94.258% | 94.258% |
| Below 70 | 4.918% | 4.918% |
| Below 54 | 1.020% | 1.020% |
| Above 180 | 0.824% | 0.824% |
| Above 250 | 0.002% | 0.002% |

Both recorded and optimized arms were rerun on every matched episode across 23 development and validation patients. The 22 missing terminal actual-CGM values use the same aligned mask and equal-patient averaging as Phase 29. All per-episode metrics reproduce the archived individual seed-123 values within tolerance; maximum episode metric difference was 1.87e−6 and maximum aggregate difference was 4.54e−10. No numerical outcome failure occurred. Recorded-dose and optimized-dose simulations remain separate from live insulin dosing. [Bolus parity](phase30/bolus_parity.csv) and [audit](phase30/bolus_audit.json).

## Verification and resource usage

Automated tests passed: 307 Python research and prediction tests, 13 database-independent API unit tests, 21 web utility tests, 38 web journey tests, 32 Flutter tests, the website production build and the real Node-to-Python service test on the workspace and clean snapshot. New regressions cover the frozen checkpoint, malformed inputs, history release, numerical fallback, wrong manifest and client model display.

The real Node forecasting entry point made authenticated HTTP forecasts to the actual Python service. The storage fixture verifies patient-specific query parameters, persistence arguments, model identity, and request deduplication. The R6 response was unchanged after restarting the Python process; explicit A0 restart returned its original version and checkpoint digest. The service refused unauthenticated requests. A clean Git-index archive was separately extracted into an empty directory with no dataset or ignored research assets, including no other checkpoints, and passed the same service and restart test.

Representative measured latency and process peak resident memory, on this Mac CPU, single Torch thread (synthetic patient inputs):

| Service | 24-hour history inference | 51-day history inference | Peak resident memory |
| --- | ---: | ---: | ---: |
| R6 warmed | ~94 ms | ~310–316 ms | ~525 MiB |
| R6 clean first long request | ~94 ms (subsequent short request) | ~1,209 ms | ~712 MiB |
| A0 configured rollback | ~94 ms | same 24-hour model input | ~342 MiB |

Actual Node-to-service round trips include input assembly, HTTP and fixture persistence; warmed 51-day requests took about 333 ms. The first request in the clean snapshot also exercised cold meal-feature kernels. These are single-request local performance measurements; concurrent production traffic and database latency have not been measured. [HTTP audit](phase30/http_verification.json).

Full PostgreSQL end-to-end verification is pending. The configured local PostgreSQL server was offline (connection refused); initializing an isolated temporary test cluster was blocked by sandbox denial of shared-memory allocation. The dedicated authenticated E2E test is included and must run against a migrated and seeded test database. The real Node-to-Python path, patient-isolated fixture queries, web UI interaction and Flutter UI interaction were verified separately. No production database was used. The pending native PostgreSQL test was subsequently completed successfully in [Phase 30.1](PHASE_30_1_E2E_REPORT.md).

## Configuration, reproducibility and rollback

Install inference dependencies and start the service from `services/prediction` with the existing service token shared with the Node API. The default `PREDICTION_MODEL=r6` applies when omitted. A normal fresh clone includes all required model assets. Allow cold numerical-kernel startup to finish before sending requests.

```sh
python -m pip install -r requirements.txt
PREDICTION_MODEL=r6 python forecast_server.py
```

For explicit rollback use `PREDICTION_MODEL=a0` and restart the same service. The API uses the actual returned version; frontend contracts and existing database schema remain compatible. No live optimizer setting needs to change. If the local service/token pairing is not configured, use the existing private service and API environment instructions in the prediction README.

From `services/prediction/research/glucose_range_weighting`, after providing the exact originally authorized `model_ready_5min.parquet` and research dependencies (including Matplotlib and pytest):

```sh
python verify_phase30.py
python r6_bolus_simulation.py
python -m pytest -q tests ../../tests
```

From the repository root, with the Python interpreter selected through `PREDICTION_TEST_PYTHON`:

```sh
npm --workspace services/api run test:forecast-service
npm --workspace services/api run db:migrate:test
npm --workspace services/api run db:seed:test
npm --workspace services/api run test:forecast-e2e
npm run build:web
npm --workspace apps/web run test:journeys
```

Run the database commands only with a dedicated `TEST_DATABASE_URL`. Flutter uses the regular `flutter test` workflow in `apps/mobile`.

Dataset provenance remains the original explicitly authorized **research-only** override. The Padova file digest `21e9fd901fb60d9cca01dd6561d82cc9927ff0b03882ef42cac55868790f4017` differs from the A0 checkpoint's expected `95b201c80404e692bffb3e7b7084ae2b868f849df70bbf9712f7402e747b3d1d`. Production dataset integrity checks retain their original behavior. The model was selected after earlier virtual-patient studies and testing patients were previously exposed. Real-world CGM irregularity, meal logging differences, fixed 70 kg physiology, false alarms and the severe-hypoglycemia trade-off described in Phase 29 remain limitations. The application forecast is experimental and the offline dose simulator has no independent counterfactual outcomes.
