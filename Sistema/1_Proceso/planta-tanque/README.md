# Planta 2 · Tanque TR-01 y temperatura del sitio

Abre `iniciar_planta_tanque.bat` con doble clic en Windows. También puedes ejecutar `py -3.13 app.py COM9` en esta carpeta y abrir [el panel](http://localhost:8092). Se necesita Python 3.13 y pyserial. Si el navegador ya tenía el panel abierto al actualizar los archivos, recárgalo con Ctrl+F5.

## Demostración

Los dos sensores tienen modos independientes. Los selectores azules indican Automático y los de color vino indican Manual. La simulación comienza en automático con 55 % y 25 °C. Las pestañas comparten el estado hasta que se reinicia el programa.

- **Nivel del tanque (LT-01).** En automático, XV-01 abierta aporta 2,5 puntos porcentuales por segundo. El consumo retira entre 0 y 1,5 puntos por segundo. En manual, el deslizador o los botones de 15, 55 y 95 % fijan la lectura. El consumo queda inactivo y se conserva su ajuste para el regreso a automático.
- **Temperatura del sitio (TT-01).** En automático elige la temperatura deseada entre −5 y 45 °C. Si el ventilador funciona, la meta baja 5 °C. La lectura recorre aproximadamente el 95 % del cambio en 15 s si el ventilador mantiene su estado. En manual el valor se aplica al instante. Al volver a automático, el último valor manual pasa a ser la temperatura deseada.
- **Actuadores.** La Heltec sigue recibiendo ambas lecturas y decidiendo ambos mandos, incluso en manual. El panel muestra sus órdenes reales. Cada sensor manual ignora el efecto de su actuador. XV-01 abre por debajo del 40 % y cierra al llegar al 70 %. FAN-01 arranca por encima de 28 °C y para por debajo de 26 °C.

**Las alarmas manuales también se transmiten.** Si hay integración con Node-RED y Odoo, una alarma de prueba podría generar una solicitud de mantenimiento.

## API local

Todas las escrituras usan POST con JSON y devuelven el estado actualizado. Los modos aceptan exactamente `automatico` o `manual`.

| Ruta | Ejemplo o respuesta |
| --- | --- |
| GET `/api/estado` | Conserva `nivel`, `temp`, `serie_ok`, `heltec_ok`, los actuadores y los datos de conexión. Añade `modo_nivel`, `modo_temp` y `temp_deseada`. Se retiró `ambiente`. |
| GET `/api/puertos` | Lista de puertos, selección actual y posible error de detección. |
| POST `/api/modo_nivel` | `{"modo":"manual"}` fija la lectura actual. |
| POST `/api/modo_temp` | `{"modo":"automatico"}` retoma la dinámica desde la lectura manual. |
| POST `/api/temperatura` | `{"valor":35}` entre −5 y 45 °C. Reemplaza `/api/ambiente`. Ajusta el objetivo en automático y la lectura en manual. |
| POST `/api/nivel` | `{"valor":55}` entre 0 y 100 %. En automático conserva su efecto anterior como valor inicial y el proceso continúa. |
| POST `/api/consumo` | `{"valor":40}` entre 0 y 100 %. Actúa únicamente con nivel automático. |
| POST `/api/puerto` | `{"puerto":"COM9"}` selecciona un puerto presente. Una cadena vacía desconecta. |

## Comunicación con la Heltec

Serie USB a 115200 baudios, 8N1, texto delimitado por salto de línea. Cada segundo se envía `S,<nivel en décimas de %>,<temperatura en décimas de °C>,<epoch UTC>`. La placa responde con `A,<XV-01>,<FAN-01>`, con 0 o 1 por actuador. Las líneas que comienzan con `[` aparecen en la consola. Tras 8 s sin una orden válida se cierra XV-01 y se detiene FAN-01. El firmware se mantiene intacto.

## Pruebas manuales

| Acción | Resultado esperado |
| --- | --- |
| Activar nivel manual y pulsar 15, 55 y 95 % | Alarma baja, normal y alarma alta al instante. El consumo se atenúa. |
| Activar temperatura manual y seleccionar 35 °C | Alarma alta al instante. El ventilador puede arrancar y la lectura sigue en 35 °C. |
| Volver a temperatura automática con FAN-01 activo | El objetivo indicado es 35 °C. La lectura baja hacia 30 °C y llega aproximadamente a 30,2 °C en 15 s. |
| Poner 5 y 30 °C, o 20 y 90 % en manual | Los cuatro límites pertenecen al intervalo normal. |
| Comprobar la pantalla de la Heltec y el indicador de último mando | Los valores de los sensores llegan a la placa cada segundo y el indicador se renueva al recibir una línea A válida. |

Las pruebas automatizadas se ejecutan desde esta carpeta con `py -3.13 -B ..\revision-TR-01\pruebas.py`. Usan una conexión serie simulada y un servidor temporal.
