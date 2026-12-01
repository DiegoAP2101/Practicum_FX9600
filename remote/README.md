# Vista remota RFID en GCP

El publicador en Windows consulta Java en localhost:8090 y envía un resumen por
HTTPS. El sitio muestra el inventario activo y el histórico por EPC. El estado
se considera vencido después de 10 segundos. Overview usa exclusivamente `tag.zoneInfo` recibido del servidor local.
No recalcula zonas ni aplica limites propios de tiempo o RSSI. Los ajustes de
la interfaz local se guardan mediante `/api/zones` y se aplican en `/api/tags`.

## Configuración de Cloud Run

1. Ejecuta la sentencia CREATE TABLE de rfid_live al final de
   persistence/schema.sql en Cloud SQL Studio, conectado a rfid.
2. Crea un login PostgreSQL dedicado llamado rfid_web y dale CONNECT a rfid,
   USAGE sobre public, SELECT en rfid_readings y SELECT, INSERT, UPDATE en
   rfid_live.
3. En Cloud Run, adjunta la instancia
   practicum-2-515814:us-east1:rfid-pilot y asigna Cloud SQL Client a la cuenta
   de servicio del servicio. Crea tres secretos en Secret Manager y concede
   acceso a esos secretos a esa cuenta de servicio.

| Variable | Contenido |
|---|---|
| RFID_DATABASE_URL | DSN de psycopg con host=/cloudsql/practicum-2-515814:us-east1:rfid-pilot, dbname=rfid y las credenciales de rfid_web |
| RFID_VIEW_PASSWORD | Contraseña fuerte de la cuenta compartida viewer |
| RFID_PUBLISH_TOKEN | Token aleatorio independiente para Windows |

Usa la carpeta remote como raíz del despliegue con su Dockerfile. Configura el
servicio en us-east1. Para usar la autenticación de esta aplicación, Cloud Run
debe permitir que las peticiones lleguen al servicio sin autenticación IAM.
La aplicación exige credenciales para cada ruta. Para un despliegue institucional,
acuerda primero el modelo de acceso con el equipo.

## Publicación desde Windows

Con FortiClient conectado y la aplicación Java en ejecución, abre una terminal
PowerShell desde la raíz del proyecto:

```powershell
Copy-Item .env.example .env
notepad .env
py -3 remote/publish.py
```

En el editor completa solo `RFID_PUBLISH_TOKEN` con el valor del secreto
`rfid-publish-token`, guarda y cierra. Las variables del entorno de la terminal
tienen prioridad sobre el archivo. Comparte únicamente el token con la persona
que publica las lecturas, por un canal privado. Prueba primero con el simulador, después con
la lectora real. La vista remota abre con usuario viewer y su contraseña.

El histórico se guarda automáticamente en `rfid_readings` al recibir publicaciones
activas en `/api/live`, sin activar CSV ni ejecutar `persistence/sync.py`.
Antes de desplegar, aplicar `persistence/migrations/002_automatic_history.sql`
como propietario de la base: concede INSERT a `rfid_web`.

Se guarda una muestra por EPC cada 5 segundos como máximo, en una transacción
por lote. El checkpoint en `rfid_live` y un bloqueo transaccional coordinan
instancias y reinicios. Los IDs deterministas evitan duplicados al reintentar.
Solo se incluyen tags vistos en los últimos 10 segundos del reloj local, con
inventario conectado y activo; no se convierten tags viejos en lecturas nuevas.
`RFID_READER_ID` identifica la lectora (predeterminado `fx9600-anahuac`). Esta
vista sigue soportando una sola lectora/publicador, igual que `rfid_live`.

Las filas automáticas tienen `state=AutoSnapshot`; `reads` es el contador
acumulado del tag, no el incremento del intervalo. `session_id` agrupa la vida
observada del EPC desde `firstSeenMs`, no una sesión global de inventario.
No son lecturas crudas ni una reproducción exacta del recorrido. El CSV sigue
siendo opcional para análisis detallados; sincronizarlo añade lecturas crudas
además de las muestras automáticas.

Histórico carga la última hora al abrirse y se actualiza cada 10 segundos.
Buscar un intervalo o cambiar de página pausa la actualización; la casilla
permite retomarla. No se consulta automáticamente con la pestaña oculta.

Mantener `publish.py` ejecutándose y el inventario activo. Los periodos sin
envíos a GCP no se recuperan: esta versión no añade una cola local. Tampoco
borra datos antiguos automáticamente. Con 100 tags continuamente activos,
el máximo nominal es 20 filas/s; ajustar frecuencia/capacidad si crece la carga.
Cloud Run conserva el límite existente de una instancia y cuatro threads.

Validación: `python -m unittest discover -s tests -p 'test_automatic_history.py'`.

## Plano e histórico

El plano superior esquemático aparece durante un inventario activo con señal
reciente. Cada EPC se muestra dentro de la zona de su antena más fuerte, sin
asignarle coordenadas físicas. Pulsa un EPC para consultarlo en el histórico.

El histórico acepta intervalos de hasta siete días y pagina de 100 en 100.
Con el EPC vacío consulta todos los tags. Con un EPC muestra además una secuencia
estimada de zonas por lectora y sesión, a partir de la lectura más fuerte de
cada intervalo de tres segundos. Un intervalo sin detecciones inicia otro
tramo. El histórico requiere capturas sincronizadas y no conserva la zona
calculada en vivo.

En instalaciones existentes aplica el índice `rfid_readings_time_event_idx`
al final de `persistence/schema.sql` para acelerar el filtro sin EPC.

El fondo `lab-plan.webp` se proyectó desde el GLB del laboratorio con corte
horizontal a 2.13 m sobre el piso. La vista usa Y de MATLAB hacia la derecha
y X hacia abajo, relativos a ESQUINA. Las divisiones quedan en Y=2.65 y
Y=6.27 m. Se muestran los cuatro pares en el orden del script MATLAB.

## Catalogo compartido de objetos

Aplicar `persistence/migrations/001_assets.sql` en la base `rfid` como propietario
antes de desplegar esta version. El script conserva tablas existentes y concede
SELECT/INSERT/UPDATE y uso de secuencias a `rfid_web`; no concede DELETE.

Configurar `RFID_ADMIN_PASSWORD` desde el secreto `rfid-admin-password`.
El usuario `viewer` consulta el catalogo; las escrituras exigen credenciales
`admin` mediante HTTPS. Objetos muestra primero una pantalla de contraseña.
POST /api/assets/unlock verifica la contraseña antes de abrir el editor.
La autorizacion se conserva solo en memoria de la pagina y se pierde al recargar.

El editor muestra solo Nombre y EPC; el codigo interno se genera automaticamente.
Al editar se conservan el codigo y la descripcion existentes.
Editar permite reemplazar o retirar el EPC. Dar de baja conserva el objeto y
cierra su asignacion, liberando el EPC. Las asignaciones tienen vigencia temporal:
el historico muestra el objeto asignado al EPC en la fecha de la lectura, con su
nombre actual. Las detecciones anteriores al alta permanecen sin objeto asociado.
La version de cada objeto evita sobrescribir una edicion concurrente.

El catalogo se actualiza cada 15 segundos. La lista muestra objetos activos;
al pasar el cursor o enfocar la fila aparecen los iconos de editar y eliminar.
En pantallas tactiles permanecen visibles. Eliminar da de baja y conserva las
asignaciones historicas. Los datos antiguos en localStorage no se borran.

Pruebas: `tests/test_assets.py` usa RFID_DATABASE_URL contra una base migrada y
revierte todos los objetos de prueba. Requiere las dependencias de remote.

## Overview: objetos registrados

El plano muestra solo EPC asignados a objetos activos del catalogo compartido,
con zona asignada por el endpoint local. No hay panel de tags sin asignar. Cada
indicador lleva el nombre del objeto y abre el historico de su EPC al pulsarlo.
Los nodos se conservan entre actualizaciones y sus posiciones transicionan en
850 ms; se respeta prefers-reduced-motion. La animacion representa cambios de
zona estimada, no coordenadas ni un recorrido fisico medido.

## Actualizacion del servidor local para zonas compartidas

Detener el programa local y actualizar la rama. En Windows ejecutar `build.bat`
y despues `run.bat`, recargar localhost:8090 y verificar los ajustes. La primera
vez se migran los filtros de ese navegador al servidor; despues se conservan en
`zones.properties` (archivo local excluido de Git). El publicador existente
reenvia `zoneConfig` y `zoneInfo` sin cambios; no requiere ajustes de credenciales.
Sin `zoneInfo`, Overview solicita actualizar el servidor y no inventa una zona.
Un `zoneInfo: null` significa sin zona y no se dibuja en el mapa. La caducidad
del enlace con el publicador sigue siendo independiente de los filtros RFID.
El historico conserva su estimacion sobre lecturas crudas; no representa una
reproduccion de configuraciones de zona pasadas.

## Búsqueda y recorrido individual en Histórico

El campo Producto o EPC busca coincidencias parciales sin distinguir mayúsculas.
La búsqueda por nombre utiliza la asignación vigente en la fecha de la lectura,
incluyendo activos dados de baja. El parámetro `q` de `/api/history` aplica este
filtro; `epc` sigue permitiendo restringir una etiqueta exacta.

El switch Lecturas / Recorrido individual conserva el intervalo consultado.
La vista individual muestra los objetos activos con EPC configurado en el catálogo,
aunque no tengan lecturas en el intervalo. La búsqueda filtra por nombre o EPC
actual del objeto; las fechas filtran sus detecciones, no la lista del catálogo.
Al seleccionar una etiqueta se puede avanzar por sus detecciones
con el deslizador, las flechas o la lista de eventos. El plano representa zonas
estimadas, sin interpolar posiciones físicas ni conectar tramos sin detecciones.
La animación del switch respeta la preferencia de movimiento reducido.

Validación de API: `python -m unittest discover -s tests -p 'test_history_search.py'`.

## Eventos de zona para el recorrido

Además de las muestras de cinco segundos, cada publicación compara `zoneInfo`
con el último estado guardado. Registra entrada (`enter`), cambio (`change`) y
pérdida de zona asignada (`lost`) sin esperar al siguiente muestreo. Se utiliza
la zona del servidor local, incluso si cambia la asignación antena/zona.
Una pérdida significa falta de zona válida (también puede ser inventario detenido,
etiqueta ausente o vencida), no una salida física demostrada.

Los eventos usan la tabla existente `rfid_readings`: `state` contiene el prefijo
`ZoneEvent:` y JSON con `kind`, `previous_zone` y `zone`. `pc_time` es el instante
de observación del servidor local; los contadores siguen siendo acumulados.
No hace falta migración. `_zone_states` en `rfid_live` es un checkpoint interno:
se ignora cualquier valor enviado por el cliente y se confirma en la misma
transacción que los eventos, bajo bloqueo. Los reenvíos o snapshots atrasados
no revierten el estado. Tras una interrupción de más de diez segundos, la
siguiente zona se registra como entrada, sin inferir una transición continua.

`/api/history` devuelve `zone_events` y el último evento anterior al intervalo
como referencia explícita (`baseline`). El mapa prioriza estos eventos y muestra
su zona guardada; una pérdida oculta el marcador. La columna Evento distingue
estos registros de las lecturas. Sin eventos disponibles se mantiene la estimación
anterior por RSSI, identificada como histórico anterior. Los eventos no recuperan
movimientos pasados ni cambios completos entre publicaciones (~1 s más latencia).
No hay cola offline: un corte de red puede perder cambios.

## Filtro de objetos en Overview

El desplegable permite mostrar todos los objetos activos con EPC o seleccionar
varios mediante casillas. Incluye búsqueda por nombre/EPC, Ver todos y
Deseleccionar todos. Filtra únicamente los indicadores del mapa: no altera la
adquisición, el almacenamiento ni el histórico. Los objetos sin zona siguen
disponibles para seleccionar, pero solo se dibujan cuando reciben una zona.

La selección se conserva en localStorage por navegador y por ID de objeto.
Ver todos incluye automáticamente los objetos que se registren posteriormente.
Una selección personalizada incluye únicamente los objetos elegidos. El menú
se puede cerrar con Escape y admite teclado y pantallas pequeñas.
