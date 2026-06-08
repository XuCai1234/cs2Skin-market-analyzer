FROM python:3.11-slim

WORKDIR /app

# Install system deps (uv needs nothing extra)
RUN pip install --no-cache-dir uv

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock ./

# Install Python dependencies
RUN uv sync --no-dev

# Copy source code
COPY src/ src/
COPY data/ data/

# Gunicorn
RUN pip install --no-cache-dir gunicorn

EXPOSE 5080

CMD ["gunicorn", "src.web_server:app", "--bind", "0.0.0.0:5080", "--workers=2", "--timeout=120"]
