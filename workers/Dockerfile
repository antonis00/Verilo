# Verilo's news pipeline on a Linux server. Built and run by hosting/compose.yaml (see hosting/HOSTING.md).
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VERILO_MODEL_CACHE=/cache

WORKDIR /app
COPY pyproject.toml requirements.lock ./
COPY verilo_workers ./verilo_workers
COPY data ./data
# Installed in place, so the code finds data/ beside it as it does on Windows
RUN pip install -c requirements.lock -e .

# The embedding model (about 67 MB) is downloaded once into the /cache volume
RUN useradd --uid 1000 --create-home verilo && mkdir -p /cache && chown verilo /cache
USER verilo

CMD ["python", "-m", "verilo_workers", "pipeline", "--loop"]
