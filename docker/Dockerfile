# Native Linux ARM64 and AMD64 builds use the platform's Python base image.
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp

WORKDIR /app
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY app.py oan_pi.py visor_web.py healthcheck.py logo_oan.png LICENSE BRANDING.md THIRD_PARTY.md ./
COPY web/ ./web/
RUN mkdir -p /app/datos /run/oan-secrets

USER 1000:1000
ENTRYPOINT ["python", "-u", "oan_pi.py"]
CMD ["run"]
