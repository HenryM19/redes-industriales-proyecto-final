# Comunicaciones · LoRaWAN (ChirpStack, nodo y gateway reales)

Proyecto final · Redes de Comunicación Industrial · DEET, Universidad de Cuenca.

Camino de radio del tanque TR-01: **nodo → LoRaWAN → gateway Microchip → ChirpStack → MQTT → Node-RED**.

```
nodo del tanque (hardware) ─► gateway ─UDP 1700─► ChirpStack ─► mosquitto :1884 ─► node-red ─► tablero / Odoo
                                              (decoder_planta.js decodifica la trama)
```

## Qué hay aquí

| Elemento | Qué es |
|---|---|
| `decoder_planta.js` | Códec de ChirpStack del tanque: temperatura, nivel, alarmas, `ts_nodo` y `ts_iso` (9 bytes, fPort 10). Se pega en el Device Profile → Payload codec |
| `probar_decoder.js` | Prueba del decoder con `node probar_decoder.js` |
| `nodo-tanque-sim/` | **Opcional, apagado por defecto**: nodo simulado solo para probar Node-RED u Odoo sin hardware. LoRaWAN se demuestra con el nodo y el gateway reales |
| `docker-compose.yml` | Solo define el nodo simulado, bajo el perfil `simulador` (no arranca con `up`) |

## ChirpStack no está en esta carpeta

La pila de ChirpStack está en `../ChirpStack` (sin bases de datos ni claves); sus datos propios no se copian
porque sus bases y respaldos contienen las claves de red (AppKey, NwkSKey/AppSKey), que no deben ir a
informes ni a repositorios.

```powershell
docker compose -f ..\..\ChirpStack\docker-compose.yml up -d
# Solo si se quiere el nodo simulado (opcional): docker compose --profile simulador up -d --build
```

| Servicio | Dirección |
|---|---|
| ChirpStack (web) | http://localhost:8081 |
| Broker MQTT (mosquitto de ChirpStack) | `localhost:1884` (desde contenedores: `host.docker.internal:1884`) |
| Gateway (UDP) | 1700 |

> Diferencias con la rúbrica: ChirpStack web en el 8081 (la rúbrica menciona el 8089) y el broker en el
> 1884 del PC (la rúbrica menciona `192.168.1.50:1883`). Si la sustentación se hace en la red del
> laboratorio, basta cambiar el nodo `Broker MQTT` de Node-RED y la variable `BROKER` del simulador.

## Probar el tanque sin hardware (regla R2 y «sin datos»)

El simulador se controla en vivo publicando en `planta/sim/tanque` (en PowerShell las comillas dobles
del JSON van con `\"`):

```powershell
docker exec chirpstack-docker-mosquitto-1 mosquitto_pub -t planta/sim/tanque -m '{\"nivel\":12}'    # alarma de nivel -> R2
docker exec chirpstack-docker-mosquitto-1 mosquitto_pub -t planta/sim/tanque -m '{\"nivel\":null}'  # vuelve a lo normal
docker exec chirpstack-docker-mosquitto-1 mosquitto_pub -t planta/sim/tanque -m '{\"silencio\":true}' # deja de enviar: aviso «sin datos»
```

Con el nodo real, Node-RED no cambia: recibe el mismo JSON por el mismo tópico
(`application/+/device/+/event/up`).

## Pendiente (requiere hardware)

- Nodo real del tanque (Heltec V3 / ESP32 PLC 14), join y uplinks con contador creciente.
- Verificar la pasarela HT-M7603 / gateway Microchip en línea y el objeto decodificado frente al monitor serie.
- Claves LoRaWAN: solo en `credenciales.h` y en ChirpStack, nunca en informes.

## Nodo del tanque con la Planta 2 simulada (Heltec V3)

`nodo-tanque-heltec/` es el firmware de la Heltec V3: recibe del panel de la Planta 2 (`../1_Proceso/planta-tanque`) el nivel y la
temperatura por serie, decide XV-01 y FAN-01 y envía la trama de 9 bytes (fPort 10) por LoRaWAN cada 20 s. `credenciales.h`
(AppKey) está en `.gitignore`: no se comparte. El `decoder_planta.js` decodifica además `valvula_llenado` y `ventilador`.
