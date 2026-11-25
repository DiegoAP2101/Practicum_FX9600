# FX9600 desde Raspberry Pi

Implementacion preparada para Linux ARM con Java 17 o superior, Python 3 y
`sllurp==2.0.1`. Java mantiene la web, el resumen y el CSV; un proceso Python
controla la FX9600 mediante LLRP TCP/5084. No utiliza JNI ni el SDK de Windows.
La biblioteca declara soporte para FX9600: https://github.com/sllurp/sllurp.

Validado localmente: compilacion Java, decodificacion de un reporte LLRP y
pruebas del protocolo entre Java y el puente con proceso simulado. **Pendiente:
prueba de conexion e inventario con la Raspberry y la FX9600 fisicas.**

## Instalacion

Desde la terminal de Raspberry Pi Connect, comprueba el sistema:

```sh
uname -m
cat /etc/os-release
```

En Raspberry Pi OS / Debian, instala los requisitos (Java 17 o superior):

```sh
sudo apt update
sudo apt install default-jdk python3-venv
java -version
```

Copia esta carpeta completa a la Raspberry, entra en ella y prepara el entorno:

```sh
cd Practicum_FX9600
python3 -m venv .venv
.venv/bin/python -m pip install -r bridge/requirements.txt
sh build.sh
sh run-pi.sh --sim
```

Abre `http://<IP-de-la-Raspberry>:8090` desde un equipo en la misma LAN; pulsa
Iniciar y Detener. Los CSV quedan en `capturas/`. Ctrl+C cierra el servidor.
Raspberry Pi Connect da acceso a la terminal, pero no publica automaticamente
este puerto web. La interfaz no tiene autenticacion: no exponerla a Internet.

## Conexion real

Conecta Raspberry y FX9600 a la misma red con ruta hacia `192.168.10.20`.
La Raspberry debe tener su propia IP, distinta a la de la lectora. Puedes comprobar
TCP sin instalar herramientas adicionales:

```sh
python3 -c 'import socket; s=socket.create_connection(("192.168.10.20",5084),5); print("TCP 5084 accesible"); s.close()'
```

Una conexion TCP exitosa no comprueba todavia el inventario LLRP.

1. Cierra la aplicacion de Windows y cualquier otro cliente de inventario.
   Este puente requiere uso exclusivo: sllurp limpia ROSpecs y AccessSpecs
   existentes al conectar y desconectar. No usar junto con otra aplicacion
   que controle la misma lectora.
2. En la consola web de la FX9600 comprueba region regulatoria, antenas y que
   LLRP TCP/5084 este disponible. Este puente no configura LLRP seguro/TLS.
3. Edita `config.raspberry.properties`: IP fija ya configurada, antena `1` y
   potencia solicitada de `20 dBm`. Usa solo los puertos con antena conectada;
   ajusta la potencia segun tu instalacion y limites regulatorios.
4. Ejecuta `sh run-pi.sh` y abre la web. El estado conectado requiere completar
   la inicializacion LLRP. Pulsa Iniciar y acerca un tag conocido.
5. Comprueba EPC, antena, RSSI y contador. Pulsa Detener y revisa el CSV.
6. Prueba una desconexion de red y reconexion. Como en Windows, hay que pulsar
   Iniciar otra vez para reanudar el inventario tras una reconexion.

Si falla, la web muestra el error y la terminal muestra el detalle de sllurp.
Un timeout puede indicar IP/ruta incorrecta, puerto bloqueado, otro cliente activo
o configuracion incompatible; no significa por si solo un fallo de la Raspberry.

## Datos y diferencias frente al SDK

Se conserva el encabezado de 14 columnas del CSV. EPC, antena, RSSI, canal,
conteo, PC, CRC y timestamps UTC se solicitan mediante LLRP. Los tiempos no
reportados quedan vacios. `pc_time` sigue usando la zona horaria del equipo.

Esta primera integracion no implementa las extensiones de Zebra para fase,
XPC ni eventos de visibilidad. La fase y XPC quedan vacios en CSV; en JSON
la fase es `null` y en la web se muestra `—`. `state` es `None`, no un evento
New/Gone inventado. No equivale aun a todos los campos del SDK API3.

La persistencia remota en GCP no forma parte de esta adaptacion; las capturas
siguen guardandose localmente.

## Pruebas sin hardware

```sh
sh build.sh
javac --release 17 -cp out-linux -d out-linux tests/LlrpSourceTest.java
.venv/bin/python -m unittest discover -s tests -v
```

Las pruebas no prueban la compatibilidad de un firmware concreto ni sustituyen
la prueba fisica de inventario. Windows conserva `build.bat`, `run.bat` y su SDK.
