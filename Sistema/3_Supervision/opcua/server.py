# Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca
"""
opcua-py · servidor OPC UA del laboratorio (asyncua)
GENERADO por el Explorador OPC UA (http://localhost:8600) a partir de opcua/modelo.json.
Si lo edita a mano, el editor lo sobrescribe al guardar: cambie el modelo, no este archivo.
"""
import asyncio
import math
import random

from asyncua import Server, ua
from pymodbus.client import ModbusTcpClient


# Pasarela Modbus -> OPC UA. Este servidor no tiene datos propios: en cada ciclo lee los registros del PLC
# por Modbus TCP (puerto 502) y los copia a las variables OPC UA del objeto Bombeo. Asi UaExpert, Node-RED y
# el Explorador ven al PLC sin hablar Modbus.
# _modbus guarda una conexion abierta por (host, puerto) para no reconectar en cada lectura.
_modbus = {}


# host, puerto: donde esta el PLC; unit: id del esclavo Modbus; funcion: metodo de pymodbus (read_holding_registers...);
# direccion: direccion Modbus base 0; escala: factor que multiplica el registro; bits: True si es bobina o entrada discreta.
# Devuelve None si la lectura falla: entonces main() NO escribe y la variable OPC UA conserva su valor anterior. Por eso,
# con el PLC caido, UaExpert sigue en Good con el dato congelado y solo envejece la marca de tiempo de origen.
def leer_modbus(host, puerto, unit, funcion, direccion, escala, bits):
    """Pasarela: lee un registro o bit Modbus TCP y lo entrega como valor OPC UA (None si el esclavo no responde)."""
    try:
        c = _modbus.get((host, puerto))
        if c is None or not c.connected:
            c = ModbusTcpClient(host, port=puerto, timeout=1, retries=0)
            c.connect()
            _modbus[(host, puerto)] = c
        r = getattr(c, funcion)(direccion, count=1, device_id=unit)
        if r.isError():
            raise ConnectionError(str(r))
        return bool(r.bits[0]) if bits else r.registers[0] * escala
    except Exception:   # PLC apagado o sin red: el valor queda como estaba
        viejo = _modbus.pop((host, puerto), None)   # descarta la conexion: si el PLC reinicio, el socket guardado ya no sirve
        if viejo is not None:
            try:
                viejo.close()
            except Exception:
                pass
        return None


# Programa principal: crea el servidor OPC UA, declara el espacio de direcciones (objeto Bombeo y sus variables)
# y entra en un bucle que, cada 1 s, lee cuatro registros del PLC y actualiza las variables.
async def main():
    srv = Server()
    await srv.init()
    srv.set_endpoint('opc.tcp://0.0.0.0:4840/lab/')   # escucha en el 4840 del contenedor; el PC lo ve en el 4950
    srv.set_server_name('Lab OPC UA Python')
    await srv.set_application_uri('urn:ot-lab:opcua-py')   # debe coincidir con el certificado del servidor
    ns = await srv.register_namespace('http://lab.local')   # índice 2: el primero tras los de la norma
    objetos = srv.nodes.objects   # carpeta Objects (ns=0;i=85)

    # ── Bombeo ──────────────────────────────────────────────────────
    bombeo = await objetos.add_object(f"ns={ns};s=Bombeo", f"{ns}:Bombeo")
    bombeo_bomba = await bombeo.add_variable(f"ns={ns};s=Bombeo.Bomba", f"{ns}:Bomba", 0, ua.VariantType.UInt16)
    bombeo_presion = await bombeo.add_variable(f"ns={ns};s=Bombeo.Presion", f"{ns}:Presion", 0, ua.VariantType.UInt16)   # cuentas
    await bombeo_presion.add_property(f"ns={ns};s=Bombeo.Presion.EngineeringUnits", "EngineeringUnits", 'cuentas')   # unidad visible en UaExpert/Ignition
    await bombeo_presion.add_property(f"ns={ns};s=Bombeo.Presion.EURange", "EURange", ua.Range(Low=0, High=1023))   # rango de ingeniería
    bombeo_orden = await bombeo.add_variable(f"ns={ns};s=Bombeo.Orden", f"{ns}:Orden", 0, ua.VariantType.UInt16)
    bombeo_alarma = await bombeo.add_variable(f"ns={ns};s=Bombeo.Alarma", f"{ns}:Alarma", 0, ua.VariantType.UInt16)

    t = 0.0   # segundos desde el arranque
    # El servidor atiende a los clientes OPC UA mientras dura este bloque; el bucle de abajo refresca los valores.
    async with srv:
        while True:
            # simulación y pasarela: un valor nuevo cada 1000 ms
            # Correspondencia: HR1 -> Bomba, HR0 -> Presion (cuentas 0-1023), HR4 -> Orden, HR5 -> Alarma
            _v = leer_modbus('172.28.0.10', 502, 1, 'read_holding_registers', 1, 1, False)   # pasarela Modbus: HR 1 de 172.28.0.10:502
            if _v is not None:
                await bombeo_bomba.write_value(ua.Variant(round(_v), ua.VariantType.UInt16))
            _v = leer_modbus('172.28.0.10', 502, 1, 'read_holding_registers', 0, 1, False)   # pasarela Modbus: HR 0 de 172.28.0.10:502
            if _v is not None:
                await bombeo_presion.write_value(ua.Variant(round(_v), ua.VariantType.UInt16))
            _v = leer_modbus('172.28.0.10', 502, 1, 'read_holding_registers', 4, 1, False)   # pasarela Modbus: HR 4 de 172.28.0.10:502
            if _v is not None:
                await bombeo_orden.write_value(ua.Variant(round(_v), ua.VariantType.UInt16))
            _v = leer_modbus('172.28.0.10', 502, 1, 'read_holding_registers', 5, 1, False)   # pasarela Modbus: HR 5 de 172.28.0.10:502
            if _v is not None:
                await bombeo_alarma.write_value(ua.Variant(round(_v), ua.VariantType.UInt16))
            await asyncio.sleep(1)
            t += 1


asyncio.run(main())
