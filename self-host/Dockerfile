# Eagle Live server image (self-host). Build context is the repo root: docker compose does that for you (self-host/docker-compose.yml).
#   docker build -f self-host/Dockerfile -t eagle-live .
# WITH_LOCAL_STT=1 also installs the bundled faster-whisper speech-to-text (about 1 GB more); default off, you bring an STT key.
FROM python:3.12-slim

ARG WITH_LOCAL_STT=0
ENV PYTHONUNBUFFERED=1 \
    EAGLE_LIVE_HOST=0.0.0.0 \
    EAGLE_LIVE_PORT=8786 \
    EAGLE_LIVE_DATA=/data \
    EAGLE_LIVE_NO_SYSTEMD_RUN=1

WORKDIR /app
COPY server/requirements.txt server/requirements-stt.txt /app/server/
RUN pip install --no-cache-dir -r /app/server/requirements.txt \
 && if [ "$WITH_LOCAL_STT" = "1" ]; then pip install --no-cache-dir -r /app/server/requirements-stt.txt; fi

# Only what the server reads at run time: the server, the two UIs it serves, the OpenAPI spec, the MCP connector and examples.
COPY server /app/server
COPY app/ui /app/app/ui
COPY app/expo-web /app/app/expo-web
COPY docs /app/docs
COPY connectors /app/connectors
COPY examples /app/examples
COPY LICENSE NOTICE /app/

RUN useradd --create-home --uid 10001 eagle && mkdir -p /data && chown eagle:eagle /data
USER eagle
ENV USER=eagle
VOLUME ["/data"]
EXPOSE 8786
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8786/health', timeout=2).status == 200 else 1)"
CMD ["python3", "/app/server/eagle_live.py"]
