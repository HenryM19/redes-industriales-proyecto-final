# Proyecto final — Redes de Comunicación Industrial

## Descripción del proyecto

En la industria, los datos de los equipos de campo llegan a los sistemas de supervisión y de gestión por protocolos distintos según el tipo de equipo y la distancia. Este proyecto integra tres de ellos en un solo sistema, organizado por los niveles de la pirámide CIM (norma IEC 62264-1): **Modbus TCP** para el control de una estación de bombeo, **OPC UA** para publicar sus datos hacia la supervisión y **LoRaWAN** para un tanque remoto sin red cableada. Ambos caminos terminan en un mismo tablero de **Node-RED** y en **Odoo**, donde una alarma sostenida crea una única solicitud de mantenimiento.

El sistema consta de dos plantas, simuladas por software, con dos caminos de comunicación:

- **Planta 1, estación de bombeo (EB-01).** Una planta simulada en Docker (`planta-sim`) es controlada por un PLC OpenPLC que se comunica con ella por Modbus TCP. El PLC protege la bomba aunque la red falle. Un servidor OPC UA lee el PLC y publica el objeto `Bombeo`, que Node-RED consume.
- **Planta 2, tanque de reserva (TR-01) y temperatura.** Un programa en Python simula el tanque y se comunica por serie USB con una placa **Heltec V3 real**, que hace de controlador y transmite por LoRaWAN a una **pasarela Microchip real**. ChirpStack decodifica los datos y los publica por MQTT hacia Node-RED.
- **Gestión.** Node-RED aplica dos reglas (R1 para la bomba y R2 para el tanque) y crea solicitudes en Odoo con antirrepetición. Si un dato envejece, el tablero muestra «SIN DATOS».

Solo la Heltec V3, la pasarela y la radio son hardware real; las dos plantas, el PLC y el resto de servicios corren por software. El informe técnico completo, con las pruebas y los resultados, está en `Informe/PF_Maldonado.pdf`.

**Autor:** Henry Maldonado · Maestría en Ciencias de la Ingeniería Eléctrica (MCIE), Universidad de Cuenca. Curso Redes de Comunicación Industrial, docente Pablo Barbecho. Trabajo individual.

## Arquitectura

Dos caminos de datos hacia un mismo tablero y un mismo ERP. Línea discontinua: planta simulada por software; recuadro grueso: equipo físico real.

```mermaid
flowchart LR
  subgraph P1["Planta 1: bombeo EB-01 (camino cableado)"]
    PS["planta-sim<br/>172.28.0.30"] <-->|"Modbus TCP 5020"| PLC["plc-bombeo (OpenPLC)<br/>172.28.0.10"]
    PLC <-->|"Modbus TCP 502"| UA["opcua-py<br/>servidor OPC UA"]
  end
  subgraph P2["Planta 2: tanque TR-01 (camino de radio)"]
    PT["planta-tanque (PC)<br/>:8092"] <-->|"serie USB 115200 8N1"| HE["Heltec V3 (real)<br/>control"]
    HE -->|"LoRaWAN US915 sub-banda 1"| GW["Pasarela Microchip (real)<br/>192.168.10.71"]
    GW -->|"UDP 1700"| CS["ChirpStack + Mosquitto<br/>:8081 / :1884"]
  end
  UA -->|"OPC UA 4840 (PC 4950)"| NR["Node-RED<br/>tablero unico :1880"]
  CS -->|"MQTT 1884"| NR
  NR -->|"HTTP JSON-RPC"| OD["Odoo 17<br/>:8069"]
  style PS stroke-dasharray: 5 5
  style PT stroke-dasharray: 5 5
  style HE stroke-width:3px
  style GW stroke-width:3px
```

Pirámide CIM (IEC 62264-1):

| Nivel | Planta 1 | Planta 2 |
|---|---|---|
| 4 ERP | Odoo (solicitudes de mantenimiento) | Odoo |
| 3 MES | Node-RED, pestaña Gestión (reglas R1/R2) | Node-RED, pestaña Gestión |
| 2 Supervisión | `opcua-py` + Node-RED | ChirpStack + Node-RED |
| 1 Control | `plc-bombeo` (OpenPLC) | Heltec V3 |
| 0 Campo | `planta-sim` | planta del tanque (Python) |

## Plantas simuladas

| Planta 1: estación de bombeo (`planta-sim`, :8091) | Planta 2: tanque y temperatura (`planta-tanque`, :8092) |
|---|---|
| ![Planta 1](docs/img/panel_planta_bombeo.png) | ![Planta 2](docs/img/panel_planta_tanque.png) |

Tablero único de Node-RED con los dos sistemas en línea:

![Tablero](docs/img/tablero_dos_sistemas.png)

## Contenido

```
Informe/       informe IEEE (PDF y fuente LaTeX), figuras, anexos y capturas de tráfico
Sistema/       0_Dashboard · 1_Proceso · 2_Control · 3_Supervision · 4_Planificacion · 5_Gestion · Comunicaciones
ChirpStack/    pila LoRaWAN (ChirpStack, Mosquitto, PostgreSQL, relevo de la pasarela) sin datos ni claves
```

Cada carpeta de `Sistema/` tiene su propio README. Resumen de arquitectura y puertos: `Sistema/README.md`.

## Requisitos

- Windows 10/11 (o Linux) con Docker Desktop y `docker compose`.
- Python 3.13 (planta del tanque, dashboard, `odoo_setup.py`).
- Para la planta 2 completa: placa Heltec WiFi LoRa 32 V3, gateway LoRaWAN Microchip en enlace directo con el PC (Ethernet 192.168.10.1/24, UDP 1700), Arduino CLI con el núcleo `esp32:esp32` y la librería RadioLib.
- La planta 1 funciona sin ningún hardware.

## Réplica paso a paso

**No hay contraseñas ni claves en el repositorio.** Cree usted los archivos `.env` y `credenciales.h` a partir de los `*.example`.

1. **Contraseñas locales.** Copie cada `.env.example` a `.env` y complete con valores propios:
   `ChirpStack/.env`, `Sistema/3_Supervision/.env`, `Sistema/5_Gestion/.env`.
   (Las claves de ChirpStack se generan con `openssl rand -base64 32`; ver `ChirpStack/configuration/chirpstack/chirpstack.toml`, campo `secret`.)
2. **Planta 1 y capas superiores:** desde `Sistema/`, `./levantar_todo.ps1` (levanta 1_Proceso, 2_Control, 3_Supervision, 5_Gestion y ChirpStack en orden; `-Detener` los detiene).
3. **PLC (primera vez):** en la web de OpenPLC (http://localhost:8085) cree su usuario, agregue el Slave Device `planta-sim` (172.28.0.30:5020) y suba `Sistema/2_Control/programa_bomba.st`. Detalle en `Sistema/2_Control/README.md`.
4. **Odoo (primera vez):** `py -3.13 Sistema/5_Gestion/odoo_setup.py` (crea la base `banco` y los equipos EB-01 y TR-01; requiere `ODOO_MASTER_PASSWORD` en el entorno).
5. **Planta 2:**
   - Gateway: apunte su servidor de paquetes a la IP del PC (puerto UDP 1700); la configuración del gateway no se modifica desde este repositorio.
   - ChirpStack (http://localhost:8081): registre el gateway, cree el perfil de dispositivo `heltec-v3-otaa-us915` (región US915, sub-banda 1, OTAA) con el decodificador `Sistema/Comunicaciones/decoder_planta.js` en la pestaña *Codec*, y un dispositivo con sus propios DevEUI y AppKey.
   - Firmware: copie `Sistema/Comunicaciones/nodo-tanque-heltec/credenciales.h.example` a `credenciales.h`, escriba allí los identificadores y la AppKey **de su dispositivo** y compile/grabe `nodo-tanque-heltec.ino` (`esp32:esp32:heltec_wifi_lora_32_V3`).
   - Planta del tanque: `Sistema/1_Proceso/planta-tanque/iniciar_planta_tanque.bat` (panel en http://localhost:8092; ajuste el puerto COM en `app.py` si no es COM9).
   - En la Heltec: botón PRG mantenido 1,5 s = LoRa encendido/apagado (arranca apagado); 3 s = apagar/encender la placa; pulsación corta = enviar ya.
6. **Tablero y reglas:** http://localhost:1880/dashboard/planta (Node-RED). Dashboard de estado general: `Sistema/0_Dashboard/Abrir_Dashboard.bat` (http://127.0.0.1:8095).
7. **Cliente OPC UA:** `opc.tcp://localhost:4950/lab/` (el puerto 4840 suele estar ocupado por el Local Discovery Server).

## Puertos usados en el PC

| Servicio | Puerto |
|---|---|
| Modbus TCP del PLC | 502 |
| Web de OpenPLC | 8085 |
| Panel planta 1 / planta 2 / dashboard | 8091 / 8092 / 8095 |
| OPC UA / Explorador | 4950 / 8600 |
| Node-RED | 1880 |
| Odoo | 8069 |
| ChirpStack / MQTT | 8081 / 1884 |

## Alcance y seguridad

Este repositorio es un trabajo académico de una asignatura. El sistema se ejecuta en un computador personal, con las plantas simuladas por software; la Heltec V3 y el gateway LoRaWAN se usan solo como material de práctica y no forman parte de una red LoRaWAN en producción. No se usan dispositivos finales ni infraestructura de la universidad.

Por eso las credenciales y los servicios son de práctica y están pensados para una red local de pruebas:

- No suba nunca `.env`, `credenciales.h`, volcados de ChirpStack ni capturas que muestren la AppKey, la NwkSKey o la AppSKey; el `.gitignore` los excluye.
- Defina sus propias contraseñas en los archivos `.env` y use sus propios identificadores y claves de dispositivo en ChirpStack.
- No exponga estos servicios a internet.
