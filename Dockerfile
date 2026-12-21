# syntax=docker/dockerfile:1

FROM python:3.15-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Use the official R8 Retrace implementation for local crash reports.
RUN apt-get update && apt-get install -y --no-install-recommends default-jdk-headless apksigner \
    && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:e4f2d1af4adb39f0f67b4a501a08a93354c2b4f3a116ee4d0813cc87f2db7e51 \
    --chmod=0444 https://dl.google.com/dl/android/maven2/com/android/tools/r8/9.3.16/r8-9.3.16.jar /opt/r8.jar
ENV FUIN_R8_JAR=/opt/r8.jar
ADD --checksum=sha256:a099cfa1543f55593bc2ed16a70a7c67fe54b1747bb7301f37fdfd6d91028e29 \
    --chmod=0444 https://github.com/google/bundletool/releases/download/1.18.3/bundletool-all-1.18.3.jar /opt/bundletool.jar
ENV FUIN_BUNDLETOOL_JAR=/opt/bundletool.jar

# Dependencies first, in their own layer, so source edits don't re-resolve them.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --extra server --no-install-project

COPY src/ src/
COPY migrations/ migrations/
COPY alembic.ini docker-entrypoint.sh ./
RUN chmod +x docker-entrypoint.sh

# Install the project itself — without this the `fuin-server` console script
# is never created and the container exits immediately on start.
RUN uv sync --frozen --no-dev --extra server

ENV FUIN_PACKED_DIR=/data/packed_apks
ENV FUIN_DATABASE_URL=sqlite:////data/fuin.db

# The service parses attacker-supplied ZIP, DEX and AXML. Do not do that as
# uid 0 with /data mounted.
RUN useradd --system --create-home --uid 10001 fuin \
    && mkdir -p /data \
    && chown -R fuin:fuin /data /app
USER fuin

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

# Migrations run in the entrypoint. Without this the container depended on
# create_all, alembic_version was never stamped, and no migration could ever
# apply to an existing volume.
CMD ["./docker-entrypoint.sh"]
