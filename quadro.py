#!/usr/bin/env python3
"""
Quadro branco compartilhado na rede local, com criação por IA.
Rode no computador:  python quadro.py
Abra o endereço mostrado no celular e no computador. O que for desenhado
em um aparece no outro.
"""
import json
import os
import queue
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ia

PORT = 8000

TIPOS = ("seg", "clear", "orient", "obj", "mv", "del", "rmsegs")
MAX_CORPO = 12 * 1024 * 1024      # maior pedido aceito (imagens de rabisco)


class Sala:
    """Estado de um quadro: traços, itens da IA e navegadores conectados."""

    def __init__(self, dados=None):
        d = dados or {}
        self.lock = threading.Lock()
        self.history = list(d.get("history", []))
        self.objs = {o["id"]: o for o in d.get("objs", [])}
        self.orient = d.get("orient", "land")
        self.clients = []
        self.sujo = False

    def aplicar(self, ev):
        if not isinstance(ev, dict) or ev.get("t") not in TIPOS:
            return
        with self.lock:
            t = ev["t"]
            if t == "clear":
                self.history.clear()
                self.objs.clear()
            elif t == "orient":
                self.orient = "port" if ev.get("v") == "port" else "land"
            elif t == "obj":
                self.objs[ev["id"]] = ev
            elif t == "mv":
                o = self.objs.get(ev["id"])
                if not o:
                    return
                for k in ("x", "y", "w", "h"):
                    o[k] = ev[k]
            elif t == "del":
                if self.objs.pop(ev["id"], None) is None:
                    return
            elif t == "rmsegs":
                x, y, w, h = ev["r"]

                def dentro(s):
                    p = s["p"]
                    return all(x <= p[i] <= x + w and y <= p[i + 1] <= y + h
                               for i in range(0, len(p) - 1, 2))
                self.history[:] = [s for s in self.history if not dentro(s)]
            else:
                self.history.append(ev)
            self.sujo = True
            data = json.dumps(ev, separators=(",", ":"))
            for q in self.clients:
                q.put(data)

    def conectar(self, extra=None):
        q = queue.Queue()
        with self.lock:
            init = {"t": "init", "orient": self.orient, "history": self.history,
                    "objs": list(self.objs.values())}
            init.update(extra or {})
            init = json.dumps(init, separators=(",", ":"))
            self.clients.append(q)
        return q, init

    def desconectar(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)

    def dados(self):
        with self.lock:
            return {"orient": self.orient, "history": list(self.history),
                    "objs": list(self.objs.values())}


def arquivo(nome):
    dirs = [getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.abspath(__file__))]
    for d in dirs:
        for sub in ("", "vendor"):
            p = os.path.join(d, sub, nome)
            if d and os.path.isfile(p):
                return p
    return None


HTML = r"""<!doctype html>
<html lang="pt-BR"><head>
<meta charset="utf-8">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>Quadro Branco</title>
<style>
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:#d9dce1;font-family:system-ui,sans-serif;overflow:hidden;overscroll-behavior:none}
  [hidden]{display:none!important}
  #bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:6px 8px;background:#fff;border-bottom:1px solid #ccc}
  .cor{width:32px;height:32px;border-radius:50%;border:3px solid #fff;box-shadow:0 0 0 1px #999;cursor:pointer}
  .cor.on{box-shadow:0 0 0 3px #333}
  button{height:34px;padding:0 10px;border:1px solid #bbb;border-radius:8px;background:#f6f6f6;font-size:14px;cursor:pointer;color:#111}
  button.on{background:#333;color:#fff}
  button.ia{background:#6d28d9;color:#fff;border-color:#6d28d9;font-weight:600}
  button:disabled{opacity:.5}
  #st{width:12px;height:12px;border-radius:50%;background:#c33;margin-left:auto}
  #wrap{display:flex;align-items:center;justify-content:center;height:calc(100% - var(--bar,50px))}
  canvas{background:#fff;box-shadow:0 2px 10px rgba(0,0,0,.25);touch-action:none}
  canvas.move{cursor:move}
  input[type=range]{width:90px}
  #selbar{position:fixed;left:50%;bottom:14px;transform:translateX(-50%);display:flex;gap:8px;
    background:#fff;padding:8px;border-radius:12px;box-shadow:0 4px 16px rgba(0,0,0,.25);white-space:nowrap}
  #selbar[hidden],.modal[hidden]{display:none}
  .modal{position:fixed;inset:0;background:rgba(0,0,0,.45);display:flex;align-items:center;justify-content:center;padding:12px;z-index:10}
  .box{background:#fff;border-radius:14px;padding:16px;width:100%;max-width:520px;box-shadow:0 10px 40px rgba(0,0,0,.3)}
  .box h3{margin:0 0 10px;font-size:18px}
  .seg{display:flex;gap:6px;margin-bottom:10px}
  .seg button{flex:1}
  textarea{width:100%;font:16px system-ui,sans-serif;padding:10px;border:1px solid #bbb;border-radius:8px;resize:vertical}
  .ex{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}
  .ex span{font-size:13px;background:#f1edfb;color:#4c1d95;padding:5px 9px;border-radius:14px;cursor:pointer}
  #iaMsg{min-height:20px;font-size:14px;color:#555;margin:6px 0}
  #iaMsg.err{color:#b91c1c}
  .acts{display:flex;justify-content:flex-end;gap:8px}
  .pri{background:#6d28d9;color:#fff;border-color:#6d28d9;font-weight:600}
  .box{max-height:94vh;overflow:auto}
  #iaImg{display:block;max-width:100%;max-height:150px;margin:0 auto 10px;border:1px solid #ddd;border-radius:8px;background:#fff}
  #iaApagaL{display:flex;gap:8px;align-items:center;font-size:14px;margin:4px 0}
  #iaApagaL input{width:18px;height:18px}
  #dica{position:fixed;top:calc(var(--bar,50px) + 10px);left:50%;transform:translateX(-50%);background:#4c1d95;color:#fff;
    padding:8px 14px;border-radius:10px;font-size:14px;box-shadow:0 4px 14px rgba(0,0,0,.25);z-index:5;text-align:center}
  #dica[hidden]{display:none}
  canvas.laco{cursor:crosshair}
  .lbl{font-weight:600;margin:12px 0 6px;font-size:14px;color:#444}
  .opts{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .opts button{height:auto;min-height:40px;padding:6px 8px;text-align:left}
  #svMsg{min-height:20px;font-size:14px;color:#555;margin:10px 0 6px}
  /* reunião */
  #reu{position:fixed;right:10px;bottom:10px;width:270px;max-height:72vh;display:flex;flex-direction:column;
    background:#16181d;color:#fff;border-radius:14px;box-shadow:0 8px 30px rgba(0,0,0,.35);z-index:6;overflow:hidden}
  #reuTop{display:flex;align-items:center;gap:8px;padding:8px 10px;font-size:14px}
  #reuTop b{flex:1}
  #reu button{height:32px;background:#2a2e36;border-color:#3a3f49;color:#fff}
  #reu button.sair{background:#b91c1c;border-color:#b91c1c}
  #reu button.off{background:#4b1d1d;border-color:#7f1d1d}
  #reuGrid{display:flex;flex-direction:column;gap:6px;padding:0 8px;overflow:auto}
  #reu.min #reuGrid,#reu.min .aviso{display:none}
  .tile{position:relative;aspect-ratio:16/9;background:#262a33;border-radius:10px;overflow:hidden;flex-shrink:0;border:2px solid transparent}
  .tile.fala{border-color:#22c55e}
  .tile video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
  .tile.local video{transform:scaleX(-1)}
  .tile:not(.comvideo) video{display:none}
  .tile.comvideo .av{display:none}
  .tile .av{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:34px;font-weight:700;color:#c4b5fd}
  .tile .nm{position:absolute;left:6px;bottom:5px;font-size:12px;background:rgba(0,0,0,.55);padding:2px 7px;border-radius:8px;max-width:90%;
    overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  #reuCtl{display:flex;gap:6px;padding:8px;justify-content:center;flex-wrap:wrap}
  #reu .aviso{font-size:12px;color:#c9ccd3;padding:0 10px 4px}
  @media (max-width:600px){
    #reu{left:8px;right:8px;width:auto;bottom:8px;max-height:46vh}
    #reuGrid{flex-direction:row;padding-bottom:4px}
    .tile{width:132px}
  }
  #ataLista{max-height:52vh;overflow:auto;border:1px solid #e3e5e8;border-radius:8px;padding:8px 10px;font-size:14px;line-height:1.45;margin-bottom:10px}
  #ataLista .it{margin:0 0 8px}
  #ataLista .hr{color:#6b7280;font-variant-numeric:tabular-nums;margin-right:6px}
  #ataLista .vazio{color:#6b7280}
  .acts .perigo{color:#b91c1c}
</style></head><body>
<div id="bar">
  <span class="cor on" data-c="#111111" style="background:#111"></span>
  <span class="cor" data-c="#d62828" style="background:#d62828"></span>
  <span class="cor" data-c="#1d4ed8" style="background:#1d4ed8"></span>
  <span class="cor" data-c="#15803d" style="background:#15803d"></span>
  <span class="cor" data-c="#f59e0b" style="background:#f59e0b"></span>
  <button id="bo">Borracha</button>
  <input id="w" type="range" min="2" max="40" value="6" title="Espessura">
  <button id="mv">✋ Mover</button>
  <button id="iab" class="ia">✨ IA</button>
  <button id="rb" class="ia">🪄 Rabisco</button>
  <button id="svb">💾 Salvar</button>
  <button id="reub" hidden>🎥 Reunião</button>
  <button id="atab" hidden>📝 Ata</button>
  <button id="gi">Girar quadro</button>
  <button id="cl">Limpar</button>
  <span id="st" title="Conexão"></span>
</div>
<div id="wrap"><canvas id="c"></canvas></div>
<div id="dica" hidden></div>
<div id="selbar" hidden>
  <button id="selIa" class="pri">✨ Alterar com IA</button>
  <button id="selRab">↩ Voltar ao rabisco</button>
  <button id="selSv">💾 Salvar</button>
  <button id="selDel">🗑 Excluir</button>
</div>
<div id="reu" hidden>
  <div id="reuTop"><b>🎥 Reunião</b><span id="reuN"></span><button id="reuMin" title="Minimizar">▾</button></div>
  <div class="aviso">📝 As falas são transcritas para a ata deste quadro.</div>
  <div id="reuGrid"></div>
  <div id="reuCtl">
    <button id="reuMic">🎤 Microfone</button>
    <button id="reuCam">📷 Câmera</button>
    <button id="reuSom" hidden>🔊 Ativar som</button>
    <button id="reuSair" class="sair">Sair</button>
  </div>
  <div id="reuAudio" hidden></div>
</div>
<div id="atam" class="modal" hidden>
  <div class="box">
    <h3>📝 Ata da reunião</h3>
    <div id="ataLista"></div>
    <div class="acts" style="flex-wrap:wrap">
      <button id="ataTxt">Baixar .txt</button>
      <button id="ataPdf">Baixar PDF</button>
      <button id="ataLimpar" class="perigo">Limpar ata</button>
      <button id="ataFechar">Fechar</button>
    </div>
  </div>
</div>
<div id="sv" class="modal" hidden>
  <div class="box">
    <h3>💾 Salvar</h3>
    <div id="svItem">
      <div class="lbl" id="svItemTit">Item selecionado</div>
      <div class="opts" id="svItemOpts"></div>
    </div>
    <div class="lbl">Quadro inteiro</div>
    <div class="opts">
      <button data-a="q-png">🖼 Imagem (PNG)</button>
      <button data-a="q-pdf">📄 PDF</button>
    </div>
    <div id="svMsg"></div>
    <div class="acts"><button id="svFechar">Fechar</button></div>
  </div>
</div>
<div id="ia" class="modal" hidden>
  <div class="box">
    <h3 id="iaTit">✨ Criar com IA</h3>
    <img id="iaImg" alt="Rabisco selecionado" hidden>
    <div class="seg" id="iaModos">
      <button data-m="diagrama" class="on">Diagrama</button>
      <button data-m="texto">Texto</button>
      <button data-m="desenho">Desenho</button>
    </div>
    <textarea id="iaTxt" rows="4"></textarea>
    <div id="iaEx" class="ex"></div>
    <label id="iaApagaL" hidden><input type="checkbox" id="iaApaga" checked>
      Apagar o rabisco ao inserir (dá para voltar depois)</label>
    <div id="iaMsg"></div>
    <div class="acts">
      <button id="iaCancel">Cancelar</button>
      <button id="iaGo" class="pri">Gerar</button>
    </div>
  </div>
</div>
<script>
const myId = Math.random().toString(36).slice(2);
const BASE = location.pathname.replace(/\/+$/, '');   // '' no modo local, '/s/<link>' online
let readonly = false;
const cv = document.getElementById('c'), ctx = cv.getContext('2d');
const bar = document.getElementById('bar');
const $ = id => document.getElementById(id);
let W = 1600, H = 1200, scale = 1, segs = [], objs = [], cache = {};
let color = '#111111', eraser = false, mode = 'draw', sel = null;

/* ---- Mermaid (carregado do próprio computador) ---- */
const mermaidPronto = new Promise(res => {
  const s = document.createElement('script');
  s.src = '/mermaid.min.js';
  s.onload = () => {
    mermaid.initialize({startOnLoad:false, securityLevel:'strict', theme:'default',
      htmlLabels:false, fontFamily:'Arial, sans-serif',
      themeVariables:{fontSize:'22px', fontFamily:'Arial, sans-serif'},
      flowchart:{htmlLabels:false, nodeSpacing:30, rankSpacing:55, padding:14}});
    res(true);
  };
  s.onerror = () => res(false);
  document.head.appendChild(s);
});

function setOrient(o){ [W,H] = o === 'land' ? [1600,1200] : [1200,1600]; resize(); }
function resize(){
  const bh = bar.offsetHeight;
  document.documentElement.style.setProperty('--bar', bh + 'px');
  const vw = innerWidth - 16, vh = innerHeight - bh - 16;
  scale = Math.min(vw / W, vh / H);
  const cw = Math.floor(W*scale), ch = Math.floor(H*scale), dpr = devicePixelRatio || 1;
  cv.style.width = cw + 'px'; cv.style.height = ch + 'px';
  cv.width = Math.round(cw*dpr); cv.height = Math.round(ch*dpr);
  ctx.setTransform(dpr*scale,0,0,dpr*scale,0,0);
  redraw();
}
function redraw(){
  ctx.save(); ctx.setTransform(1,0,0,1,0,0);
  ctx.fillStyle = '#fff'; ctx.fillRect(0,0,cv.width,cv.height); ctx.restore();
  objs.forEach(drawObj);
  segs.forEach(s => drawSeg(s));
  if (active && pending.length >= 2) drawSeg(Object.assign({p: pending}, active.style));
  drawSel();
}
function drawSeg(s, c){
  c = c || ctx;
  const p = s.p; if (!p || p.length < 2) return;
  c.strokeStyle = c.fillStyle = s.c; c.lineWidth = s.w;
  c.lineCap = 'round'; c.lineJoin = 'round';
  c.beginPath();
  if (p.length === 2){ c.arc(p[0], p[1], s.w/2, 0, Math.PI*2); c.fill(); return; }
  c.moveTo(p[0], p[1]);
  for (let i = 2; i < p.length; i += 2) c.lineTo(p[i], p[i+1]);
  c.stroke();
}
function drawObj(o){
  let c = cache[o.id];
  if (!c || c.svg !== o.svg){
    const img = new Image();
    c = cache[o.id] = {svg: o.svg, img, ok: false};
    img.onload = () => { c.ok = true; redraw(); };
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(o.svg);
  }
  if (c.ok) ctx.drawImage(c.img, o.x, o.y, o.w, o.h);
}
function getObj(id){ return objs.find(o => o.id === id); }
function hs(){ return 24 / scale; }   // tamanho da alça, em unidades do quadro
function drawSel(){
  if (laco){
    const [x, y, w, h] = laco;
    ctx.save();
    ctx.fillStyle = 'rgba(109,40,217,.07)'; ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = '#6d28d9'; ctx.lineWidth = 2/scale; ctx.setLineDash([10/scale, 6/scale]);
    ctx.strokeRect(x, y, w, h);
    ctx.restore();
  }
  const o = sel && getObj(sel); if (!o) return;
  ctx.save();
  ctx.strokeStyle = '#2563eb'; ctx.lineWidth = 2/scale; ctx.setLineDash([10/scale, 6/scale]);
  ctx.strokeRect(o.x, o.y, o.w, o.h);
  ctx.setLineDash([]); ctx.fillStyle = '#2563eb';
  const h = hs(); ctx.fillRect(o.x + o.w - h/2, o.y + o.h - h/2, h, h);
  ctx.restore();
}

/* ---- envio em ordem, um pedido por vez ---- */
let outbox = [], sending = false;
function send(ev){ if (readonly) return; ev.from = myId; outbox.push(ev); pump(); }
async function pump(){
  if (sending || !outbox.length) return;
  sending = true;
  const batch = outbox; outbox = [];
  try { await fetch(BASE + '/send', {method:'POST', body: JSON.stringify(batch)}); } catch(e) {}
  sending = false; pump();
}

/* ---- desenho e movimentação ---- */
let active = null, pending = [], last = null, moved = false, drag = null, lastMv = 0, laco = null, lacoIni = null;
function pt(e){
  const r = cv.getBoundingClientRect();
  return [Math.round((e.clientX - r.left)/scale*10)/10, Math.round((e.clientY - r.top)/scale*10)/10];
}
function strokeStyle(){ return eraser ? {c:'#ffffff', w:+wEl.value*4} : {c:color, w:+wEl.value}; }
function flush(force){
  if (!active) return;
  if (pending.length > 2 || (force && !moved)){
    const s = Object.assign({t:'seg', p: pending}, active.style);
    segs.push(s); send(s);
    pending = [last[0], last[1]];
  }
}
function sendMv(o, force){
  const now = Date.now();
  if (!force && now - lastMv < 60) return;
  lastMv = now;
  send({t:'mv', id:o.id, x:o.x, y:o.y, w:o.w, h:o.h});
}
cv.addEventListener('pointerdown', e => {
  if (active || drag || readonly) return;
  cv.setPointerCapture(e.pointerId);
  const [x, y] = pt(e);
  if (mode === 'laco'){
    drag = {id: e.pointerId, type: 'laco'}; lacoIni = [x, y]; laco = [x, y, 0, 0]; redraw();
    return;
  }
  if (mode === 'move'){
    const s = sel && getObj(sel), h = hs();
    if (s && Math.abs(x - (s.x+s.w)) < h && Math.abs(y - (s.y+s.h)) < h){
      drag = {id: e.pointerId, o: s, type: 'resize', ratio: s.w / s.h};
    } else {
      const o = [...objs].reverse().find(o => x >= o.x && x <= o.x+o.w && y >= o.y && y <= o.y+o.h);
      sel = o ? o.id : null;
      if (o) drag = {id: e.pointerId, o, type: 'move', dx: x - o.x, dy: y - o.y};
      updSel();
    }
    redraw();
    return;
  }
  last = [x, y]; moved = false;
  active = {id: e.pointerId, style: strokeStyle()};
  pending = [x, y];
  drawSeg(Object.assign({p: pending.slice()}, active.style));
});
cv.addEventListener('pointermove', e => {
  if (drag && e.pointerId === drag.id){
    const [x, y] = pt(e), o = drag.o;
    if (drag.type === 'laco'){
      laco = [Math.min(x, lacoIni[0]), Math.min(y, lacoIni[1]), Math.abs(x - lacoIni[0]), Math.abs(y - lacoIni[1])];
      redraw(); return;
    }
    if (drag.type === 'move'){ o.x = x - drag.dx; o.y = y - drag.dy; }
    else { const nw = Math.max(60, x - o.x, (y - o.y) * drag.ratio); o.w = nw; o.h = nw / drag.ratio; }
    redraw(); sendMv(o);
    return;
  }
  if (!active || e.pointerId !== active.id) return;
  const evs = e.getCoalescedEvents ? e.getCoalescedEvents() : [e];
  for (const ev of (evs.length ? evs : [e])){
    const p = pt(ev);
    drawSeg(Object.assign({p: [last[0], last[1], p[0], p[1]]}, active.style));
    pending.push(p[0], p[1]); last = p; moved = true;
  }
});
function end(e){
  if (drag && e.pointerId === drag.id){
    const d = drag; drag = null;
    if (d.type === 'laco'){ const r = laco; laco = null; abrirRabisco(r); }
    else sendMv(d.o, true);
    return;
  }
  if (!active || e.pointerId !== active.id) return;
  flush(true); active = null; pending = [];
}
cv.addEventListener('pointerup', end);
cv.addEventListener('pointercancel', end);
setInterval(() => flush(false), 35);

/* ---- barra de ferramentas ---- */
const wEl = $('w'), bo = $('bo'), mvb = $('mv');
function setMode(m){
  mode = m; mvb.classList.toggle('on', m === 'move'); cv.classList.toggle('move', m === 'move');
  $('rb').classList.toggle('on', m === 'laco'); cv.classList.toggle('laco', m === 'laco');
  dica(m === 'laco' ? 'Arraste um retângulo em volta do rabisco<br>(ou toque uma vez para usar todos os rabiscos)' : '');
  if (m !== 'move'){ sel = null; updSel(); redraw(); }
}
function dica(t){ $('dica').innerHTML = t; $('dica').hidden = !t; }
function updSel(){
  const o = mode === 'move' && sel && getObj(sel);
  $('selbar').hidden = !o;
  $('selRab').hidden = !(o && o.rab && o.rab.length);
}
document.querySelectorAll('.cor').forEach(el => el.onclick = () => {
  document.querySelectorAll('.cor').forEach(x => x.classList.remove('on'));
  el.classList.add('on'); color = el.dataset.c; eraser = false; bo.classList.remove('on');
  setMode('draw');
});
bo.onclick = () => { eraser = !eraser; bo.classList.toggle('on', eraser); setMode('draw'); };
mvb.onclick = () => setMode(mode === 'move' ? 'draw' : 'move');
$('rb').onclick = () => setMode(mode === 'laco' ? 'draw' : 'laco');
$('selRab').onclick = () => {
  const o = getObj(sel); if (!o || !o.rab) return;
  o.rab.forEach(s => { const c = {t:'seg', p:s.p, c:s.c, w:s.w}; segs.push(c); send(c); });
  send({t:'del', id: o.id}); objs = objs.filter(x => x !== o); sel = null; updSel(); redraw();
};

/* ---- salvar / exportar ---- */
const NOME_MODO = {diagrama: 'diagrama', desenho: 'desenho', texto: 'texto'};
function carimbo(){
  const d = new Date(), z = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${z(d.getMonth()+1)}-${z(d.getDate())}_${z(d.getHours())}${z(d.getMinutes())}${z(d.getSeconds())}`;
}
function baixar(blob, nome){
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = nome;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
function carregaImg(svg){
  return new Promise((ok, falha) => {
    const i = new Image();
    i.onload = () => ok(i); i.onerror = () => falha(new Error('não foi possível desenhar o item'));
    i.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  });
}
function tamanhoSvg(svg){
  const el = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement;
  return [parseFloat(el.getAttribute('width')) || 800, parseFloat(el.getAttribute('height')) || 600];
}
async function pngDoItem(o){
  const [w, h] = tamanhoSvg(o.svg), k = Math.min(4, 4000 / Math.max(w, h)), m = 24;
  const c = document.createElement('canvas');
  c.width = Math.round(w*k + 2*m); c.height = Math.round(h*k + 2*m);
  const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
  g.drawImage(await carregaImg(o.svg), m, m, w*k, h*k);
  return c;
}
async function pngDoQuadro(){
  const k = 2, c = document.createElement('canvas');
  c.width = W*k; c.height = H*k;
  const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
  g.setTransform(k, 0, 0, k, 0, 0);
  for (const o of objs) g.drawImage(await carregaImg(o.svg), o.x, o.y, o.w, o.h);
  segs.forEach(s => drawSeg(s, g));
  return c;
}
let jspdfPronto = null;
function carregaJsPDF(){
  if (!jspdfPronto) jspdfPronto = new Promise((ok, falha) => {
    const s = document.createElement('script'); s.src = '/jspdf.umd.min.js';
    s.onload = () => ok(); s.onerror = () => { jspdfPronto = null; falha(new Error('a biblioteca de PDF não carregou')); };
    document.head.appendChild(s);
  });
  return jspdfPronto;
}
async function salvarPdf(canvas, nome){
  await carregaJsPDF();
  const w = canvas.width, h = canvas.height;
  const doc = new window.jspdf.jsPDF({orientation: w > h ? 'landscape' : 'portrait', unit: 'mm', format: 'a4'});
  const pw = doc.internal.pageSize.getWidth(), ph = doc.internal.pageSize.getHeight(), m = 10;
  const k = Math.min((pw - 2*m) / w, (ph - 2*m) / h);
  doc.addImage(canvas.toDataURL('image/png'), 'PNG', (pw - w*k) / 2, (ph - h*k) / 2, w*k, h*k, undefined, 'FAST');
  doc.save(nome);
}
function salvarPng(canvas, nome){ canvas.toBlob(b => baixar(b, nome), 'image/png'); }
function abrirMermaidLive(code){
  const estado = JSON.stringify({code, mermaid: JSON.stringify({theme: 'default'}, null, 2), autoSync: true, updateDiagram: true});
  const b64 = btoa(unescape(encodeURIComponent(estado)));
  window.open('https://mermaid.live/edit#base64:' + b64, '_blank');
}
let svObj = null;
function abrirSalvar(){
  svObj = sel && getObj(sel);
  $('svItem').hidden = !svObj;
  const ops = $('svItemOpts'); ops.innerHTML = '';
  if (svObj){
    $('svItemTit').textContent = 'Item selecionado (' + (NOME_MODO[svObj.modo] || 'item') + ')';
    const lista = [['i-png', '🖼 Imagem (PNG)'], ['i-pdf', '📄 PDF'], ['i-svg', '📐 Vetor (SVG)']];
    if (svObj.modo === 'diagrama') lista.push(['i-mmd', '🧜 Código Mermaid (.mmd)'], ['i-live', '↗ Abrir no Mermaid Live']);
    if (svObj.modo === 'texto') lista.push(['i-txt', '📝 Texto (.txt)']);
    lista.forEach(([a, t]) => { const b = document.createElement('button'); b.dataset.a = a; b.textContent = t; ops.appendChild(b); });
  }
  $('svMsg').textContent = ''; $('sv').hidden = false;
}
$('svb').onclick = abrirSalvar;
$('selSv').onclick = abrirSalvar;
$('svFechar').onclick = () => $('sv').hidden = true;
$('sv').addEventListener('click', async e => {
  const a = e.target.closest('button[data-a]') && e.target.closest('button[data-a]').dataset.a;
  if (!a) return;
  const o = svObj, base = (o ? (NOME_MODO[o.modo] || 'item') : 'quadro') + '_' + carimbo();
  try {
    if (a === 'i-live'){ abrirMermaidLive(o.src); return; }
    $('svMsg').textContent = 'Preparando o arquivo…';
    if (a === 'q-png') salvarPng(await pngDoQuadro(), base + '.png');
    else if (a === 'q-pdf') await salvarPdf(await pngDoQuadro(), base + '.pdf');
    else if (a === 'i-png') salvarPng(await pngDoItem(o), base + '.png');
    else if (a === 'i-pdf') await salvarPdf(await pngDoItem(o), base + '.pdf');
    else if (a === 'i-svg') baixar(new Blob([o.svg], {type: 'image/svg+xml'}), base + '.svg');
    else if (a === 'i-mmd') baixar(new Blob([o.src], {type: 'text/plain'}), base + '.mmd');
    else if (a === 'i-txt') baixar(new Blob([o.src], {type: 'text/plain'}), base + '.txt');
    $('svMsg').textContent = '✔ Pronto! O arquivo foi para a pasta Downloads deste aparelho.';
  } catch (err){ $('svMsg').textContent = 'Não deu para salvar: ' + (err.message || err); }
});

/* ---- reunião (LiveKit) ---- */
let lkPronto = null, room = null;
function carregaLK(){
  if (!lkPronto) lkPronto = new Promise((ok, falha) => {
    const s = document.createElement('script'); s.src = '/livekit-client.umd.js';
    s.onload = () => ok(window.LivekitClient);
    s.onerror = () => { lkPronto = null; falha(new Error('o módulo de reunião não carregou')); };
    document.head.appendChild(s);
  });
  return lkPronto;
}
function pedeNome(){
  let n = '';
  try { n = localStorage.getItem('qb_nome') || ''; } catch(e) {}
  n = prompt('Seu nome na reunião:', n);
  if (n === null) return null;
  n = n.trim().slice(0, 40) || 'Participante';
  try { localStorage.setItem('qb_nome', n); } catch(e) {}
  return n;
}
function tile(p, local){
  let t = [...document.querySelectorAll('#reuGrid .tile')].find(x => x.dataset.id === p.identity);
  if (!t){
    t = document.createElement('div'); t.className = 'tile' + (local ? ' local' : ''); t.dataset.id = p.identity;
    t.innerHTML = '<div class="av"></div><span class="nm"></span>';
    if (local) $('reuGrid').prepend(t); else $('reuGrid').appendChild(t);
  }
  const nome = p.name || p.identity;
  t.querySelector('.av').textContent = (nome.trim()[0] || '?').toUpperCase();
  t.querySelector('.nm').textContent = nome + (local ? ' (você)' : '');
  contaGente();
  return t;
}
function contaGente(){ $('reuN').textContent = room ? '· ' + (room.remoteParticipants.size + 1) : ''; }
function poeVideo(t, track){
  t.querySelectorAll('video').forEach(v => v.remove());
  const v = track.attach(); v.muted = true; v.playsInline = true; t.prepend(v); t.classList.add('comvideo');
}
function tiraTile(id){ const t = [...document.querySelectorAll('#reuGrid .tile')].find(x => x.dataset.id === id); if (t) t.remove(); contaGente(); }
function botoesReu(){
  if (!room) return;
  const lp = room.localParticipant;
  $('reuMic').textContent = lp.isMicrophoneEnabled ? '🎤 Microfone' : '🔇 Mudo';
  $('reuMic').classList.toggle('off', !lp.isMicrophoneEnabled);
  $('reuCam').textContent = lp.isCameraEnabled ? '📷 Câmera' : '🚫 Câmera';
  $('reuCam').classList.toggle('off', !lp.isCameraEnabled);
}
async function entrarReuniao(){
  if (room){ $('reu').hidden = false; $('reu').classList.remove('min'); return; }
  const nome = pedeNome(); if (nome === null) return;
  $('reub').disabled = true;
  try {
    const L = await carregaLK();
    const r = await fetch(BASE + '/reuniao?nome=' + encodeURIComponent(nome));
    const cred = await r.json();
    if (!r.ok) throw new Error(cred.erro || 'reunião indisponível');
    room = new L.Room({adaptiveStream: true, dynacast: true});
    const E = L.RoomEvent;
    room.on(E.ParticipantConnected, p => tile(p))
        .on(E.ParticipantDisconnected, p => tiraTile(p.identity))
        .on(E.TrackSubscribed, (track, pub, p) => {
          if (track.kind === 'video') poeVideo(tile(p), track);
          else if (track.kind === 'audio') $('reuAudio').appendChild(track.attach());
        })
        .on(E.TrackUnsubscribed, (track, pub, p) => {
          track.detach().forEach(el => el.remove());
          if (track.kind === 'video') tile(p).classList.remove('comvideo');
        })
        .on(E.TrackMuted, (pub, p) => { if (pub.kind === 'video') tile(p, p === room.localParticipant).classList.remove('comvideo'); botoesReu(); })
        .on(E.TrackUnmuted, (pub, p) => { if (pub.kind === 'video' && pub.track) poeVideo(tile(p, p === room.localParticipant), pub.track); botoesReu(); })
        .on(E.LocalTrackPublished, pub => { if (pub.kind === 'video') poeVideo(tile(room.localParticipant, true), pub.track); botoesReu(); })
        .on(E.LocalTrackUnpublished, pub => { if (pub.kind === 'video') tile(room.localParticipant, true).classList.remove('comvideo'); botoesReu(); })
        .on(E.ActiveSpeakersChanged, fal => {
          const ids = new Set(fal.map(p => p.identity));
          document.querySelectorAll('#reuGrid .tile').forEach(t => t.classList.toggle('fala', ids.has(t.dataset.id)));
        })
        .on(E.AudioPlaybackStatusChanged, () => { $('reuSom').hidden = room.canPlaybackAudio; })
        .on(E.Disconnected, () => sairUI());
    await Promise.race([
      room.connect(cred.url, cred.token, {websocketTimeout: 12000, maxRetries: 1}),
      new Promise((_, falha) => setTimeout(() => falha(new Error(
        'o servidor de reunião não respondeu. Se você administra o servidor, confira se o LiveKit está ' +
        'rodando e se as portas 7881/tcp e 7882-7883/udp estão liberadas')), 25000)),
    ]);
    $('reuGrid').innerHTML = ''; $('reu').hidden = false;
    tile(room.localParticipant, true);
    room.remoteParticipants.forEach(p => tile(p));
    $('reuMic').hidden = $('reuCam').hidden = !cred.pode_falar;
    if (cred.pode_falar){
      try { await room.localParticipant.enableCameraAndMicrophone(); }
      catch (e){
        try { await room.localParticipant.setMicrophoneEnabled(true); } catch (e2) {}
        alert('Não deu para usar a câmera ou o microfone: ' + (e.message || e) +
              '\nConfira se o navegador tem permissão.');
      }
    }
    try { await room.startAudio(); } catch (e) {}
    $('reuSom').hidden = room.canPlaybackAudio;
    botoesReu();
  } catch (e){
    alert('Não foi possível entrar na reunião: ' + (e.message || e));
    if (room){ try { room.disconnect(); } catch (e2) {} }
    room = null;
  } finally { $('reub').disabled = false; }
}
function sairUI(){
  room = null; $('reu').hidden = true; $('reuGrid').innerHTML = ''; $('reuAudio').innerHTML = '';
  $('reub').textContent = '🎥 Reunião';
}
$('reub').onclick = entrarReuniao;
$('reuSair').onclick = () => { if (room) room.disconnect(); else sairUI(); };
$('reuMin').onclick = () => { $('reu').classList.toggle('min'); $('reuMin').textContent = $('reu').classList.contains('min') ? '▴' : '▾'; };
$('reuMic').onclick = async () => { if (room){ await room.localParticipant.setMicrophoneEnabled(!room.localParticipant.isMicrophoneEnabled); botoesReu(); } };
$('reuCam').onclick = async () => {
  if (!room) return;
  try { await room.localParticipant.setCameraEnabled(!room.localParticipant.isCameraEnabled); }
  catch (e){ alert('Não deu para ligar a câmera: ' + (e.message || e)); }
  botoesReu();
};
$('reuSom').onclick = async () => { if (room){ await room.startAudio(); $('reuSom').hidden = room.canPlaybackAudio; } };

/* ---- ata ---- */
let ata = [];
function hora(t){ return new Date(t * 1000).toLocaleTimeString('pt-BR'); }
function mostraAta(){
  $('atab').textContent = '📝 Ata' + (ata.length ? ' (' + ata.length + ')' : '');
  if ($('atam').hidden) return;
  const L = $('ataLista'); L.innerHTML = '';
  if (!ata.length){
    L.innerHTML = '<div class="vazio">Nada transcrito ainda. Entre na reunião e fale: o texto aparece aqui alguns segundos depois de cada fala.</div>';
    return;
  }
  [...ata].sort((a, b) => a.t - b.t).forEach(it => {
    const d = document.createElement('div'); d.className = 'it';
    const h = document.createElement('span'); h.className = 'hr'; h.textContent = hora(it.t);
    const n = document.createElement('b'); n.textContent = it.nome + ': ';
    d.append(h, n, document.createTextNode(it.texto));
    L.appendChild(d);
  });
  L.scrollTop = L.scrollHeight;
}
function ataTexto(){
  const titulo = document.title.replace(' · Quadro Branco', '');
  const linhas = [...ata].sort((a, b) => a.t - b.t).map(it => `[${hora(it.t)}] ${it.nome}: ${it.texto}`);
  const dia = ata.length ? new Date(Math.min(...ata.map(i => i.t)) * 1000).toLocaleDateString('pt-BR') : new Date().toLocaleDateString('pt-BR');
  return {titulo: `Ata: ${titulo} (${dia})`, linhas};
}
$('atab').onclick = () => { $('atam').hidden = false; mostraAta(); };
$('ataFechar').onclick = () => $('atam').hidden = true;
$('ataTxt').onclick = () => {
  const {titulo, linhas} = ataTexto();
  baixar(new Blob([titulo + '\n\n' + linhas.join('\n') + '\n'], {type: 'text/plain;charset=utf-8'}), 'ata_' + carimbo() + '.txt');
};
$('ataPdf').onclick = async () => {
  try {
    await carregaJsPDF();
    const {titulo, linhas} = ataTexto();
    const doc = new window.jspdf.jsPDF({unit: 'mm', format: 'a4'});
    const m = 15, larg = doc.internal.pageSize.getWidth() - 2*m, alt = doc.internal.pageSize.getHeight();
    let y = m + 4;
    doc.setFont('helvetica', 'bold'); doc.setFontSize(14); doc.text(titulo, m, y); y += 10;
    doc.setFont('helvetica', 'normal'); doc.setFontSize(11);
    for (const l of (linhas.length ? linhas : ['(ata vazia)'])){
      for (const parte of doc.splitTextToSize(l, larg)){
        if (y > alt - m){ doc.addPage(); y = m + 4; }
        doc.text(parte, m, y); y += 5.5;
      }
      y += 1.5;
    }
    doc.save('ata_' + carimbo() + '.pdf');
  } catch (e){ alert('Não deu para gerar o PDF: ' + (e.message || e)); }
};
$('ataLimpar').onclick = async () => {
  if (!confirm('Apagar toda a ata deste quadro? Não dá para desfazer.')) return;
  await fetch(BASE + '/ata/limpar', {method: 'POST'});
};

/* ---- rabisco -> IA ---- */
function dentro(s, r){
  const p = s.p;
  for (let i = 0; i < p.length - 1; i += 2)
    if (p[i] < r[0] || p[i+1] < r[1] || p[i] > r[0] + r[2] || p[i+1] > r[1] + r[3]) return false;
  return true;
}
function caixaDe(lista){
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  lista.forEach(s => { for (let i = 0; i < s.p.length - 1; i += 2){
    const m = s.w / 2;
    x0 = Math.min(x0, s.p[i] - m); y0 = Math.min(y0, s.p[i+1] - m);
    x1 = Math.max(x1, s.p[i] + m); y1 = Math.max(y1, s.p[i+1] + m);
  }});
  return [x0 - 20, y0 - 20, x1 - x0 + 40, y1 - y0 + 40];
}
function abrirRabisco(r){
  const tinta = segs.filter(s => s.c !== '#ffffff');
  if (!r || r[2] < 25 || r[3] < 25){
    if (!tinta.length){ setMode('draw'); alert('Faça um rabisco no quadro primeiro.'); return; }
    r = caixaDe(tinta);
  }
  if (!tinta.some(s => dentro(s, r))){
    redraw(); dica('Não achei rabisco dentro do retângulo. Tente de novo.'); return;
  }
  // imagem só com a tinta da área escolhida, fundo branco
  const k = Math.min(1024 / Math.max(r[2], r[3]), 2);
  const c = document.createElement('canvas');
  c.width = Math.round(r[2] * k); c.height = Math.round(r[3] * k);
  const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
  g.setTransform(k, 0, 0, k, -r[0] * k, -r[1] * k);
  segs.forEach(s => drawSeg(s, g));
  const png = c.toDataURL('image/png');
  setMode('draw');
  abrirIA(null, {r, png, img: png.split(',')[1]});
}
$('cl').onclick = () => {
  if (!confirm('Limpar o quadro (desenhos e itens da IA) em todos os aparelhos?')) return;
  segs = []; objs = []; sel = null; updSel(); redraw(); send({t:'clear'});
};
$('gi').onclick = () => {
  const o = W > H ? 'port' : 'land'; setOrient(o); send({t:'orient', v:o});
};
$('selDel').onclick = () => {
  if (!sel) return;
  send({t:'del', id: sel}); objs = objs.filter(o => o.id !== sel); sel = null; updSel(); redraw();
};

/* ---- IA ---- */
const EX = {
  diagrama: ['Organograma de uma construtora: diretor, gerentes de obras, projetos e financeiro, cada um com 2 equipes',
             'Fluxograma da compra de materiais em uma obra',
             'Mapa mental sobre energia solar'],
  texto: ['Tópicos principais das normas de segurança em canteiro de obras',
          'Passo a passo para calcular a área de um terreno irregular'],
  desenho: ['Uma casa simples com telhado, porta, janela e uma árvore ao lado',
            'Um sol sobre montanhas e um rio'],
};
const PH = {
  diagrama: 'Descreva o diagrama, organograma ou fluxograma…',
  texto: 'Sobre o que é o texto?',
  desenho: 'Descreva o desenho…',
};
const RPH = {
  diagrama: 'Instruções extras (opcional). Ex.: é um organograma',
  texto: 'Instruções extras (opcional). Ex.: organize em tópicos',
  desenho: 'Instruções extras (opcional). Ex.: bem colorido',
};
let iaModo = 'diagrama', iaEdit = null, iaCtrl = null, iaRab = null;
function setIaModo(m){
  iaModo = m;
  document.querySelectorAll('#iaModos button').forEach(b => b.classList.toggle('on', b.dataset.m === m));
  $('iaTxt').placeholder = iaEdit ? 'O que mudar? Ex.: adicione um setor de compras' : iaRab ? RPH[m] : PH[m];
  $('iaEx').innerHTML = '';
  if (!iaEdit && !iaRab) EX[m].forEach(t => {
    const s = document.createElement('span'); s.textContent = t;
    s.onclick = () => { $('iaTxt').value = t; $('iaTxt').focus(); };
    $('iaEx').appendChild(s);
  });
}
document.querySelectorAll('#iaModos button').forEach(b => b.onclick = () => { if (!iaEdit) setIaModo(b.dataset.m); });
function abrirIA(editar, rab){
  iaEdit = editar || null; iaRab = rab || null;
  $('iaTit').textContent = iaEdit ? '✨ Alterar com IA' : iaRab ? '🪄 Transformar o rabisco em…' : '✨ Criar com IA';
  document.querySelectorAll('#iaModos button').forEach(b => b.disabled = !!iaEdit && b.dataset.m !== iaEdit.modo);
  $('iaImg').hidden = !iaRab; $('iaApagaL').hidden = !iaRab;
  if (iaRab) $('iaImg').src = iaRab.png;
  const tx = {diagrama: iaRab ? 'Diagrama' : 'Diagrama', texto: iaRab ? 'Texto (ler a letra)' : 'Texto', desenho: iaRab ? 'Desenho limpo' : 'Desenho'};
  document.querySelectorAll('#iaModos button').forEach(b => b.textContent = tx[b.dataset.m]);
  setIaModo(iaEdit ? iaEdit.modo : iaRab ? 'diagrama' : iaModo);
  $('iaTxt').value = ''; msg(''); $('ia').hidden = false;
  if (!iaRab) $('iaTxt').focus();
}
function fecharIA(){ if (iaCtrl) iaCtrl.abort(); $('ia').hidden = true; }
function msg(t, err){ $('iaMsg').textContent = t; $('iaMsg').className = err ? 'err' : ''; }
function busy(b){ $('iaGo').disabled = b; $('iaTxt').disabled = b; }
$('iab').onclick = () => abrirIA();
$('selIa').onclick = () => { const o = getObj(sel); if (o) abrirIA(o); };
$('iaCancel').onclick = fecharIA;
$('iaGo').onclick = gerar;
$('iaTxt').addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) gerar(); });

async function api(body, signal){
  const r = await fetch(BASE + '/ai', {method:'POST', body: JSON.stringify(body), signal});
  return r.json();
}
let mmN = 0;
async function renderMermaid(code){
  if (!await mermaidPronto) throw new Error('a biblioteca Mermaid não carregou');
  await mermaid.parse(code);
  const {svg} = await mermaid.render('mmd' + (++mmN), code);
  return svg;
}
function esc(s){ return s.replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function textoSvg(t, cor){
  const fs = 30, lh = 42, maxW = 900, pad = 16;
  const m = document.createElement('canvas').getContext('2d');
  m.font = fs + 'px Arial, sans-serif';
  const linhas = [];
  for (const par of t.replace(/\r/g, '').split('\n')){
    if (!par.trim()){ linhas.push(''); continue; }
    let cur = '';
    for (const w of par.split(/\s+/)){
      const tryL = cur ? cur + ' ' + w : w;
      if (m.measureText(tryL).width > maxW && cur){ linhas.push(cur); cur = w; } else cur = tryL;
    }
    linhas.push(cur);
  }
  while (linhas.length && !linhas[linhas.length-1]) linhas.pop();
  const largura = Math.ceil(Math.max(100, ...linhas.map(l => m.measureText(l).width))) + pad*2;
  const altura = linhas.length * lh + pad*2;
  const tsp = linhas.map((l, i) => `<tspan x="${pad}" y="${pad + fs + i*lh}">${esc(l)}</tspan>`).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${largura}" height="${altura}" viewBox="0 0 ${largura} ${altura}">` +
         `<text font-family="Arial, sans-serif" font-size="${fs}" fill="${cor}">${tsp}</text></svg>`;
}
function normSvg(s, estrito){
  const doc = new DOMParser().parseFromString(s, 'text/html');
  const el = doc.querySelector('svg');
  if (!el) throw new Error('o resultado não é um SVG válido');
  el.querySelectorAll('script' + (estrito ? ',foreignObject,image' : '')).forEach(n => n.remove());
  [el, ...el.querySelectorAll('*')].forEach(n => [...n.attributes].forEach(a => { if (/^on/i.test(a.name)) n.removeAttribute(a.name); }));
  let vb = (el.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number), w, h;
  if (vb.length === 4 && vb[2] > 0 && vb[3] > 0){ w = vb[2]; h = vb[3]; }
  else {
    w = parseFloat(el.getAttribute('width')) || 800; h = parseFloat(el.getAttribute('height')) || 600;
    el.setAttribute('viewBox', `0 0 ${w} ${h}`);
  }
  el.setAttribute('width', w); el.setAttribute('height', h);
  el.removeAttribute('style');
  el.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  return {svg: new XMLSerializer().serializeToString(el), w, h};
}
async function montar(modo, conteudo){
  if (modo === 'diagrama') return normSvg(await renderMermaid(conteudo));
  if (modo === 'desenho') return normSvg(conteudo, true);
  return normSvg(textoSvg(conteudo, eraser ? '#111111' : color));
}
async function gerar(){
  const pedido = $('iaTxt').value.trim();
  if (!pedido && !iaRab){ msg('Escreva o que você quer criar.', true); return; }
  const modo = iaModo, atual = iaEdit ? iaEdit.src : null, imagem = iaRab ? iaRab.img : null;
  busy(true); msg(iaRab ? 'A IA está olhando o rabisco… pode levar alguns segundos (no Ollama, até alguns minutos).'
                        : 'Gerando… pode levar alguns segundos (no Ollama, até um minuto).');
  iaCtrl = new AbortController();
  try {
    let r = await api({modo, pedido, atual, imagem}, iaCtrl.signal), res;
    for (let tent = 0; ; tent++){
      if (!r.ok) throw new Error(r.error);
      try { res = await montar(modo, r.content); break; }
      catch (e){
        if (tent >= 2) throw new Error('A IA gerou algo que não deu para desenhar. Tente reformular o pedido.');
        msg('Corrigindo o resultado…');
        r = await api({modo, pedido, atual, imagem, codigo: r.content, erro: String(e && e.message || e)}, iaCtrl.signal);
      }
    }
    inserir(modo, r.content, res);
    iaCtrl = null; fecharIA();
  } catch (e){
    if (e.name !== 'AbortError') msg(e.message || String(e), true);
  } finally { busy(false); iaCtrl = null; }
}
function inserir(modo, src, r){
  let o;
  if (iaEdit && getObj(iaEdit.id)){
    o = getObj(iaEdit.id); o.h = o.w * r.h / r.w;
  } else if (iaRab){
    // coloca o resultado no lugar do rabisco, do mesmo tamanho (sem ficar minúsculo)
    const [rx, ry, rw, rh] = iaRab.r;
    let k = Math.min(rw / r.w, rh / r.h);
    if (r.w * k < 450) k = Math.min(450 / r.w, W * 0.7 / r.w, H * 0.7 / r.h);
    const w = r.w * k, h = r.h * k;
    o = {id: myId + '-' + Date.now().toString(36),
         x: Math.max(0, Math.min(W - w, rx + (rw - w) / 2)), y: Math.max(0, Math.min(H - h, ry + (rh - h) / 2)), w, h};
    if ($('iaApaga').checked){
      const fora = segs.filter(s => dentro(s, iaRab.r));
      if (fora.length){
        o.rab = fora.map(s => ({p: s.p, c: s.c, w: s.w}));
        segs = segs.filter(s => !dentro(s, iaRab.r));
        send({t:'rmsegs', r: iaRab.r});
      }
    }
    objs.push(o);
  } else {
    const k = Math.min(W*0.7 / r.w, H*0.7 / r.h, 1.6), w = r.w*k, h = r.h*k, d = (objs.length % 5) * 30;
    o = {id: myId + '-' + Date.now().toString(36), x: (W-w)/2 + d, y: (H-h)/2 + d, w, h};
    objs.push(o);
  }
  Object.assign(o, {t:'obj', modo, src, svg: r.svg});
  send(Object.assign({}, o));
  setMode('move'); sel = o.id; updSel(); redraw();
}

/* ---- recebendo do servidor ---- */
const st = $('st');
const es = new EventSource(BASE + '/events');
es.onopen = () => st.style.background = '#2a2';
es.onerror = () => st.style.background = '#c33';
es.onmessage = m => {
  const ev = JSON.parse(m.data);
  if (ev.t === 'init'){
    segs = ev.history; objs = ev.objs;
    if (ev.nome) document.title = ev.nome + ' · Quadro Branco';
    if (ev.ia === false) ['iab', 'rb', 'selIa'].forEach(id => $(id).hidden = true);
    if (ev.ro) somenteLeitura();
    if (ev.reuniao){ $('reub').hidden = false; $('atab').hidden = false; $('ataLimpar').hidden = !!ev.ro; }
    ata = ev.ata || []; mostraAta();
    setOrient(ev.orient); updSel();
  }
  else if (ev.t === 'clear'){ segs = []; objs = []; sel = null; updSel(); redraw(); }
  else if (ev.t === 'fim'){
    es.close(); readonly = true;
    document.body.innerHTML = '<div style="font:18px system-ui;padding:40px;text-align:center">' +
      'Este link de convite foi desativado.<br>Peça um link novo a quem te convidou.</div>';
  }
  else if (ev.t === 'ata'){ ata.push(ev.item); mostraAta(); }
  else if (ev.t === 'ata_limpa'){ ata = []; mostraAta(); }
  else if (ev.t === 'orient'){ if (ev.from !== myId) setOrient(ev.v); }
  else if (ev.from === myId) return;
  else if (ev.t === 'seg'){ segs.push(ev); drawSeg(ev); }
  else if (ev.t === 'obj'){
    const i = objs.findIndex(o => o.id === ev.id);
    if (i >= 0) objs[i] = ev; else objs.push(ev);
    redraw();
  }
  else if (ev.t === 'mv'){
    const o = getObj(ev.id);
    if (o && !(drag && drag.o === o)){ Object.assign(o, {x:ev.x, y:ev.y, w:ev.w, h:ev.h}); redraw(); }
  }
  else if (ev.t === 'rmsegs'){ segs = segs.filter(s => !dentro(s, ev.r)); redraw(); }
  else if (ev.t === 'del'){
    objs = objs.filter(o => o.id !== ev.id);
    if (sel === ev.id){ sel = null; updSel(); }
    redraw();
  }
};
function somenteLeitura(){
  readonly = true; setMode('draw');
  [...bar.children].forEach(el => { if (!['svb', 'st', 'reub', 'atab'].includes(el.id)) el.hidden = true; });
  const tag = document.createElement('span');
  tag.textContent = '👁 Somente visualização'; tag.style.cssText = 'font-size:14px;color:#555;padding:0 6px';
  bar.insertBefore(tag, $('svb'));
  cv.style.cursor = 'default';
}
addEventListener('resize', resize);
setIaModo('diagrama');
resize();
</script></body></html>"""


class BaseHandler(BaseHTTPRequestHandler):
    """Partes comuns ao quadro local e ao servidor online."""

    def log_message(self, *a):
        pass

    def _send(self, code, ctype, body, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj, extra=None):
        self._send(code, "application/json; charset=utf-8",
                   json.dumps(obj, ensure_ascii=False).encode(), extra)

    def _estatico(self, path):
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return True
        if path in ("/mermaid.min.js", "/jspdf.umd.min.js", "/livekit-client.umd.js"):
            p = arquivo(path[1:])
            if p:
                with open(p, "rb") as f:
                    self._send(200, "application/javascript", f.read(),
                               {"Cache-Control": "max-age=86400"})
                return True
        return False

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_CORPO:
            raise ValueError("pedido grande demais")
        return json.loads(self.rfile.read(n) or b"null")

    def _eventos(self, sala, extra=None):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        q, init = sala.conectar(extra)
        try:
            self.wfile.write(f"data: {init}\n\n".encode())
            self.wfile.flush()
            while True:
                try:
                    msg = f"data: {q.get(timeout=15)}\n\n"
                except queue.Empty:
                    msg = ": ping\n\n"
                self.wfile.write(msg.encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            sala.desconectar(q)

    def _envio(self, sala):
        try:
            evs = self._body()
            for ev in evs if isinstance(evs, list) else []:
                sala.aplicar(ev)
        except (ValueError, KeyError, TypeError, IndexError):
            pass
        self.send_response(204)
        self.end_headers()

    def _ia(self, cfg=None):
        try:
            b = self._body()
            txt = ia.gerar(b.get("modo"), b.get("pedido"), b.get("atual"),
                           b.get("codigo"), b.get("erro"), cfg=cfg, imagem=b.get("imagem"))
            out = {"ok": True, "content": txt}
        except ia.IAErro as e:
            out = {"ok": False, "error": str(e)}
        except Exception as e:                      # noqa: BLE001
            out = {"ok": False, "error": f"Erro inesperado: {e}"}
        self._json(200, out)


SALA = Sala()          # o quadro do modo local (uma sala só)


class Handler(BaseHandler):
    """Quadro local: uma sala, sem senha, para a rede de casa ou o cabo USB."""

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/events":
            return self._eventos(SALA)
        if path in ("/", "/index.html"):
            return self._send(200, "text/html; charset=utf-8", HTML.encode())
        if not self._estatico(path):
            self.send_error(404)

    def do_POST(self):
        if self.path == "/send":
            self._envio(SALA)
        elif self.path == "/ai":
            self._ia()
        else:
            self.send_error(404)


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    ThreadingHTTPServer.daemon_threads = True
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    ip = lan_ip()
    print("Quadro branco rodando!")
    print(f"  No computador: http://localhost:{PORT}")
    print(f"  No celular:    http://{ip}:{PORT}   (mesma rede Wi-Fi)")
    print("Ctrl+C para encerrar.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
