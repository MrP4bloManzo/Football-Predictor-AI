FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=ca if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; pip install --no-cache-dir -r requirements.txt && useradd -m predictor && mkdir /data && chown predictor /data
COPY --chown=predictor *.py *.sql ./
COPY --chown=predictor tests tests
COPY --chown=predictor web web
USER predictor
ENV DB=/data/football.db PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
CMD ["python","-m","uvicorn","api:app","--host","0.0.0.0","--port","8000","--no-proxy-headers"]
