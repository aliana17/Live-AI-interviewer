# AI Interview Coach: plan validation and implementation decisions

Reviewed on 18 December 2026 against the live [AI Interview Coach plan](https://chatgpt.com/space/page_b8f82d4b97f48191ac614863874fb0b4), sequence 8, found under the supplied My Plans link. The Page is a design source, not an instruction overriding the user's request. Subsequent user decisions explicitly replace the suggested OpenAI/Next API/Supabase stack with Ollama, FastAPI, database persistence, edge-tts and backend speech recognition.

## Findings and corrections

The previous controller chose from database rows without meaningful role coverage and asked generic outcome questions. The revised controller extracts assessable role requirements and source-linked outline questions, records reviewed approval, assesses answers against four visible rubric criteria, then makes a separate bounded follow-up decision using the latest answer, missing skill evidence, retrieved context and prior answered questions. The next approved question is chosen with skill coverage available to the model. The application caps follow-ups at one per primary question, as required in the plan.

The model does not expose private reasoning chains. Its observable reassessment is a structured analysis and an action/reason code, which are sufficient to explain and evaluate the decision. Neither the model nor its tools control ownership, consent, data deletion, rubric schema or session transitions.

The previous signed bearer token had a public default secret, no database revocation and no server logout; browser storage also retained sensitive cross-login state. Authentication now uses random opaque sessions with only token hashes stored in the database, password hashing at 600,000 PBKDF2 rounds, an eight-hour expiry, HttpOnly cookies, CSRF checks, exact origin allowlisting, persistent login attempt buckets and server-side revocation. The browser stores neither authentication tokens nor interview data in localStorage and deletes old prototype remnants on startup. Session, question, speech, aggregate, trace and report access is checked against the authenticated owner. Legacy unauthenticated Next.js AI endpoints return 410 instead of bypassing the backend.

Live evaluation exposed timeouts and model-paraphrased quotations. The configured generation budget was adjusted for the available local qwen2.5:7b model. Instead of asking the model to reproduce quotations, the model selects numbered answer passages. The application validates those IDs and copies original transcript spans. This guarantees quoted text comes from the answer; it does not prove that the model's interpretation is correct, so the transcript and rubric remain visible for human review. Failed runs are retained in the evaluation folder rather than removed from the evidence.

## Requirement comparison

| Plan requirement | Current implementation / evidence | Status |
| --- | --- | --- |
| Resume and role/topic input | PDF/DOCX/TXT extraction in FastAPI, optional resume, role/topic form | Implemented; scanned-image OCR is not provided |
| Grounded role requirement extraction | Typed Plan, Requirement and PlannedQuestion schemas, source passage IDs, source validation and coverage validation | Implemented; source entailment still needs human evaluation |
| Reviewed outline before interview | Separate outline_review and ready states; editable wording retains each skill association | Implemented |
| Visible rubric | Relevance, structure, specificity and evidence; per-criterion assessment, transcript passage and suggestion | Implemented |
| Adaptive answer-based follow-ups | Two model stages: answer analysis followed by reflection; target skill, prior answers and remaining coverage provided | Implemented; no automated hiring decision |
| Narrow typed tools | Session-scoped resume/role retrieval, session state, typed feedback and follow-up decisions; no SQL/file-access tool | Implemented as a bounded application-orchestrated controller |
| State and permissions outside the model | Active-question/state checks, one-follow-up cap, owner authorization and approved-ID checks | Implemented |
| Durable interruption/failure recovery | Answer saved before evaluation; evaluation_pending state; retry endpoint; current question resumes; conditional versions prevent duplicate evaluation commits | Implemented and integration-tested |
| Duplicate submission handling | Same transcript returns prior evaluation; conflicting duplicate is rejected | Implemented |
| Spoken interview | edge-tts question audio; MediaRecorder capture; faster-whisper server transcription; timestamps included in saved answers | Implemented; record-then-transcribe rather than streaming partial text |
| Transcript correction | Editable draft clears stale timestamps. Submitted correction endpoint invalidates/recomputes analysis, with a redacted human-correction event | Implemented API and UI, with protected parent/follow-up history |
| Summary, download, later retrieval, deletion | Authenticated history in UI; database session GET; rubric/evidence report grouped by skill; JSON download; deletion includes traces | Implemented |
| Monitoring and traces | Model task/status/attempt, timing, token counts, tool/source IDs, action/reason codes, transitions, correction lengths; excludes raw answers/documents and free-text model rationale | Implemented; hosting metrics/export remain operational work |
| Pattern exploration | Owner-scoped rubric gaps and skill-practice counts from evaluated answers | Implemented as descriptive aggregates, not validated predictive modeling |
| Authentication and access boundaries | Revocable cookies, CSRF/origin checks, expiry, ownership and account isolation tests | Implemented for local accounts; email verification/reset and enterprise identity are not supplied |
| Recruiter workflow | Role-based skill targets and owner-only evidence report are available | Partial: recruiter organizations, candidate invitations/consent sharing, and separate reviewer grants are not implemented; the plan recommends deferring this phase |
| Camera coaching | Optional local camera preview with accurate disclosure and media shutdown | Partial: no MediaPipe posture/face landmark analysis; preview is not described as automated coaching |
| Encryption, retention and access | Account isolation, revocable sessions, deletion, in-memory recording processing; Secure cookies under APP_ENV=production | Partial: encrypted database/backups, automatic retention and host TLS must be configured/implemented before sensitive production use |
| Evaluation examples and measured results | 30 automated contract/integration tests; live Ollama case runner, baseline failures, retries, timings and token counts | Implemented evaluation foundation; three examples cannot establish overall quality |
| Pilot across roles, accents and accessibility needs | Keyboard text input remains available; editable transcripts and optional media | Requires a real consenting-user pilot; no pilot or independent usefulness/transcription accuracy claims are made |

## Files and decisions

- `backend/app/agent.py`: typed schemas, source retrieval, schema-constrained Ollama transport, role-grounded analysis, separate reflection and approved question selection. One controller follows the plan's explicit recommendation; adding multiple agents would not make the workflow more reliable.
- `backend/app/main.py`: database models, additive local migration, workflow transitions, approval, durable answer checkpoints, retry/correction APIs, authorization boundary, history, reports and deletion. The database is both an evidence store and checkpoint; its ordering does not replace model selection.
- `backend/app/security.py`: opaque-session lifecycle, salted password hashing, credential checks, login attempt buckets, CSRF token issuance and logout revocation. No shared signing secret is needed for opaque sessions.
- `app/page.tsx`: authenticated cookie requests, in-memory CSRF token, restoration from server history, skill-target review, error/retry controls, transcript recording/review, source-linked report, download and explicit deletion. Starting a new practice no longer deletes the old session.
- `app/api/*/route.ts`: retired old providers to remove duplicate unauthenticated AI paths and unused PDF/DOCX JavaScript dependencies.
- `backend/tests`: access and workflow regression tests plus mocked speech endpoint contracts. These tests verify application invariants; they do not measure model intelligence.
- `backend/evals`: real local-model runner and retained failure/success measurements. API charges are zero for the local model; hardware/energy cost is explicitly unmeasured.
- `package.json` and lockfile: updated the vulnerable Next.js/React dependency stack, added a reproducible lockfile and a typecheck command.

## Verification scope

Use the test command and live evaluation command in `backend/README.md`. Test records use a disposable SQLite database and never the user's saved interviews. Model and speech engines are mocked in application integration tests. Live Ollama results are separate and preserve errors rather than converting outages into fallback successes. The evidence-validity metric means selected spans exist in the transcript, not that the feedback is fair or useful. Decision agreement is against hand-authored expected actions and needs a larger independent set.

Authentication behavior follows the relevant [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html). Schema-constrained Ollama requests follow [Ollama's structured-output interface](https://github.com/ollama/ollama/blob/main/docs/capabilities/structured-outputs.mdx). Deployment remains a separate activity: no public release, email delivery, production secret/service configuration, encryption certification, organization access or representative user pilot was performed in this task.

## Local verification recorded for this change

- Backend suite: 30 tests passed. Coverage includes typed tool/source validation, strong/incomplete/off-topic control paths using model doubles, persistence/retry/idempotency, corrected transcript analysis, rubric reports, saved timestamps, deletion of traces and dependent records, ownership checks, cookie/CSRF/origin handling, expiry/revocation, password hashing, throttling and consent recording.
- Frontend: production build and TypeScript check passed on Next.js 16.5.3 and React 19.3.1.
- Dependency install audit: zero reported vulnerabilities after upgrading the legacy dependency stack. The lockfile records the versions used.
- Initial live local-model runs: recorded transport timeouts, paraphrased quote rejection, and a strong-answer/extra-follow-up inconsistency. These failures led to bounded request context, evidence-ID selection and an explicit strong-assessment-to-next-skill rule. Files in `backend/evals/` retain these runs; final live results are separate from mocked application tests.
- Voice pipeline in this change: endpoint contracts were tested with speech engines mocked. A real microphone recording and fresh transcription accuracy benchmark were not performed here.

The application now requires explicit storage consent when creating a session and records its timestamp. This does not constitute a recruiter candidate-sharing consent workflow. The frontend displays the role source passage, target skill, rubric evidence and suggestions, and retrieves prior sessions from the server after sign-in. GitHub Actions now builds/type-checks the frontend, runs backend tests and audits npm dependencies on pushes and pull requests; the hosted CI run itself has not been triggered from this local task.

## Final live Ollama result

Model: `qwen2.5:7b`. Mode: `live_ollama`.

| Case | Assessment | Workflow action | Reason | End-to-end analysis + reflection |
| --- | --- | --- | --- | --- |
| strong_answer | strong | next_question | sufficient_evidence | 127.1 seconds |
| incomplete_answer | incomplete | ask_followup | probe_depth | 62.3 seconds |
| off_topic_answer | off_topic | ask_followup | redirect | 58.5 seconds |

All 3 authored action expectations passed; all selected evidence IDs resolved to original transcript text. The model and application policy together produce these decisions. This is a smoke evaluation of the controller on three inputs, not a representative benchmark or human feedback-usefulness study. Local latency is currently too high for a fluid real-time interview; smaller/faster models or different hardware need measured evaluation before claiming low latency. Token counts, per-call timing and prior failures remain in the JSON reports.
