# Claudinho — o mascote do painel

![Claudinho fazendo gracinhas](img/claudinho.gif)

O Claudinho é o bonequinho de pixel no canto inferior direito do painel. Ele muda de roupa conforme o clima e o
estado do homelab, faz gracinhas, comenta os números do painel e fica **sincronizado entre todos os aparelhos**:
quem está com o painel aberto no PC, no iPad e no iPhone vê a mesma roupa, a mesma gracinha e a mesma fala ao
mesmo tempo.

![Todas as skins](img/claudinho-skins.png)

## Onde fica

| O quê | Arquivo |
|---|---|
| Desenho (SVG), CSS e JavaScript | `app/www/index.html` — tudo num arquivo; o SVG está em `<div class="claudinho">` |
| Sincronia (skin escolhida e cliques) | `app/painel.py`, rota `/claudinho` (`GET` estado + relógio, `POST` evento) |
| Versão avulsa, para outras páginas | `claudinho/claudinho.js` (ver [Em outras páginas](#em-outras-páginas)) |

- O `index.html` é lido a cada acesso: mudou, recarregou, valeu.
- Mudanças no `painel.py` só valem depois de reiniciar o container (`docker restart homepage-sp`). O reinício
  zera a skin escolhida no clique.

## Qual roupa ele usa

A primeira regra que valer ganha:

1. `?skin=nome` na URL (só para testar, só naquele navegador)
2. **alerta**: algum serviço fora do ar → bombeiro, treme e acorda mesmo de noite
3. **backup**: backup do Proxmox em andamento → capacete de obra e barra de progresso
4. **data especial**: halloween (25–31/10), natal (1–26/12), ano novo (31/12–1/1), festa junina (junho)
5. **escolhida no clique**: vale para todos até o fim do dia
6. **roupa do clima**: sol (camisa havaiana e óculos), frio (gorro e cachecol), chuva/tempestade (guarda-chuva),
   neblina, noite (touca, e ele dorme)
7. **skin do dia**: uma das comuns, em rodízio pela data

### Skins comuns (rodízio do dia e ordem do clique)

| id | balão | o que tem |
|---|---|---|
| `hacker` | HACKER | capuz e visor verde com varredura; bits caindo |
| `astronauta` | ASTRONAUTA | capacete de vidro com antena; planeta e estrelas |
| `chef` | CHEF | chapéu de cozinheiro e bigode |
| `pirata` | PIRATA | chapéu, tapa-olho e brinco |
| `cowboy` | COWBOY | chapéu de couro e lenço vermelho |
| `mago` | MAGO | chapéu roxo com estrelas e barba |
| `dj` | DJ | fone vermelho, balança no ritmo; notas musicais |
| `rei` | REI | coroa com pedras e capa |
| `ninja` | NINJA | faixa vermelha esvoaçante e máscara |
| `mib` | MIB | terno, gravata e óculos escuros; gracinha própria `flash` (neuralizador) |
| `mj` | REI DO POP | fedora, luva de brilhantes, meia branca e mocassim; moonwalk |
| `ryu` | RYU | faixa vermelha, quimono e luvas; hadouken, shoryuken, tatsumaki |
| `juice` | 999 | dreads, correntes com pingente 999; freestyle |
| `senna` | SENNA | capacete amarelo com as faixas verde e azul, macacão sem patrocínio; carrinho de F1 cruza a tela |
| `prateado` | FREDDIE PRATEADO | corpo todo prata, bigode, sunga branca; "Ê-ÔÔÔ!" e dança da varejeira |

O clique avança na ordem da tabela (sem fantasia → hacker → … → prateado → sem fantasia). Durante alerta, backup
ou data especial ele não troca ("AGORA NÃO DÁ").

## Gracinhas

Uma a cada 21 ± 9 s (se não estiver dormindo): pulo, olha, vira, estica, dança, café, pião (→ tonto), espirro,
tropeço, soneca (→ susto), moonwalk, careta, pum, assobia, impaciente, selfie.

- Só como emenda ou de uma skin: `tonto`, `susto`, `bravo` (5 cliques em 2,5 s), `flash` (MIB), `ponta` (MJ),
  `hadouken`/`shoryuken`/`tatsumaki` (Ryu), `freestyle`/`corrente` (999), `acelera`/`bandeira` (Senna),
  `eo`/`varejeira`/`fugiu`/`opera`/`ofusca` (Prateado).
- Com uma skin que tem gracinhas próprias, 60% das vezes sai uma delas (90% se a música tocando no bot de música
  combinar: Juice WRLD para o 999, Queen para o Prateado).
- Confete quando tudo volta ao ar.

## Falas

Uma a cada 50 s, 7 s depois da atualização dos dados, para todos lerem os mesmos números. Mistura frases da
skin, do clima e frases com números do painel: uptime, CPU, RAM, DNS, temperatura, consumo em W e custo da luz,
serviços no ar, o pior 30D, o CT que mais puxa rede, Speedtest, o que está baixando, a música tocando, os jogos
grátis do dia, disco acima de 80%. De noite ele fala dormindo ("ZZZ...").

- **Economia**: com a aba ECONOMIA ele fala de dólar, Ibovespa, S&P, bitcoin, Selic, IPCA e CDI
  (`frasesEco()`), e cada skin tem 2–4 falas próprias de mercado (`frasesEcoSkin()`).
- Em `ACOES`, `f` e `f2` podem ser uma **função** que monta as falas com os números na hora.
- Balão sem quebra de linha: falas com até ~40 caracteres.

### Pimenta

Há um bloco de humor +18 e humor negro (`PIMENTA`, `PIMENTA_CLIMA`) somado às listas normais, e um bloco
separado `NEGRO_REAIS` com piadas sobre as pessoas reais das skins. Estão separados de propósito para sair fácil:
quem não quiser apaga o bloco e as linhas que o somam.

## Reações aos dados

- **Download terminou** (saiu da fila do Sonarr/Radarr): confete, pulo e "CHEGOU: NOME" — em todos os aparelhos.
- **Calor**: CPU do host > 70% ou algum disco > 80% → ele sua.
- **Mercado**: pregão abriu ("PLIM!") ou fechou, dólar ±1%, Ibovespa ±1,5%.

## Sincronia entre aparelhos

- Tudo que é sorteado usa a mesma semente por janela de tempo (`noRitmo` + `semente`, sem `Math.random`), então
  todos os navegadores sorteiam igual.
- O relógio de cada aparelho é corrigido pelo `agora` que o `GET /claudinho` devolve (consultado a cada 3 s).
- Clique numa skin ou "bravo" vira `POST /claudinho` → evento numerado que todos repetem. A skin escolhida fica
  só na memória do `painel.py`.
- Ficam só no aparelho: o "EI!" do mouse por cima, os olhos seguindo o mouse e o "bom dia" ao abrir.

**Cuidado ao testar:** um `POST /claudinho` aparece para todo mundo. Para testar só no seu navegador, use a URL:

| URL | efeito |
|---|---|
| `/?skin=mj` | força uma skin (qualquer id, inclusive `alerta`, `backup`, `natal`…) |
| `/?clima=chuva` | força o clima (`sol`, `chuva`, `tempestade`, `nublado`, `neblina`, `frio`, `noite`) |
| `/?skin=mib&flash` | dispara o neuralizador 3 s depois de abrir |

## Como criar uma skin nova

Tudo no `index.html`, mais uma linha no `painel.py`:

1. **SVG**: um `<g class="sk sk-nome">` dentro de `<g class="corpo">` (o corpo vai de x 2–10, y 0–5; braço parado
   x 0–2, y 2–4; pernas em x 2, 4, 7, 9, y 5–7). Enfeites em volta (notas, estrelas) num segundo `<g>` fora do corpo.
2. **CSS**: acrescentar `.claudinho[data-skin="nome"] .sk-nome` na lista de seletores das skins.
3. **JS**: nome no balão em `SKINS`, o id em `COMUNS` (rodízio e clique), em `BAIXAS` se o chapéu for baixo, e
   frases em `FRASES_SKIN`.
4. **painel.py**: o id em `SKINS_CLIQUE` e reiniciar o container, senão o clique nessa skin só vale no navegador
   de quem clicou.
5. Conferir com `?skin=nome` e `?skin=nome&clima=chuva`. Preto puro some no fundo: usar grafite (`#24262c`).

### Gracinha própria de uma skin

- Peças que só aparecem na gracinha ficam **fora** do `<g class="sk ...">`, dentro de `.corpo`, escondidas por
  padrão e mostradas com `.claudinho.acao-NOME .peça { display: ... }`.
- Efeito que atravessa a tela (bola do hadouken, carrinho de F1) é um `<span>` com `position: absolute` dentro de
  `.claudinho`, animado com `translateX(-110vw)`.
- A gracinha entra em `ACOES` (duração `t`, falas `f`, `quando`, `f2`), em `SO_EMENDA` e ganha um viés em
  `gracinha()`.
- Recolorir o corpo todo: `.claudinho[data-skin="nome"] .pele { fill: ... }`.

### Skins de pessoas reais

Em 8 × 5 pixels a semelhança vem de 2 ou 3 traços certos: pesquisar o visual antes de desenhar. Nada de marca de
patrocinador. Para comparar, print com `deviceScaleFactor: 4` recortando só o `svg`.

## Em outras páginas

`claudinho/claudinho.js` é o Claudinho num arquivo só (IIFE com o CSS e o SVG do painel embutidos), para usar
em qualquer página:

```html
<script>window.CLAUDINHO_MODO = "wake";</script>
<script src="claudinho.js" defer></script>
```

- Sem `CLAUDINHO_MODO` ele só desenha o boneco; a página dá a personalidade. Ganchos opcionais:
  `window.CLAUDINHO_SKIN()`, `window.CLAUDINHO_CLIMA()`, `window.CLAUDINHO_TEXTO(t)`.
- `CLAUDINHO_MODO = "wake"` é a personalidade do [wake-center](https://github.com/feartsOFC/wake-center): lê
  `GET /api/status` a cada 12 s, comenta quando um PC liga ou desliga, passeia pela tela e faz gracinhas. A skin
  vem do painel por `GET /claudinho` (no wake-center, um proxy para o painel) e o clique faz `POST /claudinho`.
- Respeita `prefers-reduced-motion` e some em telas pequenas.
- O arquivo é gerado a partir do `index.html` do painel. Ao mudar o desenho no painel, gerar de novo.

## Histórico

| Data | Mudança |
|---|---|
| 16/10/2026 | Nasce o "mini Claude" de pixels: acena, pisca e fala ao abrir. |
| 17/10/2026 | Ganha o nome, skins (comuns, do dia, datas, alerta e backup), 20 gracinhas, olhos que seguem o mouse, falas com números e sincronia entre aparelhos. |
| 19/10/2026 | Skins Rei do Pop, Ryu, 999 e Senna; comemora download concluído e sua com disco cheio. |
| 23/10/2026 | Skin Freddie Prateado; blocos de pimenta e humor negro. |
| 24/10/2026 | Chega ao Wake Center pelo `claudinho.js`, com personalidade própria. |
| 27/10/2026 | Falas e reações de economia. |
| 02/11/2026 | Ganchos no `claudinho.js` para outras páginas darem a personalidade (usados num painel de teste, apagado em 18/11). |
| 29/11/2026 | Documentação, `claudinho.js` e imagens no repositório. |
