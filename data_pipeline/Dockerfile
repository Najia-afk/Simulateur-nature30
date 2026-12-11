FROM python:3.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY requirements.txt /app/data_pipeline/requirements.txt
RUN pip install --no-cache-dir -r /app/data_pipeline/requirements.txt \
    && useradd --system --uid 10001 --create-home --home-dir /app/pipeline pipeline
COPY --chown=10001:10001 . /app/data_pipeline/
USER 10001:10001
ENTRYPOINT ["python", "-m", "data_pipeline.cli"]
