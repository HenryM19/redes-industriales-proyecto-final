# Dashboard de arquitectura

## En qué consiste

Es un panel local que dibuja la arquitectura del sistema (las plantas EB-01 y TR-01, sus capas, componentes y protocolos) y muestra el estado de cada componente. Sirve para ver de un vistazo qué está en línea antes y durante una demostración. Es solo de lectura: no publica mensajes, no escribe registros y no ejecuta cambios en Docker.

![Dashboard con las dos plantas, sus protocolos y el estado de cada componente.](img/dashboard.png)
*Dashboard con las dos plantas, sus protocolos y el estado de cada componente.*

## Cómo funciona

- **Servidor (`app.py`).** Un servidor local sin dependencias externas, que escucha solo en `127.0.0.1:8095`. Cada 3 s, mientras haya una pestaña abierta, comprueba los componentes: pregunta a Docker qué contenedores corren y prueba los puertos publicados en el mismo PC por TCP o HTTP.
- **Datos (`componentes.json`).** Define plantas, capas, componentes, vistas y conexiones. Para agregar o quitar un componente se edita este archivo, no el HTML.
- **Interfaz (`index.html`).** Dibuja el diagrama con tarjetas y flechas que siguen el recorrido del dato, con un filtro Todo, Planta 1 y Planta 2. Al seleccionar una tarjeta se ven su estado, comprobaciones, roles y enlaces; **Abrir** lleva a su web (en Node-RED, al tablero; en Gestión, al editor). Los dos indicadores superiores resumen siempre el sistema completo: 11 componentes únicos (las tarjetas Node-RED y Gestión comparten estado) y 13 contenedores previstos, incluidos los cinco de ChirpStack, Mosquitto y la base de Odoo.

| Archivo | Contenido |
| --- | --- |
| `Abrir_Dashboard.bat` | Inicia el panel con doble clic y abre el navegador |
| `app.py` | Servidor local y comprobaciones HTTP, TCP y Docker |
| `componentes.json` | Plantas, capas, componentes, vistas y conexiones |
| `index.html` | Interfaz, ilustraciones, flechas y controles |

**Significado de los colores**

| Indicador | Criterio |
| --- | --- |
| Verde | Todas las pruebas configuradas respondieron y los contenedores previstos del componente están en ejecución |
| Rojo | Falta algún contenedor, un puerto no responde, hay un error HTTP o la planta informa una falla de la serie o de la Heltec |
| Gris | Falta evidencia para verificar el estado; por ejemplo, el gateway UDP permanece gris |

Una conexión TCP indica que el puerto acepta conexiones, y una respuesta HTTP 2xx, 3xx, 401 o 403 demuestra que el servidor contestó. Ninguna prueba confirma que los sensores estén calibrados o que una solicitud llegue a Odoo.

## Requisitos

- Windows con Python 3.13.
- Acceso al CLI de Docker, para consultar el inventario de contenedores.
- Un navegador. El panel no descarga recursos externos.

## Uso

Haz doble clic en `Abrir_Dashboard.bat`: se abre el panel en el navegador. Deja abierta la ventana del servidor mientras lo uses y detenla con Ctrl+C. Si el panel ya está activo, el archivo abre otra pestaña. También puedes iniciarlo a mano:

```powershell
Set-Location '.\0_Dashboard'
py -3.13 app.py                      # http://127.0.0.1:8095
py -3.13 app.py --puerto 8096        # otro puerto
```

Usa **+** y **−** para cambiar la escala del mapa, **Actualizar** para pedir una lectura nueva y Esc para cerrar el detalle.

## Agregar un componente

1. Agrega un objeto con un identificador único al arreglo `componentes` de `componentes.json`. Este ejemplo ficticio sirve de plantilla:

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

2. `planta` es 1 o 2, o 0 si es compartido. `nivel` es una cadena: `"0"`, `"1"`, `"red"`, `"2"`, `"3"` o `"4"`. Los tipos son `Docker`, `Hardware` y `Proceso local`; para Docker agrega `contenedores` con los nombres exactos y `ip` si corresponde. Las pruebas usan `["tcp", puerto]` o `["http", puerto, "/ruta"]` con el puerto publicado en el PC. No incluyas datos de acceso.
3. Agrega el flujo real al arreglo `conexiones`, por ejemplo `{"de":"opcua-explorer","a":"panel-ejemplo","texto":"HTTP"}`. Para retirar un elemento, elimina su objeto y sus conexiones.
4. Guarda en UTF-8, reinicia solo el dashboard y recarga la pestaña.

## Verificado

Se revisó el mapa, sus controles y el panel lateral en Microsoft Edge: foco y nombres de los botones, distribución de 320 a 2560 px, contraste mínimo de 4,86 a 1 y respuesta de los controles. Las pruebas de caída del PLC y del enlace serie usaron respuestas simuladas; no se detuvieron contenedores ni se desconectó hardware. Quedan sin verificar el lector de pantalla y un móvil físico.
