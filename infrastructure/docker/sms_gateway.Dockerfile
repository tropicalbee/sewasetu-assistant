FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir 'Flask>=3.1,<4'
COPY services/sms_gateway/app.py .
EXPOSE 8025
CMD ["python", "app.py"]
