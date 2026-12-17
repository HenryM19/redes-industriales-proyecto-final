(* Autor: Henry Maldonado - Maestria en Ciencias de la Ingenieria Electrica, Universidad de Cuenca *)
(*
  PROGRAMA DE LA BOMBA - Capa 2 Control (OpenPLC)
  Proyecto final - Redes de Comunicacion Industrial
  DEET - Universidad de Cuenca

  Que hace, en cada ciclo del PLC (50 ms):
    1. LEE de la planta (planta-sim) los pulsadores y la presion.
    2. DECIDE: marcha, paro, disparo por presion y rearme.
    3. ESCRIBE en la planta los reles y el estado de la bomba.
    4. PUBLICA hacia arriba (servidor Modbus del PLC, puerto 502) el resumen
       con las direcciones de la Tabla PF.2.

  Direcciones del Slave Device planta-sim (172.28.0.30:5020):
    %IX100.0 pulsador de marcha     (DI0)
    %IX100.1 pulsador de paro       (DI1)
    %IX100.2 pulsador de rearme     (DI2)
    %IW101   presion en cuentas     (HR0, los HR de lectura siguen al IR0 que ocupa %IW100)
    %QX100.0 rele R0, bomba         (Coil0)
    %QX100.1 rele R1, alarma        (Coil1)
    %QW100   bomba en marcha        (HR1, ventana de escritura: inicio 1, tamano 1)

  Direcciones publicadas por el servidor Modbus del PLC (puerto 502), Holding Registers:
    %QW0 -> HR0 presion      %QW1 -> HR1 bomba en marcha
    %QW4 -> HR4 orden        %QW5 -> HR5 alarma
  (%QW2 y %QW3 quedan reservados.)

  Umbrales: dispara si presion > 818 cuentas; rearma solo con el pulsador de rearme
  y presion < 716 cuentas (histeresis).
*)

PROGRAM control_bomba
  VAR
    (* NOTA: cada declaracion con direccion lleva UN solo espacio entre palabras.
       La pestana Monitoring de OpenPLC separa la linea por espacios simples; si se
       alinean columnas con varios espacios, muestra tipo, ubicacion y valor
       equivocados. Tampoco se escribe la palabra reservada de direccion rodeada de
       espacios dentro de un comentario: Monitoring la tomaria por una variable. *)
    (* ---- Entradas desde la planta ---- *)
    pulsador_marcha AT %IX100.0 : BOOL;
    pulsador_paro AT %IX100.1 : BOOL;
    pulsador_rearme AT %IX100.2 : BOOL;
    presion AT %IW101 : UINT;

    (* ---- Salidas hacia la planta ---- *)
    rele_bomba AT %QX100.0 : BOOL;
    rele_alarma AT %QX100.1 : BOOL;
    bomba_planta AT %QW100 : UINT;

    (* ---- Publicacion hacia arriba (Modbus del PLC) ---- *)
    pub_presion AT %QW0 : UINT;
    pub_bomba AT %QW1 : UINT;
    pub_orden AT %QW4 : UINT;
    pub_alarma AT %QW5 : UINT;
  END_VAR

  (* Las variables con direccion (AT %...) y las internas van en bloques VAR separados:
     el compilador del PLC rechaza mezclarlas con valor inicial en el mismo bloque. *)
  VAR
    (* ---- Estado interno (memoria entre ciclos) ---- *)
    (* orden : el operador pidio marcha; se mantiene hasta paro o disparo *)
    orden  : BOOL := FALSE;
    (* alarma: disparo por sobrepresion; se mantiene hasta rearme valido *)
    alarma : BOOL := FALSE;
    (* bomba : estado real de la bomba *)
    bomba  : BOOL := FALSE;
  END_VAR

  VAR CONSTANT
    LIMITE_DISPARO : UINT := 818;
    LIMITE_REARME  : UINT := 716;
  END_VAR

  (* 1. Proteccion: sobrepresion dispara la alarma (se mantiene sola) *)
  IF presion > LIMITE_DISPARO THEN
    alarma := TRUE;
  END_IF;

  (* 2. Rearme: solo con el pulsador Y con la presion ya por debajo del limite de rearme *)
  IF alarma AND pulsador_rearme AND (presion < LIMITE_REARME) THEN
    alarma := FALSE;
  END_IF;

  (* 3. Orden de marcha con enclavamiento: el paro tiene prioridad; con alarma no arranca *)
  IF pulsador_paro THEN
    orden := FALSE;
  ELSIF pulsador_marcha AND NOT alarma THEN
    orden := TRUE;
  END_IF;

  (* 4. Un disparo borra la orden: tras rearmar hay que volver a dar marcha *)
  IF alarma THEN
    orden := FALSE;
  END_IF;

  (* 5. Estado real de la bomba *)
  bomba := orden AND NOT alarma;

  (* 6. Salidas hacia la planta *)
  rele_bomba  := bomba;
  rele_alarma := alarma;
  IF bomba THEN
    bomba_planta := 1;
  ELSE
    bomba_planta := 0;
  END_IF;

  (* 7. Publicacion hacia arriba (Tabla PF.2) *)
  pub_presion := presion;
  IF bomba THEN
    pub_bomba := 1;
  ELSE
    pub_bomba := 0;
  END_IF;
  IF orden THEN
    pub_orden := 1;
  ELSE
    pub_orden := 0;
  END_IF;
  IF alarma THEN
    pub_alarma := 1;
  ELSE
    pub_alarma := 0;
  END_IF;
END_PROGRAM

CONFIGURATION Config0
  RESOURCE Res0 ON PLC
    TASK Tarea_principal(INTERVAL := T#50ms, PRIORITY := 0);
    PROGRAM Inst0 WITH Tarea_principal : control_bomba;
  END_RESOURCE
END_CONFIGURATION
