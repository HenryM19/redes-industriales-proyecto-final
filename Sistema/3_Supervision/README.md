# Capa 3 · Supervisión (SCADA / HMI)

Proyecto final · Redes de Comunicación Industrial · DEET, Universidad de Cuenca.

## Qué hace esta capa

Toma lo que publica el PLC (capa 2) y lo ofrece a los clientes de supervisión:

```
plc-bombeo (172.28.0.10:502, Modbus) ──► opcua-py ──► UaExpert / opcua-explorer   (OPC UA)
                                     └─► node-red  ──► tablero «Planta»            (pendiente)
```

| Contenedor | IP en planta-net | Puerto PC → contenedor | Para qué |
|---|---|---|---|
| `opcua-py` | 172.28.0.21 | 4950 → 4840 | Servidor OPC UA. Lee HR0/1/4/5 del PLC y publica el objeto `Bombeo` (solo lectura) |
| `opcua-explorer` | 172.28.0.22 | 8600 → 8600 | Editor web de `opcua-py` y cliente OPC UA |
| `node-red` | 172.28.0.52 | 1880 → 1880 | Tablero «Planta» y reglas hacia Odoo (pendiente) |

El puerto 4840 del PC lo ocupa otro programa (OPC UA Local Discovery Server), por eso el servidor se
publica en **4950**: `opc.tcp://localhost:4950/lab/`.

## Modelo OPC UA (objeto `Bombeo`, namespace 2)

| NodeId | Origen en el PLC | Significado |
|---|---|---|
| `ns=2;s=Bombeo.Presion` | HR0 (`%QW0`) | Presión en cuentas (0–1023) |
| `ns=2;s=Bombeo.Bomba` | HR1 (`%QW1`) | 1 = bomba en marcha |
| `ns=2;s=Bombeo.Orden` | HR4 (`%QW4`) | 1 = orden de marcha enclavada |
| `ns=2;s=Bombeo.Alarma` | HR5 (`%QW5`) | 1 = disparo por sobrepresión |

Todas son de solo lectura: escribir en `Bombeo.Bomba` desde un cliente responde `BadUserAccessDenied`.

## Dónde está cada configuración

| Qué | Archivo |
|---|---|
| Qué variables hay y de qué registro del PLC salen | `opcua/modelo.json` |
| Código del servidor (lo **genera** el explorador desde el modelo) | `opcua/server.py` |
| Cómo se fabrica la imagen de `opcua-py` | `opcua/Dockerfile` |
| Contenedores, IPs y puertos | `docker-compose.yml` |
| Editor y generador | `opcua-explorer/` (`generator.py` convierte el modelo en `server.py`) |

Cambiar el modelo: editar en `http://localhost:8600` y «Guardar y reiniciar opcua-py», o editar
`modelo.json` y regenerar. Si el PLC no responde, el servidor deja la última lectura.

## Levantar

Primero `1_Proceso` y `2_Control` (esta capa se une a la red `planta-net`).

```powershell
docker compose up -d --build
docker compose ps
```

## Verificado

- `opcua-py` lee el PLC y entrega Presion, Bomba, Orden y Alarma con calidad Good.
- Escritura en `Bombeo.Bomba`: rechazada (`BadUserAccessDenied`).
- `opcua-explorer` (8600) y `node-red` (1880) responden HTTP 200.

## Node-RED: tablero «Planta» y reglas

Imagen propia (`nodered/Dockerfile`: imagen oficial + `@flowfuse/node-red-dashboard` + `node-red-contrib-opcua`).
Los flujos están en `nodered-data/flows.json` (montado en `/data`). Tablero: http://localhost:1880/dashboard/planta.

| Pestaña de flujo | Qué hace |
|---|---|
| Supervisión | Cliente OPC UA → `Bombeo.*` (cada 1 s) → MQTT `planta/bombeo/*`; broker de ChirpStack → `planta/lorawan/*`; vigilantes de antigüedad y «sin datos» (bomba 5 s, tanque 60 s) |
| Gestión | Reglas R1 (bomba) y R2 (tanque) → antirrepetición → solicitud en Odoo por JSON-RPC → `planta/erp/solicitud` |

Tablero único con los grupos EB-01 Bombeo y TR-01 Tanque. Conexiones: OPC UA `opc.tcp://opcua-py:4840/lab/`,
MQTT `host.docker.internal:1884` (mosquitto de ChirpStack), Odoo `http://odoo:8069` (variables `ODOO_*` del compose).
El flujo viene del trabajo previo (`firmware/Planta_Servidores/03_NodeRED`), adaptado a la red `planta-net`,
a los NodeId de este modelo (`Bombeo.Bomba` = marcha, `Bombeo.Orden`) y al nombre EB-01.

## Cambios respecto a ot-lab

- Se arregló el generador del explorador: con tipos enteros y origen Modbus escribía mal el valor
  (`TypeError`), y no toleraba que el PLC estuviera apagado.
- Red `planta-net` y nombres de contenedor de la rúbrica (`opcua-py`, `opcua-explorer`, `node-red`).

- De extremo a extremo (planta → PLC → OPC UA → Node-RED): `planta/bombeo/presion|bomba|alarma` llegan al
  broker; sobrepresión sostenida → **una** solicitud en Odoo y un mensaje en `planta/erp/solicitud`; nivel 12 %
  del nodo simulado (opcional, ya retirado) → una solicitud sobre TR-01; el camino de radio real queda para el hardware.

## Pendiente

- Revisar el aspecto del tablero en el navegador (solo se comprobó que sirve la página, HTTP 200) y la
  pestaña «Gestión» a mano.
- Probar con UaExpert (el cliente de la rúbrica); aquí se probó con un cliente `asyncua`.
- Prueba F6 en el tablero: parar `plc-bombeo` → aviso «sin datos» y bomba apagada.
