# Production image for the Flask API + static web frontend.
# Build from the project root:
#   docker build -t nutriscan-ai .
# Production run (recommended):
#   docker run --rm -p 8000:8000 --env-file .env.production nutriscan-ai
# Local/trial run with the development env file:
#   docker run --rm -p 5000:5000 -e PORT=5000 --env-file backend/.env nutriscan-ai
# The healthcheck below reads PORT at runtime, so it follows either mapping.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    ENVIRONMENT=production

WORKDIR /app

# Runtime dependencies first so code changes do not invalidate the layer.
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --upgrade pip && pip install -r backend/requirements.txt

COPY backend backend
COPY web web

RUN addgroup --system app && adduser --system --ingroup app app \
    && chown -R app:app /app
USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os,urllib.request,sys; p=os.getenv('PORT','8000'); sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+p+'/api/health', timeout=3).status == 200 else 1)"

WORKDIR /app/backend
CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
