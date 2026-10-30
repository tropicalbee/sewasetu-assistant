FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir 'Flask==3.1.3' 'Werkzeug==3.1.9'
COPY services/sms_gateway/app.py .
RUN useradd --system --uid 10002 --no-create-home smsgw
USER smsgw
EXPOSE 8025
CMD ["python", "app.py"]
