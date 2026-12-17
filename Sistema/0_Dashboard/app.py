# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
"""Mapa de la estación industrial. Python 3.13, sin dependencias."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import subprocess
from threading import Lock
import time
import webbrowser

BASE = Path(__file__).resolve().parent
LOCAL = "127.0.0.1"
TIMEOUT = 0.9


def docker_activos():
    """Se descartan todos los campos de Docker salvo el nombre del contenedor."""
    try:
        salida = subprocess.run(
            ["docker", "ps", "--format", "json"], check=True, timeout=1.8,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return {json.loads(linea)["Names"] for linea in salida.splitlines() if linea.strip()}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def sondear(tipo, puerto, ruta="/"):
    """Solo bucle local. No se siguen redirecciones ni se reenvían respuestas."""
    try:
        if tipo == "tcp":
            with socket.create_connection((LOCAL, puerto), timeout=TIMEOUT):
                return True, f"TCP · puerto {puerto} abierto", {}
        conexion = HTTPConnection(LOCAL, puerto, timeout=TIMEOUT)
        try:
            conexion.request("GET", ruta, headers={"Connection": "close"})
            with conexion.getresponse() as respuesta:
                codigo = respuesta.status
                nota = f"HTTP {codigo} · puerto {puerto}"
                if tipo == "serie" and codigo == 200:
                    datos = json.loads(respuesta.read(131072))
                    campos = ("serie_ok", "heltec_ok")
                    if not isinstance(datos, dict) or not all(
                        isinstance(datos.get(k), bool) for k in campos
                    ):
                        return None, "El panel no informó el estado de la serie y la Heltec.", {}
                    return True, nota, {k: datos[k] for k in campos}
                return 200 <= codigo < 400 or codigo in (401, 403), nota, {}
        finally:
            conexion.close()
    except (OSError, HTTPException):
        return False, f"{tipo.upper() if tipo != 'serie' else 'HTTP'} · sin respuesta en {puerto}", {}
    except ValueError:
        return None, "Respuesta de estado no válida.", {}


def resumir(componente, activos, resultados):
    pruebas, notas = [], []
    contenedores = componente.get("contenedores", [])
    if contenedores:
        if activos is None:
            notas.append("Docker no disponible. Comprueba Docker Desktop y el CLI.")
            pruebas.append(None)
        else:
            faltan = [n for n in contenedores if n not in activos]
            pruebas.append(not faltan)
            notas.append("Sin ejecutar · " + ", ".join(faltan) if faltan
                         else "Docker · en ejecución")
    for prueba in componente.get("pruebas", []):
        ok, nota, campos = resultados[tuple(prueba)]
        if prueba[0] == "serie":
            if not campos and componente.get("tipo") == "Hardware":
                ok = None
                nota = "Sin datos del panel del tanque. Comprueba el puerto 8092."
            elif campos:
                ok = all(campos.values())
                nota = " · ".join([nota, "Serie conectada" if campos["serie_ok"] else "Serie desconectada",
                                   "Heltec responde" if campos["heltec_ok"] else "Heltec sin respuesta"])
        pruebas.append(ok)
        notas.append(nota)
    if not pruebas:
        notas.append("Sin comprobación automática")
    estado = "rojo" if False in pruebas else "verde" if pruebas and all(pruebas) else "gris"
    return {"estado": estado, "notas": notas}


def medir(componentes):
    previstos = {n for c in componentes for n in c.get("contenedores", [])}
    pruebas = {tuple(p) for c in componentes for p in c.get("pruebas", [])}
    with ThreadPoolExecutor(max_workers=16) as grupo:
        docker = grupo.submit(docker_activos)
        tareas = {p: grupo.submit(sondear, *p) for p in pruebas}
        activos = docker.result()
        resultados = {p: t.result() for p, t in tareas.items()}
    return {
        "hora": time.strftime("%H:%M:%S"),
        "docker": {"total": len(previstos),
                   "activos": None if activos is None else len(previstos & activos)},
        "componentes": {c["id"]: resumir(c, activos, resultados) for c in componentes},
    }


class Monitor:
    """Una única ronda compartida si coinciden varias pestañas."""
    def __init__(self, datos):
        self.datos = datos
        self.lock = Lock()
        self.ultima = None
        self.hasta = 0

    def leer(self, manual):
        inicio = time.monotonic()
        with self.lock:
            if manual or inicio >= self.hasta:
                self.ultima = medir(self.datos["componentes"])
                self.hasta = time.monotonic() + 0.7
            return self.ultima


class Servidor(ThreadingHTTPServer):
    # En Windows SO_REUSEADDR permite dos servidores en el mismo puerto.
    allow_reuse_address = False


class Peticion(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # No guardar rutas ni cabeceras de las peticiones.

    def do_GET(self):
        puerto = self.server.server_port
        if self.headers.get("Host", "").lower() not in (f"{LOCAL}:{puerto}", f"localhost:{puerto}"):
            return self.send_error(403, "Origen no permitido")
        monitor = self.server.monitor
        tipo = "application/json"
        if self.path in ("/", "/index.html"):
            tipo = "text/html"
            cuerpo = (BASE / "index.html").read_bytes()
        elif self.path == "/componentes.json":
            cuerpo = json.dumps(monitor.datos, ensure_ascii=False).encode()
        elif self.path in ("/api/estado", "/api/estado?manual=1"):
            cuerpo = json.dumps(monitor.leer("?" in self.path), ensure_ascii=False).encode()
        else:
            return self.send_error(404, "Ruta desconocida")
        self.send_response(200)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(cuerpo)
        except ConnectionError:
            pass


def panel_activo(puerto):
    """Identifica el panel antes de abrir una instancia que ya estaba en uso."""
    conexion = HTTPConnection(LOCAL, puerto, timeout=1)
    try:
        conexion.request("GET", "/")
        with conexion.getresponse() as respuesta:
            titulo = "<title>Arquitectura del sistema · Universidad de Cuenca</title>"
            return respuesta.status == 200 and titulo.encode() in respuesta.read(1024)
    except (HTTPException, OSError):
        return False
    finally:
        conexion.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--puerto", type=int, default=8095)
    cli.add_argument("--abrir", action="store_true", help="Abrir el panel en el navegador")
    args = cli.parse_args()
    if not 1 <= args.puerto <= 65535:
        cli.error("El puerto debe estar entre 1 y 65535.")
    try:
        datos = json.loads((BASE / "componentes.json").read_text(encoding="utf-8-sig"))
        ids = [c["id"] for c in datos["componentes"]]
        if len(ids) != len(set(ids)):
            cli.error("Hay identificadores de componente repetidos.")
        for c in datos["componentes"]:
            for p in c.get("pruebas", []):
                if (len(p) not in (2, 3) or p[0] not in ("http", "tcp", "serie")
                        or not 1 <= p[1] <= 65535 or (len(p) == 3 and not p[2].startswith("/"))):
                    cli.error("Revisa las pruebas de componentes.json.")
        url = f"http://{LOCAL}:{args.puerto}/"
        try:
            servidor = Servidor((LOCAL, args.puerto), Peticion)
        except OSError:
            if not args.abrir or not panel_activo(args.puerto):
                raise
            print(f"El panel ya está disponible en {url}")
            if not webbrowser.open_new_tab(url):
                cli.error(f"Abre el navegador y visita {url}")
            return
        with servidor:
            servidor.monitor = Monitor(datos)
            print(f"Panel disponible en {url}  ·  Ctrl+C para salir", flush=True)
            if args.abrir and not webbrowser.open_new_tab(url):
                print(f"Abre el navegador y visita {url}")
            servidor.serve_forever()
    except (ValueError, TypeError, KeyError) as error:
        cli.error(f"Revisa el formato de componentes.json ({type(error).__name__}).")
    except OSError as error:
        cli.error(f"No se pudo iniciar el panel. Comprueba los archivos y el puerto ({error.errno}).")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
