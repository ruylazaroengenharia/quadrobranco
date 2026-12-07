FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PORT=8000 \
    QB_DADOS=/dados

WORKDIR /app
COPY quadro.py ia.py servidor.py ./
COPY vendor ./vendor

RUN useradd --create-home --uid 1000 quadro \
 && mkdir -p /dados && chown quadro:quadro /dados
USER quadro

VOLUME ["/dados"]
EXPOSE 8000
CMD ["python", "servidor.py"]
