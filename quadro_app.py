#!/usr/bin/env python3
"""
Quadro Branco - janela de controle.
Inicia o servidor do quadro e oferece duas formas de conectar o celular:
  * Wi-Fi: mostra o endereço e um QR code para o celular abrir.
  * Cabo USB: usa o adb (embutido no executável) e refaz o túnel sozinho
    sempre que o cabo é reconectado.
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser
import tkinter as tk
from tkinter import ttk
from http.server import ThreadingHTTPServer

import ia      # configuração da IA
import quadro  # servidor e página do quadro

try:
    import qrcode
except ImportError:
    qrcode = None

NO_WINDOW = 0x08000000 if os.name == "nt" else 0   # não abrir janelas pretas do adb


# ---------------------------------------------------------------- utilidades
def base_dirs():
    dirs = []
    if hasattr(sys, "_MEIPASS"):                     # dentro do .exe
        dirs.append(sys._MEIPASS)
    here = sys.executable if getattr(sys, "frozen", False) else __file__
    dirs.append(os.path.dirname(os.path.abspath(here)))
    return dirs


def adb_fixo(origem):
    """O .exe abre o adb numa pasta temporária com nome diferente a cada vez, e o
    firewall do Windows trata cada uma como um programa novo (e pergunta de novo).
    Por isso o adb é copiado uma vez para uma pasta fixa e usado sempre de lá."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    destino_dir = os.path.join(base, "QuadroBranco", "adb")
    try:
        os.makedirs(destino_dir, exist_ok=True)
        pasta = os.path.dirname(origem)
        for nome in os.listdir(pasta):
            if nome.lower().startswith("adb"):
                o, d = os.path.join(pasta, nome), os.path.join(destino_dir, nome)
                if not os.path.isfile(d) or os.path.getsize(d) != os.path.getsize(o):
                    shutil.copy2(o, d)
        destino = os.path.join(destino_dir, os.path.basename(origem))
        return destino if os.path.isfile(destino) else origem
    except OSError:
        return origem


def find_adb():
    exe = "adb.exe" if os.name == "nt" else "adb"
    meipass = getattr(sys, "_MEIPASS", None)
    for b in base_dirs():
        for sub in ("adb", "platform-tools", ""):
            p = os.path.join(b, sub, exe)
            if os.path.isfile(p):
                return adb_fixo(p) if meipass and b == meipass else p
    return shutil.which("adb")


def lan_ips():
    ips = []
    first = quadro.lan_ip()
    if first and not first.startswith("127."):
        ips.append(first)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith(("127.", "169.254.")):
                ips.append(ip)
    except OSError:
        pass
    return ips


def start_server():
    ThreadingHTTPServer.daemon_threads = True
    for port in range(8000, 8011):
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", port), quadro.Handler)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("Nenhuma porta livre entre 8000 e 8010.")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


# ---------------------------------------------------------------- cabo (adb)
class Cabo:
    def __init__(self, port):
        self.adb = find_adb()
        self.port = port
        self.ligado = False
        self.usado = False
        self.ok = False
        self.status = "Conexão por cabo desligada."
        self._stop = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _run(self, *args, timeout=15):
        r = subprocess.run([self.adb, *args], capture_output=True, text=True,
                           timeout=timeout, creationflags=NO_WINDOW)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def _set(self, ok, msg):
        self.ok, self.status = ok, msg

    def _loop(self):
        while not self._stop.is_set():
            if self.ligado:
                try:
                    self._check()
                except Exception as e:                  # noqa: BLE001
                    self._set(False, f"Erro ao usar o adb: {e}")
            self._stop.wait(2)

    def _check(self):
        if not self.adb:
            self._set(False, "adb não encontrado. Use o executável completo "
                             "ou coloque a pasta platform-tools ao lado do programa.")
            return
        self.usado = True
        _, out = self._run("devices")
        devs = [l.split("\t", 1) for l in out.splitlines() if "\t" in l]
        if not devs:
            self._set(False, "Nenhum celular encontrado. Ligue o cabo e confira "
                             "se a Depuração USB está ativada.")
            return
        prontos = [s for s, st in devs if st.strip() == "device"]
        if not prontos:
            st = devs[0][1].strip()
            if st == "unauthorized":
                self._set(False, "Desbloqueie o celular e toque em \"Permitir\" "
                                 "no aviso de depuração USB.")
            else:
                self._set(False, f"Celular em estado \"{st}\". Tire e ligue o cabo de novo.")
            return
        alvo = f"tcp:{self.port}"
        for serial in prontos:
            _, lst = self._run("-s", serial, "reverse", "--list")
            ativo = any(alvo in l.split()[1:2] for l in lst.splitlines())
            if not ativo:
                code, out = self._run("-s", serial, "reverse", alvo, alvo)
                if code != 0:
                    self._set(False, "Falha ao criar a conexão: " + out.strip())
                    return
        self._set(True, f"Conectado! No celular, abra  http://localhost:{self.port}")

    def encerrar(self):
        self._stop.set()
        if self.adb and self.usado:
            try:
                self._run("kill-server", timeout=5)
            except Exception:                           # noqa: BLE001
                pass


# ---------------------------------------------------------------- janela
def draw_qr(canvas, text, size=210):
    canvas.delete("all")
    if not qrcode:
        canvas.configure(width=size, height=40)
        canvas.create_text(size // 2, 20, text="(QR code indisponível)")
        return
    q = qrcode.QRCode(border=2)
    q.add_data(text)
    q.make(fit=True)
    m = q.get_matrix()
    cell = max(2, size // len(m))
    total = cell * len(m)
    canvas.configure(width=total, height=total)
    canvas.create_rectangle(0, 0, total, total, fill="white", outline="")
    for y, row in enumerate(m):
        for x, v in enumerate(row):
            if v:
                canvas.create_rectangle(x * cell, y * cell, (x + 1) * cell,
                                        (y + 1) * cell, fill="black", outline="")


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:                               # noqa: BLE001
            pass

    root = tk.Tk()
    root.title("Quadro Branco")
    root.resizable(False, False)

    try:
        srv, port = start_server()
    except Exception as e:                              # noqa: BLE001
        ttk.Label(root, text=f"Não foi possível iniciar o quadro:\n{e}",
                  padding=20).pack()
        root.mainloop()
        return

    cabo = Cabo(port)
    local = f"http://localhost:{port}"

    frm = ttk.Frame(root, padding=14)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text="Quadro Branco", font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(frm, text="O quadro está rodando. Escolha como conectar o celular.",
              foreground="#555").pack(anchor="w", pady=(0, 8))
    ttk.Button(frm, text="Abrir o quadro neste computador",
               command=lambda: webbrowser.open(local)).pack(fill="x", pady=(0, 10))

    nb = ttk.Notebook(frm)
    nb.pack(fill="both", expand=True)

    # --- aba Wi-Fi
    wifi = ttk.Frame(nb, padding=12)
    nb.add(wifi, text="  Wi-Fi  ")
    ips = lan_ips()
    if ips:
        ttk.Label(wifi, text="Com o celular na mesma rede Wi-Fi, aponte a câmera\n"
                             "para o QR code ou digite o endereço no navegador:",
                  justify="left").pack(anchor="w")
        qr = tk.Canvas(wifi, highlightthickness=0, bg="white")
        qr.pack(pady=8)
        addr = tk.StringVar()
        ent = ttk.Entry(wifi, textvariable=addr, state="readonly", justify="center",
                        font=("Segoe UI", 12))
        ent.pack(fill="x")

        def mostra(ip):
            url = f"http://{ip}:{port}"
            addr.set(url)
            draw_qr(qr, url)

        if len(ips) > 1:
            row = ttk.Frame(wifi)
            row.pack(fill="x", pady=(8, 0))
            ttk.Label(row, text="Não abre? Tente outra rede:").pack(side="left")
            cb = ttk.Combobox(row, values=ips, state="readonly", width=16)
            cb.current(0)
            cb.pack(side="left", padx=6)
            cb.bind("<<ComboboxSelected>>", lambda e: mostra(cb.get()))
        mostra(ips[0])
        ttk.Label(wifi, text="Se o Windows perguntar sobre o firewall, permita em\n"
                             "\"Redes privadas\".", foreground="#777",
                  justify="left").pack(anchor="w", pady=(8, 0))
    else:
        ttk.Label(wifi, text="Este computador não está conectado a nenhuma rede.\n"
                             "Use a aba Cabo USB.").pack()

    # --- aba Cabo
    usb = ttk.Frame(nb, padding=12)
    nb.add(usb, text="  Cabo USB  ")
    ttk.Label(usb, justify="left", text=(
        "1. No celular, ative a Depuração USB\n"
        "   (Opções do desenvolvedor).\n"
        "2. Ligue o cabo no computador e aceite o aviso\n"
        "   \"Permitir depuração USB?\" no celular.\n"
        "3. No Chrome do celular, abra o endereço abaixo.\n"
        "Se tirar o cabo, é só ligar de novo: reconecta sozinho.")).pack(anchor="w")
    ttk.Entry(usb, state="readonly", justify="center", font=("Segoe UI", 12),
              textvariable=tk.StringVar(value=local)).pack(fill="x", pady=10)
    st_row = ttk.Frame(usb)
    st_row.pack(fill="x")
    dot = tk.Canvas(st_row, width=14, height=14, highlightthickness=0)
    dot.pack(side="left", anchor="n", pady=3)
    dot_id = dot.create_oval(2, 2, 12, 12, fill="#c33", outline="")
    st_lbl = ttk.Label(st_row, text="", wraplength=330, justify="left")
    st_lbl.pack(side="left", padx=6)
    liga = tk.BooleanVar(value=bool(cabo.adb))
    cabo.ligado = liga.get()
    ttk.Checkbutton(usb, text="Conexão por cabo ativada", variable=liga,
                    command=lambda: setattr(cabo, "ligado", liga.get())
                    ).pack(anchor="w", pady=(10, 0))

    # --- aba IA
    def em_segundo_plano(func, pronto):
        res = {}

        def run():
            try:
                res["v"] = func()
            except Exception as e:                      # noqa: BLE001
                res["e"] = e
        t = threading.Thread(target=run, daemon=True)
        t.start()

        def poll():
            if t.is_alive():
                root.after(200, poll)
            else:
                pronto(res.get("v"), res.get("e"))
        poll()

    AJUDA = {
        "ollama": "Grátis e privado: a IA roda neste computador (recomendado 8 GB de RAM "
                  "ou mais).\n1. Instale o Ollama pelo site ollama.com\n"
                  "2. No PowerShell, rode:  ollama pull qwen2.5:7b\n"
                  "3. Para o 🪄 Rabisco (a IA precisa enxergar imagens), rode também:\n"
                  "    ollama pull qwen2.5vl:7b\nNão precisa de chave.",
        "claude": "Melhor qualidade nos diagramas, pago por uso. Crie a chave em "
                  "console.anthropic.com (menu API Keys) e cole acima. "
                  "O mesmo modelo entende rabiscos: deixe \"Modelo p/ rabiscos\" em branco.",
        "openai": "Para OpenAI, crie a chave em platform.openai.com. Também funciona com "
                  "Groq, OpenRouter, Gemini ou LM Studio: troque o endereço e o modelo. "
                  "Para rabiscos, o modelo precisa aceitar imagens (em branco = o mesmo).",
    }
    cfg = ia.carregar()
    provs = list(ia.PROVEDORES)
    iaf = ttk.Frame(nb, padding=12)
    nb.add(iaf, text="  IA  ")
    ttk.Label(iaf, text="Qual IA o botão ✨ IA do quadro deve usar?").pack(anchor="w")
    prov = ttk.Combobox(iaf, values=[ia.PROVEDORES[p]["nome"] for p in provs],
                        state="readonly", width=46)
    prov.pack(fill="x", pady=(4, 8))
    grade = ttk.Frame(iaf)
    grade.pack(fill="x")
    grade.columnconfigure(1, weight=1)
    ttk.Label(grade, text="Modelo:").grid(row=0, column=0, sticky="w", padx=(0, 6))
    modelo = ttk.Combobox(grade)
    modelo.grid(row=0, column=1, sticky="we", pady=2)
    ttk.Label(grade, text="Chave da API:").grid(row=1, column=0, sticky="w", padx=(0, 6))
    chave = ttk.Entry(grade, show="•")
    chave.grid(row=1, column=1, sticky="we", pady=2)
    ttk.Label(grade, text="Endereço:").grid(row=2, column=0, sticky="w", padx=(0, 6))
    url = ttk.Entry(grade)
    url.grid(row=2, column=1, sticky="we", pady=2)
    ttk.Label(grade, text="Modelo p/ rabiscos:").grid(row=3, column=0, sticky="w", padx=(0, 6))
    visao = ttk.Combobox(grade)
    visao.grid(row=3, column=1, sticky="we", pady=2)
    ajuda = ttk.Label(iaf, wraplength=360, justify="left", foreground="#555")
    ajuda.pack(anchor="w", pady=(8, 8))
    brow = ttk.Frame(iaf)
    brow.pack(fill="x")
    ia_st = ttk.Label(iaf, wraplength=360, justify="left")
    ia_st.pack(anchor="w", pady=(8, 0))
    atual = [cfg["provedor"]]

    def guarda_campos():
        p = atual[0]
        c = cfg[p]
        c["modelo"] = modelo.get().strip() or ia.PROVEDORES[p]["modelo"]
        c["url"] = url.get().strip() or ia.PROVEDORES[p]["url"]
        c["visao"] = visao.get().strip()
        if ia.PROVEDORES[p]["chave"]:
            c["chave"] = chave.get().strip()

    def mostra_prov(p):
        atual[0] = p
        c = cfg[p]
        modelo.configure(values=[])
        modelo.set(c["modelo"])
        visao.configure(values=[])
        visao.set(c["visao"])
        url.delete(0, "end")
        url.insert(0, c["url"])
        chave.configure(state="normal")
        chave.delete(0, "end")
        chave.insert(0, c["chave"])
        chave.configure(state="normal" if ia.PROVEDORES[p]["chave"] else "disabled")
        ajuda.configure(text=AJUDA[p])
        ia_st.configure(text="")
        if p == "ollama":
            def pronto(nomes, erro):
                if nomes and atual[0] == "ollama":
                    modelo.configure(values=nomes)
                    visao.configure(values=nomes)
                    if modelo.get() not in nomes:
                        modelo.set(nomes[0])
            em_segundo_plano(lambda: ia.modelos_ollama(url.get()), pronto)

    def troca(_e=None):
        guarda_campos()
        mostra_prov(provs[prov.current()])

    def salvar():
        guarda_campos()
        cfg["provedor"] = atual[0]
        ia.salvar(cfg)
        ia_st.configure(text="Salvo. O botão ✨ IA do quadro já usa esta configuração.",
                        foreground="#15803d")

    def testar():
        salvar()
        ia_st.configure(text="Testando a conexão com a IA…", foreground="#555")
        teste = ia.carregar()

        def pronto(resp, erro):
            if erro:
                ia_st.configure(text=f"Não funcionou: {erro}", foreground="#b91c1c")
            else:
                ia_st.configure(text="Funcionando! A IA respondeu.", foreground="#15803d")
        em_segundo_plano(lambda: ia.chat("Responda somente com a palavra ok.",
                                         [{"role": "user", "content": "Teste de conexão. Responda apenas: ok"}],
                                         teste, timeout=120), pronto)

    ttk.Button(brow, text="Salvar", command=salvar).pack(side="left")
    ttk.Button(brow, text="Testar conexão", command=testar).pack(side="left", padx=6)

    def buscar():
        guarda_campos()
        p = atual[0]
        c = dict(cfg[p])
        ia_st.configure(text="Buscando os modelos disponíveis…", foreground="#555")

        def pronto(nomes, erro):
            if atual[0] != p:
                return
            if erro:
                ia_st.configure(text=f"Não deu para listar: {erro}", foreground="#b91c1c")
                return
            if not nomes:
                ia_st.configure(text="Nenhum modelo encontrado.", foreground="#b91c1c")
                return
            modelo.configure(values=nomes)
            visao.configure(values=[""] + nomes)
            ia_st.configure(text=f"{len(nomes)} modelos encontrados. Clique na setinha do campo "
                                 "Modelo para escolher, depois em Salvar.", foreground="#15803d")
            modelo.focus_set()
            modelo.event_generate("<Button-1>")
        em_segundo_plano(lambda: ia.listar_modelos(p, c["url"], c["chave"]), pronto)

    ttk.Button(brow, text="Buscar modelos", command=buscar).pack(side="left")
    prov.bind("<<ComboboxSelected>>", troca)
    prov.current(provs.index(cfg["provedor"]))
    mostra_prov(cfg["provedor"])

    def atualiza():
        if not cabo.ligado:
            st_lbl.configure(text="Conexão por cabo desligada.")
            dot.itemconfigure(dot_id, fill="#999")
        else:
            st_lbl.configure(text=cabo.status)
            dot.itemconfigure(dot_id, fill="#2a2" if cabo.ok else "#c33")
        root.after(500, atualiza)
    atualiza()

    def fechar():
        cabo.encerrar()
        srv.shutdown()
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", fechar)
    root.mainloop()


if __name__ == "__main__":
    main()
