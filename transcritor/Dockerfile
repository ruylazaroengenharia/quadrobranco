FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    HF_HOME=/modelos \
    WHISPER_PASTA=/modelos

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY transcritor.py .

RUN useradd --create-home --uid 1000 quadro \
 && mkdir -p /modelos && chown quadro:quadro /modelos
USER quadro

VOLUME ["/modelos"]
CMD ["python", "transcritor.py"]
