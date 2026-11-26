# Vista remota RFID en GCP

El publicador en Windows consulta Java en localhost:8090 y envía un resumen por
HTTPS. El sitio muestra el inventario activo y el histórico por EPC. El estado
se considera vencido después de 10 segundos. La clasificación remota usa el mapa
predeterminado del proyecto, con ventana de 3 segundos y RSSI mínimo de -70 dBm.
Los cambios locales del navegador no se replican en esta versión.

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

Para el histórico, ejecuta también el sincronizador descrito en
[persistencia](../persistence/README.md) y activa CSV durante el inventario.
Al detenerlo, confirma que una búsqueda del EPC recupera las filas de la captura.
