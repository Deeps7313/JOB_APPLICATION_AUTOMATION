"""One-shot bootstrap: create the Phase 1 directory tree and package markers.

This script is a local build helper and is deleted after it runs. It is not
part of the repository.
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent

# Each package gets an __init__.py whose docstring states its responsibility
# and the phase that implements it, so the tree is navigable but not misleading.
PACKAGES: dict[str, str] = {
    "backend/app": "JobApply AI backend application package.",
    "backend/app.api": "HTTP interface layer: routers and dependency wiring.",
    "backend/app.api.routes": (
        "Route modules. Phase 1 exposes the health probes and 501 stubs that fix "
        "the API surface; handlers arrive in Phases 2-11."
    ),
    "backend/app.core": (
        "Cross-cutting infrastructure: layered settings, structured logging, "
        "typed errors and security headers."
    ),
    "backend/app.database": "Async engine, session factory and declarative base.",
    "backend/app.models": (
        "SQLAlchemy 2 ORM models, one module per aggregate. Authoritative schema "
        "definition for PostgreSQL."
    ),
    "backend/app.schemas": "Pydantic v2 request and response contracts.",
    "backend/app.services": (
        "Deterministic business services: resume, job discovery, eligibility, "
        "matching, application, approval and tracking."
    ),
    "backend/app.ai": (
        "AI layer: embeddings, candidate-scoped RAG, LLM providers, generation and "
        "validation. Implemented in Phases 5-7."
    ),
    "backend/app.ai.rag": "Candidate-scoped retrieval over verified resume chunks. Phase 6.",
    "backend/app.ai.llm": "LLMProvider interface and provider adapters. Phase 7.",
    "backend/app.ai.generation": (
        "Grounded content generation: cover letters, summaries and screening "
        "answers. Phase 7."
    ),
    "backend/app.ai.validation": (
        "Grounding, completeness and consistency validation of generated content. Phase 7."
    ),
    "backend/app.agents": (
        "LangGraph orchestration: state schema, nodes, conditional edges and "
        "checkpointing. Phase 9."
    ),
    "backend/app.automation": (
        "Controlled browser execution. All authorization logic is delegated to "
        "app.security.automation_security. Phase 11."
    ),
    "backend/app.automation.adapters": (
        "Site-specific adapters for permitted ATS workflows. Phase 11."
    ),
    "backend/app.integrations": "Third-party integrations.",
    "backend/app.integrations.ats": (
        "Permitted ATS job-source connectors and normalizers. Phase 4."
    ),
    "backend/app.workers": "Background worker and scheduler entrypoints. Phase 12.",
    "backend/app.security": (
        "Security controls: identity, authorization, encryption, upload validation, "
        "rate limiting, audit logging."
    ),
    "backend/app.security.ai_security": (
        "Prompt-injection guards, tool permissions, output validation and RAG "
        "isolation. Phases 6-7."
    ),
    "backend/app.security.automation_security": (
        "Browser isolation, domain allowlist, approval verification and the single "
        "authoritative submission guard. Phase 11."
    ),
    "backend/app.security.incident_response": (
        "Kill switch, session revocation and security alerting. Phase 12."
    ),
    "backend/tests": "Backend test suite.",
    "backend/tests.unit": "Fast, isolated tests: no network, no database.",
    "backend/tests.integration": "Tests that exercise wired application components.",
    "backend/tests.security": (
        "Security boundary tests: authorization, injection, upload, approval and "
        "submission guards."
    ),
    "backend/tests.automation": (
        "Automation boundary tests: domain allowlist, browser isolation, "
        "submission guard integration."
    ),
}

# Directories that need a .gitkeep instead of a package marker.
KEEP_DIRS: tuple[str, ...] = (
    "backend/alembic/versions",
    "frontend/public",
    "frontend/src/components/common",
    "frontend/src/components/dashboard",
    "frontend/src/components/jobs",
    "frontend/src/components/resume",
    "frontend/src/components/applications",
    "frontend/src/hooks",
    "frontend/src/context",
    "frontend/src/utils",
    "data/resumes",
    "data/generated",
    "data/sample_jobs",
    "docs",
    "frontend/src/pages",
    "frontend/src/layouts",
    "frontend/src/services",
)


def main() -> None:
    created: list[str] = []
    for dotted, docstring in PACKAGES.items():
        directory = ROOT / pathlib.Path(*dotted.split("."))
        directory.mkdir(parents=True, exist_ok=True)
        init = directory / "__init__.py"
        if not init.exists():
            init.write_text(f'"""{docstring}"""\n', encoding="utf-8")
            created.append(str(init.relative_to(ROOT)))

    for relative in KEEP_DIRS:
        directory = ROOT / relative
        directory.mkdir(parents=True, exist_ok=True)
        keep = directory / ".gitkeep"
        if not keep.exists():
            keep.write_text("", encoding="utf-8")
            created.append(str(keep.relative_to(ROOT)))

    print(f"created {len(created)} markers")
    for path in created:
        print("  +", path)


if __name__ == "__main__":
    main()
