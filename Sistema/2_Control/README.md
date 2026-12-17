# Capa 2 · Control — el PLC de la bomba

## En qué consiste

Es el nivel de control de la planta 1 (nivel 1 de la pirámide CIM): un PLC simulado con OpenPLC, en el contenedor `plc-bombeo`, que vigila la estación de bombeo y decide. Su lógica protege la bomba aunque la red de arriba falle.

![Monitoreo de las variables del programa del PLC en la web de OpenPLC.](img/openplc_monitoring.png)
*Monitoreo de las variables del programa del PLC en la web de OpenPLC.*

## Cómo funciona

OpenPLC ejecuta cada 50 ms el programa `programa_bomba.st`, escrito en Texto Estructurado. En cada ciclo:

1. **Lee** de la planta los pulsadores de marcha, paro y rearme, y la presión.
2. **Decide:** la marcha se enclava (el paro tiene prioridad); una presión mayor que 818 cuentas (8,0 bar) dispara la alarma, que se mantiene sola; el rearme exige el pulsador y una presión menor que 716 cuentas (7,0 bar); tras un disparo hay que volver a dar marcha.
3. **Escribe** en la planta los relés R0 (bomba) y R1 (alarma) y el estado de la bomba.
4. **Publica** hacia arriba, en su propio servidor Modbus (puerto 502), un resumen de cuatro registros.

Roles Modbus: `plc-bombeo` es **maestro** de `planta-sim` (inicia la comunicación y lee y escribe en cada ciclo) y a la vez **esclavo** de las capas superiores en el puerto 502. `planta-sim` solo guarda valores y responde.

| Contenedor | IP | Puerto en el PC | Servicio |
|---|---|---|---|
| `plc-bombeo` | 172.28.0.10 | 8085 (web, interno 8080) y 502 (Modbus) | OpenPLC v3 (imagen `tuttas/openplc_v3`) |

Lo que publica el PLC (Holding Registers, Tabla PF.2):

| Dirección | Variable | Significado |
|---|---|---|
| HR0 | `%QW0` | Presión (cuentas) |
| HR1 | `%QW1` | Bomba en marcha (0/1) |
| HR4 | `%QW4` | Orden de marcha (0/1) |
| HR5 | `%QW5` | Alarma (0/1) |

Conexión con la planta (menú **Slave Devices** de la web; queda guardada en el contenedor):

| Campo | Valor |
|---|---|
| Device name / Protocol / Slave ID | `planta-sim` / Generic Modbus TCP Device / 1 |
| IP y puerto | 172.28.0.30 y 5020 (la IP del contenedor, no `localhost`) |

| Tabla | Start | Size | Direcciones en el PLC |
|---|---|---|---|
| Discrete Inputs | 0 | 3 | `%IX100.0`–`%IX100.2` (pulsadores marcha, paro, rearme) |
| Coils | 0 | 2 | `%QX100.0`–`%QX100.1` (relés R0 y R1) |
| Input Registers | 0 | 1 | `%IW100` (sin uso) |
| Holding Registers, lectura | 0 | 6 | `%IW101`–`%IW106` (HR0 presión en `%IW101`) |
| Holding Registers, escritura | 1 | 1 | `%QW100` (HR1, bomba en marcha) |

## Requisitos

- Docker Desktop.
- La capa `1_Proceso` arrancada antes: crea la red `planta-net` (172.28.0.0/24) y la planta que este PLC lee.

## Uso

```powershell
docker compose up -d
```

1. En http://localhost:8085 (el 8085 porque el 8080 del PC lo ocupa otro programa), crea tu usuario si es la primera vez.
2. Registra el Slave Device `planta-sim` con los valores de la tabla.
3. Sube `programa_bomba.st`: *Programs → Upload program → Compile → Start PLC*. El PLC solo lee y escribe cuando el programa está compilado y en estado **Running**.

Detalles de OpenPLC que conviene conocer:
- La pestaña **Monitoring** solo lista variables cuando el PLC se arranca con el botón **Start PLC** de la web. Si arrancó solo, haz Stop y Start desde la web.
- Esa pestaña separa cada línea del `.st` por espacios simples: las declaraciones con dirección llevan un solo espacio entre palabras (por eso el programa no alinea columnas) y no se escribe la palabra de dirección rodeada de espacios dentro de un comentario.

**Persistencia.** La configuración (Slave Device, programa y ajustes) vive en el volumen `openplc-data`, montado en `/root/OpenPLC_v3/webserver`, y sobrevive a `down`, `up` y `--force-recreate`. Con *Start in run mode* activado, el PLC arranca solo en Running tras reiniciar el contenedor. Si la red `planta-net` se recrea, hay que recrear el PLC: `docker compose up -d --force-recreate`. Conviene guardar siempre una copia del `.st` en esta carpeta, que es la fuente del programa.

## Verificado

Con un PLC y una planta aislados se compiló el programa y se probaron: marcha con enclavamiento, disparo a 900, alarma que se mantiene al bajar la presión, rearme bloqueado a 750, rearme correcto a 700 y la publicación en HR0, HR1, HR4 y HR5. En `plc-bombeo` con la planta propia se comprobó además que, al detener el PLC, la planta apaga la bomba (vigilante de `1_Proceso`).
