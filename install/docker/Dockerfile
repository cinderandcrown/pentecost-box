# Pentecost Box in a container (Linux servers). Used by compose.yaml in this folder; see README.md here.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libportaudio2 curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY pentecost_box ./pentecost_box
COPY install/easy ./install/easy
# GPU=1 adds the NVIDIA libraries for the speech model (about 1 GB). The default image works on any computer.
ARG GPU=0
RUN pip install --no-cache-dir . "faster-whisper>=1.1" \
    && if [ "$GPU" = "1" ]; then pip install --no-cache-dir nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10"; fi
RUN useradd --create-home --uid 1000 pbox && mkdir -p /data && chown pbox /data
USER pbox
ENV PBOX_HOME=/data PBOX_DATA_DIR=/data/data PBOX_OLLAMA_URL=http://ollama:11434
EXPOSE 8090 8443
# First start: pick models for this computer, download them (checked), then serve. Later starts skip the downloads.
CMD ["sh", "-c", "python install/easy/setup_box.py --docker --yes --home /data --port 8090 ${PBOX_SETUP_ARGS:-} && \
      LD_LIBRARY_PATH=$(python -c 'import glob;print(\":\".join(glob.glob(\"/usr/local/lib/python3.12/site-packages/nvidia/*/lib\")))') \
      exec python -m pentecost_box serve --port 8090"]
