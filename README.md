# AI Interview Coach

A Next.js frontend and FastAPI backend for resume/role-grounded interview practice. Ollama generates the plan, assesses answers, and decides follow-ups. Questions are spoken with `edge-tts`; microphone recordings are transcribed on the backend with faster-whisper. Sessions, questions, answers, analysis, and traces are saved in a database.

**Run all commands below from the repository root**, the directory containing `package.json` and `backend/`. The main instructions use Windows PowerShell. No OpenAI API key, Supabase account, separate database server, or browser speech-recognition service is needed for the default local setup.

## 1. Install prerequisites

| Requirement | Version / purpose |
| --- | --- |
| [Python](https://www.python.org/downloads/) | Python 3.13 is the tested/recommended interpreter; backend metadata requires 3.11+ |
| [Node.js](https://nodejs.org/en/download) and npm | Node 24 is tested; Next.js requires Node **20.9 or newer** |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | Recommended Python project/dependency manager; a pip alternative is provided below |
| [Ollama](https://ollama.com/download) | Local model service on port 11434 |
| A modern browser | Microphone access, audio playback, and optional camera preview; use `localhost` or HTTPS |
| Internet for initial setup and question audio | Package/model downloads and Microsoft's online speech service used by `edge-tts` |

Check your tools after installation; reopen the terminal if an installer changed `PATH`:

```powershell
python --version
node --version
npm --version
uv --version
ollama --version
```

CPU operation is supported; a GPU is optional. The default Whisper configuration uses CPU/int8. The Ollama model is a multi-GB download, so allow sufficient disk space and RAM. Local model latency varies with hardware; the recorded qwen2.5:7b evaluation took approximately 58–127 seconds per answer assessment and follow-up decision.

faster-whisper uses PyAV, which bundles the FFmpeg libraries: a separate system FFmpeg installation is not required for this pipeline. Optional GPU setup has additional CUDA/cuDNN requirements; see the [faster-whisper requirements](https://github.com/SYSTRAN/faster-whisper#requirements).

## 2. Open the project and create configuration files

For this checkout:

```powershell
Set-Location 'C:\Users\Anchal Agarwal\Documents\AI_interviewer'
```

For another checkout, substitute its path. Copy the examples without overwriting existing configuration:

```powershell
if (-not (Test-Path 'backend/.env')) { Copy-Item 'backend/.env.example' 'backend/.env' }
if (-not (Test-Path '.env.local')) { Copy-Item '.env.example' '.env.local' }
```

The frontend reads **root `.env.local`**. The backend reads **`backend/.env`** when started with the command below. Environment variables already set in your shell take precedence over the backend env file.

Default `backend/.env`:

```dotenv
DATABASE_URL=sqlite:///./interview_coach.db
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:7b
TTS_VOICE=en-US-AriaNeural
WHISPER_MODEL=base
WHISPER_DEVICE=cpu
WHISPER_COMPUTE_TYPE=int8
APP_ENV=development
FRONTEND_ORIGINS=https://localhost:3000
OLLAMA_TIMEOUT=180
```

Root `.env.local`:

```dotenv
NEXT_PUBLIC_API_URL=https://localhost:8000
```

Credentials and private interview data require HTTPS in every mode. HTTPS session cookies are Secure, including in local development. Keep `APP_ENV=development` locally and use `production` when deploying. Use `localhost` consistently in browser/API URLs; mixing it with `127.0.0.1` can break cookie authentication. If you change the frontend port, update `FRONTEND_ORIGINS` to its exact origin. If you change the backend port, update `NEXT_PUBLIC_API_URL` and restart the frontend; this value is embedded during a production build.

## 3. Install backend and frontend dependencies

The Python project is **`backend/pyproject.toml`**, with a committed **`backend/uv.lock`**. There is no Python project at the repository root: pass `--project backend` when using uv from here.

```powershell
uv sync --project backend --locked --python 3.13
npm ci
```

uv creates `backend/.venv` and installs the backend package and its dependencies. Activation is unnecessary because the commands below use `uv run`. `npm ci` installs the exact frontend versions from `package-lock.json`.

### Alternative: standard Python venv and pip

Use this **instead of** `uv sync` if you prefer pip. First confirm that `python --version` selects the intended Python interpreter.

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install --upgrade pip
backend/.venv/Scripts/python.exe -m pip install -e ./backend
npm ci
```

`pip install -e ./backend` reads the new `pyproject.toml`. For the exported, pinned dependency set, use the following two install commands instead of the last pip command:

```powershell
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
backend/.venv/Scripts/python.exe -m pip install --no-deps -e ./backend
```

Do not alternate uv sync and manual pip additions in the same environment: an exact uv sync removes packages outside the selected project dependencies/extras.

## 4. Start Ollama and download the interview model

Open the Ollama desktop app. If no service is running, run `ollama serve` in a **separate terminal** and leave it open. Do not start a second service when the desktop app is already listening on port 11434.

In the setup terminal:

```powershell
ollama pull qwen2.5:7b
ollama list
Invoke-RestMethod 'http://localhost:11434/api/tags'
```

Confirm that `qwen2.5:7b` appears. To use another compatible instruction model, pull that model and set the exact same tag in `backend/.env` as `OLLAMA_MODEL`. The controller requires Ollama's [JSON-schema structured outputs](https://docs.ollama.com/capabilities/structured-outputs). No separate `ollama run` process is required; the backend calls the running service.

## 4a. Generate and trust the localhost TLS certificate

```powershell
npm run tls:setup
```

This creates `certificates/localhost.pem`, `localhost-key.pem`, and `localhost.cer` for localhost only. Files are gitignored and the certificate expires after 30 days. To renew, run `uv run --project backend --locked python backend/scripts/create_dev_cert.py --force` and trust the renewed certificate. The generator does not alter the OS/browser trust store.

On Windows, inspect and explicitly trust only this locally generated development certificate in your own user account:

```powershell
Get-PfxCertificate -FilePath 'certificates/localhost.cer' | Format-List Subject, Issuer, NotAfter, Thumbprint
Import-Certificate -FilePath 'certificates/localhost.cer' -CertStoreLocation Cert:\CurrentUser\Root
```

This trust-store change is a deliberate one-time user action; the application does not perform it. Reopen the browser if required. Other operating systems need their corresponding trust procedure. Public deployment requires properly issued certificates; never reuse these development keys there.

Passwords travel inside TLS and are stored as randomly salted PBKDF2-HMAC-SHA256 hashes with 600,000 iterations. They are not stored as plaintext or reversibly encrypted passwords. Browser DevTools can still show your local request body before TLS encryption; TLS protects network transport. The frontend blocks credential submissions over HTTP, and the API returns HTTP 426 for insecure credential/private-data requests. The certificate's private key is an ignored local development file, not a password-storage mechanism.

Stop the old HTTP frontend/backend before using the secure commands below. In particular, an existing `http://localhost:3000` dev server cannot become HTTPS simply by refreshing the page.

## 5. Start the backend — terminal A

From the repository root:

```powershell
uv run --project backend --locked python -m uvicorn app.main:app --app-dir backend --env-file backend/.env --host localhost --port 8000 --no-proxy-headers --ssl-certfile certificates/localhost.pem --ssl-keyfile certificates/localhost-key.pem --reload
```

With the pip alternative, use this equivalent command:

```powershell
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --env-file backend/.env --host localhost --port 8000 --no-proxy-headers --ssl-certfile certificates/localhost.pem --ssl-keyfile certificates/localhost-key.pem --reload
```

Alternatively, `npm run api:secure` starts the HTTPS development API using uv and reloads changes under `backend/app`. Leave the terminal running. Check the API from another terminal:

```powershell
Invoke-RestMethod 'https://localhost:8000/health'
```

Expect `status: ok` and `database: connected`. Interactive API docs are at [https://localhost:8000/docs](https://localhost:8000/docs). Protected API mutations need the session cookie and `X-CSRF-Token` from `/auth/me`; the frontend sends these automatically, while Swagger does not add that header for you. The health endpoint does **not** test Ollama, model weights, Whisper, or Microsoft's voice service; check those separately.

The updated planner also reports `outline_planner: source-bound-outline-v2`. If this field is absent, an older API process or a different checkout is still running; stop the old API terminal and restart from this repository before retrying. Merely refreshing the browser does not reload a backend that was started without reload enabled. `AI Engineer` is valid as a role-only input; a job description is optional and makes the skill targets more specific.

SQLite tables and additive local schema updates are created automatically on backend startup. With the supplied configuration and root working directory, data is stored at **`<repository>/interview_coach.db`**. No SQL installation, database creation command, seed data, or external storage service is required.

Always use the same working directory/database path across restarts. Older runs may have created `backend/interview_coach.db`; if saved sessions are missing, check which file the old run used. You can select an existing database with an absolute path, for example `DATABASE_URL="sqlite:///C:/path/to/AI_interviewer/interview_coach.db"`. Do not delete a database to fix a path or startup problem. Old ownerless prototype sessions are not automatically assigned to a new account.

## 6. Start the frontend — terminal B

Open another terminal in the repository root:

```powershell
npm run dev
```

Keep terminal A and Ollama running. Open **[https://localhost:3000](https://localhost:3000)**. The dev launcher uses your generated TLS certificate; stop the old HTTP dev process before switching. Plain HTTP sign-in is intentionally blocked. If port 3000 is occupied, stop the conflicting process or deliberately choose a new port and update `FRONTEND_ORIGINS`; do not silently use an unmatched origin.

## 7. Complete your first interview

1. Create an account with an email and a password of at least 10 characters. There are no seeded credentials and no email-confirmation step.
2. Enter a role and job description/topic. Optionally upload a text-based PDF, DOCX, or TXT resume (maximum 5 MB); scanned-image OCR is not implemented.
3. Check the storage-consent box, then build the interview plan.
4. Review the skill targets, source passages, questions, and rubric. Approve the plan to begin.
5. Allow audio playback, or press **Hear the question** if the browser blocks autoplay. Question text is sent to Microsoft's online voice service through `edge-tts`.
6. Press **Speak your answer**, allow microphone access, speak, then press **Stop recording**. The browser captures audio only; faster-whisper on the backend performs recognition. Recordings stop below three minutes and must fit within 15 MB.
7. Review/correct the transcript, then submit it. Typed answers also work. The controller assesses role-skill evidence and decides a follow-up or next skill.
8. Review/download the final report, inspect your practice patterns, or delete the session. Saved sessions remain available in the account's history after restarting the app. Camera preview is optional and does not analyze or record video.

### Whisper's first use

The first spoken answer downloads the `base` Whisper model from Hugging Face and loads it into the backend. Allow time for that download; it is separate from `ollama pull`. To preload the example's default model before an interview:

```powershell
uv run --project backend --locked python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8'); print('Whisper base model is ready')"
```

With pip, replace the `uv run --project backend --locked python` prefix with `backend/.venv/Scripts/python.exe`. If you change `WHISPER_MODEL`, download that model instead. For offline transcription, set `WHISPER_MODEL` to a downloaded faster-whisper model directory. Ollama inference and cached Whisper transcription can run locally, but `edge-tts` question audio still needs internet access. Hosted model APIs are not used for interview reasoning.

## Validation commands

From the root, after dependency installation:

```powershell
uv run --project backend --locked python -m unittest discover -s backend/tests -v
npm run build
npm run typecheck
npm test
```

For browser-level signup/login regression tests, generate the certificate first, then run `npm run test:e2e`. Windows uses installed Microsoft Edge; other systems require `npx playwright install chromium`. The tests start isolated HTTPS servers on ports 3443/8443 and use a separate database/build directory; they do not use your accounts. Self-signed certificate checks are relaxed only inside this isolated browser test. Set `COACH_TEST_PYTHON` if your backend interpreter is not in `backend/.venv`; for example use the full Python executable path.

The backend tests use a disposable SQLite database and mocked AI/speech services; they do not need Ollama or Whisper weights. The build/typecheck commands validate the frontend without requiring the API to run.

For a **real Ollama evaluation**, start Ollama, pull the configured model, and run:

```powershell
uv run --project backend --locked python backend/evals/run_eval.py
```

This runner reads `backend/.env` and writes `backend/evals/results.json`. It does not need a running FastAPI server. It can take several minutes and overwrites the results file; use `--output backend/evals/my-results.json` to retain a separate run. Three authored cases are smoke evaluation, not a general accuracy claim. See [the plan audit](docs/PLAN_AUDIT.md) for recorded results and remaining product gaps.

## Build and run without development reload

Set the frontend API URL before building. In terminal A, run the same backend command from step 5 **without `--reload`**. In terminal B:

```powershell
npm run build
npm start
```

`npm start` serves the local build over HTTPS using the generated certificate. It is not an initial setup command: it needs the completed build and certificate files. This is a local execution path, not a production deployment procedure. For HTTPS deployment, set `APP_ENV=production`, configure exact frontend origins and the API URL, and use same-site hosting/reverse proxying for cookie authentication. Production encryption, retention, email recovery and recruiter access require further work; see [the audit](docs/PLAN_AUDIT.md).

## Optional PostgreSQL configuration

SQLite is sufficient to run locally. To use an existing PostgreSQL server/database:

```powershell
uv sync --project backend --locked --extra postgres
```

Set `DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE` in `backend/.env`, URL-encoding special characters in credentials. Create the database/user separately and grant table-creation access; this application creates its tables, not the PostgreSQL database or user. Restart the API. Continue adding `--extra postgres` to `uv run`/`uv sync` commands so exact sync retains that optional driver. With pip, install the extra using `pip install -e "./backend[postgres]"` through your virtual environment's Python. This does not migrate data from SQLite.

## Troubleshooting

| Symptom | Check / fix |
| --- | --- |
| `No pyproject.toml found` | Run from the root with `--project backend`, or install with `pip install -e ./backend`. The Python project is not the frontend root. |
| `No module named uvicorn`, `dotenv`, `edge_tts`, or `faster_whisper` | Install the project dependencies; use `uv run --project backend ...` or the explicit backend venv Python, not an unrelated global interpreter. |
| `Could not import app.main` | Use the documented root command with `--app-dir backend`; the root `app/` directory is the frontend. |
| uv fails resolving/downloads | Verify access to PyPI/files.pythonhosted.org and your proxy/certificate settings. Do not use `--locked` after manually changing dependency metadata until the lockfile has been updated. |
| PowerShell blocks `npm.ps1` | Use `npm.cmd ci` / `npm.cmd run dev -- --port 3000`. The documented uv/pip commands do not require activating a PowerShell script. |
| Model connection error or HTTP 503 | Check `ollama list`, `/api/tags`, matching `OLLAMA_MODEL`, and Ollama's port. A failed answer assessment remains saved; use the UI's retry control. Large models can be slow; adjust `OLLAMA_TIMEOUT` if appropriate. |
| Outline HTTP 503 despite a reachable model | The UI now shows the specific provider/validation error. Source IDs are constrained in the generation schema; skill/question IDs are assigned by the application. Restart the API after updating, reopen the saved session, and use **Retry saved outline**. Failed attempts retain the original context and record a redacted `outline_failed` event. |
| Sign-in/network/CORS/CSRF errors | Use `https://localhost:3000`, HTTPS URLs, trusted local certificate, exact `FRONTEND_ORIGINS`, and `NEXT_PUBLIC_API_URL=https://localhost:8000`. Restart services after configuration changes. Cookies must be enabled. |
| Signup sends GET or displays HTTP 426 | Stop the old HTTP app, run the HTTPS commands, and refresh/rebuild the frontend. Signup/login forms explicitly use POST; GET `/auth/me` and `/sessions` are normal session/history checks. The client refuses credential redirects and plaintext transport. |
| Signup returns HTTP 422 | Use a valid email address and a password of 10–200 characters. The form shows field-specific errors; validation errors are not database failures. Restart/reload the frontend after updating, or rebuild and restart if using `npm start`. |
| Too many sign-in attempts | Login/signup is limited to 15 attempts per 15-minute bucket; wait before retrying. |
| No spoken question | Confirm internet access for `edge-tts`, browser playback permission, a valid `TTS_VOICE`, and the active question. Retry Hear the question. |
| Transcription unavailable | First-use model download needs Hugging Face access. Check Whisper configuration and compatible native wheels. Use CPU/int8 unless GPU prerequisites are installed. Silence/invalid audio can require a new recording. |
| Windows native-library `DLL load failed` error | Check the native speech package's installation guidance and the Microsoft Visual C++ x64 runtime. GPU configurations additionally need matching CUDA/cuDNN libraries; the default CPU mode does not. |
| No microphone/camera permission prompt | Use localhost or HTTPS, check the browser's site permissions, and make sure another app is not holding the device. Text input remains available. |
| History disappears after restart | Check `DATABASE_URL` and working directory; root and backend-relative SQLite files are different databases. Sign into the original account. |

## Project layout and dependency maintenance

```text
app/                       Next.js UI; legacy API routes return 410
backend/pyproject.toml     Python package metadata and direct dependencies
backend/uv.lock            Resolved Python dependencies
backend/requirements.txt   Pinned pip export of the default dependency set
backend/app/               FastAPI API, controller, authentication, speech
backend/tests/             Application tests
backend/evals/             Live-model evaluation and recorded results
package.json              Frontend dependencies and scripts
package-lock.json         Locked frontend dependencies
docs/PLAN_AUDIT.md         Design decisions and plan comparison
```

Update Python dependencies in `backend/pyproject.toml`, then regenerate the lock and pip export together:

```powershell
uv lock --project backend
uv export --project backend --locked --no-dev --no-emit-project --no-hashes --format requirements-txt --output-file backend/requirements.txt
```

The export excludes optional PostgreSQL dependencies. GitHub Actions checks backend installation/tests and frontend build/typecheck/audit. [Backend architecture and API details](backend/README.md) describe workflow and access-control behavior.

### Setup checks performed

The backend project was installed into a separate clean Python 3.13 environment. Its package metadata and all required imports, including both speech engines, were verified; the dependency compatibility check and all 30 backend tests passed. The documented Uvicorn entry point started successfully, created an isolated SQLite database, and returned a healthy response. Frontend build and TypeScript checks passed, and the local Ollama service reported the configured `qwen2.5:7b` model installed. Existing interview databases were not used by these checks. A fresh microphone recording, Whisper weight download, and live Microsoft speech request were not repeated for this documentation update.

For the subsequent signup/HTTPS correction, all **35 backend tests**, **7 frontend checks**, and **2 real-browser tests** passed, along with the build/typecheck. The browser test confirmed POST-only signup/login, successful account creation and login, Secure/HttpOnly cookies, no password query parameters, and disabled native submission without JavaScript. A separate local API check negotiated **TLS 1.3 with certificate and hostname validation**, returned 200 for signup, and verified the stored salted hash. Test accounts and databases were isolated from existing interviews. The generated certificate has not been installed into your OS trust store by these checks.
