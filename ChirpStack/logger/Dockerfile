FROM python:3.12-alpine
RUN pip install --no-cache-dir paho-mqtt==2.*
COPY logger.py /app/logger.py
WORKDIR /app
CMD ["python", "logger.py"]
