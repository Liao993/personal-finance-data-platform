# Debian 11 (bullseye) security updates have moved to the archive, so apt-get
# fails on that base; bookworm is the supported Debian release.
FROM python:3.11.11-slim-bookworm


WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential gcc libpq-dev && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Local AI for AI Chat and statement upload. Its own layer, so other changes
# don't compile it again (a few minutes). The models are not in the image: see
# RUNBOOK.md. Docker can't see every feature of the chip it builds on, so on a
# Mac (arm64) the fast instructions every Apple chip has are named here.
COPY requirements-ai.txt .
RUN flags="-DGGML_NATIVE=OFF"; \
    if [ "$(uname -m)" = "aarch64" ]; then \
        flags="$flags -DGGML_CPU_ARM_ARCH=armv8.2-a+dotprod+fp16"; \
    fi; \
    CMAKE_ARGS="$flags" CMAKE_BUILD_PARALLEL_LEVEL=4 \
    pip install --no-cache-dir -r requirements-ai.txt

COPY app/ /app/
COPY etl/ /etl/
COPY dbt/ /dbt/

CMD ["streamlit", "run", "/app/Home.py"]
