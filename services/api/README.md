# GlucoTwin application API

The Node ESM API stores application data in PostgreSQL through the small `pg` driver. SQL migrations remain explicit and reviewable; no ORM or backend rewrite was introduced. The server requires `DATABASE_URL` and never falls back to JSON persistence.

## Local setup

From the repository root:

```bash
cp .env.example .env
docker compose up -d postgres
npm install
npm run db:migrate
npm run db:seed
npm run dev:api
```

`db:migrate` is also the upgrade command for an existing database. It records and skips
previously applied migrations, then applies the remaining numbered migrations in order; do not
reset or recreate the database. For migration regression setup only, the runner supports
`node scripts/migrate.mjs --test --through=002_repair_triggers_and_meals.sql` against the dedicated
`TEST_DATABASE_URL`.

`db:seed` is explicit, idempotent development data. Production startup never creates demo accounts or records. Change every example credential and `TOKEN_SECRET` outside local development.

For a legacy-data migration, run `db:migrate` and then `db:import` on an otherwise unseeded target database. Do not seed first: the importer deliberately rejects an existing ID whose password hash or content differs instead of overwriting it.

If the named Docker volume existed before the test-database initialization file was added, create the test database once without deleting the volume:

```bash
docker compose exec postgres createdb -U glucotwin glucotwin_test
```

## Database commands

```bash
# Development migrations
npm run db:migrate

# Explicit development demo seed
npm run db:seed

# Atomic legacy JSON import; the source file is never modified
npm run db:import -- /absolute/path/to/data.json

# Migrate, seed, and test only TEST_DATABASE_URL
npm run test:api
```

The import performs a complete validation pass before opening its transaction. Ambiguous human-readable amounts or records without reproducible event timestamps are reported and leave the database unchanged. Known synthetic fixture IDs use the fixture's documented 2026-01-01 date. Existing password hashes are preserved.

## Supabase Session Pooler

Supabase hosting is opt-in through `DATABASE_MODE=supabase`; local Docker remains the default.
Copy `.env.supabase.example` to the ignored `.env.supabase`, restrict it to the current user with
`chmod 600 .env.supabase`, and fill it locally. Use the two **Session pooler** URLs copied from the
Supabase Connect dialog, both on port 5432:

- `MIGRATION_DATABASE_URL` uses `postgres.[PROJECT_REF]` and is used only by the migration runner.
- `DATABASE_URL` uses `glucotwin_app.[PROJECT_REF]` and is used by the API at runtime.

Download the database CA certificate from Supabase Database Settings and set its absolute path in
`SUPABASE_CA_CERT_PATH`. Supabase mode refuses transaction-pooler port 6543, URL-level TLS
overrides, missing CA material, or unverifiable TLS. Hosted mode defaults to three connections.

Run migrations without sourcing credentials into the interactive shell:

```bash
node --env-file=.env.supabase services/api/scripts/migrate.mjs
```

Migration 007 creates the private `glucotwin` schema security boundary and the restricted
`glucotwin_app` login without setting a password. Migration 008 repairs function ACLs for a
database that had already recorded 007. The migration owner must be a non-superuser with
`CREATEROLE`; every migration transaction re-applies schema-local table, sequence, RLS, policy,
and function hardening before it commits. This is necessary because PostgreSQL's global default
grants `EXECUTE` on new functions to `PUBLIC`, and a schema-specific default-privilege revoke
cannot subtract that grant. No global default privilege or unrelated Supabase schema is changed.
Set the runtime role's password interactively through
`psql` after the first migration, then place the URL-encoded value only in the ignored
`DATABASE_URL`. Keep the Supabase Data API disabled in **Project Settings → Data API**. The
application does not use Supabase Auth, `anon`, `authenticated`, `service_role`, REST, or GraphQL.

After setting the runtime-role password, run hosted verification. It creates a table, sequence,
and function inside one transaction, checks effective default and post-migration privileges, and
rolls the transaction back without leaving those objects behind:

```bash
node --env-file=.env.supabase services/api/scripts/verify-supabase.mjs
```

The private schema has RLS enabled. Its only policies grant the server-side `glucotwin_app` role
the row access already governed by the Node API's custom authentication and authorization. The
role cannot read migration history, create schema objects, truncate tables, or bypass RLS.

For Render, keep the repository root as the service root so the API can read the existing web demo
fixture. Use `npm ci` as the build command and `npm run start:api` as the start command. Hosted mode
binds `PORT` on `0.0.0.0`, requires a persistent 32-byte-or-longer `TOKEN_SECRET`, requires an
explicit `CORS_ORIGIN`, exposes database readiness at `GET /api/ready`, and ignores LinX sample and
diagnostic logging flags. Do not run the seed command in a hosted environment.
The seed script also refuses to start whenever `DATABASE_MODE=supabase`.

## LinX CGM pilot through Nightscout

1. With the patient's consent, keep the sensor paired with the official LinX app and configure its Nightscout option to send readings to a private HTTPS Nightscout site dedicated to that patient. The Egyptian iOS store lists this option starting in LinX 2.6.0. Check that the option is available on the pilot account and that fresh readings appear in Nightscout before enabling GlucoTwin import.
2. In Nightscout, set `AUTH_DEFAULT_ROLES=denied` and create a separate access token with the `readable` role for GlucoTwin. Enter the token string in `NIGHTSCOUT_READ_TOKEN` and the site URL in `NIGHTSCOUT_URL` in the API's environment. Keep the token server-side.
3. Set `NIGHTSCOUT_PATIENT_ID` to the existing GlucoTwin patient account's exact `id` (available as `account.id` in the signed-in snapshot). Use a patient account dedicated to the pilot and verify that the Nightscout site contains only that patient's readings. Restart the API. Open the patient's Flutter dashboard to see the latest reading and its measurement time.

The API syncs once on startup and about once a minute thereafter. Each poll checks the past 24 hours and 10 minutes for sensor glucose entries and deduplicates by patient and measurement timestamp. This covers the forecast history plus its starting CGM window. The first imported value for a timestamp is retained. Snapshots include the most recent three hours of Nightscout readings, with the latest reading shown up to 24 hours old during a longer gap. Older readings stay in PostgreSQL. The Flutter dashboard indicates when the latest reading is at least 15 minutes old.

Imported readings follow the existing patient and accepted-doctor snapshot permissions. For the pilot, compare values, units, and measurement times against LinX, then check delay and backfill after reconnecting. Keep using LinX for alerts. To stop GlucoTwin imports, remove the three settings and restart the API. Previously imported readings remain in the patient record.

[LinX Egyptian App Store release history](https://apps.apple.com/eg/app/linx-cgm/id6466264731) · [Nightscout token setup](https://nightscout.github.io/nightscout/security/)

## Connect LinX from a patient account

Set `LINX_UPLOAD_BASE_URL` to the HTTPS origin that serves the GlucoTwin Nightscout v1 upload routes, run `npm run db:migrate`, and restart the API. In Flutter, use a separate patient account for the device test. Open **Profile → LinX CGM → Connect LinX**, then enter the generated **URL** and **API Secret** in the official LinX app under **Nightscout**. The secret is shown once. A fresh reading should appear on the GlucoTwin overview with its measurement time. The profile shows the latest upload time. **Replace upload secret** invalidates the previous secret. **Disconnect LinX** stops further uploads and preserves records already imported.

On a Mac development setup, keep the Node API bound to loopback. Run `node services/api/scripts/linx-tunnel-proxy.mjs` from the repository root and point an HTTPS test tunnel at `127.0.0.1:8788`. Use the tunnel's HTTPS origin as `LINX_UPLOAD_BASE_URL`. The local proxy forwards the LinX status, authentication check, and glucose upload routes. GlucoTwin login, connection management, and patient snapshots stay on the original API port. For ngrok, use `ngrok http 8788 --inspect=false`. Stop the tunnel after the device test.

The receiver implements the Nightscout v1 glucose upload path. It assigns records using the patient-specific upload credential. Paste the generated access token in LinX exactly as shown. The API accepts it in the Nightscout `API-SECRET` header, in raw or SHA-1 form. Device compatibility is confirmed when the official LinX app sends a fresh reading to the configured instance. [Nightscout v1 upload contract](https://github.com/nightscout/cgm-remote-monitor/blob/master/lib/server/swagger.yaml)

Each authenticated upload can contain up to 32,768 entries or 16 MiB. The LinX receiver saves valid historical readings dated from January 2000 through the current time, preserving original timestamps and deduplicating retries. The snapshot includes the latest saved LinX reading even when historical. The dashboard displays its measurement time and a stale-reading message. Forecasts require current data and complete recent history.

## Experimental glucose forecasts

Start the [private Python forecast service](../prediction/README.md#private-glucose-forecast-service). Set `PREDICTION_SERVICE_URL` and the matching `PREDICTION_SERVICE_TOKEN` in the Node API environment, then restart the API. The signed-in patient can select **Generate forecast** in Flutter or send `POST /api/prediction/glucose` with their GlucoTwin bearer token. The account is derived from the token.

The API needs a CGM reading no more than five minutes old and a reading in every preceding five-minute window through 24 hours before that reading. It uses the most recent reading in each window, actual insulin administrations, confirmed eaten meals, and `confirmed_delivery` basal entries covering the entire 24 hours. If any required coverage is missing, the API returns HTTP 422. The basal table has no patient-facing entry screen in the active app. The pilot requires confirmed basal data loaded into `basal_schedule_entries` for that patient before generation can succeed.

The model uses announced carbohydrates from confirmed eaten meals for the GRU feature and consumed carbohydrates for physiology. If an eaten meal has no announcement, the GRU uses the confirmed amount. Dose-associated carbohydrate context stays out of the model input, so linked meal carbohydrates are counted once. The baseline projects 120 minutes assuming the last confirmed basal rate continues and no new meals or boluses occur. Insulin and meals already recorded at the origin enter the first interval. If a newer meal or dose is logged, the API waits for the next CGM observation.

The API persists the input snapshot, checkpoint hash, assumptions, and 24 forecast points atomically. The Flutter panel shows the 30-, 60-, and 120-minute estimates and their origin time. These are experimental glucose estimates. The endpoint produces no dosing recommendations.

## Schema

Identity and care:

- `users`, `patient_profiles`, `doctor_profiles`
- `patient_emergency_contacts` (partial unique index permits at most one primary contact per patient)
- `care_assignments` with pending, accepted, declined, and ended history
- `doctor_ratings`

Patient-submitted ratings require a valid patient account. Demo and imported ratings may
use a null `patient_id`; if they supply a non-null ID, it must still reference a patient.

Communication:

- `conversations`, each bound to the assignment that created it
- `messages`, including sender, server timestamp, and read state

Medical events:

- `glucose_readings` in mg/dL
- `insulin_doses` in units with nullable `carbs_g`; these are actual administrations, never hypothetical scenarios
- `insulin_doses.meal_id` is an optional contextual link to a same-patient meal. When it is set, `carbs_g` is null and carbohydrate totals come only from the linked `meals` row. Snapshots expose the link as `mealId`. Forecasts use carbohydrates from confirmed meal records.
- `basal_schedule_entries` in U/hour with prescribed-versus-confirmed kind and overlap prevention
- `meals`, separating announced carbohydrates from nullable confirmed consumption

Model history:

- `predictions`, `prediction_points` for experimental glucose forecasts
- `recommendations`, `recommendation_responses` for future recommendation persistence

Traceability:

- `audit_events`, containing identifiers and action metadata but not passwords, tokens, message bodies, or medical payloads

All event times use `timestamptz`. Database triggers enforce patient consistency across linked predictions, recommendations, responses, meals, and administered doses. Accepting a recommendation inserts only a response; it never creates an insulin dose or meal.

Medical event timestamps sent to the API must be complete ISO 8601 values ending in
`Z` or an explicit offset, for example `2026-11-09T10:15:00Z` or
`2026-11-09T12:15:00+02:00`. Glucose requires `recordedAt`, insulin requires
`administeredAt`, and meals require `plannedEatingAt` plus `actualEatingAt` when eaten.
The clients capture these once when the patient logs or confirms the event, so a retry
does not turn network receipt time into medical event time.

Actual insulin logging requires the administered dose and `administeredAt`. `carbsG` is
optional: omit it for an unknown amount, or send a finite nonnegative number (including
zero). New insulin logs do not accept or require pre-meal glucose and do not create a
glucose reading or meal. Migration 004 retains historical compatibility payloads, so old
pre-meal context remains readable while valid legacy carbohydrate values are copied into
the nullable canonical column.

## Meal lifecycle and updates

Valid normalized combinations are:

- `planned`: `actualEatingAt` and `consumedCarbsG` are null.
- `eaten`: both fields are present. `consumedCarbsG` may be zero. Send either an
  explicit value or `confirmAnnouncedAmount: true` to copy the announced amount.
- `cancelled`: both fields are null. A partially eaten meal is `eaten` with the actual
  partial amount, not `cancelled`.

Creating a planned meal (the legacy `carbs` string remains supported but is announcement
only):

```http
POST /api/food
Authorization: Bearer TOKEN
Content-Type: application/json

{"id":"meal-client-1","patientSlug":"patient-1","carbs":"45g","status":"planned","plannedEatingAt":"2026-11-09T18:00:00+02:00"}
```

Confirm it without retyping the amount:

```http
PATCH /api/food/meal-client-1
Authorization: Bearer TOKEN
Content-Type: application/json

{"expectedVersion":1,"mutationId":"device-operation-123","status":"eaten","actualEatingAt":"2026-11-09T18:07:00+02:00","confirmAnnouncedAmount":true}
```

Use a stable, unique `mutationId` when retrying the same update. The same mutation is
safe to resend; a different update with an old `expectedVersion` returns HTTP 409.
Only the owning patient can update a meal. Corrections retain prior medical values in
`meal_revisions`; general audit metadata contains only versions, transition, and the
mutation identifier.

Supplied numeric values accept finite nonnegative JSON numbers or plain decimal strings.
The documented legacy unit strings `45g` and `2 U` are accepted by their respective
fields. Booleans, blank strings, malformed strings, negatives, NaN, and infinity are
rejected. Omitted optional values become SQL `NULL`; explicit zero remains zero.

Profile form numbers use a deliberately narrower boundary rule: blank or whitespace-only
optional values (`age`, `weight`, `height`, `diagnosisYear`, and `yearsExperience`) clear
that value to SQL `NULL`, while zero remains zero and malformed, negative, boolean, or
nonfinite input is rejected. Omitting one of these properties during a profile update
preserves its stored value. Public account responses continue to represent unknown profile
numbers as empty strings for client compatibility. These profile-only rules do not apply
to glucose, carbohydrate, or insulin inputs, where blank values remain invalid.

Older rows that may have had consumption inferred solely from a legacy `carbs` field
are not rewritten automatically. Review them with a read-only query such as:

```sql
SELECT id, patient_id, announced_carbs_g, consumed_carbs_g, actual_eating_at, legacy_payload
FROM meals
WHERE status = 'eaten'
  AND legacy_payload ? 'carbs'
  AND confirmation_provenance = '{}'::jsonb;
```

Resolve each row from patient/source evidence through an audited correction workflow.
The JSON importer now keeps ambiguous real legacy meals planned with null consumption;
only the explicitly documented demo IDs use the fixed synthetic fixture date and amount.

## Access and conversation history

The current one-doctor workflow is preserved. Requesting a different doctor ends the former active assignment and conversation before creating the new pending assignment. Records are retained for history, but the snapshot API exposes messages only from the current active conversation. Therefore a newly assigned doctor cannot see a former doctor's conversation, and the former doctor loses snapshot access after reassignment. A future audited history endpoint can expose retained conversations under a separately approved policy.

Account authentication and profile synchronization do not create care requests. A new
patient registration may create its initial pending request atomically when it includes
an explicitly selected doctor. Later doctor changes and same-doctor retries after a
decline use `POST /api/patient/doctor-request`; ordinary profile edits use
`PUT /api/profile`. Existing pending or accepted requests remain idempotent, while
declined and ended assignments remain in history. Assignment responses now include an
`id` plus request/response timestamps in addition to the existing patient, doctor, and
status fields.

## Compatibility and limitations

Existing `/api` response shapes are retained for the React and Flutter clients. Snapshots additionally return normalized meal status, planned/actual times, announced/consumed carbohydrates, and version; normalized columns override stale values in `legacy_payload`.

The existing admin screens still use frontend/demo state. This migration does not create an admin role or broad administrative access. Patient and doctor registration use `/api/auth/bridge`; new doctor registrations must include the required professional profile fields and are validated before the account and profile are created transactionally.

Client-provided IDs keep identical creates idempotent, while a conflicting create returns HTTP 409. Meal edits use optimistic versions and retry-safe mutation IDs; broader durable offline conflict resolution is not claimed.

## Client synchronization

The React client persists an explicit upload state with each locally created glucose,
meal, insulin, or message record. Snapshot records are server-authoritative and are never
implicitly added to the upload queue. Pending local records survive a browser reload and
are preserved while snapshots merge; successful uploads are acknowledged before a later
snapshot replaces the local copy. Only one request per record may be in flight. Temporary
failures use bounded backoff (at most five attempts), while HTTP 409 conflicts stop
automatic retry and remain visible for review.

The queue fields `syncState`, `syncAttempts`, `syncNextAttemptAt`, and `syncError`
are browser-local metadata. They are removed before an upload, never stored in new
`legacy_payload` values, and filtered from API responses for older rows that already
contain them. Clinical timestamps, recommendation links, and confirmation provenance
remain part of the clinical request and response.

Create idempotency compares normalized clinical values and timestamp instants rather than
raw legacy JSON. Thus `2026-01-01T13:10:00Z` and
`2026-01-01T13:10:00.000Z` are equivalent, while changed ownership, amounts, event times,
sender identity, or other authoritative values still conflict. The browser queue is
durable only in that browser's local storage; clearing site data removes unsynchronized
local entries, and there is no cross-device offline queue.

## Emergency contacts

Patient profile screens in React and the active Flutter app manage structured emergency
contacts through `/api/emergency-contacts`. Patients can add, edit, delete, and select one
primary contact. Phone numbers are text in international form, for example
`+201001234567`. Contacts are stored for reference; adding one does not send an alert or
place a call. These endpoints remain patient-only.

The older `patientProfile.emergencyContact` free-text value remains visible as legacy
information but is not editable alongside structured contacts, parsed automatically, or
deleted. The patient must explicitly create a structured contact after reviewing it.

Local verification from the repository root:

```bash
npm run test:api                 # requires dedicated TEST_DATABASE_URL
npm --workspace apps/web test
npm --workspace apps/web run test:journeys
npm run test:web:integration     # simulated DOM + live API; requires TEST_DATABASE_URL with _test in its database name
npm run build:web
cd apps/mobile
flutter analyze lib/patient_app.dart lib/data/sync_api.dart
flutter test
```
