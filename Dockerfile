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

# Local AI for statement upload. Its own layer, so other changes don't
# download it again. The model itself is not in the image: see RUNBOOK.md.
COPY requirements-ai.txt .
RUN pip install --no-cache-dir -r requirements-ai.txt

COPY app/ /app/
COPY etl/ /etl/
COPY dbt/ /dbt/

CMD ["streamlit", "run", "/app/Home.py"]
