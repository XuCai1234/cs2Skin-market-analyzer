FROM node:24-slim AS frontend-build

WORKDIR /frontend

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim

WORKDIR /app

ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    NO_UPDATE_NOTIFIER=1

# Install dependencies
COPY requirements.txt ./
RUN python -m pip install \
    -i https://mirrors.tencent.com/pypi/simple/ \
    --no-cache-dir \
    --timeout 120 \
    --retries 10 \
    -r requirements.txt

# SteamDT paired history is read through Playwright. Keep the runtime small by
# copying only Node and Playwright packages from the frontend build stage.
COPY --from=frontend-build /usr/local/bin/node /usr/local/bin/node
COPY --from=frontend-build /frontend/node_modules/@playwright frontend/node_modules/@playwright
COPY --from=frontend-build /frontend/node_modules/playwright frontend/node_modules/playwright
COPY --from=frontend-build /frontend/node_modules/playwright-core frontend/node_modules/playwright-core
RUN sed -i 's|http://deb.debian.org|https://mirrors.tencent.com|g' \
        /etc/apt/sources.list.d/debian.sources \
    && node frontend/node_modules/playwright/cli.js install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

# Keep the large Playwright layer reusable when small Python-only runtime
# dependencies change. Python/uv installs Pillow from pyproject.toml.
RUN python -m pip install \
    -i https://mirrors.tencent.com/pypi/simple/ \
    --no-cache-dir \
    --timeout 120 \
    --retries 10 \
    "Pillow>=11.0.0"

ENV STEAMDT_PLAYWRIGHT_BROWSER=chromium

# Create data directory for SQLite
RUN mkdir -p /app/data

# Copy source code
COPY pyproject.toml ./
COPY resources/ resources/
COPY src/ src/
COPY --from=frontend-build /frontend/scripts/ frontend/scripts/
COPY --from=frontend-build /frontend/dist/ frontend/dist/

EXPOSE 5080

CMD ["gunicorn", "src.wsgi:app", "--bind", "0.0.0.0:5080", "--worker-class=gthread", "--workers=2", "--threads=4", "--timeout=30", "--access-logfile=-", "--preload"]
