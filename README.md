# Painel Telemetria

Painel de controle de um homelab Proxmox feito do zero: **Python puro no servidor** (só a biblioteca padrão,
`http.server`) e **uma página HTML/CSS/JS** sem framework. Tudo cabe numa tela: estado geral com radar,
medidores do host, serviços, discos, internet, São Paulo (trânsito, metrô, rodízio, clima), notícias, log,
placar da FURIA no CS2 e uma aba de economia. No iPhone deitado vira um carrossel de 4 telas, e há um widget
para o Scriptable.

![Painel no desktop](docs/img/painel-desktop.png)

| Aba Economia | iPhone deitado: estado, host e São Paulo |
|---|---|
| ![Aba Economia](docs/img/painel-economia.png) | ![Tela 1](docs/img/iphone-tela-1.png) |
| **Tela 2: serviços** | **Tela 3: chave, discos, internet, FURIA** |
| ![Tela 2](docs/img/iphone-tela-2.png) | ![Tela 3](docs/img/iphone-tela-3.png) |

- **Estilo "telemetria"**: grafite com grade, JetBrains Mono, títulos em Archivo condensada, cantos em colchete,
  verde = no ar, vermelho = alerta, amarelo = em andamento.
- **Nada de credencial no navegador**: o servidor busca tudo (Proxmox, Pi-hole, Jellyfin, qBit…) com as chaves do
  `.env` e entrega um JSON só (`/api/tudo`) que a página lê a cada 30 s.
- **Cada coleta roda no seu ritmo** em segundo plano e guarda o último dado bom. Se uma fonte cai, só aquele
  quadro fica velho.
- **Sem ninguém olhando, coleta devagar**: 10 min sem a página aberta, os coletores da rede local (serviços, rede,
  downloads, logs, discos, cotações) passam para um ritmo de 2–15 min; o primeiro pedido da página acorda todos na hora.

> **Só quer o visual?** A pasta [`estetica/`](estetica/) tem o CSS do estilo telemetria separado, com uma página de
> exemplo e o guia de cores, fontes e componentes.

> **E o bonequinho?** É o Claudinho: 15 skins, roupas de clima e de data, gracinhas e falas com os números do
> painel, sincronizado entre todos os aparelhos. Guia em [`docs/CLAUDINHO.md`](docs/CLAUDINHO.md).
>
> ![Claudinho](docs/img/claudinho.gif)

## Quadros

| Quadro | De onde vem |
|---|---|
| ESTADO GERAL + radar | serviços fora do ar, backup do Proxmox em andamento |
| HOST | CPU, RAM, disco e rede do Proxmox (API, token só leitura); uptime; **energia** (potência pelo SMC do iMac, Tarifa Branca, custo do dia/mês e dos 3 últimos meses) |
| SÃO PAULO | trânsito (CET), metrô e CPTM, rodízio, feriados, clima (Open-Meteo) — `sp.py` |
| Serviços | lista `SERVICOS` checada a cada ciclo; disponibilidade de 30 dias vinda do Uptime Kuma |
| DISCOS | storages do Proxmox + temperatura SMART |
| INTERNET | últimas medições do Speedtest Tracker + uso de rede |
| FURIA · CS2 / CHAVE | próximos jogos e chaveamento (Liquipedia, com respeito ao limite de uso) + placar ao vivo (Cito API) |
| ASF / ORACLE ARM | contas do ArchiSteamFarm e jogos grátis; o caçador de VM ARM da Oracle |
| NOTÍCIAS / LOG | RSS (Tecnoblog, G1 SP); log do Proxmox, dos avisos do host e da mídia (24 h) |
| Aba ECONOMIA | cotações e gráficos (Yahoo Finance), pregões, juros e inflação (BCB) |
| Claudinho | o mascote no canto da tela; o clique vale para todos que estão com o painel aberto — [guia completo](docs/CLAUDINHO.md) |

## Como roda

```
navegador ──▶ :80  painel.py  ──▶ Proxmox API, Pi-hole, Jellyfin, Seerr, *arr, qBit, Liquipedia, Cito, Yahoo, BCB, RSS…
                     ▲  :8099 (X-Token)
host Proxmox ── cron 2 min ── host/homelab-painel-avisos.sh  (fim do log de avisos, status do caçador Oracle)
                            └ host/homelab-painel-extras.py  (dados de dentro de outros CTs: Kuma, Speedtest, Lucky,
                                                              ASF; energia do host)
```

O painel num container não enxerga o que está dentro dos outros CTs, então o **host** junta esses dados (só leitura,
bancos SQLite abertos com `mode=ro`) e faz POST para o painel com um token.

## Estrutura

```
app/painel.py         servidor: coletas, /api/tudo, /api/economia, /api/widget, recepção do host, Claudinho
app/sp.py             dados de São Paulo (trânsito, metrô, rodízio, feriados) e endpoints antigos
app/www/index.html    a página inteira (HTML + CSS + JS num arquivo)
app/www/widget.js     widget do iPhone (Scriptable)
app/www/interacoes.*  kit de interações do homelab (cópia da v1.1.2: abas, busca, esqueleto, inclinação)
host/                 scripts do host que alimentam o painel + o cron
docker-compose.yml    python:3.13-alpine com ./app montado (sem build)
estetica/             kit visual: telemetria.css + exemplo.html + guia (para copiar o estilo)
claudinho/            o mascote num arquivo só, para usar em outras páginas (docs/CLAUDINHO.md)
sincronizar.sh        traz para cá a versão em produção (CT207 + host); só lê
```

## Hospedar

Veja [docs/INSTALAR.md](docs/INSTALAR.md). Resumo: `cp .env.example .env`, ajustar os pontos de
[adaptação](docs/INSTALAR.md#adaptar-para-a-sua-casa) (IPs e lista de serviços estão no código) e `docker compose up -d`.

## Neste homelab

- CT207 `homepage` (10.0.77.38), `/opt/homepage` (compose de produção com `.env` + `painel.env`), container
  `homepage-sp`; **https://homepage.home** pelo Caddy do CT204.
- Scripts do host em `/usr/local/bin/homelab-painel-{avisos.sh,extras.py}`, cron `/etc/cron.d/homelab-painel`;
  energia por `homelab-energia.py` (host).
- Regras: a lista `SERVICOS` acompanha toda mudança de serviço do homelab; prints e testes visuais pelo **host**
  (Playwright), nunca dentro do CT207 (512 MB).
- Documentação: `/opt/homelab-memory/services/ct207-homepage.md`; estudo de caso no portfólio
  (`docs/casos/03-painel-telemetria.md`).

---
Projetado e operado por feartsOFC. O Claude Code ajudou na investigação e na manutenção.

Histórico de versões: [CHANGELOG.md](CHANGELOG.md).

## Testes

Sem rede, sem Discord e sem tocar no Proxmox: tudo com dados falsos e pastas temporárias.
Os testes das rotas sobem o servidor do painel em 127.0.0.1 numa porta livre.

```bash
python3 -m unittest discover -s tests -t .   # painel.py (coletores e rotas HTTP), sp.py, homelab-painel-extras.py, homelab-painel-avisos.sh
node --test tests/*.test.mjs                 # widget.js (Scriptable) e claudinho.js (Node 22, sem npm)
```

Bugs conhecidos que ainda não foram corrigidos ficam marcados como falha esperada (`expectedFailure` no Python,
`todo` no Node), com a explicação no próprio teste.
