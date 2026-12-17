# Capa 1 · Proceso — las plantas simuladas

## En qué consiste

Esta capa es el equipo de campo del sistema (nivel 0 de la pirámide CIM). Tiene las dos plantas, simuladas por software: la estación de bombeo EB-01 (contenedor `planta-sim`) y el tanque de reserva TR-01 con la temperatura de su caseta (programa en Python, carpeta `planta-tanque`). Ninguna decide nada: solo guardan sensores y actuadores y obedecen al controlador de la capa superior.

![Panel de la planta 1: estación de bombeo EB-01.](img/planta_bombeo.png)
*Panel de la planta 1: estación de bombeo EB-01.*

![Panel de la planta 2: tanque TR-01 y temperatura del sitio.](img/planta_tanque.png)
*Panel de la planta 2: tanque TR-01 y temperatura del sitio.*

## Cómo funciona

**Planta 1, estación de bombeo (`planta-sim`).** Un programa en Python corre en un contenedor y actúa sobre una misma memoria como servidor Modbus TCP esclavo (puerto 5020) y como panel web (puerto 8090). El panel representa el depósito, la bomba EB-01, el manómetro PT-01, la válvula P1 y tres pulsadores (marcha, paro y rearme); el operador los pulsa y ajusta la presión desde allí. El PLC de la capa 2 es el maestro: lee los pulsadores y la presión y escribe los relés de la bomba y de la alarma.

| Dato | Valor |
|---|---|
| Contenedor / IP | `planta-sim` / 172.28.0.30 en `planta-net` (172.28.0.0/24, la crea este compose) |
| Modbus TCP | contenedor 5020 → PC **5030** |
| Panel web | contenedor 8090 → PC **8091** (http://localhost:8091) |

Mapa de memoria (Tabla PF.2). La dirección Modbus (0-based) es la clave de `modbus/server.json` menos 1.

| Tabla | Dirección | Significado | Quién escribe |
|---|---|---|---|
| Discrete input | 0 / 1 / 2 | Pulsadores marcha, paro y rearme | el panel (solo lectura por Modbus) |
| Coil | 0 / 1 | Relé R0 de la bomba / relé R1 de la alarma | el PLC |
| Input register | 0 | Sin uso (evita el desfase de direcciones en OpenPLC) | — |
| Holding register | 0 | Presión en cuentas (0–1023; 716 = 7,0 bar, 818 = 8,0 bar) | el panel (P1) |
| Holding register | 1 | Bomba en marcha | el PLC |
| Holding register | 4 / 5 | Orden / Alarma (el PLC las publica en su puerto 502) | el PLC |

**Vigilante del PLC.** Cada escritura Modbus del PLC sobre los coils cuenta como latido. Si pasan más de 3 s sin latido, la planta apaga la bomba (coil 0 y HR1 a 0) y `/api/estado` devuelve `plc_ok: false` (el panel muestra «PLC sin señal»). Al volver el PLC, `plc_ok` vuelve a `true` y el PLC retoma el control.

**Planta 2, tanque y temperatura (`planta-tanque`).** Un programa en Python corre en el PC, no en Docker, porque necesita el puerto serie USB de la Heltec V3. Modela el tanque TR-01 (sensor de nivel LT-01, válvula de llenado XV-01 y consumo) y la caseta (sensor de temperatura TT-01 y ventilador FAN-01). Cada variable tiene un modo Automático y un modo Manual en el que el operador fija el valor. Se comunica con la Heltec por serie a 115200 baudios, 8N1: cada segundo envía `S,<nivel en décimas de %>,<temperatura en décimas de °C>,<epoch UTC>` y recibe `A,<XV-01>,<FAN-01>` con 0 o 1 por actuador. Tras 8 s sin una orden válida cierra XV-01 y para FAN-01 (estado seguro). Su detalle está en `planta-tanque/README.md`.

## Archivos

| Archivo | Para qué |
|---|---|
| `docker-compose.yml` | Plan A: planta propia (`build: ./planta-sim`) |
| `docker-compose.oitc.yml` | Plan B: imagen `oitc/modbus-server` (sin panel ni vigilante) |
| `modbus/server.json` | Registros y valores iniciales |
| `planta-sim/app.py` | Servidor Modbus, panel web y vigilante |
| `planta-sim/panel.html` | Esquema de la planta (SVG) y mando manual |
| `planta-sim/Dockerfile` | Receta de la imagen (`panel.html` y `app.py` van dentro: reconstruir con `--build`) |
| `planta-tanque/` | Planta 2: `app.py`, `panel.html` e `iniciar_planta_tanque.bat` |

## Requisitos

- Docker Desktop (planta 1) y Python 3.13 con `pyserial` (planta 2).
- La capa 1 se arranca primero: crea la red `planta-net` de las demás.

## Uso

```powershell
docker compose up -d --build         # planta 1; panel en http://localhost:8091
planta-tanque\iniciar_planta_tanque.bat   # planta 2; panel en http://localhost:8092
```

Para cambiar de plan, `docker compose down` y luego `up -d` (plan A) o `docker compose -f docker-compose.oitc.yml up -d` (plan B).

API del panel de la planta 1: `GET /api/estado` devuelve `{di, co, hr, modo, plc_ok, plc_edad_s}`; `POST /api/pulsador {indice, valor}`, `/api/presion {valor}` y `/api/modo {modo}` (`manual` o `auto`: en auto la presión sube con la bomba y baja sin ella).

## Verificado

- El PLC lee presión y pulsadores y escribe relés; el panel y Modbus ven la misma memoria.
- Vigilante: marcha → detener `plc-bombeo` → a los 3 s `plc_ok=false` y bomba apagada → al volver el PLC, `plc_ok=true`.
