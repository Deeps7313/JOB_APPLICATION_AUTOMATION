# Workflow Design (LangGraph)

Status: blueprint. Phase 9 implements `backend/app/agents/`. Phase 1 fixes the
state shape, node boundaries and interrupt placement so later code has one
contract to satisfy.

The graph coordinates deterministic services. It does not let an LLM choose the
next step: every transition is a typed predicate over state.

## 1. Two execution boundaries, not one run

The architecture diagram is logical. In the implementation, preparation and
submission are **separate, resumable runs**:

- Run A - preparation: `discover_jobs` through `request_approval`. Runs in the
  background worker. Ends by interrupting for human review.
- Run B - submission: `verify_approval` through `update_application`. Starts only
  from an explicit candidate action (`POST /api/applications/{id}/submit`), with a
  fresh idempotency key.

They share a `graph_thread_id` so the history is continuous, but Run A can never
continue into a submission on its own. The approval pause is a real process
boundary: after the interrupt the worker's graph is finished, and Run B requires
a session-authenticated request plus a passing submission guard.

## 2. State schema

```python
from __future__ import annotations

from typing import Annotated, Literal, NotRequired, TypedDict


def _append_list(existing: list, new: list) -> list:
    """Reducer for append-only channels."""
    return [*existing, *new]


Eligibility = Literal["eligible", "not_eligible", "needs_review"]
ApplicationStatus = Literal[
    "prepared", "awaiting_approval", "approved", "submission_pending",
    "submitted", "failed", "unknown", "rejected",
]


class RetrievedFact(TypedDict):
    fact_id: str            # stable id of the verified resume fact
    resume_version_id: str
    chunk_text: str         # candidate-verified text, fenced as data downstream
    similarity: float


class ValidationResult(TypedDict):
    passed: bool
    missing_fields: list[str]
    unsupported_claims: list[str]
    identity_mismatch: bool
    checked_at: str


class ApplicationState(TypedDict):
    # --- identity: set once, never from a request body --------------------
    candidate_id: str
    job_id: str
    application_id: NotRequired[str]
    resume_version_id: str

    # --- discovery / eligibility / matching -------------------------------
    discovered_job_ids: NotRequired[list[str]]
    job_source: NotRequired[str]
    eligibility_result: NotRequired[Eligibility]
    eligibility_reasons: NotRequired[list[str]]
    match_score: NotRequired[float]
    component_scores: NotRequired[dict[str, float]]
    match_explanation: NotRequired[list[str]]

    # --- grounded generation ----------------------------------------------
    retrieved_fact_ids: NotRequired[list[str]]
    retrieved_facts: NotRequired[list[RetrievedFact]]
    generated_content: NotRequired[dict]
    validation_result: NotRequired[ValidationResult]
    generation_attempts: NotRequired[int]

    # --- approval and submission ------------------------------------------
    content_hash: NotRequired[str]
    approval_id: NotRequired[str]
    approval_status: NotRequired[Literal["none", "active", "revoked", "superseded"]]
    submission_status: NotRequired[ApplicationStatus]
    idempotency_key: NotRequired[str]
    automation_run_id: NotRequired[str]
    verification_evidence: NotRequired[dict]

    # --- control and diagnostics ------------------------------------------
    workflow_status: NotRequired[str]
    current_node: NotRequired[str]
    kill_switch_engaged: NotRequired[bool]
    errors: Annotated[list[dict], _append_list]
    node_trail: Annotated[list[dict], _append_list]
```

Notes on the state:

- `candidate_id` is injected by the caller from the authenticated session. No
  node reads it from generated content or retrieved text.
- `errors` and `node_trail` use an append reducer; everything else is
  last-write-wins, which matches how each node's output supersedes the previous
  value.
- `retrieved_facts[].chunk_text` is the only place resume text enters the graph.
  It is treated as untrusted-but-verified data and is never interpolated into
  instructions (see `security_design.md` 5.1).
- Nothing in state is a credential. No API key, session id or cookie is ever
  written to a checkpoint.

## 3. Nodes

| Node | Responsibility | LLM dependency | Reads | Writes |
| --- | --- | --- | --- | --- |
| `discover_jobs` | Fetch from permitted connectors, store normalized rows | No | candidate filters, source allowlist | `discovered_job_ids`, `job_source` |
| `normalize_jobs` | Canonicalize title, location, skills; keep original title/description | Optional (skill synonym resolution only) | `discovered_job_ids` | job rows |
| `deduplicate_jobs` | Compute `dedupe_key`, collapse duplicates | No | job rows | job rows |
| `check_eligibility` | Apply mandatory rules; produce eligible / not_eligible / needs_review | No | job, candidate profile | `eligibility_result`, `eligibility_reasons` |
| `calculate_match` | Score eligible and needs_review jobs | Embedding model only | job, profile, resume version | `match_score`, `component_scores`, `match_explanation` |
| `retrieve_resume_facts` | Candidate-scoped retrieval over verified chunks | Embedding model only | `candidate_id`, `resume_version_id`, job requirements | `retrieved_fact_ids`, `retrieved_facts` |
| `generate_content` | Produce structured draft: cover letter, summary, answers | **Yes** | job, retrieved facts (fenced as data) | `generated_content` |
| `validate_content` | Schema, grounding, completeness, identity check | Rules first; optional LLM assist never has final say | `generated_content`, facts | `validation_result` |
| `prepare_application` | Persist draft, compute `content_hash`, attach documents | No | `generated_content`, `validation_result` | `application_id`, `content_hash`, `submission_status` |
| `request_approval` | Set status `awaiting_approval`, interrupt the graph | No | `application_id`, `content_hash` | `workflow_status`, `approval_status` |
| `verify_approval` | Re-resolve approval, recompute hash, evaluate the guard | No | application, approval record, session identity, idempotency key | `approval_status`, `errors` |
| `execute_submission` | Run the permitted adapter and fill the form | **No LLM control** | approval-verified state | `automation_run_id` |
| `verify_submission` | Read confirmation evidence; classify outcome | No | adapter evidence | `submission_status`, `verification_evidence` |
| `update_application` | Persist final status, write audit rows | No | state | `submission_status` |

Two boundaries are structural, not stylistic:

- `generate_content` is the only node that sends data to an LLM with untrusted
  content in the prompt.
- `execute_submission` accepts no model output. It calls
  `require_submission_allowed()` immediately before the irreversible action.

## 4. Conditional edges

| From | Predicate | To | Otherwise |
| --- | --- | --- | --- |
| `discover_jobs` | `len(discovered_job_ids) > 0 and not kill_switch_engaged` | `normalize_jobs` | END (`workflow_status = "completed"`, no jobs) |
| `check_eligibility` | `eligibility_result in {"eligible", "needs_review"}` | `calculate_match` | `update_application` (record reason, close) |
| `calculate_match` | `match_score >= settings.match_threshold` | `retrieve_resume_facts` | `update_application` (record low-match result) |
| `retrieve_resume_facts` | `len(retrieved_facts) > 0` | `generate_content` | `update_application` (`needs_review`, insufficient evidence to ground a draft) |
| `validate_content` | `validation_result["passed"] is True` | `prepare_application` | `generate_content` if `generation_attempts < settings.max_generation_attempts`, else `update_application` (flag for correction) |
| `prepare_application` | `application_id` set | `request_approval` | END (`workflow_status = "failed"`) |
| `request_approval` | always | END via interrupt | - |
| `verify_approval` | `guard.result.allowed` | `execute_submission` | END (`workflow_status = "failed"`, errors carry failed check names) |
| `execute_submission` | `adapter_completed and not captcha_or_otp_encountered` | `verify_submission` | `update_application` (`unknown` or handed back to candidate) |
| `verify_submission` | `evidence is not None` | `update_application` | `update_application` with `submission_status = "unknown"` (terminal, never retried) |

Predicates are pure functions in `app/agents/edges.py` operating on state, so
each one is unit-testable without running the graph.

Retry policy: `generation_attempts` caps generation retries. There is no retry
edge for submission. `unknown` is terminal.

## 5. Checkpointing

- Checkpointer: `SqliteSaver` for local development, `PostgresSaver` in Compose,
  `app/agents/checkpointer.py` selects by configuration.
- Key: one `graph_thread_id` per `(candidate_id, job_id, resume_version_id)`.
  `workflow_runs.graph_thread_id` is UNIQUE and is the ownership anchor for
  `GET /api/workflows/{id}`.
- `workflow_runs.current_node` and `checkpoint_reference` are updated after each
  node so a stalled workflow is diagnosable from PostgreSQL.
- Recovery: a restart resumes from the last checkpoint. Because the
  `application_id` and `content_hash` are in state, a resumed run does not
  re-run expensive LLM calls and does not create a second application
  (`uq_applications_candidate_job` would reject it anyway).
- Checkpoints never store credentials, session ids or raw LLM prompts containing
  personal data.

## 6. Interrupt and re-entry

**Interrupt**: `request_approval` is the only node allowed to pause the graph
(`interrupt_before=["request_approval"]` plus an explicit interrupt inside the
node). The graph stops. The worker's job for that thread ends.

**Between the interrupt and re-entry**, all of the following happen outside the
graph, in normal API handlers:

1. Candidate reviews the draft (`GET /api/applications/{id}`).
2. Candidate edits (`PUT`), which recomputes `content_hash` and supersedes any
   active approval.
3. Candidate approves (`POST .../approve`), creating an `approval_records` row
   bound to the exact hash, or rejects (`POST .../reject`).
4. Candidate separately initiates submission (`POST .../submit`) with an
   idempotency key.

**Re-entry**: `POST /api/applications/{id}/submit` evaluates the submission
guard *before* resuming anything. Only a passing guard resumes the graph at
`verify_approval`, and `verify_approval` evaluates the guard again from
persisted state - the first evaluation authorizes the resume, the second one
guards the browser action. A denial ends the run and writes an audit row.

The candidate is therefore involved at exactly the two points where the
architecture puts them: approval of the exact content, and authorization of the
irreversible action.

## 7. Background versus user-controlled work

| Background worker may do | Requires the candidate |
| --- | --- |
| Discover, normalize and deduplicate jobs | Review a draft |
| Check eligibility, compute match scores | Edit content or answers |
| Retrieve resume facts, generate and validate drafts | Approve or reject |
| Save a prepared application and its content hash | Initiate submission |
| Pause at `request_approval` | Confirm the final submit in the browser |
| Recompute matches when the resume or preferences change | Verify an `unknown` outcome |

Nothing in the left column can move an application to `approved`,
`submission_pending` or `submitted`. Enforced by the guard, the unique
constraints, and the fact that submission lives in a separate run that starts
from an authenticated request.

## 8. Scheduled tasks (Phase 12)

| Task | Default cadence | Notes |
| --- | --- | --- |
| Discover new jobs | every 6 hours | Respects per-source permission and rate limits |
| Refresh job status | daily | Marks closed/expired |
| Recalculate matches | on resume or preference change | Not on a timer |
| Prepare applications | per candidate settings, capped | Stops at `request_approval` |
| Clean expired temporary files | daily | Also purges orphaned vectors |
| Worker health check | every minute | Writes a heartbeat row |

APScheduler runs with a persistent job store and a lock so more than one
scheduler instance cannot double-fire. Submission is never a scheduled task.
