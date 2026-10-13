FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install --no-cache-dir .

RUN mkdir -p /var/sewasetu/uploads /var/log/sewasetu

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "sevasetu.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
