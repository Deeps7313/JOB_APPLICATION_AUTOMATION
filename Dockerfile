# JobApply AI - one image for the API and the background worker.
#
# The same image runs both services with different commands. The browser worker
# (Phase 11) will get its own image: Playwright and its browser sandbox must stay
# separate from the API process, which holds the database and LLM credentials.
#
# Security posture of this image:
#   - no secret, key or connection string is baked in at any layer;
#   - dependencies are installed from a pinned requirements file;
#   - the runtime user is unprivileged and has no login shell;
#   - no compiler or build toolchain is kept in the final layer.

FROM python:3.11-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Unprivileged account. /usr/sbin/nologin means a compromised process cannot get
# an interactive shell even if it spawns one.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home \
       --shell /usr/sbin/nologin app

WORKDIR /app

# Requirements first: the dependency layer is cached independently of the source.
COPY backend/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY --chown=app:app backend/ ./

# Private document storage. Outside the repository and never web-served; the API
# streams files through an authenticated endpoint only. Mounted as a volume in
# compose so nothing written here is lost with the container.
RUN mkdir -p /data/resumes /data/generated \
    && chown -R app:app /data

USER app

EXPOSE 8000

# Liveness only. The probe hits the same static endpoint the API already exposes
# and reports nothing about configuration or dependencies. urllib is used so the
# image needs neither curl nor a package install for health checking.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
