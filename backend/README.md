# Interview Coach

FastAPI owns authentication, interview state, source evidence, question/answer records, model analysis and redacted traces. Next.js calls it directly with a revocable HttpOnly cookie and CSRF token. All legacy Next.js AI/document routes return HTTP 410.

## Run

From the repository root (PowerShell):

```powershell
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --env-file backend/.env --port 8000
npm run dev
```

For a fresh checkout, install `backend/requirements.txt` in a virtual environment and run `npm ci`. Copy `backend/.env.example` to `backend/.env` first. The API defaults to a SQLite database relative to its working directory; keep that working directory consistent. Existing databases receive additive schema migrations; old ownerless sessions remain inaccessible rather than being assigned to a new user. Set `DATABASE_URL` to PostgreSQL and install its driver for a shared database.

The installed local model is `qwen2.5:7b`; start Ollama and use `OLLAMA_MODEL` to change it. The controller calls `/api/chat` with a JSON schema, validates returned objects and exact transcript quotes, and records token counts/latency. It retries model transport/schema failures once. A model outage saves an `evaluation_pending` checkpoint, returns 503, and supports explicit retry; it never substitutes a heuristic assessment.

## Interview state and typed tools

`setup -> outline_review -> ready -> interviewing -> evaluation_pending -> interviewing -> complete`.

The model extracts source-linked role skills and drafts one question per skill. The candidate reviews question wording and the four-part rubric before approval. A session-scoped tool object provides `get_role_requirements`, `get_resume_evidence`, and `get_session_state`; the controller's `submit_answer_feedback` and `select_follow_up` functions have validated typed outputs. These tools never expose another session, files, SQL, permissions or arbitrary network operations to the model.

For each answer, the controller sees the target skill, retrieved role/resume evidence, prior answers and skill coverage. It assesses relevance, structure, specificity and evidence, then makes a separate reflection decision: probe the missing skill evidence, redirect an off-topic response, or move to an uncovered skill. A strong model assessment advances to the next skill; an off-topic assessment marks a redirect. The application enforces one follow-up per primary question, approved question IDs, active-question checks, persisted checkpoints, idempotent re-submission and version checks against competing evaluation commits.

## Authentication and access

Passwords use salted PBKDF2-SHA256 with 600,000 rounds; old hashes upgrade at login. Random opaque sessions expire after eight hours and are stored as hashes. Browser clients receive an HttpOnly, SameSite=Lax cookie, never an access token in localStorage. The browser retrieves an in-memory CSRF token from `/auth/me` and sends it on mutations. Explicit origin allowlists protect login and other mutations. Logout revokes the server record. Ownership is checked for session, question, audio, trace, report, deletion and aggregate routes. Invalid, expired, tampered and revoked sessions are rejected. Login/signup attempts are limited by hashed IP and email buckets (15 requests per 15-minute bucket).

Set `APP_ENV=production` to enable Secure cookies, deploy behind HTTPS, and configure `FRONTEND_ORIGINS` to the exact frontend origin. Same-site frontend/API hosting is required for this cookie policy; use a same-origin reverse proxy in production. Proxy IP handling and rate-limit thresholds must be configured for the actual host. This account system does not verify email ownership or implement password-reset email. No public deployment is configured or certified by the tests.

## Spoken answers

Questions are synthesized on the backend with edge-tts; question text goes to Microsoft's online speech service. Answers use getUserMedia/MediaRecorder for capture only and faster-whisper on the server for transcription. There are no browser recognition/synthesis APIs. Audio is processed in memory and discarded. Segment timestamps are retained with submitted transcripts. Editing the draft clears timestamp associations, since the edited text can no longer be assumed to match the original audio.

`WHISPER_MODEL=base`, `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE_TYPE=int8` are the defaults. First use downloads Whisper weights; a local model directory can be supplied for offline use. `TTS_VOICE` selects the Edge voice. Recordings are capped below three minutes. Silence, invalid recording, unavailable speech engines and blocked playback return actionable errors; transcripts are shown for correction before submission. Camera is a local optional preview only, with no automated visual analysis or recruiter visual scoring.

## API flow

1. `POST /auth/signup` or `/auth/login`; `GET /auth/me` restores cookie login; `POST /auth/logout` revokes it.
2. `POST /sessions` stores supplied context; `POST /sessions/{id}/outline` generates a skill-linked plan.
3. `POST /sessions/{id}/questions` approves edited wording; `POST /sessions/{id}/next` selects or resumes the active question.
4. `POST /questions/{id}/speech` produces MP3; `/transcribe` receives recorded audio and returns text/timestamps.
5. `POST /questions/{id}/answers` checkpoints the answer, evaluates it and decides a follow-up. `/sessions/{id}/retry` resumes failed evaluation.
6. `GET /sessions` lists the signed-in user's history; `GET /sessions/{id}` returns the persisted state/report for display and download.
7. `PATCH /questions/{id}/answer` corrects a submitted transcript and regenerates its analysis. It refuses to overwrite a parent whose follow-up was answered, preserving the recorded interview sequence.
8. `GET /sessions/{id}/evidence-report` groups job-related evidence by skill. This owner-only review is not a recruiter invitation/organization system. `GET /patterns` aggregates retained rubric gaps and skill practice, without hiring predictions.
9. `DELETE /sessions/{id}` removes questions, answers, analysis and traces.

## Verification and limitations

Run `backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -v`, `npm run typecheck`, and `npm run build` from the repository root. Controller tests use explicit model doubles and do not measure model quality.

`backend/.venv/Scripts/python.exe backend/evals/run_eval.py` runs the real local model and writes `backend/evals/results.json`. It reports decision agreement, exact quote validation, token counts, latency and errors; the original failing run is retained in `baseline-results.json`. These three authored cases are smoke evaluation only. Independent feedback usefulness ratings, measured transcription accuracy across accents, deployment load testing, camera coaching validation, recruiter workflows, encryption at rest and automated retention remain distinct requirements. See `docs/PLAN_AUDIT.md` for the source plan comparison and implementation decisions.
