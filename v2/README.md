# Football Predictor AI 2.0

Aplicación independiente para Python 3.12 y SQLite con JSON1 y RETURNING. El sitio estático y el Worker anteriores permanecen en la raíz para no interrumpir GitHub Pages. La API sirve su propio dashboard y reutiliza el icono del proyecto. GitHub Pages por sí solo no ejecuta Python.

## Inicio reproducible sin cuentas

Desde la raíz del repositorio en Linux o macOS, con la base de zonas horarias del sistema instalada, ejecuta

```bash
cd v2
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python seed.py
python -m uvicorn api:app --host 127.0.0.1 --port 8070
```

Abre http://127.0.0.1:8070 y elige **Próxima o última fecha**. En una base recién inicializada verás diez encuentros de Premier League del 25 de mayo de 2025 en OF-E0. Abre uno para ver el análisis y pasa a Draftea manual para introducir una cuota y multiplicador observados por ti. El 16 de agosto de 2024 sirve para comprobar la abstención por muestra insuficiente. Todas las fechas de consulta usan America/Mexico_City. Los horarios de los archivos ingleses se interpretan en Europe/London y se guardan en UTC.

El histórico incluido es [OpenFootball 2024/25](https://github.com/openfootball/football.json/blob/master/2024-25/en.1.json), de dominio público. El script seed.py permite reproducir el análisis sin depender del estado de una API. No hay cuotas precargadas. Consulta [pruebas, licencias, límites y roadmap](REPORT.md).

## Operación

Desde v2 y con el entorno virtual activo

```bash
SEASON=2425 LEAGUE=E0 python jobs.py sync
SEASON=2425 python jobs.py open
LEAGUE=E0 python jobs.py train
python schedule_jobs.py
```

Los dos primeros comandos descargan resultados y calendario de Football-Data.co.uk y JSON de OpenFootball respectivamente. El tercero recalcula métricas, guarda proyecciones a siete días y evalúa resultados disponibles. El último ejecuta un proceso continuo cada seis horas con temporada automática desde julio y ambas fuentes en E0. Para cron usa un solo planificador. El comando puntual sin SEASON usa 2425 para reproducibilidad. La actualización vuelve a leer archivos completos tras seis horas y aplica cambios por clave, sin eliminar resultados ausentes de un archivo parcial. No detecta automáticamente cancelaciones ni todos los cambios de hora. Comprueba el calendario con la competición antes de usarlo.

El esquema 001.sql se aplica al abrir una base nueva y registra user_version. Usa una ruta persistente en DB, por defecto football.db. Haz copias consistentes con la API de backup de SQLite. El origen, la hora de carga y la validación estructural de resultados y estadísticas se heredan del encuentro y del registro sync. Los pronósticos se identifican por partido y versión. Los catálogos son internos. Una temporada de liga admite un partido como local por cada pareja. No sirve para eliminatorias con repeticiones.

Los códigos activos son E0 y E1 de Inglaterra, SC0 de Escocia, SP1 de España, D1 de Alemania, I1 de Italia y F1 de Francia. Solo E0 se probó de extremo a extremo. OF-E0 conserva su nomenclatura. El puente incorpora en E0 únicamente partidos futuros de equipos con alias explícito y al menos un cruce verificado de fecha, rivales y marcador en la temporada. Las dos vistas pueden contener los mismos encuentros y no se deben sumar.

## Administración y API

No se necesitan claves de proveedor. Para habilitar escrituras genera ADMIN_TOKEN localmente y reinicia el servidor con la variable exportada. Por ejemplo, usa `export ADMIN_TOKEN="$(python -c 'import secrets;print(secrets.token_hex(32))')"`. Para el panel pega el valor en Fuentes y datos. Nunca lo incluyas en una URL. Compose carga .env para interpolación. En ejecución nativa exporta las variables en el shell. Sin token de al menos 24 caracteres las operaciones de administración devuelven 403.

La [documentación interactiva](http://127.0.0.1:8070/docs) y [/openapi.json](http://127.0.0.1:8070/openapi.json) se generan desde FastAPI. Ejemplos para una base con seed

```bash
curl 'http://127.0.0.1:8070/matches?league=OF-E0&date=2025-05-25&market=Local'
curl 'http://127.0.0.1:8070/metrics?league=OF-E0&market=Local'
curl 'http://127.0.0.1:8070/standings?league=OF-E0&year=2425&date=2025-05-25'
curl -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: text/plain' --data-binary @historico.csv 'http://127.0.0.1:8070/import?league=E0&year=2425'
```

Importa UTF-8 CSV de Football-Data o una lista JSON de objetos con las mismas columnas. Div, Date (DD/MM/YYYY), Time (HH:MM), HomeTeam y AwayTeam son obligatorias. FTHG y FTAG deben ir juntas para finales. Opcionales HTHG, HTAG, HS, AS, HST, AST, HC, AC, HY, AY, HR y AR. Usa temporadas julio–junio y el código de liga correspondiente. Se acepta el objeto OpenFootball inglés con su nomenclatura nativa mediante jobs.py open. La exportación analítica JSON no es un respaldo ni tiene el formato de entrada. Se rechazan cargas de más de 3 MB y transferencias fragmentadas.

GET /analysis/{id}, /probabilities/{id}, /teams, /compare, /history, /export y /providers cubren las consultas restantes. POST /calculator acepta una cuota decimal conjunta, multiplicador, mínimos, mercados, objetivo y texto libre. Implicada = 1/cuota y cuota teórica = 1/p si p es positiva. La intersección se obtiene sumando celdas compatibles. El multiplicador filtra por objetivo, no determina la probabilidad. El número de selecciones se deriva de la lista. No se accede a cuentas, no se ejecutan operaciones financieras y no se interpretan automáticamente promociones. POST /update, /import y /backtest requieren Bearer.

## Despliegue y pruebas

En una máquina Linux con Docker Compose, almacenamiento persistente y acceso saliente HTTPS

```bash
cp .env.example .env
docker compose up --build -d
docker compose logs -f scheduler
```

La API escucha en 127.0.0.1:8070 del host y el volumen football sobrevive a reinicios. El planificador arranca tras el chequeo de salud. En máquinas detrás de una autoridad TLS privada configura la cadena de confianza en construcción y ejecución. No desactives la verificación. Para una instancia cloud propia usa un túnel SSH o proxy autenticado con TLS, restringe las rutas administrativas y aplica límites de cuerpo y frecuencia en el proxy. Las lecturas son públicas para quien alcance el servicio. El límite local es 90 solicitudes por minuto por IP y proceso. Usa un único proceso con SQLite. No existen RLS ni aislamiento multiusuario en esta edición. Para detener usa docker compose down sin borrar el volumen.

```bash
python -m unittest -v
python -m pip install -r requirements-ml.txt
LEAGUE=E0 python challengers.py
python -m pip install playwright
python -m playwright install chromium
python smoke.py
```

Para challengers.py carga primero E0 con sync. Si hay 2000 casos evaluables instala también xgboost. Para smoke.py usa el servidor local anterior con E0 2425 cargado y seleccionado por defecto. Las pruebas unitarias usan bases temporales. No se despliega ni contrata infraestructura al ejecutar estas pruebas.
