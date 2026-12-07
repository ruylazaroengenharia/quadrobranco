#!/usr/bin/env python3
"""
Transcritor da reunião do Quadro Branco.

Fica de olho nas salas do LiveKit. Quando alguém entra numa reunião, ele
entra junto como participante invisível, escuta cada pessoa separadamente,
corta as falas pelas pausas, transcreve com o faster-whisper (local, na CPU)
e manda o texto para a ata do quadro.

Variáveis de ambiente:
  LIVEKIT_URL            ws://... do servidor LiveKit (padrão ws://localhost:7880)
  LIVEKIT_API_KEY, LIVEKIT_API_SECRET
  QB_INTERNO_URL         endereço interno do quadro (padrão http://quadro:8000)
  QB_SEGREDO_INTERNO     opcional; por padrão é derivado do LIVEKIT_API_SECRET
  WHISPER_MODELO         tiny | base | small | medium | large-v3 ... (padrão small)
  WHISPER_IDIOMA         padrão pt
  WHISPER_THREADS        núcleos da CPU para o Whisper (padrão: todos)
"""
import asyncio
import collections
import hashlib
import json
import logging
import os
import queue
import threading
import time
import urllib.request

import numpy as np

log = logging.getLogger("transcritor")

TAXA = 16000                # o Whisper trabalha com 16 kHz mono
QUADRO_MS = 20              # tamanho de cada pedaço de áudio analisado

# Frases que o Whisper "inventa" em silêncio ou ruído (comuns em português)
ALUCINACOES = {
    "legendas pela comunidade amara.org", "obrigado.", "obrigada.", "tchau.", "tchau, tchau.",
    "inscreva-se no canal", "e aí", "...", "obrigado por assistir.", "legenda adriana zanotto",
}


def segredo_interno():
    v = os.environ.get("QB_SEGREDO_INTERNO", "").strip()
    if v:
        return v
    s = os.environ.get("LIVEKIT_API_SECRET", "").strip()
    return hashlib.sha256(("qb-interno:" + s).encode()).hexdigest() if s else ""


# ------------------------------------------------------------------ cortes de fala
class Segmentador:
    """Junta o áudio de UMA pessoa e entrega cada fala quando ela faz uma pausa."""

    def __init__(self, entregar, pausa_ms=800, max_ms=20000, min_fala_ms=400):
        self.entregar = entregar
        self.pausa_ms, self.max_ms, self.min_fala_ms = pausa_ms, max_ms, min_fala_ms
        self.ruido = 0.003
        self.antes = collections.deque(maxlen=15)      # 300 ms antes da fala começar
        self.buf, self.falando, self.silencio, self.fala_ms, self.inicio = [], False, 0, 0, 0.0

    def limiar(self):
        return max(0.012, self.ruido * 3.0)

    def empurrar(self, x):
        rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        alto = rms > self.limiar()
        if not self.falando:
            if not alto:
                self.ruido = 0.97 * self.ruido + 0.03 * rms
                self.antes.append(x)
                return
            self.falando, self.silencio, self.fala_ms = True, 0, QUADRO_MS
            self.inicio = time.time() - len(self.antes) * QUADRO_MS / 1000
            self.buf = list(self.antes) + [x]
            self.antes.clear()
            return
        self.buf.append(x)
        if alto:
            self.silencio = 0
            self.fala_ms += QUADRO_MS
        else:
            self.silencio += QUADRO_MS
        dur = len(self.buf) * QUADRO_MS
        if self.silencio >= self.pausa_ms or dur >= self.max_ms:
            self.finalizar()

    def finalizar(self):
        if self.falando and self.fala_ms >= self.min_fala_ms and self.buf:
            self.entregar(np.concatenate(self.buf), self.inicio)
        self.buf, self.falando, self.silencio, self.fala_ms = [], False, 0, 0


# ------------------------------------------------------------------ Whisper
class Transcritor:
    """Uma fila única: as falas são transcritas uma de cada vez (protege a CPU)."""

    def __init__(self, enviar):
        self.fila = queue.Queue()
        self.enviar = enviar
        self.modelo = None
        threading.Thread(target=self._rodar, daemon=True).start()

    def _carregar(self):
        from faster_whisper import WhisperModel
        nome = os.environ.get("WHISPER_MODELO", "small")
        threads = int(os.environ.get("WHISPER_THREADS", "0") or 0)
        log.info("Carregando o Whisper '%s' (na primeira vez ele é baixado)…", nome)
        self.modelo = WhisperModel(nome, device="cpu", compute_type="int8", cpu_threads=threads,
                                   download_root=os.environ.get("WHISPER_PASTA", "/modelos"))
        log.info("Whisper pronto.")

    def adicionar(self, sala, nome, audio, inicio):
        self.fila.put((sala, nome, audio, inicio))

    def transcrever(self, audio):
        segs, _ = self.modelo.transcribe(
            audio, language=os.environ.get("WHISPER_IDIOMA", "pt"),
            beam_size=int(os.environ.get("WHISPER_BEAM", "2")),
            vad_filter=True, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs).strip()

    def _rodar(self):
        self._carregar()
        while True:
            sala, nome, audio, inicio = self.fila.get()
            t0 = time.time()
            try:
                texto = self.transcrever(audio)
            except Exception as e:                       # noqa: BLE001
                log.error("Falha ao transcrever: %s", e)
                continue
            dur = len(audio) / TAXA
            log.info("[%s] %s (%.1fs de fala em %.1fs): %s", sala, nome, dur, time.time() - t0, texto)
            if texto and texto.lower().strip() not in ALUCINACOES:
                self.enviar(sala, nome, inicio, texto)


def enviar_ata(sala, nome, inicio, texto):
    url = os.environ.get("QB_INTERNO_URL", "http://quadro:8000").rstrip("/") + "/interno/ata"
    corpo = json.dumps({"sala": sala, "nome": nome, "t": inicio, "texto": texto}).encode()
    req = urllib.request.Request(url, data=corpo, headers={
        "Content-Type": "application/json", "X-QB-Interno": segredo_interno()})
    for tentativa in range(3):
        try:
            with urllib.request.urlopen(req, timeout=10):
                return
        except Exception as e:                           # noqa: BLE001
            log.warning("Não consegui mandar a ata (%s), tentando de novo…", e)
            time.sleep(2 * (tentativa + 1))


# ------------------------------------------------------------------ LiveKit
class Sessao:
    """O transcritor dentro de uma sala de reunião."""

    def __init__(self, sala, transcritor):
        from livekit import rtc
        self.rtc = rtc
        self.sala = sala
        self.t = transcritor
        self.room = rtc.Room()
        self.tarefas = set()
        self.sozinho_desde = None

    async def entrar(self, url, key, secret):
        from livekit import api
        token = (api.AccessToken(key, secret)
                 .with_identity("transcritor-" + os.urandom(3).hex())
                 .with_name("Ata")
                 .with_grants(api.VideoGrants(room_join=True, room=self.sala, can_publish=False,
                                              can_publish_data=False, hidden=True))
                 .to_jwt())

        @self.room.on("track_subscribed")
        def _(track, publication, participant):
            if track.kind == self.rtc.TrackKind.KIND_AUDIO:
                nome = participant.name or participant.identity
                tarefa = asyncio.ensure_future(self.ouvir(track, nome))
                self.tarefas.add(tarefa)
                tarefa.add_done_callback(self.tarefas.discard)

        await self.room.connect(url, token)
        log.info("Entrei na reunião do quadro %s", self.sala)

    async def ouvir(self, track, nome):
        stream = self.rtc.AudioStream(track, sample_rate=TAXA, num_channels=1, frame_size_ms=QUADRO_MS)
        seg = Segmentador(lambda audio, inicio: self.t.adicionar(self.sala, nome, audio, inicio))
        try:
            async for ev in stream:
                x = np.frombuffer(ev.frame.data, dtype=np.int16).astype(np.float32) / 32768.0
                seg.empurrar(x)
        finally:
            seg.finalizar()
            await stream.aclose()

    def pessoas(self):
        return len(self.room.remote_participants)

    async def sair(self):
        for tarefa in list(self.tarefas):
            tarefa.cancel()
        await self.room.disconnect()
        log.info("Saí da reunião do quadro %s", self.sala)


async def principal():
    from livekit import api
    url = os.environ.get("LIVEKIT_URL", "ws://localhost:7880")
    key = os.environ.get("LIVEKIT_API_KEY", "")
    secret = os.environ.get("LIVEKIT_API_SECRET", "")
    if not key or not secret:
        raise SystemExit("Defina LIVEKIT_API_KEY e LIVEKIT_API_SECRET.")
    t = Transcritor(enviar_ata)
    sessoes = {}
    lk = api.LiveKitAPI(url.replace("ws://", "http://").replace("wss://", "https://"), key, secret)
    log.info("Transcritor pronto, vigiando as reuniões em %s", url)
    while True:
        try:
            salas = (await lk.room.list_rooms(api.ListRoomsRequest())).rooms
            for r in salas:
                if r.name not in sessoes and r.num_participants > 0:
                    s = Sessao(r.name, t)
                    try:
                        await s.entrar(url, key, secret)
                        sessoes[r.name] = s
                    except Exception as e:               # noqa: BLE001
                        log.warning("Não consegui entrar na sala %s: %s", r.name, e)
            for nome, s in list(sessoes.items()):
                if s.pessoas() == 0:
                    s.sozinho_desde = s.sozinho_desde or time.time()
                    if time.time() - s.sozinho_desde > 15:
                        await s.sair()
                        del sessoes[nome]
                else:
                    s.sozinho_desde = None
        except Exception as e:                           # noqa: BLE001
            log.warning("Erro ao consultar o LiveKit: %s", e)
        await asyncio.sleep(4)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    asyncio.run(principal())
