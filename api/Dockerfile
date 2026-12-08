FROM python:3.15-alpine3.25

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install -r api/requirements.txt \
    && addgroup -S -g 10001 app \
    && adduser -S -u 10001 -G app -h /app -H app
COPY api/*.py api/alembic.ini api/
COPY api/migrations/ api/migrations/
USER app
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "30", "--no-control-socket", "api.wsgi:app"]
