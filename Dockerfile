FROM node:24-slim AS frontend-build

WORKDIR /frontend

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Create data directory for SQLite
RUN mkdir -p /app/data

# Copy source code
COPY pyproject.toml ./
COPY resources/ resources/
COPY src/ src/
COPY --from=frontend-build /frontend/dist/ frontend/dist/

EXPOSE 5080

CMD ["gunicorn", "src.wsgi:app", "--bind", "0.0.0.0:5080", "--worker-class=gthread", "--workers=2", "--threads=4", "--timeout=30", "--access-logfile=-", "--preload"]
