FROM python:3.11-slim

WORKDIR /app

# System dependencies required by the Azure Speech SDK (OpenSSL + ALSA)
RUN apt-get update && \
    apt-get install -y --no-install-recommends libssl-dev libasound2 && \
    rm -rf /var/lib/apt/lists/*

# Install Python dependencies first (layer caching)
COPY speech-to-text-service/requirements.txt /app/speech-to-text-service/requirements.txt
WORKDIR /app/speech-to-text-service
RUN pip install --no-cache-dir -r requirements.txt

# Copy shared utilities and service code
WORKDIR /app
COPY shared/ /app/shared/
COPY speech-to-text-service/ /app/speech-to-text-service/

WORKDIR /app/speech-to-text-service

EXPOSE 8002

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]
