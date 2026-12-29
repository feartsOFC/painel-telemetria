# Changelog

Formato: [SemVer](https://semver.org/lang/pt-BR/). Mais nova em cima.

## [1.5.3] — 29/12/2026

### Corrigido
- Faixa LOG parada em eventos antigos, e um e-mail do cron a cada 2 minutos, depois de uma queda de energia: bytes nulos
  no log de avisos faziam o `grep` do `homelab-painel-avisos.sh` tratar o arquivo como binário. Agora eles são ignorados.

## [1.5.2] — 19/12/2026

### Novo
- Card **MDM** (gerenciador de celulares, `mdm.home`) no grupo Infraestrutura da lista de serviços.

## [1.5.1] — 19/12/2026

### Mudou
- Cópia do kit de interações do homelab atualizada para a **v1.1.2** (`app/www/interacoes.*`): o kit não mexe mais no
  `position` da página (usa `:where()`), e o botão de progresso mantém a largura. No painel não muda nada visível — é
  para ficar na mesma versão das outras páginas.

## [1.5.0] — 18/12/2026

### Novo
- **Kit de interações do homelab v1.1.1** (cópia em `app/www/interacoes.js` e `interacoes.css`, servida pelo próprio
  painel em `/www/`, para o repositório funcionar fora do homelab). O CSS é lido por `fetch` e entra antes do estilo da
  página, porque o `/www/` do `painel.py` não serve `.css` com o tipo `text/css`. Aplicado só onde o elemento já existia:
  - **Abas PAINEL | ECONOMIA** e **1D / 1M / 1A** dos gráficos: o fundo do item ativo virou uma marca que desliza até o
    item clicado (cantos retos, como o resto do painel).
  - **Busca no Google**: fechada fica só o `>`; abre no clique ou com a tecla `/`, Esc fecha, Enter busca como antes. A
    coluna da barra tem a largura da busca aberta, então o relógio não se mexe.
  - **Primeiro carregamento**: os quadros (host, discos, internet, FURIA, ASF, chave, serviços e os da economia) mostram
    um esqueleto no formato do conteúdo até chegar o `/api/tudo` (ou o `/api/economia`); o conteúdo entra no lugar dele.
    As atualizações seguintes continuam trocando só o que mudou, sem esqueleto e sem piscar.
  - **Serviços**: as linhas inclinam de leve conforme a velocidade da rolagem (PC e iPhone em pé, onde a página rola).
  - **⟳ AUTO / ❚❚ PARADO** (iPhone deitado): o botão dá uma amassada ao trocar.
- Com "reduzir movimento" ligado no aparelho, as animações do kit ficam desligadas.

### Mudou
- 1D/1M/1A são montados uma vez e depois só trocam o estado (antes, o HTML era reescrito a cada desenho).

### Testes
- Python: 169 → 170 (o kit é servido em `/www/` e a página aponta para a versão certa).

## [1.4.2] — 17/12/2026

### Mudou
- Card novo "Celular" no grupo "Bots e páginas": página estática com os testes do suporte remoto ao celular
  (`celular.home`, também por IP em `/celular/`).

## [1.4.1] — 15/12/2026

### Mudou
- Uma leitura só da lista de CTs/VMs do Proxmox (`cluster/resources`) a cada ~30 s: os números do host e o quadro de
  rede pediam a mesma lista separados. Com a página aberta, 4 → 2 pedidos por minuto ao Proxmox (medido no pveproxy
  com uma cópia de teste); o `?type=vm` deixou de ser pedido. O "CT que mais usa a rede" passa a usar a hora da
  leitura (que pode ter vindo dos números há alguns segundos) e não divide por zero se a mesma leitura vier duas vezes.
- O Minerva é checado no máximo uma vez por minuto (antes, a cada ciclo de 30 s): o `/api/saude` dele soma o índice
  de arquivos. Entre uma checagem e outra vale o último resultado, sem contar a falha duas vezes.
- `docker-compose.yml`: healthcheck no `/saude` da porta 8099 (só diz se o processo está de pé).

### Testes
- Python: 164 → 169 (cache compartilhado, validade e erro; rede sem divisão por zero; Minerva 1 vez por minuto).

## [1.4.0] — 14/12/2026

### Novo
- **Modo ocioso**: com a página fechada há 10 min (nenhum `/api/tudo` ou `/api/economia`), os coletores da rede local
  vão para um ritmo mais lento — serviços e rede 30 s → 2 min, downloads 20 s → 2 min, logs do Proxmox 1 → 5 min,
  mídia 2 → 10 min, discos/SMART 5 → 15 min, cotações 5 → 15 min. O primeiro pedido da página acorda todos na hora
  (dado novo em ~10 s; a página pega na consulta seguinte). O widget do iPhone não acorda nada: lê o último dado
  guardado. Medido no CT207: 78 → 23 conexões por minuto para os serviços da casa sem ninguém olhando (−70%).
  Notícias, clima, FURIA e indicadores continuam no ritmo de antes.

### Mudou
- `sincronizar.sh` não traz cópias de segurança `*.bak-*` da produção.

## [1.3.5] — 08/12/2026

### Novo
- Mais testes (o código do programa não mudou), todos sem rede e com respostas falsas. Python: 51 → 160 testes;
  cobertura de linhas medida com `trace`: `painel.py` 25% → 98%, `sp.py` 24% → 99%, `homelab-painel-extras.py`
  88% → 100% (o que falta é só o bloco `if __name__ == "__main__"`, que abre as portas 8080/8099 e fica rodando).
  - `tests/test_painel_coletores.py` (68): `pedir` (gzip, JSON inválido, resposta vazia, HTTP 4xx/5xx, timeout),
    `checar` (4xx conta como no ar, 5xx/timeout como fora), token do Proxmox, sessão do Pi-hole e cookie do
    qBittorrent (login uma vez, relogar só no 401/403, outros erros não relogam), os números dos 10 serviços em
    paralelo (ordem fixa, um fora não derruba os outros), situação ok/soluço/fora/backup, logs do Proxmox, Jellyfin e
    qBittorrent, discos e SMART (SATA e NVMe), filas do Sonarr/Radarr, notícias, clima, uso de rede, aba ECONOMIA
    (Yahoo, pregão aberto/feriado, histórico, indicadores do BC fora de ordem), FURIA (jogos e chave da Liquipedia,
    placar ao vivo da Cito do lado certo, sem chave/sem jogo não gasta pedido) e `em_loop` seguindo depois de erro.
  - `tests/test_painel_http.py` (16): o servidor de verdade em 127.0.0.1 — `/api/tudo`, `/api/widget`,
    `/api/economia`, `/claudinho` (GET/POST), POST do host com token certo, errado ou sem token, página, ícones,
    `/www/` e as rotas antigas do `sp.py`. Caminhos que tentam sair de `www/` (`../`, `%2e%2e`, barra invertida,
    caminho absoluto, link simbólico para fora, subpasta) dão 404 sem conteúdo.
  - `tests/test_sp.py` (25): Páscoa (2019, 2024–2027, 2038), feriados da BrasilAPI + os de SP (Corpus Christi =
    Páscoa + 60), trânsito da CET e metrô com HTML mínimo, rodízio por final de placa × dia da semana e horário,
    fim de semana e feriado sem rodízio, próximo rodízio pulando feriado, próximo feriado, o ciclo de 5 min com uma
    fonte fora, `/saude` e o `Handler`.
- Nenhum bug novo achado nesta rodada.

## [1.3.4] — 08/12/2026

### Corrigido
- Quadro ORACLE ARM: numa instalação nova, sem `/var/log/homelab-avisos.log`, `homelab-painel-avisos.sh` saía antes
  de mandar o status do caçador Oracle e o quadro ficava vazio. Agora só a parte da faixa LOG é pulada.
- ASF: uma licença gravada no mesmo segundo da leitura anterior era contada duas vezes em "licenças hoje". O estado
  no CT200 guarda quantas licenças daquele segundo já contaram (`no_corte`); as gravadas depois, no mesmo segundo,
  continuam contando.
- Coleta dos extras: um cache em `/var/lib/homelab-painel/extras-cache.json` que é JSON válido mas fora do formato
  (lista, `null`, entrada que não é objeto) derrubava a coleta e o painel ficava sem Kuma/Speedtest/Lucky/ASF.
  Agora é ignorado, como o cache corrompido.
- Widget do iPhone na tela bloqueada: se a resposta viesse sem `host` ou `internet`, o widget dava erro; agora
  mostra "—" no lugar do número. Para valer no iPhone, cole de novo o `widget.js` no Scriptable.
- Os 4 testes que estavam como falha esperada na v1.3.3 passam de verdade (mais um teste: licença nova no mesmo
  segundo do corte ainda conta).

## [1.3.3] — 08/12/2026

### Novo
- Testes para o que ainda não tinha (o código do programa não mudou):
  - `tests/test_extras.py` (26): `homelab-painel-extras.py` — filtro do que vem dos CTs (tipos, tamanhos, chaves
    extras), `lxc-attach` e `homelab-energia.py` com falha/timeout, cache do Kuma (30 min) e do Speedtest (10 min),
    consultas em paralelo, e os trechos que rodam dentro dos CTs (Kuma, Speedtest, Lucky, ASF) contra bancos SQLite
    temporários; o script inteiro como o cron roda, com POST e token falsos.
  - `tests/test_avisos.py` (6): `homelab-painel-avisos.sh` com curl/lxc falsos — só linhas com data, as últimas 60,
    token, Oracle a cada 6 min ou com `ORACLE_AGORA=1`, CT parado não envia.
  - `tests/widget.test.mjs` (17): widget do Scriptable num `vm` do Node — barras, cores dos discos, os 3 tamanhos e a
    tela bloqueada, sem sinal, dados faltando.
  - `tests/claudinho.test.mjs` (27): datas especiais, noite, rodízio diário, sincronia de skin com o painel, clique,
    falas do Wake Center (PC ligou/desligou), passeio e resize; CSS cobre toda skin e gracinha; skins iguais às do
    painel.
- Testes JS: `node --test tests/*.test.mjs` (Node 22, sem dependências).

### Observação
Bugs achados pelos testes e ainda **não corrigidos** (marcados como falha esperada):
- `homelab-painel-avisos.sh`: sem `/var/log/homelab-avisos.log` o script sai antes da parte da Oracle, e o quadro
  ORACLE ARM não recebe nada (instalação nova).
- `homelab-painel-extras.py`: `licencas_hoje` do ASF conta de novo uma linha gravada no mesmo segundo da leitura
  anterior; cache que é JSON válido mas não é objeto derruba a coleta.
- `widget.js`: na tela bloqueada, JSON sem `host` ou `internet` quebra o widget (hoje o painel sempre manda os dois).

## [1.3.2] — 05/12/2026

### Mudou
- Faixa LOG: as linhas da varredura mensal de novidades do Claude (`claude-novidades`, homelab-scripts v1.5.0)
  aparecem com a etiqueta CLAUDE, e não com o prefixo cru.

## [1.3.1] — 02/12/2026

### Novo
- `tests/`: 18 testes de unidade sem rede (`python3 -m unittest discover -s tests -t .`): etiquetas da faixa LOG
  (inclusive o formato antigo `[copia-windows]` e o ruído de cooldown), todo prefixo de log dos scripts do host com
  etiqueta, tetos da Cito (dia, mês, virada) e a conta sobrevivendo ao reinício, um re-login por vez, leitura do status
  da Oracle e dos extras, lista de serviços.

## [1.3.0] — 02/12/2026

### Mudou
- Faixa LOG: os avisos do host aparecem com a etiqueta de quem avisou (REDE, CLAUDE, CÓPIA, MINERVA, BACKUP,
  DOWNLOAD) e sem o prefixo cru; "em cooldown, ignorado" e "já há um diagnóstico rodando" não viram mais evento;
  linhas com "falhou" contam como alerta.
- ASF: "grátis hoje" conta jogos **distintos** (antes, 35 contas pegando o mesmo jogo contavam 35); as licenças
  (conta × jogo) vêm à parte em `licencas_hoje`. O log do ASF é lido só a partir de onde parou, não o dia inteiro a
  cada 2 min.
- Placar ao vivo (Cito): 1 pedido a cada 2 min durante o jogo, teto de 120 por dia **e 470 por mês** (plano grátis =
  500/mês), com a conta guardada em `/dados/cito.json` — reiniciar o container não zera mais. Precisa do volume
  `./dados:/dados` no `docker-compose.yml`.
- Os ~10 números dos serviços (Proxmox, Pi-hole, Kuma, Jellyfin, *arr, qBit) são buscados em paralelo: um serviço
  travado não atrasa mais os outros.

### Corrigido
- `sp.py` ainda baixava o dólar da AwesomeAPI, que não aparece mais em lugar nenhum; se essa API caísse, o `/saude`
  acusava "extras" atrasado e o Uptime Kuma marcava o painel como fora. Saiu.
- Dois re-logins ao mesmo tempo no Pi-hole/qBit (threads de números e mídia) abriam sessões a mais; agora um por vez.

## [1.2.1] — 02/12/2026

### Mudou
- A página para de consultar o servidor enquanto está em segundo plano (aba escondida, app minimizado, tela do
  iPhone/iPad apagada) e atualiza tudo na hora em que volta — menos bateria e menos pedidos.
- Ícones, manifest e `widget.js` ficam 1 dia no cache do navegador (a página e a API continuam sem cache).
- Host: `homelab-painel-extras.py` consulta os CTs ao mesmo tempo e com `lxc-attach` (o `pct exec` gastava ~0,8 s
  de CPU por chamada); Kuma 30 dias e Speedtest só são relidos a cada 30 e 10 min (cache em
  `/var/lib/homelab-painel/`). Rodada: 9 s / 3 s de CPU → 5 s / 0,3 s.
- Host: o status da Oracle (`homelab-painel-avisos.sh`) vai a cada 6 min em vez de 2.

## [1.2.0] — 30/11/2026

### Mudou
- Trocar PAINEL ↔ ECONOMIA (e as telas do iPhone deitado) não deixa mais a tela vazia nem repete a animação de abertura: os quadros que aparecem sobem em cascata curta e os gráficos se desenham da esquerda para a direita. A animação de abertura ("liga") roda só ao carregar a página.
- Radar: cada ponto acende (cresce e brilha) quando a varredura passa por ele e vai apagando até a próxima volta; serviço fora do ar continua piscando em vermelho.
- Glitch: não sacode mais a página inteira; ficam o título dividido em cores e o ruído.
 — 29/11/2026

### Novo
- Guia do Claudinho (`docs/CLAUDINHO.md`): skins, ordem das roupas, gracinhas, falas, sincronia entre aparelhos, como criar uma skin e como usá-lo em outras páginas.
- `claudinho/claudinho.js`: o mascote num arquivo só (o mesmo usado pelo wake-center), agora no repositório e no `sincronizar.sh`.
- Imagens: todas as skins e um GIF das gracinhas no README e no guia.

## [1.0.0] — 29/11/2026
Primeira versão marcada; é o que roda em produção hoje.

### Novo
- Kit da estética "telemetria" em `estetica/` (CSS, página de exemplo e guia).
- README com a aba Economia e as telas do iPhone.
- Painel do `homepage.home`: host, serviços, discos, internet, São Paulo, notícias, FURIA no CS2, aba Economia, carrossel de 4 telas no iPhone e widget do Scriptable (26/11).
