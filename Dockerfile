FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-motion.txt ./
RUN python -m pip install --no-cache-dir -r requirements-motion.txt
COPY server ./server
COPY web ./web
COPY web-admin ./web-admin
COPY web-shared ./web-shared
COPY scripts ./scripts
COPY docs/examples/open-desk-saturday.json ./docs/examples/open-desk-saturday.json
RUN chmod -R a+rX server web web-admin web-shared scripts docs && useradd -m daolook && mkdir -m 700 data && chown daolook:daolook data
USER daolook
ENV HOST=0.0.0.0 PORT=8000 DAOLOOK_DB=/app/data/daolook.db
EXPOSE 8000
VOLUME ["/app/data"]
HEALTHCHECK --interval=30s --timeout=6s --start-period=20s CMD ["python", "scripts/healthcheck.py"]
CMD ["python", "-m", "server.app"]
