# Image used by the node's container sandbox to run esptool.
# Build it once on the node:
#   podman build -t localhost/firmgrid-flasher:0.1 -f containers/flasher.Containerfile containers
FROM docker.io/library/python:3.12-slim
RUN python -m pip install --no-cache-dir "esptool==4.8.1" \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin flasher
USER flasher
ENTRYPOINT ["python", "-m", "esptool"]
