# Primo in a container, for Windows (Docker Desktop), macOS and Linux.
# Build and start:  docker compose up -d --build   then open http://localhost:8000
# See "Run with Docker" in README.md.

FROM python:3.12-slim

# No .pyc files in the image, log lines appear right away, no pip cache, upgrade nag or
# root-user warning (the image is the isolated environment), presets saved in /data.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    PRIMO_DATA_DIR=/data

WORKDIR /app

# Dependencies first, so editing the app doesn't reinstall them. --require-hashes refuses any
# package whose checksum doesn't match requirements.txt.
COPY requirements.txt .
RUN pip install --require-hashes -r requirements.txt

COPY presets.default.json ./
COPY fonts/ fonts/
COPY static/ static/
COPY labelapp/ labelapp/

# Make the app readable by the user it runs as: COPY keeps each file's permissions from your
# computer, and private ones (-rw-------, common on macOS) would make the code unreadable.
# a+rX = everyone may read, and enter folders; nothing becomes writable.
# Then run as an ordinary user. /data holds your saved presets (a volume, so they survive rebuilds).
RUN chmod -R a+rX /app \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin primo \
 && mkdir /data && chown primo /data
USER primo
VOLUME /data

EXPOSE 8000
# Healthy = the server accepts connections (a page request could get 401 in access-code mode).
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8000), 4).close()"

CMD ["python", "-m", "labelapp", "--container"]
