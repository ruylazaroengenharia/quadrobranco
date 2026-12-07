# 🖊️ Quadro Branco

Quadro branco compartilhado entre **celular e computador**, com **IA** que transforma rabiscos à mão em diagramas limpos.

Você desenha no celular e o desenho aparece na hora no computador (e vice-versa), pelo **Wi-Fi** ou pelo **cabo USB**. Com um toque, a IA cria organogramas, fluxogramas, textos e desenhos — ou olha o seu rabisco e o redesenha caprichado.

![Quadro com itens criados pela IA](docs/quadro-com-ia.png)

## ✨ Recursos

- **Sincronização em tempo real** entre vários aparelhos (celular, tablet, PC), sem instalar app: basta o navegador.
- **Conexão por Wi-Fi** (com QR code) ou **por cabo USB** (via `adb`, sem precisar de rede).
- **Ferramentas de desenho**: 5 cores, borracha, espessura, girar o quadro (deitado/em pé) e limpar.
- **✨ IA — criar a partir de texto**:
  - **Diagramas** com [Mermaid](https://mermaid.js.org/): organogramas, fluxogramas, mapas mentais, linhas do tempo, cronogramas…
  - **Textos** (tópicos, resumos, passo a passo).
  - **Desenhos** simples em SVG.
- **🪄 Rabisco → IA**: contorne um rabisco feito à mão e a IA o transforma em **diagrama**, **texto** (lê a letra de mão) ou **desenho limpo** — no mesmo lugar, com opção de voltar ao rabisco original.
- **Itens editáveis**: mover, redimensionar, excluir e **alterar com IA** ("adicione um setor de compras").
- **💾 Exportar**: quadro inteiro ou item em **PNG**, **PDF** e **SVG**; diagramas também em **código Mermaid (`.mmd`)** ou abrindo direto no **[Mermaid Live](https://mermaid.live)**.
- **🌐 Modo online**: rode num servidor (VPS) com HTTPS; você cria quadros privados num painel com senha e envia **links de convite** — um para quem desenha e outro só para ver. Veja o guia **[ONLINE.md](ONLINE.md)**.
- **🎥 Reunião com vídeo + 📝 ata automática** (modo online): reunião dentro do quadro com [LiveKit](https://github.com/livekit/livekit) e transcrição de cada participante com **Whisper local** ([faster-whisper](https://github.com/SYSTRAN/faster-whisper)). A ata pode ser baixada em .txt ou PDF.
- **Várias IAs**: Ollama (grátis, roda no seu PC), Claude, OpenAI e qualquer serviço compatível (Google Gemini, DeepSeek, Groq, OpenRouter, Kimi, LM Studio…).

### Do rabisco ao diagrama

| Rabisco no quadro | Resultado da IA |
|:-:|:-:|
| ![Rabisco à mão](docs/rabisco-antes.png) | ![Diagrama gerado](docs/rabisco-depois.png) |

<p align="center">
  <img src="docs/rabisco-celular.png" alt="Tela do rabisco no celular" width="260">
  &nbsp;&nbsp;
  <img src="docs/janela-programa.png" alt="Janela do programa" width="360">
</p>

## 🚀 Como usar

> Quer usar pela internet, com convites? Veja **[ONLINE.md](ONLINE.md)**. As opções abaixo são para usar em casa (Wi-Fi ou cabo).

### Opção 1 — Executável (Windows)

Baixe o `QuadroBranco.exe` na página de [Releases](../../releases) (se houver) ou gere o seu (veja [Gerar o executável](#-gerar-o-executável-windows)). Dê dois cliques e pronto.

### Opção 2 — Rodar pelo Python

Requer **Python 3.9+**.

```bash
git clone https://github.com/ruylazaroengenharia/quadrobranco.git
cd QuadroBranco
pip install -r requirements.txt
python quadro_app.py
```

Abre uma janela com três abas:

| Aba | Para quê |
|---|---|
| **Wi-Fi** | Mostra o endereço e um QR code. Com o celular na mesma rede, aponte a câmera e abra. |
| **Cabo USB** | Conecta o celular pelo cabo (reconecta sozinho se o cabo sair). |
| **IA** | Escolhe e configura a IA usada pelos botões ✨ IA e 🪄 Rabisco. |

> Só quer o quadro, sem janela? `python quadro.py` inicia o servidor e mostra os endereços no terminal.

### Conexão por cabo USB

1. No celular, ative as **Opções do desenvolvedor** (toque 7 vezes em *Número da versão*) e a **Depuração USB**.
2. Ligue o cabo e aceite o aviso **"Permitir depuração USB?"**.
3. No Chrome do celular, abra `http://localhost:8000`.

Precisa do `adb`: ele vem dentro do `.exe`; rodando pelo Python, baixe o [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) e coloque a pasta `platform-tools` ao lado dos arquivos do projeto.

## 🤖 Configurar a IA

Na aba **IA** do programa, escolha o provedor, preencha os campos e clique em **Buscar modelos** e **Testar conexão**.

| Provedor | Custo | O que precisa |
|---|---|---|
| **Ollama** | Grátis, roda no seu PC | Instale em [ollama.com](https://ollama.com) e rode `ollama pull qwen2.5:7b` (e `ollama pull qwen2.5vl:7b` para rabiscos) |
| **Claude (Anthropic)** | Pago por uso | Chave em [console.anthropic.com](https://console.anthropic.com) |
| **OpenAI ou compatível** | Varia | Chave + endereço do serviço (tabela abaixo) |

Endereços para a opção **"OpenAI ou compatível"**:

| Serviço | Endereço |
|---|---|
| OpenAI | `https://api.openai.com/v1` |
| Google Gemini (tem plano grátis) | `https://generativelanguage.googleapis.com/v1beta/openai` |
| DeepSeek | `https://api.deepseek.com` |
| Groq | `https://api.groq.com/openai/v1` |
| Kimi (Moonshot) | `https://api.moonshot.ai/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| LM Studio (local) | `http://localhost:1234/v1` |

> **Rabiscos** precisam de um modelo que entenda imagens. Use o campo **"Modelo p/ rabiscos"** para escolher um modelo de visão (em branco = o mesmo modelo principal).

A configuração (incluindo a chave da API) fica salva **só no seu computador**, em `%APPDATA%\QuadroBranco\config.json` (Windows) ou `~/.config/QuadroBranco/config.json` (Linux/macOS). Ela **não** fica na pasta do projeto, então não vai parar no Git.

## 📦 Gerar o executável (Windows)

1. Baixe o [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) e coloque a pasta `platform-tools` dentro da pasta do projeto (ou deixe em `Downloads`).
2. Dê dois cliques em **`construir.bat`**.
3. O `QuadroBranco.exe` aparece na pasta do projeto, com o `adb`, o Mermaid e o jsPDF embutidos.

Na primeira execução o Windows pode mostrar "O Windows protegeu o computador" (o programa não tem assinatura digital): clique em **Mais informações → Executar assim mesmo** e, no aviso do firewall, permita em **Redes privadas**.

## 🗂️ Estrutura do projeto

```
QuadroBranco/
├── quadro.py          # servidor do quadro + página web (desenho, sincronização, IA, exportação)
├── quadro_app.py      # janela do programa (Wi-Fi, cabo USB, configuração da IA)
├── ia.py              # integração com as IAs (Ollama, Claude, OpenAI e compatíveis)
├── servidor.py        # modo online: quadros privados com links de convite e painel /admin
├── construir.bat      # gera o QuadroBranco.exe com PyInstaller
├── requirements.txt
├── Dockerfile         # imagem do modo online
├── docker-compose.yml # app + Caddy (HTTPS automático)
├── Caddyfile
├── livekit.yaml       # configuração do servidor de reunião (LiveKit)
├── transcritor/       # serviço que transcreve a reunião com faster-whisper
│   ├── transcritor.py
│   ├── requirements.txt
│   └── Dockerfile
├── .env.exemplo       # modelo de configuração do servidor
├── ONLINE.md          # guia de instalação na VPS
├── vendor/            # bibliotecas JavaScript servidas localmente (funciona sem internet)
│   ├── mermaid.min.js
│   ├── jspdf.umd.min.js
│   └── livekit-client.umd.js
└── docs/              # imagens do README
```

### Como funciona

- O computador roda um pequeno servidor HTTP (só biblioteca padrão do Python).
- Os navegadores enviam os traços por `POST` e recebem as atualizações por **Server-Sent Events**.
- Os pedidos à IA passam pelo servidor, então o celular não precisa de internet: só o computador.
- Os diagramas são desenhados pelo Mermaid **no navegador**; se o código gerado pela IA tiver erro, o quadro pede a correção automaticamente.

## ⚠️ Segurança

No **modo local** (`quadro_app.py` / `.exe`) o quadro não tem senha: **qualquer pessoa na mesma rede** que souber o endereço pode abrir e desenhar. Use em redes confiáveis (casa, escritório) ou pelo cabo USB.

No **modo online** (`servidor.py`) cada quadro só abre com o link secreto, e só o administrador cria quadros. Detalhes em [ONLINE.md](ONLINE.md#segurança).

## 📄 Licença

Distribuído sob a licença MIT — veja [LICENSE](LICENSE).

Bibliotecas de terceiros incluídas em `vendor/`:
- [Mermaid](https://github.com/mermaid-js/mermaid) — licença MIT
- [jsPDF](https://github.com/parallax/jsPDF) — licença MIT
- [LiveKit client](https://github.com/livekit/client-sdk-js) — licença Apache 2.0

Serviços usados no modo online (instalados pelo Docker): [LiveKit Server](https://github.com/livekit/livekit) (Apache 2.0), [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT) e [Caddy](https://github.com/caddyserver/caddy) (Apache 2.0).
