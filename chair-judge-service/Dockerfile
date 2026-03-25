FROM python:3.11-slim

WORKDIR /app

# Install Python dependencies first (layer caching)
COPY chair-judge-service/requirements.txt /app/chair-judge-service/requirements.txt
WORKDIR /app/chair-judge-service
RUN pip install --no-cache-dir -r requirements.txt

# Copy shared utilities and service code
WORKDIR /app
COPY shared/ /app/shared/
COPY chair-judge-service/ /app/chair-judge-service/

WORKDIR /app/chair-judge-service

EXPOSE 8004

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8004"]
