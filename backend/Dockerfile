FROM python:3.12.16-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini ./alembic.ini
COPY migrations ./migrations
COPY app ./app

# Run as a dedicated, non-root, non-login user (defense in depth: limits
# blast radius if the process is ever compromised via a code-level bug).
RUN addgroup --system app && adduser --system --ingroup app --no-create-home app
USER app

EXPOSE 8000

# --proxy-headers is uvicorn's default; kept explicit. Which peers are trusted comes from
# FORWARDED_ALLOW_IPS (default: loopback only), see backend/.env.example.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
