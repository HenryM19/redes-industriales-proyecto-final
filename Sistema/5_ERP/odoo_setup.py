# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
# Nivel 4 (ERP): preparacion inicial de Odoo. Es un script lineal: se ejecuta de arriba abajo, una vez
# (y se puede repetir sin danio: cada paso comprueba antes si ya esta hecho).
"""
odoo_setup.py - Deja Odoo listo para el proyecto (una sola vez, es repetible):
  1. crea la base de datos «banco» si no existe,
  2. instala la aplicacion Mantenimiento (maintenance) si falta,
  3. crea los equipos EB-01 (Bomba de impulsion) y TR-01 (Tanque de reserva) si faltan,
  4. guarda sus ids en equipos_odoo.json (los usa Node-RED: EQUIPO_BOMBA_ID / EQUIPO_TANQUE_ID).
Uso:  py -3.13 odoo_setup.py        (con Odoo levantado: docker compose up -d)
Todo va por la API externa /jsonrpc, la misma que usa Node-RED.
"""
import os
import json
import pathlib
import time

import odoo_jsonrpc as o     # cliente minimo de la API de Odoo (URL, base, usuario y funciones llamar/login/ejecutar)

CLAVE_MAESTRA = os.environ.get("ODOO_MASTER_PASSWORD", "")   # master password de Odoo: definala en el entorno
# Nombres de los equipos de mantenimiento: la solicitud de cada alarma se asocia a uno de ellos.
EQUIPOS = {"bomba": "EB-01 Bomba de impulsión", "tanque": "TR-01 Tanque de reserva"}

# 1. Base de datos. Odoo tarda en arrancar: se reintenta hasta 90 s.
#    "db list" es una llamada que no necesita iniciar sesion: sirve para saber si Odoo ya responde.
for _ in range(45):
    try:
        bases = o.llamar("db", "list")
        break
    except Exception:
        time.sleep(2)
else:   # el bucle termino sin "break": Odoo no respondio en los 90 s
    raise SystemExit("Odoo no responde en " + o.URL + ": ¿está levantado? (docker compose up -d)")
if o.DB not in bases:
    print(f"creando la base «{o.DB}» (tarda ~1 min)...")
    # Argumentos: clave maestra, nombre de la base, sin datos de demostracion (False), idioma, clave y
    # usuario del administrador, pais.
    o.llamar("db", "create_database", CLAVE_MAESTRA, o.DB, False, "es_EC", o.CLAVE, o.USUARIO, "EC")
else:
    print(f"la base «{o.DB}» ya existe")

# 2. Aplicacion Mantenimiento
#    Se inicia sesion (uid = identificador numerico del usuario) y se busca el modulo "maintenance".
#    Si no esta instalado ("installed"), se instala con button_immediate_install (tarda unos minutos).
uid = o.login()
print(f"login correcto: base={o.DB} usuario={o.USUARIO} uid={uid}")
mod = o.ejecutar(uid, "ir.module.module", "search_read", [["name", "=", "maintenance"]], fields=["state"])
if not mod:
    raise SystemExit("el modulo maintenance no existe en esta imagen de Odoo")
if mod[0]["state"] != "installed":
    print("instalando la aplicación Mantenimiento...")
    o.ejecutar(uid, "ir.module.module", "button_immediate_install", [mod[0]["id"]])
print("Mantenimiento: instalada")

# 3. Equipos
#    Para cada equipo: se busca por nombre y, si no existe, se crea. "ids" guarda el id de Odoo de cada uno.
ids = {}
for clave, nombre in EQUIPOS.items():
    ya = o.ejecutar(uid, "maintenance.equipment", "search", [["name", "=", nombre]])
    ids[clave] = ya[0] if ya else o.ejecutar(uid, "maintenance.equipment", "create", [{"name": nombre}])[0]
    print(f"equipo {nombre!r}: id {ids[clave]} ({'existia' if ya else 'creado'})")
# Se listan las etapas del flujo de mantenimiento; las marcadas "done" son de cierre (la antirrepeticion
# solo cuenta las solicitudes que NO estan en una etapa de cierre).
etapas = o.ejecutar(uid, "maintenance.stage", "search_read", [], fields=["name", "done"])
print("etapas:", ", ".join(f"{e['name']}{' (cierre)' if e['done'] else ''}" for e in etapas))

# 4. Ids para Node-RED
#    Node-RED necesita saber el id de cada equipo para crear solicitudes sobre el equipo correcto;
#    se los pasa el compose de 3_Supervision como EQUIPO_BOMBA_ID y EQUIPO_TANQUE_ID.
pathlib.Path(__file__).with_name("equipos_odoo.json").write_text(json.dumps(ids, indent=2))
print("EQUIPO_BOMBA_ID=%d  EQUIPO_TANQUE_ID=%d  (en el compose de 3_Supervision)" % (ids["bomba"], ids["tanque"]))
