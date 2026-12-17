# Sistema — supervisión integrada de una estación de bombeo y un tanque remoto

## En qué consiste

Este directorio contiene todo el sistema del proyecto final de la asignatura Redes de Comunicación Industrial. Reúne dos plantas simuladas, con dos caminos de comunicación distintos, en una sola pirámide CIM (IEC 62264-1): una estación de bombeo que usa Modbus TCP y OPC UA, y un tanque remoto que usa LoRaWAN. Ambos caminos terminan en un tablero de Node-RED y en Odoo, que crea las solicitudes de mantenimiento.

![Dashboard de la arquitectura: las dos plantas, sus capas y el estado de cada componente.](img/dashboard.png)
*Dashboard de la arquitectura: las dos plantas, sus capas y el estado de cada componente.*

![Tablero único de Node-RED con los dos sistemas en línea.](img/tablero_dos_sistemas.png)
*Tablero único de Node-RED con los dos sistemas en línea.*

## Cómo funciona

Cada carpeta numerada es un nivel de la pirámide, de abajo hacia arriba:

| Carpeta | Nivel | Qué contiene |
|---|---|---|
| `1_Proceso` | 0 Campo | Las dos plantas simuladas: la estación de bombeo (contenedor `planta-sim`) y el tanque con temperatura (programa en Python) |
| `2_Control` | 1 Control | El PLC `plc-bombeo` (OpenPLC) y su programa de la bomba |
| `Comunicaciones` | 1–2 | El camino LoRaWAN: firmware de la Heltec V3 (control del tanque), decodificador de ChirpStack |
| `3_Supervision` | 2 Supervisión | Servidor OPC UA (`opcua-py`), su editor y Node-RED (tablero y reglas) |
| `4_Planificacion` | 3 MES | Sin contenedores: lo cumple la pestaña Gestión de Node-RED |
| `5_Gestion` | 4 ERP | Odoo 17 con la aplicación Mantenimiento |
| `0_Dashboard` | — | Panel local que muestra la arquitectura y el estado de los componentes |

El dato de la planta 1 recorre `planta-sim → plc-bombeo → opcua-py → node-red → odoo` (Modbus TCP, Modbus TCP, OPC UA, JSON-RPC). El de la planta 2 recorre `planta del tanque → Heltec V3 → pasarela → ChirpStack → node-red → odoo` (serie, LoRaWAN, UDP/MQTT, JSON-RPC).

| Capa | Contenedor | IP | Puerto PC → contenedor | Servicio |
|---|---|---|---|---|
| 1 | `planta-sim` | 172.28.0.30 | 5030 → 5020 · 8091 → 8090 | Modbus TCP esclavo · panel web |
| 2 | `plc-bombeo` | 172.28.0.10 | 502 → 502 · 8085 → 8080 | Modbus TCP (resumen hacia arriba) · web de OpenPLC |
| 3 | `opcua-py` | 172.28.0.21 | 4950 → 4840 | Servidor OPC UA (objeto `Bombeo`) |
| 3 | `opcua-explorer` | 172.28.0.22 | 8600 → 8600 | Editor y cliente OPC UA |
| 3 | `node-red` | 172.28.0.52 | 1880 → 1880 | Tablero y reglas R1/R2 |
| 5 | `odoo` | 172.28.0.60 | 8069 → 8069 | ERP, aplicación Mantenimiento |
| 5 | `odoo-db` | red interna | — | PostgreSQL 15 |
| Com. | pila ChirpStack (seis contenedores, proyecto aparte) | red propia | 8081 · 1884 · 1700 | LoRaWAN y broker MQTT |

Los contenedores se comunican en la red Docker `planta-net` (172.28.0.0/24), que crea `1_Proceso`; las demás capas se unen a ella. Entre contenedores se usa la IP o el nombre y el puerto del contenedor; desde el PC, el puerto publicado.

## Decisiones y diferencias con la guía

| La guía | Aquí | Motivo |
|---|---|---|
| OPC UA en `:4840` | `:4950` | El 4840 del PC lo ocupa el OPC UA Local Discovery Server |
| ChirpStack en `:8089` | `:8081` | Pila propia |
| Broker en `192.168.1.50:1883` | `localhost:1884` | Mosquitto de la pila ChirpStack |
| Bomba «B-101» | `EB-01` | Nombre que pide la guía |
| Web de OpenPLC en `:8080` | `:8085` | El 8080 del PC está ocupado |
| PLC y planta físicos | Contenedores y programas | Cambio de alcance del proyecto |

## Requisitos

- Windows 10/11 (o Linux) con Docker Desktop y `docker compose`.
- Python 3.13 (planta del tanque, dashboard y `odoo_setup.py`).
- Para la planta 2 completa: una Heltec WiFi LoRa 32 V3, un gateway LoRaWAN en enlace directo con el PC y Arduino CLI. La planta 1 funciona sin hardware.
- Las contraseñas se definen en archivos `.env` (hay un `.env.example` por capa). No se suben al repositorio.

## Puesta en marcha

```powershell
.\levantar_todo.ps1                # levanta las capas en orden (1, 2, 3, 5 y ChirpStack)
py -3.13 5_Gestion\odoo_setup.py   # solo la primera vez: crea la base «banco» y los equipos
.\levantar_todo.ps1 -Detener       # detiene todo (conserva red, volúmenes y datos)
```

En OpenPLC (http://localhost:8085), la primera vez hay que registrar el Slave Device `planta-sim` y subir `2_Control/programa_bomba.st` (ver `2_Control/README.md`). La planta 2 se arranca con `1_Proceso/planta-tanque/iniciar_planta_tanque.bat`.

## Alcance y seguridad

Es un trabajo académico: las plantas son simuladas y el gateway y la Heltec V3 se usan solo como material de práctica, no como una red LoRaWAN en producción. Las contraseñas se definen en archivos `.env` y no están en el repositorio; los servicios son de práctica y no deben exponerse a internet. Las claves LoRaWAN (AppKey, NwkSKey, AppSKey) no van a informes, imágenes ni repositorios.
