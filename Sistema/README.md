# Sistema — Proyecto final de Redes de Comunicación Industrial

Proyecto final de la asignatura Redes de Comunicación Industrial. Estación de bombeo y reserva de agua, sin equipos físicos: la planta
y el PLC son contenedores Docker, organizados por **niveles de la pirámide CIM**.

```
 Gestión        5_Gestion         Odoo 17 + PostgreSQL            solicitudes de mantenimiento
 Planificación  4_Planificacion   (no implementada: no hay producción por lotes)
 Supervisión    3_Supervision     opcua-py · opcua-explorer · node-red     tablero «Planta»
 Control        2_Control         plc-bombeo (OpenPLC)            lógica de la bomba
 Proceso        1_Proceso         planta-sim                      sensores y actuadores (Modbus)
 Comunicaciones Comunicaciones    ChirpStack + hardware real     camino de radio (LoRaWAN)
```

## Flujo de datos

```
planta-sim ──Modbus 5020──► plc-bombeo ──Modbus 502──► opcua-py ──OPC UA──► node-red ──JSON-RPC──► odoo
 (esclavo)     (maestro del                (esclavo hacia arriba)                │ ▲
               Slave Device)                                                     │ └─ MQTT ◄─ ChirpStack ◄─ nodo del tanque
                                                                                 └──► MQTT planta/*  (broker de ChirpStack, :1884)
```

## Redes y contenedores

Red Docker `planta-net` (172.28.0.0/24), la crea `1_Proceso`; las demás capas se unen a ella (`external: true`).

| Capa | Contenedor | IP | Puerto PC → contenedor | Servicio |
|---|---|---|---|---|
| 1 | `planta-sim` | 172.28.0.30 | 5030 → 5020 · 8091 → 8090 | Modbus TCP esclavo · panel web |
| 2 | `plc-bombeo` | 172.28.0.10 | 502 → 502 · 8085 → 8080 | Modbus TCP (resumen hacia arriba) · web de OpenPLC |
| 3 | `opcua-py` | 172.28.0.21 | 4950 → 4840 | Servidor OPC UA (objeto `Bombeo`) |
| 3 | `opcua-explorer` | 172.28.0.22 | 8600 → 8600 | Editor y cliente OPC UA |
| 3 | `node-red` | 172.28.0.52 | 1880 → 1880 | Tablero y reglas R1/R2 |
| 5 | `odoo` | 172.28.0.60 | 8069 → 8069 | ERP, aplicación Mantenimiento |
| 5 | `odoo-db` | red interna | — | PostgreSQL 15 |
| Com. | pila ChirpStack (6 contenedores, proyecto aparte) | red propia | 8081 · 1884 · 1700 | LoRaWAN, broker MQTT |

El PC reenvía `puerto-PC:puerto-contenedor`; entre contenedores se usa IP (o nombre) y el puerto del contenedor.

## Arranque

```powershell
.\levantar_todo.ps1             # levanta todo en orden (1, 2, 3, 5, ChirpStack). LoRaWAN es hardware real: nodo y gateway no se simulan
py -3.13 5_Gestion\odoo_setup.py   # solo la primera vez (crea la base «banco» y los equipos)
.\levantar_todo.ps1 -Detener    # detiene todo (stop; conserva red, volúmenes y datos)
```

Primera vez en OpenPLC (web http://localhost:8085): Slave Device `planta-sim` (172.28.0.30:5020; DI 0/3,
Coils 0/2, IR 0/1, HR lectura 0/6, HR escritura 1/1) y subir `2_Control/programa_bomba.st`. Ver `2_Control/README.md`.

## Decisiones y diferencias con la rúbrica (declararlas en el informe)

| Rúbrica | Aquí | Motivo |
|---|---|---|
| OPC UA en `:4840` | `:4950` | el 4840 del PC lo ocupa el OPC UA Local Discovery Server |
| ChirpStack en `:8089` | `:8081` | pila propia ya existente |
| Broker `192.168.1.50:1883` | `localhost:1884` | mosquitto de la pila ChirpStack |
| Bomba «B-101» | `EB-01` | nombre que pide la guía |
| Web de OpenPLC en 8080 | 8085 | el 8080 del PC está ocupado |
| PLC y planta físicos | contenedores | cambio de alcance del proyecto |

## Seguridad

Entorno de laboratorio: las contraseñas no están en el repositorio; se definen en archivos `.env` (ver `.env.example`); no exponer fuera de la red del banco.

