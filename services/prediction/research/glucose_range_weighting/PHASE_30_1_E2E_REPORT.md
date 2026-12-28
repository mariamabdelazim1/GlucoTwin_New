# Phase 30.1 — PostgreSQL end-to-end verification of R6 seed 123

## Result

**PASS — the R6 seed-123 application integration is ready for a technical merge.** The existing Phase 30 frozen forecasting pipeline was verified against a running native PostgreSQL 17.12 test database using the real Node API, Python inference service, React web journey and Flutter HTTP client. No changes to the trained checkpoint, physiological model, inference logic, database schema, optimizer or production security rules were needed.

The previously blocked PostgreSQL test was executed. PostgreSQL initialized successfully in an isolated Docker container from the locally available `postgres:17-alpine` image. Its only published port was on 127.0.0.1. The new database was named `glucotwin_phase301_test`. All six repository migrations and the existing demo seed script succeeded. Test fixtures used synthetic patient accounts and observations. The hosted Supabase database and existing patient records were untouched. The temporary database was used only for this verification.

The exact selected F5 checkpoint remains SHA-256 `2565a0fee59e6b4ded313dbbab63630fe7c47bf401b3e08744ef7476915138a9`. A0 remains `0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac`.

## End-to-end checklist

| Verification | Outcome |
| --- | --- |
| Native PostgreSQL 17.12, all six migrations and synthetic seed data | Pass |
| Patient registration, login, authenticated snapshot and forecast generation | Pass |
| Unauthorized patient request and private service request rejected | Pass (401) |
| Doctor forecast request rejected | Pass (403) |
| Patient-specific observed CGM, meals, doses and confirmed basal retrieved chronologically | Pass |
| Announced versus consumed carbohydrates and recorded origin events preserved | Pass |
| Planned therapy and manual glucose excluded from forecast inputs | Pass |
| Deployment proxy uses held confirmed basal and no new future meals or boluses | Pass |
| Correct model identity, 24 five-minute values and 30/60/120-minute endpoints | Pass |
| Prediction, all 24 points, input snapshot/hash and audit event persisted | Pass |
| Identical forecast request retrieves identical persisted points without duplicate writes | Pass |
| Missing current history, CGM gap and incomplete confirmed basal rejected | Pass (422) |
| Recorded therapy newer than observed CGM rejected until an eligible new reading | Pass (422) |
| Patient isolation, including attempted other-patient request body | Pass |
| Actual authenticated LinX upload updates forecast origin and predictions | Pass |
| Other patient's predictions remain identical after the upload | Pass |
| PostgreSQL, Node and Python restart preserves frozen R6 default and saved results | Pass |
| Explicit A0 fallback and subsequent restored R6 default | Pass |
| React actual login, backend forecast request, rendered R6 endpoints and updated rolling forecast | Pass |
| Flutter real client login, snapshot, R6 forecast identity, endpoints and sign-out | Pass |
| Phase 30 forecast/bolus research and all protected inference assets preserved | Pass |

## Direct inference parity

The test reconstructed the exact model input using independent reads of the synthetic database records, compared each 289-row history, consumed-carbohydrate stream, future controls and ordered CGM timestamp against the forecast's persisted input snapshot, and checked the 51-day personalization row count and SHA-256 digest. Explicit assertions also checked the time-weighted basal transition, separately recorded meal/dose fields, confirmed versus planned basal, and observed origin events. The private forecasting service receives no patient identifier.

A separate Python process loaded the same verified R6 asset and called the packaged `R6Model.forecast` on those identical inputs. Comparison included all 24 steps for three independently executed forecast requests, for a total of 72 predicted glucose values. **Every value matched exactly (maximum absolute difference 0.000 mg/dL)**, inside the existing 0.003 mg/dL tolerance. The long-history request used 14,689 rows and the short-history request used 289 rows. Short-history personalization correctly reported zero completed response support and zero filter fallbacks.

Representative synthetic patient forecasts from the final passing test:

| Forecast | 30 min (mg/dL) | 60 min (mg/dL) | 120 min (mg/dL) | Max direct difference |
| --- | ---: | ---: | ---: | ---: |
| Patient A, original 51-day history | 143.535 | 144.586 | 136.490 | 0.000 |
| Patient B, 24-hour history | 198.362 | 203.511 | 190.619 | 0.000 |
| Patient A, after native database and service restart | 143.535 | 144.586 | 136.490 | Identical saved result |
| Patient A, explicit A0 rollback | 144.916 | 146.414 | 136.181 | A0 identity verified |
| Patient A, restored default R6 | 143.535 | 144.586 | 136.490 | Identical saved result |
| Patient A, after real LinX CGM upload | 159.680 | 154.903 | 135.995 | 0.000 |

These are deterministic synthetic workflow fixtures and are not a new accuracy benchmark. Phase 29 accuracy and physiological findings remain in the verified Phase 30 report. The R6 rolling forecast returned the expected end-of-horizon timestamps relative to each origin. The recorded event after the original CGM boundary returned 422 until the new CGM was uploaded through the authenticated LinX endpoint. The updated forecast produced a new origin, a distinct forecast ID and changed values. Patient B retained the identical original forecast. The proven duplicate request path reads existing prediction points, and there is no new standalone forecast-history API to retrieve arbitrary predictions.

The measured Node API round trips in the final run were approximately 115–421 ms for R6 (one request at a time on the local Mac). Recorded endpoint values, personalization counts and unrounded parity results are in [E2E results](phase30_1/e2e_results.json).

## Automated verification

| Suite | Results |
| --- | --- |
| Original Phase 30 PostgreSQL forecast test | 1 passed |
| Extended PostgreSQL forecast E2E, including all service restarts | 1 passed |
| Real Node-to-Python forecast service regression test | 1 passed |
| PostgreSQL API and migration tests | 17 passed |
| Python prediction and research tests | 307 passed |
| Website production build | Pass |
| Web utility tests | 21 passed |
| Web journey tests | 38 passed |
| Actual PostgreSQL React integration tests | 2 passed |
| Flutter widget and offline tests | 32 passed |
| Opt-in real Flutter HTTP client test | 1 passed |

The opt-in Flutter API test skips in the ordinary unit-test suite and was executed successfully inside the real PostgreSQL E2E. The React PostgreSQL integration suite now exercises the currently available manual bolus log instead of a removed manual-glucose form. The test retains its original login, single persistence, acknowledgment and repeated polling checks. It also adds a real R6 forecast journey using the existing backend feature flag. The current website and mobile application code needed no changes.

The first expanded test fixture attempted to change a confirmed basal segment to a planned kind that overlapped another planned segment. PostgreSQL correctly rejected this under the existing overlap trigger. The fixture was adjusted to simulate a time-coverage gap without overlapping entries. Restarting a Docker container originally bound to a random host port resulted in a new port; the test now reads the verified loopback mapping after restart. These were test setup issues, and the corrected full test passed without weakening database checks.

## Reproducing the verification

The normal runtime configuration remains R6 when `PREDICTION_MODEL` is omitted. The test runner explicitly clears that variable at each default service start. It sets A0 temporarily, confirms the original checkpoint identity, then restarts both application processes with R6 restored. No deployment settings or real account data need to be changed to run the test.

Use an installed Python interpreter with the prediction service requirements, Node workspace dependencies, Docker Desktop and Flutter for the optional real client test. Run from the repository root with an isolated database and a non-production test password. The following commands reproduce the test-only setup.

```sh
python3 -m pip install -r services/prediction/requirements.txt
phase301_container="glucotwin-phase301-test-$(date +%s)"
docker run --rm -d --name "$phase301_container" \
  -e POSTGRES_USER=glucotwin \
  -e POSTGRES_PASSWORD=phase301-isolated-test-password \
  -e POSTGRES_DB=glucotwin_phase301_test \
  -p 127.0.0.1::5432 postgres:17-alpine
# Wait for pg_isready to report accepting connections.
docker exec "$phase301_container" pg_isready -U glucotwin -d glucotwin_phase301_test
phase301_port=$(docker port "$phase301_container" 5432/tcp | cut -d: -f2)
export TEST_DATABASE_URL="postgresql://glucotwin:phase301-isolated-test-password@127.0.0.1:$phase301_port/glucotwin_phase301_test"
export PREDICTION_TEST_PYTHON="$(command -v python3)"
npm --workspace services/api run db:migrate:test
npm --workspace services/api run db:seed:test
PHASE301_TEST_POSTGRES_CONTAINER="$phase301_container" \
  PHASE301_TEST_FLUTTER="$(command -v flutter)" \
  npm --workspace services/api run test:forecast-e2e

# The ephemeral port may change on native PostgreSQL restart.
phase301_port=$(docker port "$phase301_container" 5432/tcp | cut -d: -f2)
export TEST_DATABASE_URL="postgresql://glucotwin:phase301-isolated-test-password@127.0.0.1:$phase301_port/glucotwin_phase301_test"
npm run test:api
npm run test:web:integration
docker stop "$phase301_container"
```

With no optional container environment variable, the E2E still verifies restart of both application services. With no Flutter executable variable, it verifies the core authenticated PostgreSQL workflow without the additional mobile-client invocation. The web integration test starts the real Python service when `PREDICTION_TEST_PYTHON` is set. All endpoints and paths use the isolated test database for these commands.

## Merge recommendation

Ready to merge the Phase 30/30.1 technical integration into the intended application branch when authorized. No Phase 30.1 manual verification remains pending. For a new deployment, run the ordinary dependency installation, configure the existing service URL and matching private token, apply any outstanding existing database migrations, and restart the services. No extra model downloads, new schema migration or manual personalization setup are required.

R6 remains an experimentally evaluated forecasting model; the frozen Phase 29 dataset-hash mismatch and previous virtual-patient testing exposure still apply. Live dosing behavior and safety guardrails remain unchanged. This end-to-end application test establishes software behavior on synthetic observations, and does not establish clinical safety or clinical performance on new patient data.
