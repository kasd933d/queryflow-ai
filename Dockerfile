# QueryFlow AI API — Hugging Face Spaces (Docker SDK, free CPU hardware).
#
# Hugging Face builds this image remotely, so Docker is not needed on your
# machine. The Space repository root must contain this file, `backend/` and a
# README.md whose YAML front matter sets `sdk: docker` and `app_port: 7860`
# (docs/HF_SPACE_README.md is that file).
#
# Every secret arrives as an environment variable at runtime; none is baked in.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production

WORKDIR /app/backend

# Dependencies first, so changing application code does not reinstall them.
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./

# Spaces runs the container as root by default and recommends uid 1000 instead.
RUN useradd --create-home --uid 1000 appuser \
    && chown -R appuser:appuser /app
USER appuser

# 7860 is the port Spaces exposes; it must match `app_port` in README.md.
EXPOSE 7860
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
