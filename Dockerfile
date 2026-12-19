FROM python:3.12-slim

LABEL org.opencontainers.image.title="upd-ms-studio-sdk-action" \
      org.opencontainers.image.description="Update a ModelScope Studio SDK to the latest version and deep-restart the space" \
      org.opencontainers.image.source="https://github.com/worm-holes/upd-ms-studio-sdk-action" \
      org.opencontainers.image.licenses="Apache-2.0"

COPY requirements.txt /action/requirements.txt
RUN pip install --no-cache-dir -r /action/requirements.txt

COPY upd.py restart.py common.py /action/
COPY entrypoint.sh /action/entrypoint.sh
RUN chmod +x /action/entrypoint.sh

ENTRYPOINT ["/action/entrypoint.sh"]
