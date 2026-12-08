// Testes do app/www/widget.js (widget do iPhone no Scriptable), sem rede e sem iPhone.
//
//     node --test tests/*.test.mjs
//
// O widget.js é um script do Scriptable (await no topo, APIs globais Color/Font/Request/ListWidget/config/Script) e
// não exporta nada. Aqui ele roda num contexto `vm` do Node com essas APIs falsas: o Request devolve o JSON do
// teste, ListWidget/stack só guardam a árvore de textos, e no fim o script entrega o widget em Script.setWidget.
// Para testar as funções pequenas (barra, corPct), o texto do arquivo ganha uma linha no fim que as expõe —
// o arquivo em si não muda.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const FONTE = readFileSync(new URL("../app/www/widget.js", import.meta.url), "utf8");

class Color {
  constructor(hex) { this.hex = hex; }
  static white() { return new Color("#ffffff"); }
}
const Font = {
  boldMonospacedSystemFont: (t) => ({ t, peso: "bold" }),
  mediumMonospacedSystemFont: (t) => ({ t, peso: "medium" }),
  regularMonospacedSystemFont: (t) => ({ t, peso: "regular" }),
};

class Pilha {
  constructor() { this.filhos = []; this.vertical = false; }
  addText(t) { const x = { tipo: "texto", text: t }; this.filhos.push(x); return x; }
  addStack() { const p = new Pilha(); this.filhos.push(p); return p; }
  addSpacer(n) { this.filhos.push({ tipo: "espaco", n }); }
  layoutVertically() { this.vertical = true; }
  centerAlignContent() {}
}
class ListWidget extends Pilha {
  setPadding(...p) { this.padding = p; }
  async presentLarge() { this.apresentado = true; }
}

// todos os textos do widget, em ordem; cada pilha horizontal vira uma linha só
function linhas(p, saida = []) {
  for (const f of p.filhos) {
    if (f.tipo === "texto") saida.push(f.text);
    else if (f instanceof Pilha) {
      if (f.vertical) linhas(f, saida);
      else {
        const sub = [];
        for (const g of f.filhos) {
          if (g.tipo === "texto") sub.push(g.text);
          else if (g instanceof Pilha) { if (sub.length) { saida.push(sub.join("")); sub.length = 0; } linhas(g, saida); }
        }
        if (sub.length) saida.push(sub.join(""));
      }
    }
  }
  return saida;
}
function textos(p, saida = []) {
  for (const f of p.filhos) {
    if (f.tipo === "texto") saida.push(f);
    else if (f instanceof Pilha) textos(f, saida);
  }
  return saida;
}

async function rodar({ familia = "large", dados = DADOS, erro = null, noWidget = true } = {}) {
  const reg = { pedidos: [] };
  class Request {
    constructor(url) { this.url = url; reg.pedidos.push(this); }
    async loadJSON() { if (erro) throw erro; return structuredClone(dados); }
  }
  const ctx = vm.createContext({
    Color, Font, Request, ListWidget, structuredClone,
    config: { widgetFamily: familia, runsInWidget: noWidget },
    Script: { setWidget: (w) => { reg.widget = w; }, complete: () => { reg.completo = true; } },
  });
  const codigo = `(async () => {\n${FONTE}\nglobalThis.__teste = { barra, corPct, COR, widget };\n})()`;
  await vm.runInContext(codigo, ctx, { filename: "widget.js" });
  reg.t = ctx.__teste;
  reg.linhas = reg.t ? linhas(reg.t.widget) : [];
  return reg;
}

const DADOS = {
  agora: "13:45", fora: [], total: 30, backup: false,
  host: { cpu: 12, mem: 61, cts: 11, cts_total: 12 },
  discos: [{ nome: "local-lvm", pct: 4 }, { nome: "ssd", pct: 72 }, { nome: "hd-grande", pct: 91 }],
  downloads: [{ nome: "Filme A", pct: 41.6 }, { nome: "Serie B", pct: 0 }, { nome: "Jogo C", pct: 99.5 }, { nome: "D", pct: 5 }],
  internet: { down: 480, up: 290, ping: 9.5 },
  lucky: { conectado: true, pausado: false, titulo: "Musica", artista: "Banda" },
  asf: { online: 30, ativas: 35, gratis_hoje: 2 },
  oracle: { estado: "tentando", tentativas: 1234 },
};

test("barra de texto: arredonda, limita 0–100 e mantém o tamanho", async () => {
  const { t } = await rodar();
  assert.equal(t.barra(50), "▮▮▮▮▮▮▯▯▯▯▯▯");
  assert.equal(t.barra(0), "▯".repeat(12));
  assert.equal(t.barra(100), "▮".repeat(12));
  assert.equal(t.barra(150), "▮".repeat(12));
  assert.equal(t.barra(-20), "▯".repeat(12));
  assert.equal(t.barra(4, 10), "▯".repeat(10));   // 0,4 → 0
  assert.equal(t.barra(5, 10), "▮" + "▯".repeat(9)); // 0,5 → 1
  for (let p = 0; p <= 100; p += 7) assert.equal(t.barra(p, 10).length, 10);
});

test("cor do disco: verde < 70, amarelo 70–84, vermelho ≥ 85", async () => {
  const { t } = await rodar();
  assert.equal(t.corPct(0), t.COR.verde);
  assert.equal(t.corPct(69.9), t.COR.verde);
  assert.equal(t.corPct(70), t.COR.amarelo);
  assert.equal(t.corPct(84.9), t.COR.amarelo);
  assert.equal(t.corPct(85), t.COR.vermelho);
  assert.equal(t.corPct(100), t.COR.vermelho);
});

test("pede a API do painel com timeout e entrega o widget", async () => {
  const r = await rodar();
  assert.equal(r.pedidos.length, 1);
  assert.equal(r.pedidos[0].url, "http://10.0.77.38/api/widget");
  assert.equal(r.pedidos[0].timeoutInterval, 8);
  assert.equal(r.widget, r.t.widget);
  assert.equal(r.widget.url, "https://homepage.home");
  assert.ok(r.completo);
  const daqui5 = r.widget.refreshAfterDate.getTime() - Date.now();
  assert.ok(daqui5 > 4 * 60e3 && daqui5 <= 5 * 60e3);
});

test("fora do widget (abrindo no app) mostra a prévia grande", async () => {
  const r = await rodar({ noWidget: false });
  assert.equal(r.widget, undefined);
  assert.ok(r.t.widget.apresentado);
});

test("grande: tudo no ar", async () => {
  const { linhas: l } = await rodar();
  assert.deepEqual(l.slice(0, 5), ["▮ HOMELAB13:45", "TUDO NO AR", "30 serviços respondem", "CPU 12%  RAM 61%  CT 11/12", "NET ↓480 ↑290 9,5ms"]);
  assert.ok(l.includes("DISCOS") && l.includes("BAIXANDO") && l.includes("LUCKY · ASF · ORACLE"));
  assert.ok(l.includes("local-lv▯▯▯▯▯▯▯▯▯▯  4%"));          // nome cortado em 8, % com 2 casas
  assert.ok(l.includes("hd-grand▮▮▮▮▮▮▮▮▮▯ 91%"));
  // 3 downloads no máximo; 0% = "fila"
  assert.ok(l.includes("Filme A42%") && l.includes("Serie Bfila") && l.includes("Jogo C100%"));
  assert.ok(!l.some((x) => x.startsWith("D5")));
  assert.ok(l.includes("♪ Musica · Banda"));
  assert.ok(l.includes("ASF 30/35 online · 2 grátis hoje"));
  assert.ok(l.includes("ORACLE TENTANDO · 1234 tentativas"));
});

test("grande: cores dos discos e do estado", async () => {
  const { t } = await rodar();
  const tx = textos(t.widget);
  const cor = (txt) => tx.find((x) => x.text === txt).textColor;
  assert.equal(cor("TUDO NO AR"), t.COR.verde);
  assert.equal(cor("▯".repeat(10)), t.COR.verde);              // 4%
  assert.equal(cor("▮▮▮▮▮▮▮▯▯▯"), t.COR.amarelo);              // 72%
  assert.equal(cor("▮▮▮▮▮▮▮▮▮▯"), t.COR.vermelho);             // 91%
  for (const x of tx) { assert.equal(x.lineLimit, 1); assert.equal(x.minimumScaleFactor, 0.6); }
});

test("serviços fora: vermelho, contagem e só os 3 primeiros nomes", async () => {
  const { t, linhas: l } = await rodar({ dados: { ...DADOS, fora: ["A", "B", "C", "D"] } });
  assert.equal(l[1], "4 FORA");
  assert.equal(l[2], "A, B, C");
  assert.equal(textos(t.widget)[2].textColor, t.COR.vermelho);
});

test("backup em andamento: amarelo", async () => {
  const { t, linhas: l } = await rodar({ dados: { ...DADOS, backup: true } });
  assert.equal(l[1], "BACKUP");
  assert.equal(textos(t.widget).find((x) => x.text === "BACKUP").textColor, t.COR.amarelo);
});

test("dados faltando não quebram o grande", async () => {
  const { linhas: l } = await rodar({ dados: { agora: "01:00", total: 0 } });
  assert.ok(l.includes("CPU —%  RAM —%  CT —/—"));
  assert.ok(l.includes("NET —"));
  assert.ok(l.includes("nada baixando"));
  assert.ok(!l.some((x) => x.startsWith("ASF") || x.startsWith("ORACLE") || x.startsWith("♪")));
});

test("Lucky pausado ou desconectado: ■ e cinza", async () => {
  for (const lucky of [{ conectado: true, pausado: true, titulo: "T" }, { conectado: false, titulo: "T", artista: "A" }]) {
    const { t, linhas: l } = await rodar({ dados: { ...DADOS, lucky } });
    const linha = l.find((x) => x.startsWith("■"));
    assert.ok(linha, JSON.stringify(lucky));
    assert.equal(textos(t.widget).find((x) => x.text === linha).textColor, t.COR.apagado);
  }
});

test("Oracle sem tentativas não mostra contagem", async () => {
  const { linhas: l } = await rodar({ dados: { ...DADOS, oracle: { estado: "criada", tentativas: 0 } } });
  assert.ok(l.includes("ORACLE CRIADA"));
});

test("sem sinal (fora de casa sem Tailscale)", async () => {
  const { linhas: l } = await rodar({ erro: new Error("timeout") });
  assert.deepEqual(l, ["▮ HOMELAB--:--", "SEM SINAL", "Fora de casa? Ligue o Tailscale."]);
  for (const familia of ["accessoryInline", "accessoryCircular", "accessoryRectangular"]) {
    const r = await rodar({ familia, erro: new Error("x") });
    assert.deepEqual(r.linhas, ["HOMELAB: sem sinal"], familia);
  }
});

test("pequeno: estado, host e rede, sem discos", async () => {
  const { linhas: l } = await rodar({ familia: "small" });
  assert.deepEqual(l, ["▮ HOMELAB13:45", "TUDO NO AR", "30 serviços respondem", "CPU 12%  RAM 61%  CT 11/12", "NET ↓480 ↑290 9,5ms"]);
});

test("médio: duas colunas, discos e só 1 download", async () => {
  const { linhas: l } = await rodar({ familia: "medium" });
  assert.ok(l.includes("DISCOS") && l.includes("BAIXANDO"));
  assert.ok(l.includes("Filme A42%"));
  assert.ok(!l.some((x) => x.startsWith("Jogo C")));
  assert.ok(!l.includes("LUCKY · ASF · ORACLE"));
});

test("família desconhecida/ausente cai no grande", async () => {
  for (const familia of [null, "extraLarge"]) {
    const { linhas: l } = await rodar({ familia });
    assert.ok(l.includes("LUCKY · ASF · ORACLE"), String(familia));
  }
});

test("tela bloqueada: inline, circular e retangular", async () => {
  assert.deepEqual((await rodar({ familia: "accessoryInline" })).linhas, ["● NO AR · CPU 12%"]);
  assert.deepEqual((await rodar({ familia: "accessoryInline", dados: { ...DADOS, fora: ["A", "B"] } })).linhas, ["● 2 FORA"]);
  assert.deepEqual((await rodar({ familia: "accessoryCircular" })).linhas, ["OK", "homelab"]);
  assert.deepEqual((await rodar({ familia: "accessoryCircular", dados: { ...DADOS, fora: ["A"] } })).linhas, ["1", "fora"]);
  assert.deepEqual((await rodar({ familia: "accessoryRectangular" })).linhas, ["● HOMELAB NO AR", "CPU 12% · RAM 61%", "↓ Filme A 42%"]);
  assert.deepEqual((await rodar({ familia: "accessoryRectangular", dados: { ...DADOS, fora: ["A", "B"], downloads: [] } })).linhas,
    ["● 2 FORA: A, B", "CPU 12% · RAM 61%", "NET ↓480 Mbps"]);
});

// BUG (08/12/2026): na tela bloqueada o widget usa d.host.cpu e d.internet.down sem o `|| {}` que o tamanho grande
// usa; se o painel responder sem `host` ou `internet` (JSON parcial), o script do Scriptable lança TypeError e o widget
// mostra erro em vez de "sem sinal". Hoje o /api/widget sempre manda as duas chaves, então não acontece em produção.
test("tela bloqueada com JSON parcial não quebra", { todo: "widget.js usa d.host/d.internet sem proteção na tela bloqueada" }, async () => {
  for (const familia of ["accessoryInline", "accessoryRectangular"]) {
    const r = await rodar({ familia, dados: { agora: "01:00", fora: [] } });
    assert.ok(r.linhas.length > 0, familia);
  }
});
