FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    # Trust X-Forwarded-For only from the reverse proxy; set to its address.
    FORWARDED_ALLOW_IPS=127.0.0.1
COPY pyproject.toml README.md ./
COPY requirements/constraints-linux.txt requirements/
COPY src/ ./src/
RUN pip install --no-cache-dir -c requirements/constraints-linux.txt .

# Run unprivileged; named volumes inherit this ownership on first use.
RUN useradd --system --uid 10001 --no-create-home sevasetu \
    && mkdir -p /var/sewasetu/uploads /var/log/sewasetu \
    && chown -R sevasetu /var/sewasetu /var/log/sewasetu
USER sevasetu

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"]
CMD ["python", "-m", "uvicorn", "sevasetu.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log", "--proxy-headers"]
