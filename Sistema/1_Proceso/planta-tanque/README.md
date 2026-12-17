# Planta 2 · Tanque TR-01 y temperatura del sitio

## En qué consiste

Es la planta simulada del tanque de reserva TR-01 y de la caseta que lo acompaña. Un programa en Python modela el nivel del tanque (sensor LT-01, válvula de llenado XV-01 y consumo) y la temperatura (sensor TT-01 y ventilador FAN-01), y ofrece un panel web para observarla y manipularla. Hace de equipo de campo: no decide nada, solo entrega las lecturas a la Heltec V3 (su controlador) y aplica las órdenes que esta devuelve.

![Panel de la planta del tanque TR-01.](img/planta_tanque.png)
*Panel de la planta del tanque TR-01.*

## Cómo funciona

- **Modelo.** Cada variable tiene su propio modo. En *Automático* la planta evoluciona sola: con XV-01 abierta el nivel sube 2,5 puntos porcentuales por segundo y el consumo retira entre 0 y 1,5; la temperatura tiende a la temperatura deseada (entre −5 y 45 °C) y, si el ventilador funciona, la meta baja 5 °C. En *Manual* el operador fija el valor y la lectura cambia al instante, sin efecto del actuador.
- **Comunicación con la Heltec.** Serie USB a 115200 baudios, 8N1, texto delimitado por salto de línea. Cada segundo la planta envía `S,<nivel en décimas de %>,<temperatura en décimas de °C>,<epoch UTC>` y la placa responde `A,<XV-01>,<FAN-01>` con 0 o 1 por actuador. Las líneas que comienzan con `[` son informativas y aparecen en la consola del panel.
- **Estado seguro.** Tras 8 s sin una orden válida, la planta cierra XV-01 y detiene FAN-01.
- **Control en la Heltec.** XV-01 abre por debajo del 40 % y cierra al llegar al 70 %; FAN-01 arranca por encima de 28 °C y para por debajo de 26 °C. Las alarmas manuales también se transmiten: con la integración completa, una alarma de prueba puede generar una solicitud de mantenimiento en Odoo.

API local (escrituras con POST y JSON; devuelven el estado actualizado):

| Ruta | Ejemplo o respuesta |
| --- | --- |
| GET `/api/estado` | `nivel`, `temp`, `serie_ok`, `heltec_ok`, actuadores, `modo_nivel`, `modo_temp`, `temp_deseada` y datos de conexión |
| GET `/api/puertos` | Lista de puertos, selección actual y posible error de detección |
| POST `/api/modo_nivel`, `/api/modo_temp` | `{"modo":"manual"}` o `{"modo":"automatico"}` |
| POST `/api/temperatura` | `{"valor":35}` entre −5 y 45 °C: ajusta la meta en automático y la lectura en manual |
| POST `/api/nivel` | `{"valor":55}` entre 0 y 100 % |
| POST `/api/consumo` | `{"valor":40}` entre 0 y 100 %; solo actúa con el nivel en automático |
| POST `/api/puerto` | `{"puerto":"COM9"}` selecciona un puerto presente; una cadena vacía desconecta |

## Requisitos

- Windows con Python 3.13 y `pyserial`.
- Para ver el control real, una Heltec V3 con el firmware `../../Comunicaciones/nodo-tanque-heltec` conectada por USB.

## Uso

Haz doble clic en `iniciar_planta_tanque.bat` o ejecuta `py -3.13 app.py COM9` en esta carpeta, y abre http://localhost:8092. Si el navegador ya tenía el panel abierto, recárgalo con Ctrl+F5. El panel permite elegir el puerto serie de la Heltec.

## Pruebas manuales

| Acción | Resultado esperado |
| --- | --- |
| Activar nivel manual y pulsar 15, 55 y 95 % | Alarma baja, normal y alarma alta al instante |
| Activar temperatura manual y seleccionar 35 °C | Alarma alta al instante; el ventilador puede arrancar y la lectura sigue en 35 °C |
| Volver a temperatura automática con FAN-01 activo | La lectura baja hacia 30 °C en unos 15 s |
| Poner 5 y 30 °C, o 20 y 90 % en manual | Los cuatro límites pertenecen al intervalo normal |
| Mirar la pantalla de la Heltec | Los valores llegan cada segundo y el indicador de último mando se renueva al recibir una línea `A` válida |
