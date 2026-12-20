# Stage 1: Build Frontend
FROM node:20-alpine AS build-stage
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci || npm install
COPY frontend/ ./
RUN npm run build

# Stage 2: Setup Python Backend
FROM python:3.11-slim
WORKDIR /app

# Build dependencies for python packages like psutil
RUN apt-get update && apt-get install -y --no-install-recommends gcc python3-dev \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY backend/requirements.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.txt

# Copy built frontend
COPY --from=build-stage /app/frontend/dist ./frontend/dist

# Copy backend source
COPY backend/ ./backend/

WORKDIR /app/backend

# Run as an ordinary user, not root. Fixed ids (10001) so file ownership on a volume is
# predictable. /data is created here, owned by that user and private to it (0700), before
# VOLUME: a new named volume copies this owner and mode.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data && chown app:app /data && chmod 0700 /data

# The database, generated JWT signing key and logs live here. Mount it as a volume to
# keep your accounts across container upgrades (see docker-compose.yml).
ENV UNIFIEDSYSMON_DATA_DIR=/data \
    UNIFIEDSYSMON_MODE=server \
    UNIFIEDSYSMON_HOST=0.0.0.0 \
    UNIFIEDSYSMON_PORT=8000
VOLUME ["/data"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/info', timeout=4).status==200 else 1)"

# Everything below runs as the non-root user. The health check only needs loopback.
USER app

# server.py honours UNIFIEDSYSMON_* and prints the resolved address on startup.
CMD ["python", "server.py"]
