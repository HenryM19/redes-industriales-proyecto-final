FROM python:3.12-alpine
RUN pip install --no-cache-dir pg8000==1.31.2
WORKDIR /app
CMD ["python", "-u", "/app/relay.py"]
