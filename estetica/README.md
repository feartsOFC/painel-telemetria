# Estética "telemetria"

Kit para montar um painel com a mesma cara do Painel Telemetria, sem precisar do resto do projeto:
`telemetria.css` (tudo o que é visual) e `exemplo.html` (uma página de demonstração com dados de mentira).
Abra o `exemplo.html` direto no navegador.

![Página de exemplo](../docs/img/estetica-exemplo.png)

## Como usar

1. Copie `telemetria.css` para o seu projeto.
2. No `<head>`, carregue as fontes e o CSS:
   ```html
   <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
   <link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
   <link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,500..900&family=JetBrains+Mono:wght@400;500;700;800&display=swap" rel="stylesheet">
   <link rel="stylesheet" href="telemetria.css">
   ```
3. Monte a página com `<main class="hud">`, linhas `<section class="linha-quadros" style="--cols: 3">` e
   quadros `<div class="p">`. O `exemplo.html` tem um exemplo de cada componente para copiar.

## Paleta

| Token | Cor | Para quê |
|---|---|---|
| `--fundo` | `#0a0a0a` | página (com grade de 24 px a 2,5 % de branco) |
| `--celula` / `--celula-2` | `#0f0f0f` / `#141414` | quadro / item e hover dentro do quadro |
| `--linha` | `#262626` | bordas e divisórias |
| `--texto` | `#e8e6e1` | texto (branco "papel", nunca `#fff`) |
| `--apagado` | `#75726c` | rótulos, unidades, secundário |
| `--verde` | `#4af626` | no ar, ok, seleção, cursor |
| `--vermelho` | `#ff2a2a` | fora do ar, alerta, valor alto |
| `--amarelo` | `#ffd23f` | em andamento, atenção, backup |

## Tipografia

- **JetBrains Mono** em caixa alta com espaçamento largo (`.04em` no texto, `.16em` nos rótulos) para tudo o que é
  interface.
- **Archivo** condensada (`font-stretch: 62%`, peso 800–900) para números e títulos grandes; larga
  (`font-stretch: 125%`, peso 900) só para o nome no topo.
- Nomes próprios (serviços, arquivos) em Archivo 700 **sem** caixa alta; frases explicativas (`.nota`) também em
  caixa normal.
- Números sempre com `font-variant-numeric: tabular-nums` e a unidade menor e apagada (`42<small>%</small>`).

## Componentes

| Classe | O que é |
|---|---|
| `.p` | quadro com os cantos em colchete (`.sem-pad` para listas que vão até a borda) |
| `.rot` | rótulo do quadro: `<b>NOME</b><span>detalhe</span>`; `.alerta` / `.atencao` trocam a cor do ▮ |
| `.barra` | barra do topo com nome, info, abas, busca e relógio |
| `.abas`, `.bt`, `.busca` | abas e botões (selecionado = verde cheio), busca só com a linha de baixo |
| `.estado-titulo`, `.cursor`, `.radar` | o "TUDO / NO AR" gigante, cursor piscando e radar girando |
| `.num`, `.leg`, `.nota`, `.mini`, `.linha-info` | número grande, legenda, frase, bloco chave/valor, linha fina |
| `.anel` | medidor em anel (SVG); `style="--v: 42"` é a porcentagem; `.alto` fica vermelho |
| `.barrinha`, `.item`, `.trilha` | barra segmentada (`--cor`, ou `.medio`/`.cheio`), item com barra, trilha de checagens |
| `.svc` | linha de serviço com ponto pulsando; `.off` (fora) e `.bk` (manutenção) |
| `.selo`, `.chip`, `.ok`/`.ruim`/`.aviso` | selos de estado, chips e cores de texto |
| `.faisca`, `.eixo` | gráfico de linha em SVG com área suave e eixo |
| `.log`, `.vivo-ponto` | log com hora e linhas de aviso/erro; ponto "ao vivo" |
| `.chega`, `.tick` | entrada em cascata (`--i`) e número que muda |

## Regras que mantêm a cara

- **Cor só com significado.** Se não está ok, em alerta ou em andamento, é cinza.
- **Nada de vidro, degradê decorativo, sombra, cantos arredondados ou efeito de tubo (CRT).** A profundidade vem
  das bordas de 1 px e dos colchetes.
- **Barras segmentadas**, não lisas; **pontos quadrados**, não redondos (exceto no radar).
- **Movimento discreto e com função**: piscar quando algo está fora, pulsar quando está vivo. Tudo para com
  "reduzir movimento" do sistema.
- **Densidade**: fonte base 12 px, espaçamento de 10 px entre quadros; cabe muita coisa numa tela sem parecer
  apertado porque tudo se alinha à grade.

O painel de verdade (`app/www/index.html`) usa este mesmo CSS, mais os quadros específicos do homelab.
