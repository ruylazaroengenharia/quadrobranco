#!/usr/bin/env python3
"""
Quadro Branco - modo online (servidor na internet).

Cada quadro é uma "sala" com dois links secretos:
  * link de edição  -> quem tem pode desenhar e usar a IA
  * link de leitura -> quem tem só assiste
Só o administrador (com a senha) cria, renova e apaga salas, em /admin.

Configuração por variáveis de ambiente (veja .env.exemplo):
  QB_SENHA_ADMIN      senha da página /admin (obrigatória)
  PORT                porta HTTP (padrão 8000)
  QB_DADOS            pasta onde as salas são salvas (padrão ./dados)
  QB_IA_PROVEDOR      ollama | claude | openai  (vazio = sem IA)
  QB_IA_URL, QB_IA_CHAVE, QB_IA_MODELO, QB_IA_MODELO_VISAO
  QB_IA_LIMITE_DIA    pedidos de IA por sala por dia (padrão 60, 0 = sem limite)
  LIVEKIT_API_KEY, LIVEKIT_API_SECRET   ativam a reunião com vídeo (LiveKit)
  LIVEKIT_URL_PUBLICA endereço wss do LiveKit para os navegadores
                      (padrão: wss://<mesmo domínio>/livekit)
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import ia
import quadro

PORTA = int(os.environ.get("PORT", "8000"))
DADOS = os.environ.get("QB_DADOS", "dados")
SENHA = os.environ.get("QB_SENHA_ADMIN", "")
LIMITE_IA = int(os.environ.get("QB_IA_LIMITE_DIA", "60") or 0)
SEGREDO = os.environ.get("QB_SEGREDO", "").encode() or secrets.token_bytes(32)
COOKIE = "qb_admin"

LK_KEY = os.environ.get("LIVEKIT_API_KEY", "").strip()
LK_SECRET = os.environ.get("LIVEKIT_API_SECRET", "").strip()
LK_URL = os.environ.get("LIVEKIT_URL_PUBLICA", "").strip()
REUNIAO = bool(LK_KEY and LK_SECRET)


def segredo_interno():
    """Senha que o transcritor usa para mandar a ata (igual nos dois lados)."""
    v = os.environ.get("QB_SEGREDO_INTERNO", "").strip()
    if v:
        return v
    return hashlib.sha256(("qb-interno:" + LK_SECRET).encode()).hexdigest() if LK_SECRET else ""


def _b64(d):
    return base64.urlsafe_b64encode(d).rstrip(b"=").decode()


def token_livekit(sala, nome, pode_falar):
    """JWT de acesso à sala de reunião do LiveKit (HS256)."""
    agora = int(time.time())
    corpo = {
        "iss": LK_KEY, "sub": "p-" + secrets.token_hex(6), "name": nome,
        "nbf": agora - 10, "exp": agora + 6 * 3600,
        "video": {"room": sala.id, "roomJoin": True, "canSubscribe": True,
                  "canPublish": pode_falar, "canPublishData": pode_falar},
    }
    cab = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    dados = _b64(json.dumps(corpo, separators=(",", ":"), ensure_ascii=False).encode())
    assin = hmac.new(LK_SECRET.encode(), f"{cab}.{dados}".encode(), hashlib.sha256).digest()
    return f"{cab}.{dados}.{_b64(assin)}"


# ------------------------------------------------------------------ IA
def config_ia():
    p = os.environ.get("QB_IA_PROVEDOR", "").strip().lower()
    if not p:
        return None
    if p not in ia.PROVEDORES:
        sys.exit(f"QB_IA_PROVEDOR inválido: {p} (use ollama, claude ou openai)")
    d = ia.PROVEDORES[p]
    cfg = {"provedor": p}
    cfg[p] = {
        "url": os.environ.get("QB_IA_URL", "").strip() or d["url"],
        "modelo": os.environ.get("QB_IA_MODELO", "").strip() or d["modelo"],
        "chave": os.environ.get("QB_IA_CHAVE", "").strip(),
        "visao": os.environ.get("QB_IA_MODELO_VISAO", "").strip() or d.get("visao", ""),
    }
    return cfg


CFG_IA = None


# ------------------------------------------------------------------ salas
class SalaOnline(quadro.Sala):
    def __init__(self, meta, dados=None, ata=None):
        super().__init__(dados)
        self.ata = list(ata or [])
        self.id = meta["id"]
        self.nome = meta.get("nome") or "Quadro"
        self.edit = meta["edit"]
        self.ver = meta["ver"]
        self.criado = meta.get("criado", time.time())
        self.ativo = meta.get("ativo", self.criado)
        self.ia_dia = meta.get("ia_dia", "")
        self.ia_cont = meta.get("ia_cont", 0)

    def meta(self):
        return {"id": self.id, "nome": self.nome, "edit": self.edit, "ver": self.ver,
                "criado": self.criado, "ativo": self.ativo,
                "ia_dia": self.ia_dia, "ia_cont": self.ia_cont}

    def usar_ia(self):
        """Conta um pedido de IA; devolve False se a cota do dia acabou."""
        hoje = time.strftime("%Y-%m-%d")
        with self.lock:
            if self.ia_dia != hoje:
                self.ia_dia, self.ia_cont = hoje, 0
            if LIMITE_IA and self.ia_cont >= LIMITE_IA:
                return False
            self.ia_cont += 1
            self.sujo = True
            return True

    def adicionar_ata(self, item):
        with self.lock:
            self.ata.append(item)
            self.sujo = True
            msg = json.dumps({"t": "ata", "item": item}, ensure_ascii=False)
            for q in self.clients:
                q.put(msg)

    def limpar_ata(self):
        with self.lock:
            self.ata.clear()
            self.sujo = True
            for q in self.clients:
                q.put(json.dumps({"t": "ata_limpa"}))

    def ata_copia(self):
        with self.lock:
            return list(self.ata)


salas = {}          # id -> SalaOnline
links = {}          # token -> (sala, "editar" | "ver")
reg = threading.Lock()


def _token():
    return secrets.token_urlsafe(18)


def _indexar(s):
    links[s.edit] = (s, "editar")
    links[s.ver] = (s, "ver")


def criar_sala(nome):
    with reg:
        s = SalaOnline({"id": secrets.token_hex(6), "nome": nome.strip()[:80] or "Quadro",
                        "edit": _token(), "ver": _token()})
        salas[s.id] = s
        _indexar(s)
        s.sujo = True
    salvar(s)
    return s


def renovar_links(s):
    with reg:
        links.pop(s.edit, None)
        links.pop(s.ver, None)
        s.edit, s.ver = _token(), _token()
        _indexar(s)
        s.sujo = True
    with s.lock:                       # derruba quem estava conectado com o link antigo
        for q in s.clients:
            q.put(json.dumps({"t": "fim"}))
    salvar(s)


def apagar_sala(s):
    with reg:
        salas.pop(s.id, None)
        links.pop(s.edit, None)
        links.pop(s.ver, None)
    with s.lock:
        for q in s.clients:
            q.put(json.dumps({"t": "fim"}))
    try:
        os.remove(os.path.join(DADOS, s.id + ".json"))
    except OSError:
        pass


# ------------------------------------------------------------------ disco
def salvar(s):
    os.makedirs(DADOS, exist_ok=True)
    with s.lock:
        s.sujo = False
    conteudo = {"meta": s.meta(), "quadro": s.dados(), "ata": s.ata_copia()}
    final = os.path.join(DADOS, s.id + ".json")
    tmp = final + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(conteudo, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, final)


def carregar_tudo():
    os.makedirs(DADOS, exist_ok=True)
    for nome in os.listdir(DADOS):
        if not nome.endswith(".json"):
            continue
        try:
            with open(os.path.join(DADOS, nome), encoding="utf-8") as f:
                d = json.load(f)
            s = SalaOnline(d["meta"], d.get("quadro"), d.get("ata"))
            salas[s.id] = s
            _indexar(s)
        except (OSError, ValueError, KeyError) as e:
            print(f"Aviso: não consegui ler {nome}: {e}")


def salvador():
    while True:
        time.sleep(5)
        for s in list(salas.values()):
            if s.sujo and s.id in salas:
                try:
                    salvar(s)
                except OSError as e:
                    print(f"Erro ao salvar a sala {s.id}: {e}")


# ------------------------------------------------------------------ páginas
ESTILO = """
<style>
  :root{--fundo:#f4f5f7;--card:#fff;--txt:#1f2328;--sub:#59636e;--borda:#d8dde3;--roxo:#6d28d9}
  *{box-sizing:border-box}
  body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--fundo);color:var(--txt)}
  main{max-width:860px;margin:0 auto;padding:32px 16px}
  h1{font-size:26px;margin:0 0 6px}
  p.sub{color:var(--sub);margin:0 0 24px}
  .card{background:var(--card);border:1px solid var(--borda);border-radius:12px;padding:18px;margin-bottom:16px}
  input{font:inherit;padding:10px 12px;border:1px solid var(--borda);border-radius:8px;width:100%}
  button{font:inherit;padding:9px 14px;border-radius:8px;border:1px solid var(--borda);background:#fff;cursor:pointer;color:var(--txt)}
  button.pri{background:var(--roxo);border-color:var(--roxo);color:#fff;font-weight:600}
  button.perigo{color:#b91c1c}
  .linha{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .sala h3{margin:0 0 4px;font-size:18px}
  .sala small{color:var(--sub)}
  .link{display:flex;gap:6px;align-items:center;margin-top:10px}
  .link label{width:120px;font-size:14px;color:var(--sub);flex-shrink:0}
  .link input{font-family:ui-monospace,Consolas,monospace;font-size:13px;padding:7px 9px}
  .acoes{margin-top:12px;display:flex;gap:8px;flex-wrap:wrap}
  #msg{color:#b91c1c;min-height:20px;margin-top:8px}
  @media (max-width:560px){.link{flex-wrap:wrap}.link label{width:100%}}
</style>
"""

INICIO = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Quadro Branco</title>""" + ESTILO + """</head><body><main>
<h1>🖊️ Quadro Branco</h1>
<p class="sub">Este é um quadro privado. Para entrar, use o link de convite que você recebeu.</p>
</main></body></html>"""

NAO_ACHEI = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Link inválido</title>""" + ESTILO + """</head><body><main>
<h1>Link inválido ou expirado</h1>
<p class="sub">Este convite não existe mais. Peça um link novo a quem te convidou.</p>
</main></body></html>"""

ADMIN = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<meta name="referrer" content="no-referrer">
<title>Quadros · Administração</title>""" + ESTILO + """</head><body><main>
<h1>🖊️ Meus quadros</h1>
<p class="sub">Crie um quadro e envie o link para quem você quiser convidar.</p>

<div id="login" class="card" hidden>
  <form id="fLogin" class="linha">
    <input id="senha" type="password" placeholder="Senha de administrador" autocomplete="current-password" style="flex:1;min-width:200px">
    <button class="pri">Entrar</button>
  </form>
  <div id="msg"></div>
</div>

<div id="painel" hidden>
  <div class="card">
    <form id="fNovo" class="linha">
      <input id="nome" placeholder="Nome do novo quadro (ex.: Reunião de obra)" maxlength="80" style="flex:1;min-width:200px">
      <button class="pri">Criar quadro</button>
    </form>
  </div>
  <div id="lista"></div>
  <div class="linha" style="justify-content:flex-end"><button id="sair">Sair</button></div>
</div>
</main>
<script>
const $ = id => document.getElementById(id);
async function api(caminho, corpo){
  const r = await fetch('/admin/api' + caminho, {method: corpo === undefined ? 'GET' : 'POST',
    headers: {'Content-Type': 'application/json'}, body: corpo === undefined ? undefined : JSON.stringify(corpo)});
  if (r.status === 401){ mostrar(false); throw new Error('login'); }
  return r.json();
}
function mostrar(logado){ $('login').hidden = logado; $('painel').hidden = !logado; if (!logado) $('senha').focus(); }
function data(t){ return new Date(t * 1000).toLocaleString('pt-BR', {dateStyle: 'short', timeStyle: 'short'}); }
function campo(rotulo, url){
  const d = document.createElement('div'); d.className = 'link';
  d.innerHTML = '<label></label><input readonly><button>Copiar</button><button>Abrir</button>';
  d.querySelector('label').textContent = rotulo;
  const inp = d.querySelector('input'); inp.value = url;
  const [bc, ba] = d.querySelectorAll('button');
  bc.onclick = async () => { try { await navigator.clipboard.writeText(url); } catch(e) { inp.select(); document.execCommand('copy'); }
                             bc.textContent = 'Copiado ✔'; setTimeout(() => bc.textContent = 'Copiar', 1500); };
  ba.onclick = () => window.open(url, '_blank', 'noopener');
  return d;
}
async function carregar(){
  const salas = await api('/salas');
  mostrar(true);
  const L = $('lista'); L.innerHTML = '';
  if (!salas.length) L.innerHTML = '<p class="sub">Nenhum quadro ainda. Crie o primeiro acima.</p>';
  salas.forEach(s => {
    const c = document.createElement('div'); c.className = 'card sala';
    const h = document.createElement('h3'); h.textContent = s.nome; c.appendChild(h);
    const sm = document.createElement('small');
    sm.textContent = `Criado em ${data(s.criado)} · última atividade ${data(s.ativo)} · ${s.conectados} conectado(s) · IA hoje: ${s.ia_hoje}`;
    c.appendChild(sm);
    c.appendChild(campo('✏️ Pode desenhar', location.origin + '/s/' + s.edit));
    c.appendChild(campo('👁 Só ver', location.origin + '/s/' + s.ver));
    const a = document.createElement('div'); a.className = 'acoes';
    const br = document.createElement('button'); br.textContent = '🔄 Gerar links novos';
    br.title = 'Os links antigos param de funcionar (use se um convite vazou)';
    br.onclick = async () => { if (confirm('Gerar links novos? Os links antigos deste quadro vão parar de funcionar.')){ await api('/salas/' + s.id + '/renovar', {}); carregar(); } };
    const bx = document.createElement('button'); bx.textContent = '🗑 Apagar quadro'; bx.className = 'perigo';
    bx.onclick = async () => { if (confirm('Apagar o quadro "' + s.nome + '" com tudo o que foi desenhado? Não dá para desfazer.')){ await api('/salas/' + s.id + '/apagar', {}); carregar(); } };
    a.append(br, bx); c.appendChild(a);
    L.appendChild(c);
  });
}
$('fLogin').onsubmit = async e => {
  e.preventDefault(); $('msg').textContent = '';
  const r = await fetch('/admin/entrar', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                         body: JSON.stringify({senha: $('senha').value})});
  if (r.ok){ $('senha').value = ''; carregar(); } else $('msg').textContent = 'Senha incorreta.';
};
$('fNovo').onsubmit = async e => {
  e.preventDefault();
  await api('/salas', {nome: $('nome').value}); $('nome').value = ''; carregar();
};
$('sair').onclick = async () => { await fetch('/admin/sair', {method: 'POST'}); mostrar(false); };
carregar().catch(() => {});
</script></body></html>"""


# ------------------------------------------------------------------ HTTP
class OnlineHandler(quadro.BaseHandler):
    def _https(self):
        return self.headers.get("X-Forwarded-Proto", "") == "https"

    def _sessao(self):
        return hmac.new(SEGREDO, b"admin:" + SENHA.encode(), hashlib.sha256).hexdigest()

    def _admin(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        v = c.get(COOKIE)
        return bool(v) and hmac.compare_digest(v.value, self._sessao())

    def _html(self, code, html):
        self._send(code, "text/html; charset=utf-8", html.encode(),
                   {"X-Robots-Tag": "noindex", "Cache-Control": "no-store",
                    "X-Frame-Options": "DENY"})

    def _rota_sala(self, path):
        m = re.fullmatch(r"/s/([A-Za-z0-9_-]{10,64})(/events|/send|/ai|/reuniao|/ata/limpar)?/?", path)
        if not m:
            return None
        with reg:
            alvo = links.get(m.group(1))
        return (alvo, m.group(2) or "") if alvo else (None, m.group(2) or "")

    # ---------------- GET
    def do_GET(self):
        path = self.path.split("?")[0]
        if self._estatico(path):
            return
        if path == "/":
            return self._html(200, INICIO)
        if path == "/admin":
            return self._html(200, ADMIN)
        if path == "/admin/api/salas":
            if not self._admin():
                return self._json(401, {"erro": "login"})
            hoje = time.strftime("%Y-%m-%d")
            lista = sorted(salas.values(), key=lambda s: -s.ativo)
            return self._json(200, [{
                "id": s.id, "nome": s.nome, "edit": s.edit, "ver": s.ver,
                "criado": s.criado, "ativo": s.ativo, "conectados": len(s.clients),
                "ia_hoje": s.ia_cont if s.ia_dia == hoje else 0} for s in lista])
        r = self._rota_sala(path)
        if r is not None:
            alvo, sub = r
            if not alvo:
                return self._html(404, NAO_ACHEI) if not sub else self.send_error(404)
            sala, papel = alvo
            if sub == "/events":
                return self._eventos(sala, {"nome": sala.nome, "ro": papel == "ver",
                                            "ia": bool(CFG_IA) and papel == "editar",
                                            "reuniao": REUNIAO, "ata": sala.ata_copia()})
            if sub == "/reuniao":
                if not REUNIAO:
                    return self._json(404, {"erro": "A reunião não está ativada neste servidor."})
                q = parse_qs(urlsplit(self.path).query)
                nome = (q.get("nome", [""])[0].strip() or "Participante")[:40]
                url = LK_URL or f"{'wss' if self._https() else 'ws'}://{self.headers.get('Host', 'localhost')}/livekit"
                return self._json(200, {"url": url, "token": token_livekit(sala, nome, papel == "editar"),
                                        "pode_falar": papel == "editar"}, {"Cache-Control": "no-store"})
            if sub == "":
                return self._html(200, quadro.HTML)
        self.send_error(404)

    # ---------------- POST
    def do_POST(self):
        path = self.path.split("?")[0]
        if path == "/admin/entrar":
            try:
                senha = str((self._body() or {}).get("senha", ""))
            except (ValueError, AttributeError):
                senha = ""
            if not hmac.compare_digest(senha.encode(), SENHA.encode()):
                time.sleep(1.5)                      # atrasa quem tenta adivinhar a senha
                return self._json(403, {"erro": "senha"})
            seg = "; Secure" if self._https() else ""
            return self._json(200, {"ok": True}, {"Set-Cookie":
                f"{COOKIE}={self._sessao()}; Path=/admin; HttpOnly; SameSite=Strict; Max-Age=2592000{seg}"})
        if path == "/interno/ata":
            seg = segredo_interno()
            if not seg or not hmac.compare_digest(self.headers.get("X-QB-Interno", ""), seg):
                return self.send_error(403)
            try:
                b = self._body()
                s = salas.get(str(b["sala"]))
                texto = str(b["texto"]).strip()[:4000]
                if s and texto:
                    s.adicionar_ata({"nome": str(b.get("nome", "?"))[:40], "t": float(b.get("t", time.time())),
                                     "texto": texto})
                    s.ativo = time.time()
            except (ValueError, KeyError, TypeError):
                return self._json(400, {"ok": False})
            return self._json(200, {"ok": True})
        if path == "/admin/sair":
            return self._json(200, {"ok": True}, {"Set-Cookie":
                f"{COOKIE}=; Path=/admin; HttpOnly; SameSite=Strict; Max-Age=0"})
        if path.startswith("/admin/api/"):
            if not self._admin():
                return self._json(401, {"erro": "login"})
            if path == "/admin/api/salas":
                try:
                    nome = str((self._body() or {}).get("nome", ""))
                except (ValueError, AttributeError):
                    nome = ""
                s = criar_sala(nome)
                return self._json(200, {"id": s.id})
            m = re.fullmatch(r"/admin/api/salas/([0-9a-f]+)/(renovar|apagar)", path)
            s = salas.get(m.group(1)) if m else None
            if not s:
                return self._json(404, {"erro": "sala"})
            if m.group(2) == "renovar":
                renovar_links(s)
            else:
                apagar_sala(s)
            return self._json(200, {"ok": True})

        r = self._rota_sala(path)
        if r is None or not r[0]:
            return self.send_error(404)
        (sala, papel), sub = r
        if papel != "editar":
            return self._json(403, {"ok": False, "error": "Este link é só para ver."})
        sala.ativo = time.time()
        if sub == "/ata/limpar":
            sala.limpar_ata()
            return self._json(200, {"ok": True})
        if sub == "/send":
            return self._envio(sala)
        if sub == "/ai":
            if not CFG_IA:
                return self._json(200, {"ok": False, "error": "A IA não está ativada neste servidor."})
            if not sala.usar_ia():
                return self._json(200, {"ok": False, "error":
                                        f"Este quadro já usou os {LIMITE_IA} pedidos de IA de hoje. Tente amanhã."})
            return self._ia(CFG_IA)
        self.send_error(404)


def main():
    global CFG_IA
    if not SENHA or len(SENHA) < 8:
        sys.exit("Defina QB_SENHA_ADMIN com pelo menos 8 caracteres (veja .env.exemplo).")
    CFG_IA = config_ia()
    carregar_tudo()
    threading.Thread(target=salvador, daemon=True).start()
    ThreadingHTTPServer.daemon_threads = True
    srv = ThreadingHTTPServer(("0.0.0.0", PORTA), OnlineHandler)
    ia_txt = f"{CFG_IA['provedor']} ({CFG_IA[CFG_IA['provedor']]['modelo']})" if CFG_IA else "desativada"
    print(f"Quadro Branco online na porta {PORTA} · {len(salas)} quadro(s) · IA: {ia_txt} · "
          f"reunião: {'ativada' if REUNIAO else 'desativada'}", flush=True)
    print(f"Administração: http://SEU-ENDERECO/admin", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for s in list(salas.values()):
            if s.sujo:
                salvar(s)


if __name__ == "__main__":
    main()
