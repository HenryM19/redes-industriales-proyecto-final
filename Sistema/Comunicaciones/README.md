# Comunicaciones · LoRaWAN del tanque

## En qué consiste

Es el camino de radio de la planta 2: lleva el nivel y la temperatura del tanque TR-01 desde una placa **Heltec V3 real**, que actúa como controlador, hasta Node-RED. Pasa por un **gateway Microchip real** y por un servidor **ChirpStack** propio. Esta carpeta contiene el firmware de la placa y el decodificador que ChirpStack usa para interpretar la trama.

![Gateway LoRaWAN en línea en ChirpStack.](img/lora_pasarelas.png)
*Gateway LoRaWAN en línea en ChirpStack.*

![Mensaje del ascendente en el broker MQTT.](img/lora_broker_fcnt11.png)
*Mensaje del ascendente en el broker MQTT.*

## Cómo funciona

```
planta del tanque (PC) ─serie USB─► Heltec V3 ─LoRaWAN─► gateway ─UDP 1700─► ChirpStack ─► Mosquitto :1884 ─► Node-RED ─► tablero / Odoo
                                                                           (decoder_planta.js decodifica la trama)
```

- **Firmware (`nodo-tanque-heltec/`).** Recibe cada segundo del panel de la planta 2 (`../1_Proceso/planta-tanque`) el nivel y la temperatura por serie, decide XV-01 y FAN-01 con histéresis y responde por la misma línea. Cada 20 s arma una trama de 9 bytes (fPort 10) y la transmite por LoRaWAN de clase A, activada por OTAA y sin confirmación. La pantalla OLED y el botón PRG (1,5 s: LoRa encendido o apagado; 3 s: apagar o encender la placa; pulsación corta: enviar ya) completan el nodo. La placa arranca con el LoRa apagado.
- **Trama de 9 bytes.** `[0]` banderas (versión 1, alarma de temperatura, alarma de nivel, XV-01, FAN-01); `[1..2]` temperatura en décimas de °C; `[3..4]` nivel en décimas de %; `[5..8]` epoch UTC.
- **Decodificador (`decoder_planta.js`).** Es el códec de ChirpStack: entrega temperatura, nivel, alarmas, `valvula_llenado`, `ventilador`, `ts_nodo` y `ts_iso`. Se pega en *Device profiles → perfil del dispositivo → pestaña Codec*. `probar_decoder.js` lo prueba con `node probar_decoder.js`.
- **ChirpStack.** Recibe los paquetes de la pasarela, los decodifica y publica cada ascendente por MQTT en `application/+/device/+/event/up`; Node-RED se suscribe a ese tema.
- **Nodo simulado (`nodo-tanque-sim/`).** Opcional y apagado por defecto: sirve para probar Node-RED y Odoo sin hardware. `docker-compose.yml` solo lo define, bajo el perfil `simulador`.

| Servicio | Dirección |
|---|---|
| ChirpStack (web) | http://localhost:8081 |
| Broker MQTT (Mosquitto de ChirpStack) | `localhost:1884` (desde contenedores: `host.docker.internal:1884`) |
| Gateway (UDP) | 1700 |

La guía menciona ChirpStack en el 8089 y el broker en `192.168.1.50:1883`; aquí son el 8081 y el 1884 del PC. Si la sustentación se hace en otra red, basta cambiar el nodo `Broker MQTT` de Node-RED.

## Requisitos

- Una Heltec WiFi LoRa 32 V3 con antena, Arduino CLI con el núcleo `esp32:esp32` y la biblioteca RadioLib.
- Un gateway LoRaWAN apuntado al PC (UDP 1700), en este proyecto con cable Ethernet directo (PC en `192.168.10.1/24`, gateway en `192.168.10.71`).
- Docker Desktop para la pila de ChirpStack.
- Un dispositivo registrado en ChirpStack con su DevEUI y su AppKey. Estas claves van solo en `credenciales.h` (que está en `.gitignore`; hay un `credenciales.h.example`) y en ChirpStack, nunca en informes ni en el repositorio.

## Uso

La pila de ChirpStack no está en esta carpeta, porque sus bases y respaldos contienen las claves de red:

```powershell
docker compose -f ..\..\ChirpStack\docker-compose.yml up -d
```

1. Crea en ChirpStack el perfil `heltec-v3-otaa-us915` (US915, sub-banda 1, OTAA) con `decoder_planta.js` y un dispositivo con tus claves.
2. Copia `nodo-tanque-heltec/credenciales.h.example` como `credenciales.h`, escribe tus datos, compila y graba la placa (`esp32:esp32:heltec_wifi_lora_32_V3`).
3. Arranca la planta 2 (`../1_Proceso/planta-tanque`), activa el LoRa con el botón PRG (1,5 s) y comprueba el *join* y los ascendentes en ChirpStack.

**Probar sin hardware.** Con el nodo simulado (`docker compose --profile simulador up -d --build`), publica en `planta/sim/tanque` (en PowerShell las comillas dobles del JSON van con `\"`):

```powershell
docker exec chirpstack-docker-mosquitto-1 mosquitto_pub -t planta/sim/tanque -m '{\"nivel\":12}'      # alarma de nivel -> R2
docker exec chirpstack-docker-mosquitto-1 mosquitto_pub -t planta/sim/tanque -m '{\"nivel\":null}'    # vuelve a lo normal
docker exec chirpstack-docker-mosquitto-1 mosquitto_pub -t planta/sim/tanque -m '{\"silencio\":true}' # deja de enviar: «sin datos»
```

Con el nodo real, Node-RED no cambia: recibe el mismo JSON por el mismo tema.
