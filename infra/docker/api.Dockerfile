FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY infra/certs/*.crt /usr/local/share/ca-certificates/
RUN update-ca-certificates

ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
ENV REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt

RUN useradd --system --create-home --uid 10001 appuser

WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
ENV FASTEMBED_CACHE_PATH=/app/model-cache
ENV OMP_NUM_THREADS=1
ENV ORT_NUM_THREADS=1
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /app/requirements.txt \
    && mkdir -p /app/model-cache \
    && python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', threads=1)" \
    && chmod -R a+rX /app/model-cache

COPY backend/app /app/app
COPY kb /app/kb

USER appuser
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
