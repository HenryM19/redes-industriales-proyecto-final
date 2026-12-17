# nodo-tanque-sim: nodo LoRaWAN del tanque TR-01 simulado (publica ascendentes en el MQTT de ChirpStack).
FROM python:3.12-slim
RUN pip install --no-cache-dir paho-mqtt==2.1.0
WORKDIR /app
COPY nodo_tanque_sim.py .
CMD ["python", "-u", "nodo_tanque_sim.py"]
