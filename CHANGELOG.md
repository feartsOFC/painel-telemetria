# Changelog

Formato: [SemVer](https://semver.org/lang/pt-BR/). Mais nova em cima.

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
