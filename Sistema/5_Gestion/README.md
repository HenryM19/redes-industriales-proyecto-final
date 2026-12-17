# Capa 5 · Gestión (ERP) — Odoo

Proyecto final · Redes de Comunicación Industrial · DEET, Universidad de Cuenca.

Odoo 17 con la aplicación **Mantenimiento**. Node-RED (capa 3) le crea una solicitud de mantenimiento
correctiva cuando hay alarma:

| Regla | Condición | Equipo | Prioridad |
|---|---|---|---|
| R1 | `Bombeo.Alarma` = 1 durante más de 10 s | EB-01 Bomba de impulsión | 3 |
| R2 | ascendente del tanque con alarma de nivel o temperatura | TR-01 Tanque de reserva | 2 |

**Antirrepetición:** antes de crear, Node-RED cuenta las solicitudes abiertas del equipo
(`search_count`, etapa no final). Si hay una, no crea otra. Al cerrarla (etapa *Repaired*) y repetirse la
alarma, crea una nueva. Cada creación se publica en MQTT en `planta/erp/solicitud`.

| Contenedor | IP en planta-net | Puerto PC → contenedor |
|---|---|---|
| `odoo` | 172.28.0.60 | 8069 → 8069 |
| `odoo-db` (PostgreSQL 15) | solo red interna del proyecto | — |

Node-RED llama a Odoo como `http://odoo:8069/jsonrpc` (variables `ODOO_*` en el compose de `3_Supervision`).

## Levantar (primera vez)

```powershell
docker compose up -d
py -3.13 odoo_setup.py     # crea la base «banco», instala Mantenimiento y crea EB-01 y TR-01 (~2 min)
py -3.13 prueba_antirrepeticion.py
```

Web: http://localhost:8069 (base `banco`, usuario y clave definidos en `.env`). Entorno de laboratorio:
credenciales de fábrica, no exponer fuera de la red del banco.

## Archivos

| Archivo | Para qué |
|---|---|
| `docker-compose.yml` | Odoo y PostgreSQL, volúmenes `odoo-db-data` y `odoo-web-data` |
| `odoo_setup.py` | Crea la base, instala el módulo y los equipos; guarda `equipos_odoo.json` |
| `odoo_jsonrpc.py` | Cliente mínimo de la API externa `/jsonrpc` (la misma llamada de Node-RED) |
| `prueba_antirrepeticion.py` | Ensaya crear / no duplicar / cerrar / volver a crear |

## Verificado

- `odoo_setup.py` desde cero: base creada, Mantenimiento instalada, equipos 1 (EB-01) y 2 (TR-01).
- `prueba_antirrepeticion.py`: 4 de 4 casos correctos.
- De extremo a extremo: sobrepresión en la planta → alarma del PLC → OPC UA → Node-RED → **una** solicitud
  sobre EB-01 (sostenerla no crea otra) y un mensaje en `planta/erp/solicitud`; ascendente del tanque con
  nivel 12 % → una solicitud sobre TR-01.
