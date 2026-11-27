# Hospedar o Painel Telemetria

Este painel nasceu para **um** homelab, e os endereços dos serviços estão no código. Para usar na sua casa, você
copia, troca os endereços e as listas (uns 20 minutos) e sobe com Docker. Não há build nem dependências: é Python
padrão num `python:3.13-alpine`.

## 1. Subir do jeito que está

```bash
git clone <este repositório> painel && cd painel
cp .env.example .env && chmod 600 .env       # preencha o que você tiver; o resto fica vazio
docker compose up -d
# abra http://<ip-da-máquina>/
```

Sem nenhuma chave já aparecem relógio, clima, São Paulo, notícias, economia e FURIA (fontes públicas). Os quadros
que dependem do seu ambiente ficam vazios até a adaptação.

## 2. Adaptar para a sua casa

Tudo está em `app/painel.py`:

| O quê | Onde | O que trocar |
|---|---|---|
| Serviços do quadro de status | `SERVICOS` (linha ~45) | nome, descrição, grupo, link bonito, link por IP e **URL de checagem** de cada serviço |
| Grupos | `GRUPOS` | os nomes usados em `SERVICOS` |
| Qual container mora em qual IP | `CT_DO_IP` | IP → número do CT (para mostrar "em backup" em vez de "fora") |
| Monitor do Kuma de cada serviço | `KUMA_MON` | nome do serviço → nome do monitor no Uptime Kuma (disponibilidade de 30 dias) |
| Discos | `DISCOS` | storages do Proxmox e o disco físico (temperatura SMART) |
| Proxmox | `pve()` e as chamadas `nodes/prox/...` | IP do host e o **nome do nó** (aqui `prox`) |
| Pi-hole, Jellyfin, Seerr, Radarr/Sonarr/Prowlarr/Bazarr, qBittorrent | funções `pihole()`, `qbit()`, `coletar_midia()`, `numeros()`, `coletar_downloads()` | IP e porta de cada um |
| Uptime Kuma | `numeros()` (status page `home`) | IP e o slug da sua status page |
| Notícias | `NOTICIAS` | feeds RSS |
| Clima | `CLIMA` | latitude/longitude no URL do Open-Meteo |
| São Paulo | `app/sp.py` | é específico de SP (CET, Metrô, rodízio); apague o quadro se não servir |
| Widget do iPhone | `app/www/widget.js` → `API` | IP do painel |

Dica: procure por `10.0.77.` no código para achar todos os endereços.

## 3. Proxmox (opcional, recomendado)

1. No Proxmox: **Datacenter → Permissões → Tokens de API** → crie um token para um usuário com o papel
   `PVEAuditor` (só leitura), **sem** separação de privilégios.
2. No `.env`: `HOMEPAGE_VAR_PROXMOX_USER=usuario@pve!nome-do-token` e `HOMEPAGE_VAR_PROXMOX_TOKEN=<segredo>`.
3. Copie a CA do Proxmox para que o token só vá para o host certo:
   `scp root@proxmox:/etc/pve/pve-root-ca.pem app/pve-root-ca.pem` (o `.gitignore` já ignora `*.pem`).

## 4. Dados do host (opcional)

O que mora **dentro** de outros containers (Kuma, Speedtest, ASF, Lucky) e a energia do host chegam por POST, feito
pelos scripts de `host/`, a cada 2 minutos:

```bash
sudo install -m 755 host/homelab-painel-avisos.sh host/homelab-painel-extras.py /usr/local/bin/
echo -n '<o mesmo PAINEL_TOKEN do .env>' | sudo tee /etc/homelab-painel.token >/dev/null && sudo chmod 600 /etc/homelab-painel.token
sudo cp host/homelab-painel.cron /etc/cron.d/homelab-painel
```

Ajuste nos scripts o IP do painel (`:8099`) e os números/caminhos dos CTs (`pct exec <ct>`). Cada bloco do
`homelab-painel-extras.py` é independente: apague o que você não tiver.

## 5. HTTPS e acesso

Ponha atrás do seu proxy reverso (Caddy: `painel.casa { reverse_proxy <ip>:80 }`). A porta 8099 só precisa ser
alcançável pelo host que manda os dados. **Não exponha na internet**: o painel mostra o estado da sua rede.

## 6. iPhone

- Tela de início: abra no Safari → Compartilhar → "Adicionar à Tela de Início" (ícone e `manifest` incluídos).
- Deitado, a página vira um carrossel de 4 telas, sem rolagem.
- Widget: instale o app **Scriptable**, crie um script com o conteúdo de `app/www/widget.js` (ou abra
  `http://<painel>/www/widget.js`) e adicione o widget do Scriptable na tela de início.

## Problemas comuns

| Sintoma | Causa provável |
|---|---|
| Quadro HOST vazio | token do Proxmox sem permissão, nome do nó diferente de `prox`, ou falta `app/pve-root-ca.pem` |
| Todos os serviços vermelhos | URLs de checagem em `SERVICOS` ainda apontam para os IPs deste homelab |
| LOG/INTERNET/ASF vazios | os scripts do host não estão rodando, ou `PAINEL_TOKEN` diferente do token do host |
| Página antiga depois de mudar o código | o container monta `./app` só leitura: `docker compose restart` |
