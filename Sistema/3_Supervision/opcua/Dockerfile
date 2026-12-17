# opcua-py: servidor OPC UA (asyncua) que lee el PLC por Modbus y lo publica como el objeto Bombeo.
# server.py lo GENERA el Explorador OPC UA a partir de modelo.json; aqui solo se instalan las librerias.
FROM python:3.12-slim
# asyncua: servidor OPC UA | pymodbus: lee el PLC por Modbus TCP | cryptography: politicas cifradas (opcional)
RUN pip install --no-cache-dir asyncua==2.1.0 pymodbus==3.12.1 cryptography
COPY server.py /app/server.py
CMD ["python", "-u", "/app/server.py"]
