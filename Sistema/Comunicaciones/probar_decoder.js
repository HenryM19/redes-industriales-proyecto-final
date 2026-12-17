// Prueba del decodificador sin ChirpStack:  node probar_decoder.js
var fs = require('fs');
eval(fs.readFileSync(__dirname + '/decoder_planta.js', 'utf8'));
function trama(tempC, nivelP, ts, aT, aN) {
  var t = Math.round(tempC * 10), n = Math.round(nivelP * 10);
  return [0x10 | (aT ? 8 : 0) | (aN ? 4 : 0), t >> 8, t & 255, n >> 8, n & 255,
          (ts >>> 24) & 255, (ts >>> 16) & 255, (ts >>> 8) & 255, ts & 255];
}
var casos = [
  ["normal con RTC",        trama(22.5, 55.0, 1797012460, false, false)],
  ["alarma de nivel bajo",  trama(22.5, 12.3, 1797012460, false, true)],
  ["alarma de temperatura", trama(34.0, 55.0, 1797012460, true, false)],
  ["reloj sin poner",       trama(22.5, 55.0, 4321, false, false)]
];
var fallos = 0;
casos.forEach(function (c) {
  var r = decodeUplink({ fPort: 10, bytes: c[1] });
  console.log(c[0].padEnd(24), JSON.stringify(r.data));
});
var r0 = decodeUplink({ fPort: 10, bytes: trama(22.5, 55.0, 1797012460) }).data;
if (r0.temperatura !== 22.5 || r0.nivel !== 55 || r0.ts_iso !== new Date(1797012460 * 1000).toISOString()) { fallos++; console.log("FALLA caso 1", r0.ts_iso); }
if (decodeUplink({ fPort: 10, bytes: trama(22.5, 55.0, 4321) }).data.ts_iso !== null) { fallos++; console.log("FALLA ts_iso debia ser null"); }
console.log(fallos ? "FALLOS: " + fallos : "TODO OK");
