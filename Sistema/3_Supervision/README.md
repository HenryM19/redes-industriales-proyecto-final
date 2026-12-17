# Capa 3 · Supervisión (SCADA / HMI)

## En qué consiste

Es el nivel de supervisión (nivel 2 de la pirámide CIM). Toma los datos de las dos plantas y los ofrece a los clientes de supervisión: un servidor OPC UA con el objeto `Bombeo` de la planta 1, y un tablero único de Node-RED con los dos sistemas, que además aplica las reglas de gestión hacia Odoo.

![Tablero «Planta» de Node-RED con la bomba EB-01 y el tanque TR-01.](img/tablero_dos_sistemas.png)
*Tablero «Planta» de Node-RED con la bomba EB-01 y el tanque TR-01.*

![Flujo de Supervisión de Node-RED para la bomba.](img/nr_flujo_bombeo.png)
*Flujo de Supervisión de Node-RED para la bomba.*

## Cómo funciona

```
plc-bombeo (172.28.0.10:502, Modbus) ──► opcua-py ──► UaExpert / opcua-explorer / node-red   (OPC UA)
ChirpStack (MQTT :1884) ───────────────────────────────────────────────────► node-red ──► tablero «Planta», reglas y Odoo
```

| Contenedor | IP en planta-net | Puerto PC → contenedor | Para qué |
|---|---|---|---|
| `opcua-py` | 172.28.0.21 | 4950 → 4840 | Servidor OPC UA: lee HR0/1/4/5 del PLC cada 0,5 s y publica el objeto `Bombeo` (solo lectura) |
| `opcua-explorer` | 172.28.0.22 | 8600 → 8600 | Editor web de `opcua-py` y cliente OPC UA |
| `node-red` | 172.28.0.52 | 1880 → 1880 | Tablero «Planta» y reglas hacia Odoo |

El puerto 4840 del PC lo ocupa otro programa (OPC UA Local Discovery Server), por eso el servidor se publica en **4950**: `opc.tcp://localhost:4950/lab/`.

**Modelo OPC UA** (objeto `Bombeo`, espacio de nombres 2). Todas las variables son de solo lectura: escribir en `Bombeo.Bomba` desde un cliente responde `BadUserAccessDenied`. Si el PLC no responde, el servidor deja la última lectura.

| NodeId | Origen en el PLC | Significado |
|---|---|---|
| `ns=2;s=Bombeo.Presion` | HR0 (`%QW0`) | Presión en cuentas (0–1023) |
| `ns=2;s=Bombeo.Bomba` | HR1 (`%QW1`) | 1 = bomba en marcha |
| `ns=2;s=Bombeo.Orden` | HR4 (`%QW4`) | 1 = orden de marcha enclavada |
| `ns=2;s=Bombeo.Alarma` | HR5 (`%QW5`) | 1 = disparo por sobrepresión |

**Node-RED.** Imagen propia (`nodered/Dockerfile`: imagen oficial más `@flowfuse/node-red-dashboard` y `node-red-contrib-opcua`). Los flujos están en `nodered-data/flows.json`. El tablero es http://localhost:1880/dashboard/planta, con los grupos EB-01 Bombeo y TR-01 Tanque.

| Pestaña de flujo | Qué hace |
|---|---|
| Supervisión | Cliente OPC UA → `Bombeo.*` (cada 1 s) → MQTT `planta/bombeo/*`; broker de ChirpStack → `planta/lorawan/*`; vigilantes de antigüedad y «sin datos» (bomba 5 s, tanque 60 s) |
| Gestión | Reglas R1 (bomba) y R2 (tanque) → antirrepetición → solicitud en Odoo por JSON-RPC → `planta/erp/solicitud` |

Conexiones: OPC UA `opc.tcp://opcua-py:4840/lab/`, MQTT `host.docker.internal:1884` (el Mosquitto de ChirpStack) y Odoo `http://odoo:8069` (variables `ODOO_*` del compose).

**Dónde está cada configuración**

| Qué | Archivo |
|---|---|
| Variables y registro del PLC de donde salen | `opcua/modelo.json` |
| Código del servidor (lo genera el explorador desde el modelo) | `opcua/server.py` |
| Imagen de `opcua-py` | `opcua/Dockerfile` |
| Contenedores, IPs y puertos | `docker-compose.yml` |
| Editor y generador | `opcua-explorer/` (`generator.py` convierte el modelo en `server.py`) |

## Requisitos

- Docker Desktop.
- Las capas `1_Proceso` y `2_Control` arrancadas antes: esta capa se une a la red `planta-net`.
- Una copia de `.env.example` como `.env`, con el usuario y la clave de tu Odoo (los usa Node-RED).
- Un cliente OPC UA como UaExpert, opcional.

## Uso

```powershell
docker compose up -d --build
docker compose ps
```

Para cambiar el modelo, edítalo en http://localhost:8600 y usa «Guardar y reiniciar opcua-py», o edita `modelo.json` y regenera el servidor.

## Verificado

- `opcua-py` entrega Presion, Bomba, Orden y Alarma con calidad Good; la escritura en `Bombeo.Bomba` es rechazada.
- De extremo a extremo: `planta/bombeo/presion|bomba|alarma` llegan al broker; una sobrepresión sostenida crea una única solicitud en Odoo y un mensaje en `planta/erp/solicitud`.
- El generador del explorador se corrigió: con tipos enteros y origen Modbus escribía mal el valor y no toleraba el PLC apagado.
