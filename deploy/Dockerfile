# Eagle Live server + copilot image (spec 006 T003): runs on Daytona (credits held), Cloud Run later, or anywhere that runs a container.
#   docker build -f deploy/Dockerfile -t eagle-live .      Build context is the repo root.
# The server reads state through server/state_store.py (EAGLE_LIVE_STATE_BACKEND=local|gcs), speech-to-text through Deepgram live
# (DEEPGRAM_API_KEY) with faster-whisper on CPU as the fallback (baked in; WITH_LOCAL_STT=0 leaves it out). Kimi copilot: copilot/ when present.
# Secrets are never in the image: pass them as env or mounted files at run time.
FROM python:3.12-slim AS src
COPY . /src

FROM python:3.12-slim

ARG WITH_LOCAL_STT=1
ENV PYTHONUNBUFFERED=1 \
    EAGLE_LIVE_HOST=0.0.0.0 \
    EAGLE_LIVE_PORT=8786 \
    EAGLE_LIVE_DATA=/data \
    EAGLE_LIVE_NO_SYSTEMD_RUN=1 \
    EAGLE_LIVE_AUDIO_STT=auto \
    KIMI_CODE_HOME=/data/kimi

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates git nodejs npm \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server/requirements.txt server/requirements-stt.txt /app/server/
RUN pip install --no-cache-dir -r /app/server/requirements.txt \
 && if [ "$WITH_LOCAL_STT" = "1" ]; then pip install --no-cache-dir -r /app/server/requirements-stt.txt; fi

COPY server /app/server
COPY app/ui /app/app/ui
COPY app/expo-web /app/app/expo-web
COPY docs /app/docs
COPY connectors /app/connectors
COPY examples /app/examples
COPY capture /app/capture
COPY stt /app/stt
COPY LICENSE NOTICE /app/
# The copilot moves into copilot/ (spec 003): taken when it is in the repo, skipped when it is not.
RUN --mount=type=bind,from=src,source=/src,target=/src sh -c 'if [ -d /src/copilot ]; then cp -r /src/copilot /app/copilot; fi'
COPY deploy/entrypoint.sh /app/deploy/entrypoint.sh

RUN useradd --create-home --uid 10001 eagle && mkdir -p /data && chown eagle:eagle /data && chmod +x /app/deploy/entrypoint.sh
USER eagle
ENV USER=eagle
VOLUME ["/data"]
EXPOSE 8786
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=5 \
  CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8786/health', timeout=2).status == 200 else 1)"
CMD ["/app/deploy/entrypoint.sh"]
