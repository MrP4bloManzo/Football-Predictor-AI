# Evidencias y límites de la versión 2.0.2

Ejecución en Codex Cloud, reloj UTC del entorno 16 de diciembre de 2026. Se usaron Python 3.12, FastAPI, SQLite y Chromium. Las bases locales, tokens y archivos crudos de Football-Data.co.uk quedan fuera de Git.

## Comprobaciones

- Se descargaron y recuperaron 380 encuentros de Premier League 2024/25 por cada proveedor. Son las mismas jornadas, no 760 partidos distintos. SHA-256 de la copia de OpenFootball incluida en tests/en.1.json: c3d18f552d83382cd4b6b21127adbbfe38e7f8618ddc979fb5404f2df07d0a75.
- Nueve pruebas correctas con unittest. Cubren reimportación, reversión de lote inválido, abstención, corte temporal, métricas, normalización, OpenAPI, autorización, intersección incompatible y ciclo de pronóstico con reloj controlado. El ciclo oculta los últimos diez marcadores, congela predicciones y las evalúa al restaurar los resultados reales. Starlette emitió una advertencia de futura retirada de su adaptador de pruebas httpx.
- Chromium a 390 y 1280 píxeles verificó diez partidos el 25 de mayo, detalle, rendimiento y la calculadora. Con cuota de prueba 2 y multiplicador de prueba 3, Local y 1X devolvieron 57,01 % para el primer partido ordenado por probabilidad. Son entradas de prueba, no cuotas publicadas por Draftea.
- docker compose config validó el archivo. Se construyó la imagen con la CA del entorno mediante el secreto de BuildKit ca y se ejecutó seed.py sin red con usuario predictor. Compose arrancó ambos servicios con esa imagen, el certificado del entorno y SEASON=2425. El planificador descargó 380 encuentros por fuente. Al reiniciar la API, Chromium repitió ambas pruebas con el volumen persistente. Se detuvieron los servicios de prueba. La operación continuada y el despliegue externo siguen pendientes.
- En 2026/27, Football-Data.co.uk ofreció 150 resultados y OpenFootball 50. Tras cotejar alias se incorporaron 230 partidos futuros al historial de E0. Los diez registros iniciales 2.0.1 de OF-E0 presentaban más de 45 días de inactividad aparente y quedan excluidos. Se guardaron diez registros 2.0.2 de E0 previos al inicio. Los marcadores aún no estaban disponibles. Estos registros permanecen en la base local del entorno. No hay evidencia de precisión prospectiva todavía.

## Evaluación cronológica

Para E0 2024/25 se evaluó victoria local sobre 330 de 380 partidos. Se exigen 30 partidos previos de liga, cinco de cada equipo y como máximo 45 días de inactividad. Se excluye todo el día mexicano del partido objetivo. No se dispone de instantáneas históricas de publicación y correcciones del proveedor. La reconstrucción presupone que los resultados de fechas anteriores estaban disponibles.

|Modelo|Brier binario|Log loss|
|---|---:|---:|
|Uniforme 1/3|0,25051|0,69533|
|Elo con empate agregado|0,22367|0,63809|
|Poisson|0,21928|0,62482|
|Dixon–Coles|0,21955|0,62526|
|Adaptativo|0,21925|0,62486|

La ventaja sobre Poisson simple es mínima y cambia de signo según la métrica. No se ha demostrado superioridad generalizable. El motor contrae tasas hacia la media, pondera hasta 20 partidos por equipo con factor 0,94 y estima la localía por liga. Se normaliza la cuadrícula de 0 a 16 goles. La corrección Dixon–Coles fija rho en −0,06, sin ajuste de máxima verosimilitud. Desde 60 casos se compara Brier 1X2 acumulado anterior entre Poisson y Dixon–Coles con cuatro grados de contracción hacia 1/3. Se preserva la coherencia de los mercados al reescalar la masa de cada resultado. Elo se evalúa aparte.

Los intervalos Wilson aproximan la frecuencia en bandas de diez puntos con al menos 30 observaciones del candidato base. No son intervalos individuales garantizados. El indicador de calidad suma muestra (40), actualidad (20), cobertura de validación (20) y Brier histórico local (20). Es heurístico. La sensibilidad varía simultáneamente las tasas −15 % y +15 %. Los mercados auxiliares usan frecuencia suavizada con al menos 15 encuentros por equipo y cobertura completa, sin asumir independencia para combinarlos. Las curvas de calibración están disponibles como puntos por banda. El aviso de deterioro compara el Brier de los últimos 50 con el anterior tras 100 casos y exige un incremento mayor de 0,05. No constituye una prueba de significación.

[Comparación experimental](comparison.json) sobre 109 encuentros del mismo histórico con reentrenamiento mensual y al menos 200 ejemplos previos. El Brier aquí suma las tres clases, por lo que no es comparable con la tabla binaria. Random Forest obtuvo 0,57955 y Poisson 0,58669. Esta muestra no justifica activar el modelo complejo. Se probaron logística, boosting, bivariado con componente compartido 0,08 y Monte Carlo con semilla 7 y 20 000 simulaciones. XGBoost no alcanzó el umbral y queda sin probar.

## Fuentes consultadas

|Fuente|Evidencia y decisión|
|---|---|
|[Football-Data.co.uk](https://www.football-data.co.uk/data.php)|CSV históricos y calendario. Declara actualización al menos dos veces por semana, domingo y miércoles. Sin garantía de tiempo real. No se confirmó permiso de redistribución comercial ni cuota de descarga. No se incluyen sus archivos en Git.|
|[OpenFootball](https://github.com/openfootball/football.json)|JSON de dominio público, sin clave. Se comprobaron temporadas 2024/25 y 2026/27. No se confirmó periodicidad fija. La disponibilidad de calendario no garantiza resultados al día.|
|[API-Football](https://www.api-football.com/pricing)|Plan gratuito anunciado de 100 peticiones por día y temporadas limitadas. Requiere clave propia. Sin conector activo en v2.|
|[Football-Data.org](https://www.football-data.org/pricing)|Plan gratuito con 10 llamadas por minuto y horarios/resultados diferidos. Requiere token. Cobertura de temporada no probada.|
|[StatsBomb](https://github.com/statsbomb/open-data)|Datos abiertos para competiciones seleccionadas. Al publicar análisis se pide atribución y logotipo. Pendiente homologar partidos y verificar licencia aplicable a cada uso.|
|[TheSportsDB](https://www.thesportsdb.com/api.php)|Existe oferta JSON gratuita. No se confirmó una cuota ni cobertura garantizada. Solo permanece en la aplicación anterior.|
|[Understat](https://understat.com/)|La página respondió con aviso de indisponibilidad. No se confirmó API pública autorizada. No se implementó extracción.|

La revisión no constituye autorización de explotación comercial. Los dos conectores activos usan destinos HTTPS fijos, caché de seis horas por recurso y temporada y hasta tres intentos ante transporte o 5xx. No se reintenta automáticamente un 429 en el mismo ciclo.

## Pendientes y orden recomendado

1. Medir varias temporadas y ligas, almacenar revisiones con fecha de disponibilidad, tratar aplazamientos y validar la calibración en un periodo final intacto. Completar pruebas de operación sostenida y alertas externas. El coste del backtest crece aproximadamente de forma cuadrática.
2. Añadir identificadores canónicos internacionales, xG/xGA, posesión, alineaciones, lesiones, suspensiones y estadísticas individuales con fuentes y derechos comprobados. Hoy las tablas de jugadores, bajas, alineaciones y cuotas son de reserva. La calculadora no persiste entradas. No hay estimaciones individuales ni combinadas entre partidos.
3. Migrar a PostgreSQL con control por usuario y RLS antes de una operación multiusuario. Añadir colas, cuotas distribuidas, trazabilidad por atributo y pruebas de carga. El esquema incluye deportes pero solo se implementó fútbol.
4. Incorporar gráficos de calibración, mejores tablas de comparación, autenticación para asistentes y MCP. Para otras APIs se requerirían claves de API-Football o Football-Data.org. Para publicar en infraestructura externa falta elegir destino, almacenamiento y permisos. No se necesitan credenciales de apuestas.
