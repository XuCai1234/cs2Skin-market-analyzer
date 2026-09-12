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

EXPOSE 5080

CMD ["gunicorn", "src.wsgi:app", "--bind", "0.0.0.0:5080", "--workers=2", "--timeout=120", "--access-logfile=-", "--preload"]
