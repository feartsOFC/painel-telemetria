# Changelog

Formato: [SemVer](https://semver.org/lang/pt-BR/). Mais nova em cima.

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
