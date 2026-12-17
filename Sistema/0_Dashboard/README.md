# Arquitectura del sistema industrial

Panel local de la Universidad de Cuenca para las plantas EB-01 y TR-01. Solo requiere Python 3.13 y acceso al CLI de Docker para consultar el inventario. El navegador no descarga recursos externos.

## Arranque en Windows

Haz doble clic en **Abrir_Dashboard.bat**. Se abrirá el panel en el navegador predeterminado. Deja abierta la ventana que inició el servidor mientras lo uses. Para detenerlo, presiona Ctrl+C en esa ventana. Si el panel ya está activo, el archivo abre otra pestaña y la segunda consola se cierra.

Para elegir otro puerto desde la carpeta del panel, ejecuta `.\Abrir_Dashboard.bat --puerto 8096`.

También puedes iniciar el servidor manualmente desde la carpeta `Sistema` con PowerShell

```powershell
Set-Location '.\0_Dashboard'
py -3.13 app.py
```

Abre [el panel local](http://127.0.0.1:8095). Para usar otro puerto, ejecuta por ejemplo `py -3.13 app.py --puerto 8096` y abre [el puerto 8096](http://127.0.0.1:8096). Detén esta instancia con Ctrl+C en su propia consola. Si ya hay una instancia en el puerto elegido, abre su dirección o elige otro puerto.

| Archivo | Contenido |
| --- | --- |
| `Abrir_Dashboard.bat` | Inicia el panel con doble clic y abre el navegador. |
| `app.py` | Servidor local y comprobaciones HTTP, TCP y Docker. |
| `componentes.json` | Plantas, capas, componentes, vistas y conexiones. |
| `index.html` | Interfaz, ilustraciones, flechas y controles. |

## Lectura del diagrama

- El filtro cambia el diagrama. Los dos indicadores superiores siempre resumen el sistema completo. El primero cuenta 11 componentes únicos. Las tarjetas Node-RED y Gestión comparten estado. El segundo cuenta 13 contenedores previstos, incluidos los cinco de ChirpStack, Mosquitto y la base de Odoo. Excluye cualquier contenedor ajeno al inventario.
- Selecciona una tarjeta para consultar el estado, las comprobaciones, los roles y los enlaces. Cierra el detalle con Esc. **Abrir** lleva a otra pestaña. En Node-RED abre el tablero y en Gestión abre el editor. El puente OPC UA muestra la dirección para UaExpert.
- Las flechas siguen el dato, incluso cuando el cliente inicia la consulta en sentido inverso. La rama discontinua del explorador representa la lectura de OPC UA. Selecciona una etiqueta MQTT para ver los tópicos. La flecha violeta que vuelve al broker identifica publicaciones de Node-RED.
- Usa **+** y **−** para cambiar la escala. El porcentaje ajusta el mapa al ancho disponible con un mínimo del 40 %. En pantallas estrechas, desplaza el mapa horizontalmente. La vista móvil conserva el acceso local del servidor.
- Una pestaña abierta pide una lectura cada 3 segundos. **Actualizar** solicita una nueva ronda. El servidor solo escucha en `127.0.0.1` y comprueba puertos del mismo PC. No inicia los demás servicios.

## Interpretación del estado

| Indicador | Criterio |
| --- | --- |
| Verde | Todas las pruebas configuradas respondieron y los contenedores previstos del componente están en ejecución. |
| Rojo | Falta algún contenedor, un puerto no responde, hay un error HTTP o la planta informa una falla de la serie o de la Heltec. |
| Gris | Falta evidencia para verificar el estado. El gateway UDP permanece gris. Si falta la API del tanque, la planta aparece en rojo y la Heltec en gris. |

Una conexión TCP indica que el puerto acepta conexiones. Una respuesta HTTP 2xx, 3xx, 401 o 403 demuestra que el servidor contestó. Ninguna de estas comprobaciones confirma que los sensores estén calibrados o que una solicitud llegue a Odoo. El panel no publica mensajes, no escribe registros y no ejecuta cambios en Docker.

## Agregar un componente

1. Agrega un objeto con un identificador único al arreglo `componentes` de `componentes.json`. El orden dentro de cada capa sigue el orden del archivo. Este ejemplo ficticio sirve como plantilla. Sustituye el nombre y el puerto por los del servicio local.

```json
{
  "id": "panel-ejemplo",
  "titulo": "Panel auxiliar",
  "nombre": "Panel auxiliar de bombeo",
  "nivel": "2",
  "planta": 1,
  "icono": "servidor",
  "tipo": "Proceso local",
  "equipo": "Python en Windows",
  "direccion": "localhost:8100",
  "resumen": "HTTP",
  "protocolos": ["HTTP · servidor en 8100"],
  "enlaces": {"Panel": "http://localhost:8100"},
  "pruebas": [["http", 8100]]
}
```

2. Usa `planta` igual a 1 o 2, o 0 si es compartido. Los valores de `nivel` son cadenas `"0"`, `"1"`, `"red"`, `"2"`, `"3"` o `"4"`. Los tipos disponibles son `Docker`, `Hardware` y `Proceso local`. Para Docker agrega `contenedores` con los nombres exactos y `ip` cuando corresponda. Si no hay web, omite `enlaces`. Las pruebas opcionales usan `["tcp", puerto]` o `["http", puerto, "/ruta"]` con el puerto publicado en el PC. No incluyas datos de acceso.
3. Agrega el flujo real al arreglo `conexiones`, por ejemplo `{"de":"opcua-explorer","a":"panel-ejemplo","texto":"HTTP"}` si ese es el origen. Para retirar un elemento, elimina su objeto y las conexiones asociadas.
4. Guarda en UTF-8, reinicia solo el dashboard y recarga la pestaña. No necesitas editar el HTML.

## Pruebas manuales

| Prueba | Resultado esperado |
| --- | --- |
| Alternar Todo, Planta 1 y Planta 2 | Se ven ambos carriles o solo el elegido. Node-RED, Gestión y Odoo siguen visibles. |
| Ocultar y volver a mostrar Protocolos | Las flechas conservan su dirección. Las etiquetas desaparecen y reaparecen. |
| Abrir el detalle de MQTT y el de OPC UA | Se ven los tópicos por dirección y la dirección para UaExpert, respectivamente. |
| Abrir Node-RED y Gestión | Ambos detalles muestran el mismo estado, el tablero y el editor. El total sigue siendo 11. |
| Con autorización para interrumpir el laboratorio, detener temporalmente `plc-bombeo` | En la siguiente lectura, PLC en rojo y un contenedor activo menos. Al recuperarse la web y Modbus, vuelve a verde. |
| Con el panel TR-01 activo, desconectar la Heltec en una prueba de laboratorio | Cuando la API informe alguno de los dos campos en falso, tanque y placa se verán en rojo. El gateway sigue gris. |
| Seleccionar Actualizar | Cambia la hora de lectura al terminar la ronda. Se mantienen el filtro y la escala. |


## Verificación de la interfaz

La revisión cubrió el mapa, sus controles y el panel lateral en Microsoft Edge mediante Playwright, con Python 3.13. Se aplicó la cabecera institucional y la paleta del encargo. No se encontró una guía de interfaz adicional específica de esta carpeta.

| Área | Comprobación | Resultado |
| --- | --- | --- |
| Accesibilidad | Abrir Gestión con Enter, cerrar con Esc, revisar el foco y los nombres de los botones | El foco volvió a la tarjeta y todos los botones tenían nombre. |
| Distribución | Probar las tres vistas a 320, 390, 640, 1280, 1366, 1440, 1920 y 2560 px | Las tarjetas y sus etiquetas de conexión quedaron separadas. El desplazamiento horizontal se limita al diagrama. |
| Redacción | Simular un error de lectura y un inventario vacío en el navegador | El panel mostró instrucciones de recuperación. Los estados anteriores pasaron a gris al perder la lectura. |
| Tipografía | Revisar nombres, IP, puertos y el detalle de Node-RED a 320 px | El detalle se ajustó al ancho disponible. |
| Color | Medir el contraste del texto visible en la vista Todo a 1440 px | Contraste mínimo observado de 4,86 a 1. |
| Controles | Alternar protocolos, consultar los tópicos MQTT, cambiar escala, entrar y salir de pantalla completa y actualizar | Los controles respondieron. Se recibió la siguiente lectura automática. |

Se verificó la incorporación de la tarjeta de ejemplo en una copia temporal de los datos. Las pruebas de caída del PLC, de los auxiliares y del enlace serie usaron respuestas simuladas. No se detuvieron contenedores ni se desconectó hardware. Quedan sin verificar el lector de pantalla, un móvil físico y el ciclo completo con las dos plantas activas.

**Resultado de la revisión** — Aprobado para las vistas y pruebas descritas. No quedaron incidencias pendientes en esas comprobaciones.
