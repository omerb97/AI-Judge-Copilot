FROM python:3.11-slim

WORKDIR /app

# Copy shared utilities first (changes less frequently → better layer caching)
COPY shared/ /app/shared/

# Copy judge-service
COPY judge-service/ /app/judge-service/

WORKDIR /app/judge-service

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8003

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8003"]
