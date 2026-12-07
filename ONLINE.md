# 🌐 Quadro Branco online (VPS)

Este guia coloca o Quadro Branco na internet, num servidor seu (VPS), com HTTPS e quadros privados.

**Como funciona:**
- Você entra em `https://seu-endereco/admin` com uma senha e cria os quadros.
- Cada quadro tem **dois links secretos**:
  - **✏️ Pode desenhar**: quem tem o link desenha, usa a IA e o 🪄 Rabisco.
  - **👁 Só ver**: quem tem o link acompanha ao vivo e pode salvar em PNG ou PDF, mas não altera nada.
- Os links não dão para adivinhar. Se algum vazar, use **🔄 Gerar links novos** e os antigos param de funcionar na hora.
- Os quadros ficam salvos no disco do servidor e continuam lá depois de reiniciar.
- A IA usa a **sua** chave, configurada no servidor, com um limite de pedidos por quadro por dia para ninguém gastar a sua cota.
- **🎥 Reunião com vídeo** dentro do quadro (com [LiveKit](https://github.com/livekit/livekit)) e **📝 ata automática**: um transcritor com **Whisper local** (faster-whisper) escuta cada participante e escreve quem falou o quê, com horário. A ata pode ser baixada em .txt ou PDF.

---

## 1. Ter uma VPS

Para só o quadro, **1 GB de RAM** basta. Com a **reunião e a transcrição**, conte com pelo menos **2 núcleos e 4 GB de RAM**. Algumas opções:
- **Oracle Cloud Always Free**: grátis, com instância ARM (Ampere). Na criação, escolha **Ubuntu 24.04**.
- Pagas e baratas: Hostinger, Contabo, DigitalOcean, Hetzner, Magalu Cloud etc.

Anote o **IP público** do servidor.

### Liberar as portas

| Porta | Protocolo | Para quê |
|---|---|---|
| 80 e 443 | TCP | site (HTTP/HTTPS) |
| 7881 | TCP | reunião (quando a rede bloqueia UDP) |
| 7882-7883 | **UDP** | áudio e vídeo da reunião |

- **No painel do provedor:** libere a entrada das portas acima. Na Oracle, o caminho é *Networking → Virtual Cloud Networks → sua VCN → Security Lists → Add Ingress Rules*, com origem `0.0.0.0/0`. Crie uma regra TCP com as portas `80,443,7881` e outra **UDP** com as portas `7882-7883`.
- **Só na Oracle**, o Ubuntu ainda tem um firewall interno. Depois de entrar no servidor (passo 2), rode:
  ```bash
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 7881 -j ACCEPT
  sudo iptables -I INPUT 6 -p udp --dport 7882:7883 -j ACCEPT
  sudo netfilter-persistent save
  ```

## 2. Entrar no servidor

No PowerShell do Windows:
```bash
ssh ubuntu@SEU-IP
```
Na Oracle, use a chave `.key` que você baixou: `ssh -i caminho\da\chave.key ubuntu@SEU-IP`.

## 3. Instalar o Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
exit
```
Entre de novo com `ssh` para a permissão valer.

## 4. Baixar o projeto e configurar

```bash
git clone https://github.com/ruylazaroengenharia/quadrobranco.git
cd quadrobranco
cp .env.exemplo .env
nano .env
```

No `.env`, preencha:

| Campo | O que colocar |
|---|---|
| `DOMINIO` | Seu domínio (ex.: `quadro.meusite.com.br`). **Sem domínio?** Use o IP com **sslip.io**: se o IP é `203.0.113.10`, coloque `203-0-113-10.sslip.io`. |
| `QB_SENHA_ADMIN` | Uma senha forte, para a página /admin |
| `QB_IA_*` | A mesma IA que você usa no programa (já vem pronto para o Gemini, é só colar a chave em `QB_IA_CHAVE`) |
| `QB_IA_LIMITE_DIA` | Quantos pedidos de IA cada quadro pode fazer por dia |
| `LIVEKIT_API_SECRET` | Um segredo longo para a reunião. Gere com `openssl rand -hex 24` e cole aqui |
| `WHISPER_MODELO` | `small` (padrão). Se a ata demorar muito para aparecer, troque por `base` |

Para salvar no `nano`, aperte **Ctrl+O**, depois **Enter**, e saia com **Ctrl+X**.

> Com um domínio próprio, crie no painel do domínio um registro **A** apontando para o IP da VPS.

## 5. Ligar

```bash
docker compose up -d --build
```

Pronto! Abra **`https://SEU-DOMINIO/admin`**, entre com a senha e crie o primeiro quadro. O cadeado do HTTPS é configurado sozinho pelo Caddy na primeira visita, o que pode levar alguns segundos.

A primeira vez demora mais: o Docker monta as imagens e, na primeira reunião, o transcritor baixa o modelo do Whisper (uns 500 MB para o `small`). Acompanhe com `docker compose logs -f transcritor`.

---

## 🎥 Reunião e ata

- No quadro, toque em **🎥 Reunião**, digite o seu nome e permita a câmera e o microfone. Quem tem o link **✏️** fala e aparece no vídeo; quem tem o link **👁** só assiste e escuta.
- O painel da reunião fica no canto da tela (embaixo, no celular) e pode ser minimizado com **▾**. O quadro continua funcionando normalmente.
- Enquanto as pessoas falam, o transcritor escreve a ata. Cada fala aparece alguns segundos depois de a pessoa fazer uma pausa.
- Toque em **📝 Ata** para ler, **baixar em .txt ou PDF** ou limpar a ata.
- Por respeito e pela LGPD, o painel avisa a todos que **as falas são transcritas**. Combine isso com os participantes antes de começar.

**Sobre o desempenho:** o Whisper roda na CPU da VPS e transcreve uma fala de cada vez. A velocidade depende da VPS: não consegui medir numa máquina igual à sua, então observe nas primeiras reuniões. O log do transcritor mostra quanto tempo cada fala levou. Em reuniões com muita gente falando sem parar, a ata pode ir ficando atrasada, mas nada se perde: tudo entra na fila. Para ficar mais rápido, use `WHISPER_MODELO=base`.

---

## Dia a dia

| Tarefa | Comando (dentro da pasta `quadrobranco`) |
|---|---|
| Ver os registros (logs) | `docker compose logs -f quadro` (ou `livekit`, `transcritor`) |
| Atualizar depois de um `git push` | `git pull && docker compose up -d --build` |
| Reiniciar | `docker compose restart` |
| Desligar | `docker compose down` (os quadros continuam salvos) |
| Fazer backup dos quadros | `docker compose cp quadro:/dados ./backup-quadros` |

## Testar no seu PC antes de subir

No PowerShell, dentro da pasta do projeto:
```powershell
$env:QB_SENHA_ADMIN="minha-senha-teste"
python servidor.py
```
Depois abra `http://localhost:8000/admin`. Para usar a IA no teste, defina também `$env:QB_IA_PROVEDOR`, `$env:QB_IA_URL`, `$env:QB_IA_CHAVE` e `$env:QB_IA_MODELO`, como no `.env.exemplo`.

## Alternativa com painel: Coolify

Se preferir clicar em vez de digitar comandos, instale o [Coolify](https://coolify.io) na VPS. Ele é um painel open-source parecido com Render e Heroku. Depois:
1. Conecte o seu GitHub e escolha o repositório.
2. Use **Docker Compose** como tipo de build. O Coolify já cuida do HTTPS, então você pode usar só o serviço `quadro`.
3. Cadastre as variáveis do `.env.exemplo` no painel.

## Segurança

- **Nunca** suba o arquivo `.env` para o GitHub. Ele já está no `.gitignore`.
- Quem tem o link de edição pode desenhar e apagar o quadro. Envie esse link só para quem deve editar e mande o link "Só ver" para o resto.
- Se um link vazar, clique em **🔄 Gerar links novos** no /admin.
- Use uma senha de administrador forte. Cada tentativa errada espera 1,5 segundo, o que dificulta quem tenta adivinhar.
- O áudio da reunião **não é gravado**: o transcritor ouve, transcreve e descarta o som. Fica guardado só o texto da ata, no seu servidor. Nada vai para serviços de fora.

## Problemas comuns na reunião

| O que acontece | O que fazer |
|---|---|
| "O servidor de reunião não respondeu" | Rode `docker compose logs livekit` e confira se as portas 7881/tcp e 7882-7883/udp estão liberadas (no painel **e**, na Oracle, no `iptables`) |
| Entra, mas não aparece vídeo nem som dos outros | Quase sempre é a porta UDP bloqueada. Confira as regras UDP 7882-7883 |
| A câmera e o microfone não são pedidos | O site precisa estar em **https://**. Confira o cadeado no navegador |
| A ata não aparece | Rode `docker compose logs -f transcritor`. Na primeira vez, ele ainda pode estar baixando o modelo |
