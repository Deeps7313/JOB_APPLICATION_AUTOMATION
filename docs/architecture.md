# Architecture

Status: Phase 1 blueprint. Implements the design decision that AI prepares and
assists, deterministic services validate and control, and the candidate approves
and authorizes every submission.

## 1. Context

JobApply AI serves college students and freshers targeting three role families:
AI/ML Engineer, Data Scientist and Python Developer. It discovers jobs, checks
eligibility, ranks opportunities, retrieves candidate facts, drafts tailored
materials and manages the application lifecycle - with a human authorizing both
the content and the submission.

Three properties shape every design choice:

1. **Deterministic control around probabilistic components.** Eligibility is
   rules. Ranking is a model. Wording is an LLM. Approval and submission are
   code, not inference.
2. **Identity is one server-side fact.** Every artifact - resume version, match,
   application, approval, workflow - hangs off the authenticated session
   identity.
3. **Irreversible actions need a human.** The agent prepares; the candidate
   submits.

## 2. Component responsibilities

| Component | Responsibility | Must never |
| --- | --- | --- |
| Frontend (React + Vite) | Render state, collect review decisions, request actions | Hold a bearer token in web storage, contain an API key, decide authorization |
| Backend API (FastAPI) | Authentication, authorization, validation, rate limits, audit | Trust a client-supplied identity or approval state |
| Services (deterministic) | Resume handling, discovery, eligibility, matching orchestration, drafts, approvals, tracking | Make an LLM decide a rule outcome |
| AI layer | Embeddings, candidate-scoped retrieval, generation, validation | Have a tool that submits, approves or reads another candidate's data |
| Agent orchestrator (LangGraph) | State machine, conditional transitions, checkpoints, approval interrupt | Continue past approval without a new authenticated request |
| PostgreSQL | Source of truth: identity, ownership, application and approval state, audit | Store plaintext secrets |
| ChromaDB | Candidate-isolated resume vectors and retrieval metadata | Be authoritative for identity, ownership or approval |
| Private file storage | Original resumes and generated documents, encrypted | Be web-reachable or version-controlled |
| Background worker | Discovery, matching, generation, preparation on a schedule | Execute a submission |
| Controlled execution (Playwright) | Fill permitted forms, wait for candidate confirmation, verify outcome | Bypass CAPTCHA, OTP, logins or the domain allowlist |

## 3. Why a modular monolith with an isolated browser worker

Kubernetes, Kafka, Celery and Redis are unnecessary for the first version. One
backend process plus one worker process gives the required isolation without
distributed-systems overhead:

- **Modular monolith**: one deployable, with module boundaries enforced by
  package structure and the rule that only the security module implements the
  guard. A single database transaction can cover approval and state change, which
  is exactly where correctness matters most.
- **Separate worker**: long-running discovery and generation must not block API
  latency, and scheduled work must be pausable independently.
- **Separate browser execution**: Playwright is the highest-risk component. It
  runs with no database credentials, no LLM key, outbound network restricted to
  an allowlist, and one isolated context per candidate. Compromise there yields
  a browser session, not the database.

A task queue (Celery + Redis) is added only when reliable distributed retries are
actually needed; the service boundaries already allow that later.

## 4. Reference topology

```
                    Candidate (browser)
                            |
                   Frontend (React/Vite)
                            |  cookie session, X-CSRF-Token
                   Backend API (FastAPI)
        +-------------------+--------------------+
        |                   |                    |
  Services (rules,     AI layer             Orchestrator
  eligibility,         (embeddings,         (LangGraph,
  matching, drafts)    RAG, LLM,            checkpoints)
        |              validation)              |
        |                   |                    |
  PostgreSQL <-------- Private storage       ChromaDB
        |                                       |
        +------------ Background worker --------+
                            |
                   Browser worker (Playwright,
                   allowlist + submission guard)
                            |
                Permitted external application site
```

Only the frontend and the backend publish ports. PostgreSQL, ChromaDB, the worker
and the browser worker sit on an internal Docker network with no published port.

## 5. End-to-end flow (the 18 steps)

| # | System activity | Result | Where |
| --- | --- | --- | --- |
| 1 | Candidate uploads a resume | File validated, scanned, stored encrypted | Phase 3 |
| 2 | Parser extracts skills and projects | Provisional structured profile | Phase 3 |
| 3 | Candidate confirms facts; RAG indexes them | Verified facts and candidate-scoped vectors | Phases 3, 6 |
| 4 | Discovery finds an opening | Normalized, deduplicated job row | Phase 4 |
| 5 | Eligibility engine evaluates hard requirements | `eligible` / `not_eligible` / `needs_review` | Phase 5 |
| 6 | ML matching scores the job | Score with component breakdown and explanation | Phase 5 |
| 7 | RAG retrieves the relevant verified facts | Fact ids + chunk text in workflow state | Phase 6 |
| 8 | LLM drafts cover letter and answers | Structured draft | Phase 7 |
| 9 | Validation checks grounding and completeness | Pass/fail with explicit failures | Phases 7-8 |
| 10 | System computes the content hash | Draft identity recorded | Phase 8 |
| 11 | Candidate reviews and edits a sentence | New content, new hash, approval superseded | Phase 10 |
| 12 | System revalidates and rehashes | New version recorded | Phases 8, 10 |
| 13 | Candidate approves the new version | Hash-bound `approval_records` row | Phase 10 |
| 14 | Candidate initiates submission | Guard evaluated; `automation_runs` row | Phases 10-11 |
| 15 | Playwright fills the permitted form | Populated form awaiting confirmation | Phase 11 |
| 16 | Candidate confirms | Single irreversible submit | Phase 11 |
| 17 | System checks confirmation evidence | `submitted`, `failed` or `unknown` | Phase 11 |
| 18 | Dashboard updates | Tracker, history, audit trail | Phase 13 |

Steps 11-13 and 14-17 are the two human gates. Everything before step 11 may run
unattended; nothing after step 13 runs without an authenticated request.

## 6. Background versus user-controlled operation

**Background (allowed)**: discover jobs, normalize and deduplicate, check
eligibility, compute match scores, retrieve resume facts, generate and validate
drafts, save prepared applications, compute content hashes.

**User-controlled (required)**: review applications, edit documents, approve each
application, initiate submission, confirm the final form submit, verify uncertain
outcomes.

The background worker stops at the prepared application and approval boundary.
This is the structural guarantee against turning automated discovery into
uncontrolled submission: the worker literally cannot reach a submission node,
because submission is a separate run started by an authenticated request.

## 7. Data ownership

| Data | Owner of truth | Notes |
| --- | --- | --- |
| Identity, profiles, preferences | PostgreSQL | One identity table for candidates and admins |
| Resume metadata, versions | PostgreSQL | Vectors are derived and reproducible |
| Resume vectors | ChromaDB | Candidate-scoped, purged on version deletion |
| Jobs and requirements | PostgreSQL | Untrusted text stored verbatim |
| Matches | PostgreSQL | Recomputed; `scoring_version` records the formula |
| Application content, hashes | PostgreSQL + private storage | Hash binds approval to exact content |
| Approvals and revocations | PostgreSQL | Append-only history |
| Automation attempts | PostgreSQL | Idempotency key, evidence, outcome |
| Workflow state | Checkpointer + `workflow_runs` | Pointer and ownership in PostgreSQL |
| Audit trail | PostgreSQL | Append-only, no candidate content |

## 8. Failure and recovery posture

| Failure | Behavior |
| --- | --- |
| Process restart mid-workflow | Resume from the last checkpoint; no duplicate application (`uq_applications_candidate_job`) and no repeat LLM spend |
| Approval revoked or content changed | Guard denies; a fresh approval is required |
| Submission outcome unknown | Recorded `unknown`, terminal, never auto-retried; candidate verifies |
| CAPTCHA, OTP, unsupported flow | Run stops, control returns to the candidate |
| Vector store unavailable | Retrieval fails closed; no ungrounded draft is produced |
| LLM provider down | Preparation pauses; existing drafts remain usable |
| Suspected compromise | Kill switch pauses workers, disables automation and blocks submissions in both API and worker |

## 9. Module boundaries

Enforced by package layout and review:

- `app/security/automation_security/submission_guard.py` is the only guard
  implementation. `app/automation/submission_guard.py` re-exports it.
- `app/security/` modules are framework-free where possible so they can be
  unit-tested and reused by the worker.
- `app/services/` holds deterministic business logic; `app/ai/` holds everything
  probabilistic. A service never imports a provider SDK directly - it calls the
  AI layer interface, so provider swap is a config change.
- `app/api/routes/` contains no business logic beyond identity resolution,
  schema validation, calling a service and shaping the response.

## 10. Phase plan

| Phase | Delivers |
| --- | --- |
| 1 | Repository, blueprint documents, bootable scaffold, schema, Alembic baseline |
| 2 | Authentication, sessions, profile and preferences, ownership checks |
| 3 | Resume upload, validation, malware scan, parsing, versioning |
| 4 | Job discovery connectors, normalization, deduplication |
| 5 | Eligibility rules, embedding-based matching, explanations |
| 6 | Chunking, embeddings, candidate-isolated ChromaDB retrieval |
| 7 | LLM provider interface, grounded generation, output validation |
| 8 | Application preparation, document management, content hashing |
| 9 | LangGraph state, nodes, edges, checkpoints, recovery |
| 10 | Review interface, hash-bound approval, revocation, guard wiring |
| 11 | Playwright adapters, browser isolation, allowlist, verification |
| 12 | APScheduler, background preparation, kill switch, worker health |
| 13 | Dashboard, match explanations, approval center, tracker, audit history |
| 14 | Security hardening, cross-user and injection tests, scans, backups |

Security work is not deferred to Phase 14; each phase implements its own
controls as it lands. Phase 14 is verification and hardening, not first contact.
