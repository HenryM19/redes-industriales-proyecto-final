# node-red: imagen oficial + los dos nodos que usa el flujo de la planta.
#   @flowfuse/node-red-dashboard  -> tablero «Planta» (Dashboard 2.0)
#   node-red-contrib-opcua        -> cliente OPC UA que lee el objeto Bombeo de opcua-py
# Los flujos (flows.json) NO van en la imagen: se montan desde ./nodered-data (ver docker-compose.yml).
FROM nodered/node-red:latest
RUN npm install --no-audit --no-fund --omit=dev @flowfuse/node-red-dashboard@~1.36.0 node-red-contrib-opcua@~0.2.355
