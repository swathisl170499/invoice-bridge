FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 INVOICE_DB=/data/production.sqlite
WORKDIR /app
COPY pyproject.toml ./
COPY invoice_bridge ./invoice_bridge
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless && rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir '.[production]' && \
    groupadd --gid 10001 bridge && useradd --uid 10001 --gid 10001 --no-create-home bridge && \
    mkdir /data && chown bridge:bridge /data
COPY web ./web
COPY examples ./examples
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready',timeout=3)"
CMD ["uvicorn","invoice_bridge.production:create_app","--factory","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
