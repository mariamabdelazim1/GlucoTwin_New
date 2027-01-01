# GlucoTwin

GlucoTwin is organized as a monorepo. The website, patient mobile app, application API, and Python prediction service are versioned together but can be built and deployed independently.

## Repository layout

```text
apps/
  web/                 React and Vite website
  mobile/              Flutter patient application
services/
  api/                 Node.js authentication and synchronization API
  prediction/          Python GRU–Hovorka inference and bolus simulation code
packages/
  api-contract/        Shared, versioned API contract
docs/                  Architecture and project documentation
```

## Local development

Run the backend commands from the repository root. You’ll need Node.js with npm and a running Docker installation with Compose. To run the patient app in a browser, install Flutter and Chrome.

### First time running GlucoTwin

1. Create the local environment file if it doesn’t already exist, install the Node dependencies, and initialize PostgreSQL.

   ```bash
   [ -f .env ] || cp .env.example .env
   npm install
   docker compose up -d --wait postgres
   npm run db:migrate
   ```

2. Seed the local database if you want demo accounts and sample records.

   ```bash
   npm run db:seed
   ```

   The demo patient login is `omar.hassan@example.com` with password `password`.

3. Install the Flutter dependencies, then follow [Start the API and client](#start-the-api-and-client).

   ```bash
   cd apps/mobile
   flutter pub get
   ```

### If you’ve run GlucoTwin before

Keep your existing `.env` and database volume. Start PostgreSQL and apply pending migrations from a terminal at the repository root.

```bash
docker compose up -d --wait postgres
npm run db:migrate
```

Run `npm install` after Node dependency changes and `flutter pub get` from `apps/mobile` after Flutter dependency changes. The demo accounts and records remain in the database volume between runs. Continue with [Start the API and client](#start-the-api-and-client).

### Start the API and client

If you’re testing a live sensor, follow [Start the LinX upload connection](#start-the-linx-upload-connection) before starting the API. Any changes to `.env` take effect after an API restart.

Start the API in a terminal at the repository root and leave it running.

```bash
npm run dev:api
```

Open a second terminal at the repository root to launch the Flutter app in Chrome.

```bash
cd apps/mobile
flutter run -d chrome --web-hostname 127.0.0.1 --web-port 5173 \
  --dart-define=API_BASE_URL=http://127.0.0.1:8787
```

Open [the Flutter app](http://127.0.0.1:5173). For a native run, use `flutter devices` to find the device ID, use it with `-d`, and drop the `--web-*` flags. Set `API_BASE_URL` to `http://127.0.0.1:8787` for iOS Simulator or `http://10.0.2.2:8787` for Android Emulator. See the [mobile README](apps/mobile/README.md#run) for physical-device setup.

To open the React website as well, start Vite in another terminal at the repository root.

```bash
npm --workspace apps/web run dev -- --host 127.0.0.1 --port 5174
```

Open [the React website](http://127.0.0.1:5174). Its Vite development and preview
servers proxy `/api` requests to the hosted Oracle backend at
`https://api.92-6-26-54.sslip.io`. Sign in again when switching from a local API
session to Oracle. To use the local development API instead, explicitly override
the proxy target when starting Vite:

```bash
GLUCOTWIN_API_PROXY_TARGET=http://127.0.0.1:8787 \
  npm --workspace apps/web run dev -- --host 127.0.0.1 --port 5174
```

### Start the LinX upload connection

For a live LinX test, start the upload proxy and ngrok in separate terminals at the repository root. Leave both running during the test.

```bash
node services/api/scripts/linx-tunnel-proxy.mjs
```

```bash
ngrok http 8788 --inspect=false
```

Set `LINX_UPLOAD_BASE_URL` in `.env` to the full HTTPS origin ngrok prints, then start or restart the API. In the Flutter patient account, open **Profile → LinX CGM → Connect LinX** and copy the generated URL and API Secret into **Nightscout** in the official LinX app. If you’ve already connected LinX and the tunnel URL changed, update the URL in LinX. The existing secret stays valid until you replace it or disconnect. See the [backend README](services/api/README.md#connect-linx-from-a-patient-account).

### Run forecasts or stop the stack

For **Generate forecast**, start the optional [Python forecast service](services/prediction/README.md#private-glucose-forecast-service) and set `PREDICTION_SERVICE_URL` and `PREDICTION_SERVICE_TOKEN` in the API’s `.env` before starting the API. The Python process needs the same token. Forecasts default to the frozen R6 seed-123 pipeline and require eligible CGM and confirmed basal history. Set `PREDICTION_MODEL=a0` on the Python service and restart to roll back forecasting. See the [forecast requirements](services/api/README.md#experimental-glucose-forecasts).

To stop local development, press **Ctrl+C** in the running service terminals and run `docker compose stop postgres` from the repository root. The PostgreSQL volume is retained for your next run.

## Deployment

Configure each deployment with its own root directory:

- Website: `apps/web`
- Mobile build: `apps/mobile`
- Application API: `services/api`
- Prediction service: `services/prediction`

Keeping these projects in one repository does not require deploying them as one service.
