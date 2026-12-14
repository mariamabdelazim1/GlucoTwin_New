# Meal photo experiment

Research simulation only. Do not use for dosing. [LayaMacro weights](https://huggingface.co/Aquos06/LayaMacro) are noncommercial (CC BY-NC-SA 4.0). Portion size and the central 80% interval are estimates. Coverage may be much worse on unfamiliar food.

## Reproduce in PowerShell

Start in the repository root with Node 22, Python 3.12, Git and Flutter. The protected checkpoint is already tracked. Its source needs LF endings. The lab directory is outside Git.

```powershell
$lab = Join-Path (Split-Path $PWD -Parent) 'meal-preview-lab'
New-Item -ItemType Directory -Force $lab | Out-Null
py -3.12 -m venv "$lab/venv"
$py = "$lab/venv/Scripts/python.exe"
& $py -m pip install "git+https://github.com/Aquos06/LayaMacro.git@396e1c470bd2d1db44b08da55b70b2ae6193d774" "laya==0.4.1" "transformers==5.19.0" "huggingface-hub==2.2.0" "torch==2.11.0" pandas scikit-learn
npm ci --workspace @glucotwin/api
npm install --prefix services/api/scripts --no-save --package-lock=false --workspaces=false @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.4
curl.exe -fLsS "https://images.unsplash.com/photo-1565299624946-b28f40a0ae38?w=768" -o "$lab/pizza.jpg"
& $py services/prediction/download_meal_weights.py $lab
$env:LAYAMACRO_WEIGHTS = "$lab/Aquos06/LayaMacro/layamacro-laya.pt"
$env:MEAL_PREWARM = '1'
$service = (Resolve-Path services/prediction/meal_preview.py).Path
Push-Location $lab
& $py $service
# After Ctrl+C
Pop-Location
```

Starting in the lab directory lets the base models resolve local paths. Wait for Ready. For independent lazy loading omit MEAL_PREWARM. The serial Python worker caches each model and removes its temporary photo after inference, including on failure. Keep port 8790 private. Use HTTPS between app and API outside local testing.

In another terminal from the same repository root run the isolated demo and tests.

```powershell
$lab = Join-Path (Split-Path $PWD -Parent) 'meal-preview-lab'
node services/api/scripts/meal-photo-demo.mjs "$lab/pizza.jpg"
node --test services/api/test/meal-preview.test.mjs
Push-Location services/prediction
& "$lab/venv/Scripts/python.exe" -m unittest test_meal_preview
Pop-Location
Push-Location apps/mobile
flutter pub get
flutter test --no-pub
Pop-Location
```

The demo starts in-memory PGlite PostgreSQL on loopback port 55491, applies migrations and launches the Node API on 18787. It signs in as a temporary patient, tests an invalid image, estimates the [public pizza photo](https://images.unsplash.com/photo-1565299624946-b28f40a0ae38?w=768) before any history exists, checks the missing-history response, inserts synthetic history and compares full and half portions. It checks the only meal left is the future decoy and prints both trajectories. The API and database stop automatically. Photo SHA-256 was `7381c5842948bcd7d6b36c381470d76af322be10c5aeffaf46693c7769831d49`.

For the patient app keep Python running. Use the existing configured API or start a fresh local development database with Docker. Seed only a fresh development database.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d postgres
npm run db:migrate
npm run db:seed
npm run dev:api
```

From another terminal run `cd apps/mobile` and `flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8787` for an Android emulator. Use a device-accessible API URL for other targets. In Record → Add food, choose Estimate carbs from photo, check the whole portion, edit expected grams and tap Preview glucose. Manual Save uses only the existing manual fields. The normal seed lacks current model history.

## Contract and limits

* Patient-only routes accept base64 image JSON at `POST /api/meal-preview/estimate` and use only `confirmed_g` at `POST /api/meal-preview/forecast`. The app never queues these requests. Pending records block simulation.
* A single database snapshot anchors the meal at the signed-in patient's latest CGM/imported reading within five minutes. It requires a unique reading at each exact five-minute boundary, 288 completed intervals and a current row. Only records available by the boundary are used. Confirmed basal must cover each interval and be known at the boundary. There is no interpolation, prescribed basal fallback or automatic demo fallback.
* Completed intervals are half-open. Delivered doses are summed at administration. Announcements use planned eating time. Only eaten meals contribute consumed grams at actual eating time. Absent meal and dose events are assumed zero, so the simulation depends on complete logs. Preview a new meal only. Boundary meal or bolus conflicts are rejected.
* The unchanged adapter verifies source, checkpoint and metadata and uses saved scaling. The GRU receives 289 rows in repository order. Hovorka replays 72 completed intervals with 73 CGMs. Confirmed grams enter only the first future consumed-carbohydrate slot. The two-hour trajectory uses fixed parameters, 70 kg, five substeps, current basal, no bolus, no other food and no future CGM correction. Both validity masks are checked. No optimization runs.
* Flutter tests substitute the picker and HTTP responses. Standalone Node tests mock transport and storage. Python tests wrap the real simulator to inspect state and inputs. The isolated demo uses real HTTP, SQL and inference.


## Measured run, 14 December 2026

The pictured portion was 73.78263854980469 g with a reported 80% range of 39.48292541503906–112.16128540039062 g. This is a model estimate without a weighed reference. The synthetic history used 289 CGMs at 120 mg/dL, basal 1 U/h and zero prior meals and boluses. Both forecasts started at 18:31:17.670 UTC.

| Confirmed grams | Start | +30 min | +60 min | +120 min |
|---:|---:|---:|---:|---:|
| 73.78263854980469 | 120 | 129.86 | 151.84 | 204.00 |
| 36.891319274902344 | 120 | 124.24 | 134.67 | 160.81 |

Glucose values are mg/dL. A temporary wrapper around the real predict_from_state verified identical state, parameters and insulin tensors. The consumed column was the exact confirmed amount followed by 23 zeros. The only meal in the database after preview was the future decoy. A separate Flutter widget run supplied the public JPEG through a gallery stub and made actual HTTP requests to the local API using a test client. The half-portion trajectory matched at every point. Native camera hardware and real patient data were not tested.

The measured CPU run used the installed Python 3.14.4 and PyTorch 2.11.0 after the Python 3.12 environment install stalled. The upstream project declares Python 3.12. For the measured setup the unmodified upstream source was imported directly. All three downloaded weight hashes matched Hugging Face. The Laya loader warned of clamping a choice:11+ temperature and Transformers warned about SigLIP text token IDs. The nutrition path uses score questions and the vision encoder. Treat the range as an experimental model output.

To use the measured source setup instead of the 3.12 package install above, run these commands after creating the lab directory. Then use the same npm, photo, weights and service commands. In a new shell restore PYTHONPATH and use python for the Python tests.

```powershell
git clone https://github.com/Aquos06/LayaMacro.git "$lab/laya"
git -C "$lab/laya" checkout 396e1c470bd2d1db44b08da55b70b2ae6193d774
$py = 'python'
& $py -m pip install --target "$lab/deps" torch==2.11.0 pandas==3.0.2 scikit-learn==1.8.0 numpy==2.4.4 pillow==12.2.0 pyyaml==6.0.3 laya==0.4.1 transformers==5.19.0 huggingface-hub==2.2.0 tokenizers==0.23.3 pydantic==2.14.0 safetensors==0.8.0
$env:PYTHONPATH = "$lab/deps;$lab/laya/src"
$env:OMP_NUM_THREADS = '3'
```
