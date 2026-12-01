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
# 浏览器系统依赖总要在；浏览器本体默认下载（CI / 本机）。服务器上可用
# PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 + 挂载 ./ms-playwright 复用已有浏览器。
ARG PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=0
RUN sed -i 's|http://deb.debian.org|https://mirrors.tencent.com|g' \
        /etc/apt/sources.list.d/debian.sources \
    && node frontend/node_modules/playwright/cli.js install-deps chromium \
    && rm -rf /var/lib/apt/lists/*
RUN if [ "$PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD" = "1" ]; then \
        echo "skip chromium download: using mounted browsers"; \
    else \
        node frontend/node_modules/playwright/cli.js install chromium; \
    fi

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
