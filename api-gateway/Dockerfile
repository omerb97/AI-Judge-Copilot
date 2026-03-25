FROM python:3.11-slim

WORKDIR /app

# Install dependencies first (layer caching)
COPY api-gateway/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy shared utilities (build context must be the repo root)
COPY shared/ /app/shared/

# Copy the service code
COPY api-gateway/ /app/

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
