# Capa 1 · Proceso — planta simulada

Proyecto final · Redes de Comunicación Industrial · DEET, Universidad de Cuenca.

Estación de bombeo simulada en un contenedor (`planta-sim`). Es el equipo de campo: **esclavo Modbus TCP**
(no decide nada; el PLC de la capa 2 lo lee y le escribe) y, sobre la misma memoria, un **panel web** donde
el operador pulsa marcha/paro/rearme y ajusta la presión P1.

| Dato | Valor |
|---|---|
| Contenedor / IP | `planta-sim` / 172.28.0.30 en `planta-net` (172.28.0.0/24, la crea este compose) |
| Modbus TCP | contenedor 5020 → PC **5030** |
| Panel web | contenedor 8090 → PC **8091** (http://localhost:8091) |

## Mapa de memoria (Tabla PF.2)

Dirección Modbus (0-based) = clave de `modbus/server.json` − 1.

| Tabla | Dir. | Significado | Quién escribe |
|---|---|---|---|
| Discrete input | 0 / 1 / 2 | Pulsadores marcha (I16), paro (I17), rearme (I18) | el panel (solo lectura por Modbus) |
| Coil | 0 | R0 relé de la bomba | el PLC |
| Coil | 1 | R1 relé de alarma | el PLC |
| Input register | 0 | sin uso (evita el desfase de direcciones en OpenPLC) | — |
| Holding register | 0 | Presión en cuentas (0–1023; 716 = 7,0 bar, 818 = 8,0 bar) | el panel (P1) |
| Holding register | 1 | Bomba en marcha | el PLC (ventana de escritura) |
| Holding register | 4 / 5 | Orden / Alarma | el PLC publica en su puerto 502 |

## Archivos

| Archivo | Para qué |
|---|---|
| `docker-compose.yml` | **Plan A**: planta propia (`build: ./planta-sim`) |
| `docker-compose.oitc.yml` | **Plan B**: imagen `oitc/modbus-server` (sin panel ni vigilante) |
| `modbus/server.json` | Registros y valores iniciales (los dos planes lo usan) |
| `planta-sim/app.py` | Servidor Modbus + panel web + vigilante del PLC |
| `planta-sim/panel.html` | Esquema de la planta (SVG) y mando manual |
| `planta-sim/Dockerfile` | Receta de la imagen (`panel.html` y `app.py` van **dentro**: reconstruir con `--build`) |

Cambiar de plan: `docker compose down` y luego `up -d` (plan A) o `docker compose -f docker-compose.oitc.yml up -d` (plan B).

## Vigilante del PLC (prueba F6)

Cada escritura Modbus del PLC sobre los coils cuenta como latido. Si pasan más de `TIEMPO_SIN_PLC_S`
(3 s) sin latido, la planta **apaga la bomba** (coil 0 y HR1 a 0) y `/api/estado` devuelve `plc_ok: false`
(el panel muestra «PLC sin señal»). Al volver el PLC, `plc_ok` vuelve a `true` y el PLC retoma el control.
Con el plan B (oitc) no existe este vigilante.

## API del panel

`GET /api/estado` → `{di, co, hr, modo, plc_ok, plc_edad_s}`; `POST /api/pulsador {indice, valor}`,
`/api/presion {valor}`, `/api/modo {modo}` (`manual` | `auto`: en auto la presión sube con la bomba y baja sin ella).

## Verificado

- El PLC lee presión y pulsadores y escribe relés; panel y Modbus ven la misma memoria.
- Vigilante: marcha → `docker stop plc-bombeo` → a los 3 s `plc_ok=false` y bomba apagada → al volver el PLC, `plc_ok=true`.
