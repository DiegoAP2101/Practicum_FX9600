# Persistencia en Cloud SQL para PostgreSQL

El histórico de la vista GCP ahora se guarda automáticamente desde el publicador
(ver [vista remota](../remote/README.md)). Este sincronizador CSV es opcional
y conserva las lecturas crudas para análisis detallado.

La aplicación en Windows guarda las capturas activas como `.csv.part`. Al pulsar Detener
las publica como `.csv`. El sincronizador puede ejecutarse en paralelo y
sube las capturas cerradas cada 10 segundos. Si falla la red, conserva los
archivos y reintenta. Una sesión sin captura CSV no se sincroniza. Los archivos
parciales tras un cierre inesperado se conservan para revisión manual.

1. Conecta la computadora Windows a la red de Anáhuac vía FortiClient.
   Comprueba la lectora con `Test-NetConnection 192.168.10.20 -Port 5084`.
   Con el JDK y el SDK Zebra instalados, ejecuta `build.bat` y `run.bat`.
   Abre `http://localhost:8090` y activa la grabación CSV al iniciar.
2. En el proyecto `practicum-2-515814` ya existe la base `rfid` en `rfid-pilot`.
   El esquema está en `persistence/schema.sql`. Usa un usuario PostgreSQL dedicado
   con acceso a la base y al esquema y permisos INSERT en la tabla y SELECT sobre
   `event_id` para la resolución de conflictos.
3. En una terminal, inicia el
   [Cloud SQL Auth Proxy](https://docs.cloud.google.com/sql/docs/postgres/sql-proxy)
   con una identidad autorizada con Cloud SQL Client.

```powershell
gcloud auth application-default login
.\cloud-sql-proxy.exe --port 5432 practicum-2-515814:us-east1:rfid-pilot
```

Desde la raíz del repositorio, en otra terminal PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r persistence/requirements.txt
$env:RFID_DATABASE_URL = 'host=127.0.0.1 port=5432 dbname=rfid user=rfid_writer'
$credential = Get-Credential -UserName rfid_writer -Message 'Contraseña de PostgreSQL'
$env:PGPASSWORD = $credential.GetNetworkCredential().Password
try {
    .\.venv\Scripts\python.exe persistence/sync.py --reader fx9600-anahuac --timezone America/Mexico_City --watch
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    Remove-Variable credential
}
```

La zona debe coincidir con la del sistema que generó el CSV. Quita
`--watch` para sincronizar una vez. La dirección web predeterminada
`127.0.0.1` limita el acceso a esa computadora. Para acceso desde otras
computadoras, la red y el firewall de Windows deben permitir conexiones
entrantes al puerto 8090. La interfaz incluye controles sin autenticación.

El proceso también procesa CSV anteriores en el directorio indicado.
Se genera un ID por fila a partir de la lectora, el nombre del archivo y
la posición de la fila. Conserva estos valores al reintentar. El marcador
`.csv.synced` se crea tras confirmar la transacción y corresponde a esa base.
Para migrar a otra base, usa una copia del directorio sin esos marcadores.
Usa un directorio separado para CSV de simulación.

```sql
SELECT reader_id, count(*), min(pc_time), max(pc_time)
FROM rfid_readings GROUP BY reader_id;
```
