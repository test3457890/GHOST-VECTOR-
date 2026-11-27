FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OUTPUT_DIR=/app/data PORT=8080
# The base image advertises its bundled setuptools in an env var. We remove setuptools
# below, so clear the stale metadata too (otherwise image scanners still report it).
ENV PYTHON_SETUPTOOLS_VERSION= PYTHON_PIP_VERSION=
WORKDIR /app
# Pull in the latest Debian security fixes (the image scan in CI fails on fixable HIGH/CRITICAL).
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
COPY app/requirements.txt .
# Build tools are not needed at runtime, so remove them (smaller attack surface).
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt \
    && pip uninstall -y setuptools wheel \
    && find /usr/local/lib -depth \( -name 'setuptools*' -o -name 'wheel-*' \) -exec rm -rf {} + \
    && rm -rf /usr/local/lib/python3.12/ensurepip/_bundled
COPY app/ /app/
COPY entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh && useradd -m ctf && mkdir -p /app/data && chown -R ctf /app/data
USER ctf
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/health')"
ENTRYPOINT ["/entrypoint.sh"]
