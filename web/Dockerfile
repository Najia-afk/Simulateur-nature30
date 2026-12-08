FROM python:3.15-alpine3.25

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt \
    && addgroup -S -g 10001 app \
    && adduser -S -u 10001 -G app -h /app -H app \
    && mkdir -p /var/lib/nature30/sessions \
    && chown app:app /var/lib/nature30/sessions \
    && chmod 0700 /var/lib/nature30/sessions
COPY --chown=app:app nature30 nature30
COPY --chown=app:app wsgi.py .
USER app
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "30", "--no-control-socket", "--access-logfile", "-", "--access-logformat", "%(m)s %(U)s %(s)s", "wsgi:app"]
