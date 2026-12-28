# Prediction service

This directory contains the protected GRU–Hovorka runtime and experimental bolus optimization package. The default rolling forecast is frozen R6 seed 123, packaged at `r6_assets/F5_seed123_best.pt`. The original A0 checkpoint remains at `baseline/model.pt` for rollback, the historical optimizer and basal research.

The current model contract requires 288 completed five-minute history rows plus the current boundary row. The feature order is:

1. `cgm_mg_dl`
2. `basal_rate_u_per_hour`
3. `bolus_u`
4. `carbs_g`

The physiological simulator uses basal rate, delivered bolus, and `consumed_carbs_g`. The runtime currently uses a fixed 70 kg physiological weight. The migrated bolus optimizer remains experimental and must not automatically deliver insulin.

## Research bolus-optimizer default

`bolus_optimization/migrated_selected_configuration.json` is the single canonical default for research bolus-optimizer entry points. It preserves the migrated trigger, glucose-penalty, feasibility, meal-consumption, physiological-initialization, parameter-refresh, and four-hour simulation settings, with these research-default changes:

- candidates are exactly `0, 0.5, 1.0, ..., 19.5, 20.0` U;
- the insulin penalty weight is `0.0`;
- candidates are scored from the raw Hovorka trajectory; and
- gated-endpoint and residual scoring corrections are disabled.

The 20 U ceiling is an experimental search bound, not a validated safe-dose limit. This configuration is not connected to web/mobile dosing, automatic insulin delivery, or any clinical dosing flow. Dataset/checkpoint identity verification remains strict by default.

The supporting exploratory run reported 3,949 matched complete pairs from 3,950 attempted episodes across 23 development/validation patients. One pair failed simulator-validity checks, testing patients were excluded, and the run used an explicit dataset-hash mismatch override. These are internal exploratory simulations—not independent validation, final test-set validation, or clinical evidence.

Historical alternatives remain available for explicit reproducibility:

- `bolus_optimization/historical_migrated_selected_configuration_v1.json` is the previous migrated 3 U policy;
- `bolus_optimization/bolus_search_configuration_migrated_final_v1.json` and `scoring_configuration_migrated_final_v1.json` are its standalone components; and
- `bolus_search_configuration_v1.json`, `scoring_configuration_v1.json`, and `trigger_configuration_v1.json` are earlier standalone diagnostic defaults.

The standalone paired runner uses the canonical policy when no component paths are supplied:

```bash
python -m bolus_optimization.run_paired_episodes model_ready_5min.parquet
```

Explicit historical or custom component paths still take precedence, for example:

```bash
python -m bolus_optimization.run_paired_episodes model_ready_5min.parquet \
  --search-configuration bolus_optimization/bolus_search_configuration_migrated_final_v1.json \
  --scoring-configuration bolus_optimization/scoring_configuration_migrated_final_v1.json
```

The paired runner performs strict dataset/checkpoint verification. The mismatch override in `run_expanded_exploratory_bolus.py` is scoped only to that archived exploratory experiment and is not a normal optimizer default.

## Private glucose forecast service

Install `requirements.txt` in the Python environment. From this directory, start the service with `PREDICTION_SERVICE_TOKEN` set to the same secret used by the Node API:

```bash
python forecast_server.py
```

The service binds to `127.0.0.1:8790` by default. For a separate host, put it behind private HTTPS and configure `PREDICTION_HOST`, `PREDICTION_PORT`, and the API's `PREDICTION_SERVICE_URL` for that deployment. Only `services/api` should call `POST /internal/forecast`. The request contains normalized arrays and the service token. Patient identifiers remain in the Node API.

The endpoint loads and verifies the exact F5 seed-123 weights and every locked R6 inference asset before listening. It reuses the original A0 anchor, IOB/COB features, G2/C4 historical carbohydrate timing, S3 constrained replay, R4/P15-G5 and Phase 24 R6 readout. The original request shape (289 five-minute GRU rows, confirmed-consumption series and 24 future controls) remains supported. The Node API supplies optional contiguous history up to 51 days to reconstruct released patient-specific evidence. With only 24 hours of history, the frozen personalization fallbacks use neutral corrections. Missing current CGM or confirmed basal coverage still prevents a forecast. No new meals or boluses are assumed and the latest confirmed basal rate is held.

The response retains the 24 five-minute predictions and reports the exact model and checkpoint version. The website and mobile clients use the same patient-authenticated API. The sample demo graphs remain separate. The service uses fixed 70 kg physiology and experimental predictions. R6 is research-derived and independently validated clinical safety has not been established.

### Configuration and rollback

- Default `PREDICTION_MODEL=r6` (or unset). The selected checkpoint is 200,592 bytes and is versioned directly with Git. No dataset, extra checkpoint or ignored research output is needed for ordinary inference.
- `PREDICTION_MODEL=a0` explicitly restores the original frozen forecast model after a service restart. Invalid/missing R6 assets fail startup, and numerical inference failure can fall back to verified A0 with a logged and returned model identity.
- Run `pip install -r requirements.txt` before restarting. The first R6 startup compiles the numerical kernels. Allow the service to finish startup before initiating forecasts.
- The live optimizer and basal research keep their existing behavior. Experimental R6 bolus simulation is invoked separately from the research directory with `python r6_bolus_simulation.py`. It uses its own simulated history, the unchanged 0–20 U candidate grid and 240-minute scoring, with learned readout corrections through 120 minutes only.

The Phase 30 verification commands and unrounded results are in [PHASE_30_INTEGRATION_REPORT.md](research/glucose_range_weighting/PHASE_30_INTEGRATION_REPORT.md).

## Retrospective basal preparation

Steps 1–3 of the retrospective basal design are implemented in
`basal_optimization/`. They use only the repository-relative
`services/prediction/model_ready_5min.parquet`, require 72 complete hours before
the decision boundary, build separate 24-hour initialization and 48-hour replay
windows, and initialize the frozen 70 kg GRU–Hovorka twin at the replay start.
See `basal_optimization/README.md` for boundaries, units, provenance, and usage.
