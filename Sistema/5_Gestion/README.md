# Capa 5 · Gestión (ERP) — Odoo

## En qué consiste

Es el nivel de gestión (nivel 4 de la pirámide CIM): Odoo 17 con la aplicación **Mantenimiento**. Guarda los equipos EB-01 (bomba de impulsión) y TR-01 (tanque de reserva) y recibe de Node-RED las solicitudes de mantenimiento correctivo cuando hay una alarma.

![Solicitudes de mantenimiento en Odoo.](img/r2_odoo_cerradas.png)
*Solicitudes de mantenimiento en Odoo.*

## Cómo funciona

Node-RED (capa 3) llama a Odoo por JSON-RPC (`http://odoo:8069/jsonrpc`) y aplica una regla por planta:

| Regla | Condición | Equipo | Prioridad |
|---|---|---|---|
| R1 | `Bombeo.Alarma` = 1 durante más de 10 s | EB-01 Bomba de impulsión | 3 |
| R2 | Ascendente del tanque con alarma de nivel o de temperatura | TR-01 Tanque de reserva | 2 |

**Antirrepetición.** Antes de crear, Node-RED cuenta las solicitudes abiertas del equipo (`search_count`, etapa no final). Si hay una, no crea otra. Al cerrarla (etapa *Repaired*) y repetirse la alarma, crea una nueva. Cada creación se publica en MQTT en `planta/erp/solicitud`.

| Contenedor | IP en planta-net | Puerto PC → contenedor |
|---|---|---|
| `odoo` | 172.28.0.60 | 8069 → 8069 |
| `odoo-db` (PostgreSQL 15) | solo red interna del proyecto | — |

| Archivo | Para qué |
|---|---|
| `docker-compose.yml` | Odoo y PostgreSQL, con los volúmenes `odoo-db-data` y `odoo-web-data` |
| `odoo_setup.py` | Crea la base, instala el módulo y los equipos; guarda `equipos_odoo.json` |
| `odoo_jsonrpc.py` | Cliente mínimo de la API externa `/jsonrpc` (la misma llamada de Node-RED) |
| `prueba_antirrepeticion.py` | Ensaya crear, no duplicar, cerrar y volver a crear |

## Requisitos

- Docker Desktop y Python 3.13.
- La red `planta-net` creada por `1_Proceso`.
- Una copia de `.env.example` como `.env` con la clave de la base de datos de Odoo. Para `odoo_setup.py`, la clave maestra de Odoo en la variable de entorno `ODOO_MASTER_PASSWORD`.

## Uso (primera vez)

```powershell
docker compose up -d
py -3.13 odoo_setup.py     # crea la base «banco», instala Mantenimiento y crea EB-01 y TR-01 (unos 2 min)
py -3.13 prueba_antirrepeticion.py
```

La web está en http://localhost:8069 (base `banco`). Es un entorno de práctica: no lo expongas a internet.

## Verificado

- `odoo_setup.py` desde cero: base creada, Mantenimiento instalada, equipos 1 (EB-01) y 2 (TR-01).
- `prueba_antirrepeticion.py`: 4 de 4 casos correctos.
- De extremo a extremo: una sobrepresión en la planta crea una única solicitud sobre EB-01 (sostenerla no crea otra) y un mensaje en `planta/erp/solicitud`; un ascendente del tanque con nivel 12 % crea una única solicitud sobre TR-01.
