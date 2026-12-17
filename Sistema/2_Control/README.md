# Capa 2 - Control (PLC)

Nivel "Control" de la pirámide CIM: el equipo que vigila el proceso y decide.

## Contenedor

| Contenedor | IP | Puerto en el PC | Servicio |
|---|---|---|---|
| `plc-bombeo` | 172.28.0.10 | 8085 (web, interno 8080) y 502 (Modbus) | OpenPLC v3 (imagen `tuttas/openplc_v3`) |

Red `planta-net` (172.28.0.0/24), creada por la capa `1_Proceso`. Esa capa se arranca primero.
La web usa el 8085 porque el 8080 del PC lo ocupa otro programa.

## Roles Modbus

| Equipo | Rol | Qué hace |
|---|---|---|
| `plc-bombeo` (OpenPLC) | **Maestro / cliente** | Inicia la comunicación. En cada ciclo lee de la planta y escribe en ella |
| `planta-sim` (capa 1) | **Esclavo / servidor** | Guarda los valores y responde. Nunca inicia una comunicación |

OpenPLC además tiene su propio servidor Modbus (puerto 502), distinto del anterior: por ahí lo leerán capas superiores.

## Configuración (no está en archivos: se hace en la web de OpenPLC)

La conexión con la planta se define en la web, menú **Slave Devices**. Queda guardada dentro del contenedor.

| Campo | Valor |
|---|---|
| Device name | `planta-sim` |
| Protocol | Generic Modbus TCP Device |
| Slave ID | 1 |
| IP / puerto | 172.28.0.30 / 5020 (IP del contenedor, no `localhost`) |

| Tabla | Start | Size | Direcciones en el PLC |
|---|---|---|---|
| Discrete Inputs | 0 | 3 | `%IX100.0` - `%IX100.2` (pulsadores marcha, paro, rearme) |
| Coils | 0 | 2 | `%QX100.0` - `%QX100.1` (relés R0 bomba, R1 alarma) |
| Input Registers | 0 | 1 | `%IW100` (sin uso) |
| Holding Registers - Read | 0 | 6 | `%IW101` - `%IW106` (HR0 presión en `%IW101`) |
| Holding Registers - Write | 1 | 1 | `%QW100` (HR1, bomba en marcha) |

Los HR de lectura se ubican a continuación de los Input Registers, por eso HR0 cae en `%IW101`.

Registrar el dispositivo no basta: el PLC solo lee y escribe cuando el programa está compilado y en estado **Running**.

## Arranque

```powershell
docker compose up -d
```

## Programa de la bomba: `programa_bomba.st`

Se sube en la web de OpenPLC (Programs -> Upload program -> Compile -> Start PLC). Cada ciclo (50 ms):
lee pulsadores y presion, decide (marcha, paro, disparo > 818, rearme solo con pulsador y presion < 716),
escribe reles y bomba en la planta, y publica el resumen hacia arriba.

Lo que el PLC publica por su servidor Modbus (puerto 502), Holding Registers (Tabla PF.2):

| Direccion Modbus | Variable del PLC | Significado |
|---|---|---|
| HR0 | `%QW0` | Presion (cuentas) |
| HR1 | `%QW1` | Bomba en marcha (0/1) |
| HR4 | `%QW4` | Orden de marcha (0/1) |
| HR5 | `%QW5` | Alarma (0/1) |

Los pulsadores son Discrete Inputs de la planta: por Modbus solo se leen. Con la planta propia (plan A) se
pulsan desde su panel web (http://localhost:8091); la presion (HR0) se ajusta alli o por Modbus.

Dos detalles de OpenPLC que conviene conocer:
- La pestana **Monitoring** solo lista las variables cuando el PLC se arranca con el boton **Start PLC** de la
  web. Si arranca solo (ver abajo), la tabla sale vacia: hacer Stop y Start desde la web.
- Esa pestana separa cada linea del `.st` por espacios simples: las declaraciones con direccion llevan un solo
  espacio entre palabras (por eso el programa no alinea columnas) y no se debe escribir la palabra de direccion
  rodeada de espacios dentro de un comentario.

## Persistencia

La configuracion (Slave Device, programa y ajustes) vive en el volumen `openplc-data`, montado en
`/root/OpenPLC_v3/webserver`: sobrevive a `down`, `up` y `--force-recreate`. El ajuste **Start in run mode**
esta activado (`Start_run_mode=true` en `openplc.db`), asi que el PLC arranca solo en Running tras reiniciar el
contenedor. Si la red `planta-net` se recrea (por un `down` de `1_Proceso` con el PLC detenido), hay que recrear
el PLC: `docker compose up -d --force-recreate`.

## Verificado

Con un PLC y una planta de prueba aislados (no los de esta carpeta) se compilo el programa y se probaron:
marcha con enclavamiento, disparo a 900, alarma que se mantiene al bajar la presion, rearme bloqueado a 750,
rearme correcto a 700 y la publicacion en HR0, HR1, HR4 y HR5 del puerto 502.

En `plc-bombeo` (con la planta propia): marcha con enclavamiento, disparo por sobrepresion, rearme, y que al
detener el PLC la planta apaga la bomba (vigilante de `1_Proceso`).

## Pendiente

- Guardar siempre una copia del `.st` en esta carpeta (la configuracion vive en el volumen, pero el `.st` es la fuente).
