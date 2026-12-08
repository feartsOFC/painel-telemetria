// Testes do claudinho/claudinho.js (o mascote avulso do Wake Center), sem rede e sem navegador.
//
//     node --test tests/*.test.mjs
//
// O claudinho.js é um script de navegador (IIFE) que não exporta nada além de window.claudinho. Aqui ele roda num
// contexto `vm` do Node com document/window/fetch falsos, relógio (Date) parado, Math.random controlado e timers
// virtuais (setTimeout/setInterval só andam quando o teste chama `avancar`). O arquivo não muda.
// Nomes de PCs nos testes são exemplos.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

process.env.TZ = "America/Sao_Paulo";
const FONTE = readFileSync(new URL("../claudinho/claudinho.js", import.meta.url), "utf8");
const PAINEL = readFileSync(new URL("../app/painel.py", import.meta.url), "utf8");

// literais do arquivo (CSS, SVG, ANTICS, FRASES), lidos do texto sem executar o resto
const literal = (nome) => {
  const m = FONTE.match(new RegExp(`\\n  var ${nome} = ([\\s\\S]*?);\\n`));
  assert.ok(m, `não achei var ${nome}`);
  return vm.runInNewContext(`(${m[1]})`);
};
const CSS = literal("CSS"), SVG = literal("SVG"), ANTICS = literal("ANTICS"), FRASES = literal("FRASES");
const TODAS = Object.values(FRASES).flat();

class Classes {
  constructor(l = []) { this.s = new Set(l); }
  add(c) { this.s.add(c); }
  remove(c) { this.s.delete(c); }
  contains(c) { return this.s.has(c); }
}
class El {
  constructor(tag) {
    this.tagName = tag; this.classList = new Classes(); this.dataset = {}; this.style = {};
    this.textContent = ""; this.ouvintes = {}; this.filhos = []; this.firstElementChild = null;
  }
  set innerHTML(h) {
    const m = h.match(/^<div class="([^"]+)"/);
    if (!m) return;
    const cl = new El("div");
    cl.classList = new Classes(m[1].split(" "));
    cl.html = h;
    const b = h.match(/<span class="balao" id="balao">([^<]*)</);
    cl.balao = b ? Object.assign(new El("span"), { textContent: b[1] }) : null;
    this.firstElementChild = cl;
  }
  querySelector(sel) { return (sel === "#balao" || sel === ".balao") ? this.balao : null; }
  appendChild(x) { this.filhos.push(x); return x; }
  addEventListener(t, f) { (this.ouvintes[t] ||= []).push(f); }
  disparar(t) { for (const f of this.ouvintes[t] || []) f({ type: t }); }
}

const esperar = () => new Promise((r) => setImmediate(r));

// Monta o ambiente e carrega o script. `respostas(url, opts)` devolve o JSON do fetch (ou lança).
async function carregar({ modo, agora = new Date(2026, 2, 10, 12, 0), largura = 1400, altura = 900, reduzido = false,
  respostas = () => ({ v: 0, skin: null, eventos: [] }), extra = {} } = {}) {
  const h = { agora: agora.getTime(), relogio: 0, timers: [], seq: 0, fetches: [], rand: () => 0.99, respostas };
  class Data extends Date {
    constructor(...a) { if (a.length) super(...a); else super(h.agora); }
    static now() { return h.agora; }
  }
  const mathFalso = Object.create(Math);
  mathFalso.random = () => h.rand();
  const head = new El("head"), body = new El("body");
  const janela = {
    Date: Data, Math: mathFalso, innerWidth: largura, innerHeight: altura,
    document: { head, body, createElement: (t) => new El(t) },
    matchMedia: (q) => ({ matches: q.includes("reduce") && h.reduzido }),
    setTimeout: (fn, ms) => { const id = ++h.seq; h.timers.push({ id, at: h.relogio + (ms || 0), fn }); return id; },
    setInterval: (fn, ms) => { const id = ++h.seq; h.timers.push({ id, at: h.relogio + ms, fn, rep: ms }); return id; },
    clearTimeout: (id) => { h.timers = h.timers.filter((t) => t.id !== id); },
    fetch: (url, opts) => {
      h.fetches.push({ url, opts });
      return new Promise((ok, falha) => {
        let r;
        try { r = h.respostas(url, opts); } catch (e) { falha(e); return; }
        ok({ json: async () => structuredClone(r) });
      });
    },
    ouvintes: {},
    addEventListener(t, f) { (this.ouvintes[t] ||= []).push(f); },
    ...extra,
  };
  if (modo !== undefined) janela.CLAUDINHO_MODO = modo;
  janela.window = janela;
  h.reduzido = reduzido;
  const ctx = vm.createContext(janela);
  h.ctx = ctx; h.head = head; h.body = body;
  h.rodar = () => vm.runInContext(FONTE, ctx, { filename: "claudinho.js" });
  h.rodar();
  h.cl = body.filhos[0];
  h.api = ctx.claudinho;
  h.fala = () => (h.cl.classList.contains("fala") ? h.cl.balao.textContent : null);
  h.avancar = async (ms) => {
    const alvo = h.relogio + ms;
    await esperar();
    for (;;) {
      const prox = h.timers.filter((t) => t.at <= alvo).sort((a, b) => a.at - b.at || a.id - b.id)[0];
      if (!prox) break;
      h.relogio = prox.at;
      if (prox.rep) prox.at += prox.rep; else h.timers = h.timers.filter((t) => t !== prox);
      prox.fn();
      await esperar();
    }
    h.relogio = alvo;
  };
  h.resize = (w, a = altura) => { ctx.innerWidth = w; ctx.innerHeight = a; for (const f of ctx.ouvintes.resize || []) f(); };
  await esperar();
  return h;
}

const SKINS_PAINEL = new Set(PAINEL.match(/^SKINS_CLIQUE = \{(.*)\}$/m)[1].split(",").map((s) => s.trim().replace(/"/g, "")));

// ---------- desenho ----------

test("injeta o CSS e o desenho uma vez só", async () => {
  const h = await carregar({ modo: "painel" });
  assert.equal(h.head.filhos.length, 1);
  assert.ok(h.head.filhos[0].textContent.startsWith(CSS));
  assert.match(h.head.filhos[0].textContent, /@media \(max-width:640px\)/);
  assert.equal(h.body.filhos.length, 1);
  assert.ok(h.cl.classList.contains("claudinho"));
  assert.equal(h.cl.balao.textContent, "OI!");
  assert.deepEqual(Object.keys(h.api).sort(), ["antic", "el", "falar", "nomes", "vestir"]);
  h.rodar();  // segunda cópia do <script> na página
  assert.equal(h.body.filhos.length, 1);
  assert.equal(h.head.filhos.length, 1);
});

test("toda skin, data especial, gracinha e clima usados têm regra no CSS", async () => {
  const h = await carregar({ modo: "painel" });
  for (const s of [...Object.keys(h.api.nomes), "halloween", "natal", "anonovo", "junina"])
    assert.ok(CSS.includes(`data-skin="${s}"`), `skin sem CSS: ${s}`);
  for (const a of [...ANTICS, "bravo"]) assert.ok(CSS.includes(`.acao-${a}`), `gracinha sem CSS: ${a}`);
  assert.ok(CSS.includes(`data-clima="noite"`));
  assert.match(SVG, /id="balao"/);
});

test("skins do mascote = skins que o painel aceita no clique (SKINS_CLIQUE)", async () => {
  const h = await carregar({ modo: "painel" });
  assert.deepEqual(new Set(["", ...Object.keys(h.api.nomes)]), SKINS_PAINEL);
});

// ---------- roupa: data, clima e rodízio ----------

const skinEm = async (data, extra) => (await carregar({ modo: "painel", agora: data, extra })).cl.dataset.skin;

test("datas especiais", async () => {
  const casos = [
    [[2026, 9, 24], null], [[2026, 9, 25], "halloween"], [[2026, 9, 31], "halloween"],
    [[2026, 10, 30], null], [[2026, 11, 1], "natal"], [[2026, 11, 26], "natal"], [[2026, 11, 27], null],
    [[2026, 11, 31], "anonovo"], [[2027, 0, 1], "anonovo"], [[2027, 0, 2], null],
    [[2026, 4, 31], null], [[2026, 5, 1], "junina"], [[2026, 5, 30], "junina"], [[2026, 6, 1], null],
  ];
  for (const [[a, m, d], esperado] of casos) {
    const s = await skinEm(new Date(a, m, d, 12, 0));
    if (esperado) assert.equal(s, esperado, `${d}/${m + 1}`);
    else assert.ok(!["halloween", "natal", "anonovo", "junina"].includes(s), `${d}/${m + 1}: ${s}`);
  }
  // data especial vale até de noite (o clima não tira a roupa)
  assert.equal(await skinEm(new Date(2026, 9, 31, 22, 0)), "halloween");
});

test("noite (19h–5h59) sem fantasia; dia com fantasia do rodízio", async () => {
  for (const [hora, minuto, noite] of [[18, 59, false], [19, 0, true], [23, 59, true], [0, 0, true], [5, 59, true], [6, 0, false]]) {
    const h = await carregar({ modo: "painel", agora: new Date(2026, 2, 10, hora, minuto) });
    assert.equal(h.cl.dataset.clima, noite ? "noite" : "", `${hora}:${minuto}`);
    assert.equal(h.cl.dataset.skin === "", noite, `${hora}:${minuto}`);
  }
});

test("clima vindo da página: sol/frio tiram a fantasia, chuva não, null usa a hora", async () => {
  const com = (c, hora = 12) => carregar({ modo: "painel", agora: new Date(2026, 2, 10, hora), extra: { CLAUDINHO_CLIMA: () => c } });
  for (const c of ["sol", "frio"]) { const h = await com(c); assert.equal(h.cl.dataset.clima, c); assert.equal(h.cl.dataset.skin, ""); }
  const chuva = await com("chuva");
  assert.equal(chuva.cl.dataset.clima, "chuva");
  assert.ok(chuva.cl.dataset.skin in chuva.api.nomes);
  assert.equal((await com(null, 21)).cl.dataset.clima, "noite");
  assert.equal((await com(null, 12)).cl.dataset.clima, "");
});

test("rodízio: uma fantasia por dia (dia local), as 15 em 15 dias", async () => {
  const chuva = { CLAUDINHO_CLIMA: () => "chuva" };  // sem noite, para olhar só o rodízio
  const vistas = [];
  for (let d = 0; d < 15; d++) vistas.push(await skinEm(new Date(2026, 2, 1 + d, 12), chuva));
  const h = await carregar({ modo: "painel" });
  assert.deepEqual(new Set(vistas), new Set(Object.keys(h.api.nomes)));
  assert.equal(await skinEm(new Date(2026, 2, 16, 12), chuva), vistas[0]);
  // muda à meia-noite de São Paulo, não à meia-noite UTC (21h)
  assert.equal(await skinEm(new Date(2026, 2, 5, 0, 1), chuva), await skinEm(new Date(2026, 2, 5, 23, 59), chuva));
  assert.notEqual(await skinEm(new Date(2026, 2, 4, 23, 59), chuva), await skinEm(new Date(2026, 2, 5, 0, 1), chuva));
});

test("CLAUDINHO_SKIN da página (alerta/backup) ganha de tudo; vazio não conta", async () => {
  assert.equal(await skinEm(new Date(2026, 11, 8, 12), { CLAUDINHO_SKIN: () => "alerta" }), "alerta");
  assert.equal(await skinEm(new Date(2026, 11, 8, 12), { CLAUDINHO_SKIN: () => "" }), "natal");
});

test("a roupa é revista a cada minuto", async () => {
  const h = await carregar({ modo: "painel", agora: new Date(2026, 2, 10, 18, 59, 30) });
  assert.notEqual(h.cl.dataset.skin, "");
  h.agora = new Date(2026, 2, 10, 19, 0, 30).getTime();
  await h.avancar(60000);
  assert.equal(h.cl.dataset.skin, "");
});

// ---------- sincronia com o painel ----------

test("sincronia: estado inicial sem falar, depois só eventos novos", async () => {
  let resp = { v: 5, skin: "pirata", eventos: [{ v: 4, tipo: "skin", skin: "chef" }] };
  const h = await carregar({ modo: "painel", respostas: () => resp });
  assert.equal(h.fetches[0].url, "/claudinho?desde=0");
  assert.equal(h.fetches[0].opts.cache, "no-store");
  assert.equal(h.cl.dataset.skin, "pirata");
  assert.equal(h.fala(), null);  // o estado inicial não vira fala

  resp = { v: 7, eventos: [{ v: 5, tipo: "skin", skin: "ninja" }, { v: 6, tipo: "skin", skin: "mj" }] };
  await h.avancar(3000);
  assert.equal(h.fetches.at(-1).url, "/claudinho?desde=5");
  assert.equal(h.cl.dataset.skin, "mj");  // o evento 5 já tinha sido visto
  assert.equal(h.fala(), "AGORA SOU REI DO POP");

  resp = { v: 8, eventos: [{ v: 8, tipo: "skin", skin: "novidade" }] };
  await h.avancar(3000);
  assert.equal(h.fetches.at(-1).url, "/claudinho?desde=7");
  assert.equal(h.fala(), "AGORA SOU NOVIDADE");  // skin que o mascote não conhece: nome em maiúsculas

  resp = { v: 9, eventos: [{ v: 9, tipo: "skin", skin: "" }] };
  await h.avancar(3000);
  assert.equal(h.fala(), "TIREI A FANTASIA");
  assert.equal(h.cl.dataset.skin, "");

  resp = { v: 9, eventos: [{ v: 9, tipo: "skin", skin: "rei" }] };  // repetido
  await h.avancar(3000);
  assert.equal(h.cl.dataset.skin, "");
});

test("sincronia: falha de rede não quebra e tenta de novo", async () => {
  let falhar = true;
  const h = await carregar({ modo: "painel", respostas: () => { if (falhar) throw new Error("offline"); return { v: 1, skin: "dj" }; } });
  await h.avancar(3000);
  assert.equal(h.fetches.length, 2);
  falhar = false;
  await h.avancar(3000);
  assert.equal(h.cl.dataset.skin, "dj");
});

test("clique: pede a próxima skin na ordem e dá a volta", async () => {
  const pedidos = [];
  const h = await carregar({ modo: "painel", respostas: (url, o) => { if (o.method === "POST") { pedidos.push(JSON.parse(o.body)); throw new Error("sem painel"); } return { v: 0 }; } });
  const ordem = ["", ...Object.keys(h.api.nomes)];
  for (let i = 0; i < ordem.length; i++) { h.cl.disparar("click"); await esperar(); }
  assert.equal(h.fetches.find((f) => f.opts.method === "POST").url, "/claudinho");
  assert.deepEqual(pedidos.map((p) => p.tipo), Array(ordem.length).fill("skin"));
  // começa sem escolha → 1ª fantasia; sem resposta do painel, a escolha vale só aqui e o próximo clique segue dela
  assert.deepEqual(pedidos.map((p) => p.skin), [...ordem.slice(1), ""]);
  assert.equal(h.cl.dataset.skin, "");
});

test("clique com painel no ar: a resposta é que veste", async () => {
  let v = 0;
  const h = await carregar({ modo: "painel", respostas: (url, o) => (o.method === "POST"
    ? { v: ++v, eventos: [{ v, tipo: "skin", skin: JSON.parse(o.body).skin }] } : { v, skin: null, eventos: [] }) });
  h.cl.disparar("click");
  await esperar();
  assert.equal(h.cl.dataset.skin, Object.keys(h.api.nomes)[0]);
  assert.equal(h.fala(), "AGORA SOU " + Object.values(h.api.nomes)[0]);
});

// ---------- fala e gracinhas ----------

test("falar: balão some em 5,4 s; vazio não fala; a página pode reescrever", async () => {
  const h = await carregar({ modo: "painel", extra: { CLAUDINHO_TEXTO: (t) => t.replace("OI", "OLÁ") } });
  h.api.falar("");
  assert.equal(h.fala(), null);
  h.api.falar("OI GENTE");
  assert.equal(h.fala(), "OLÁ GENTE");
  await h.avancar(5300);
  assert.equal(h.fala(), "OLÁ GENTE");
  h.api.falar("DE NOVO");  // nova fala reinicia o prazo
  await h.avancar(5300);
  assert.equal(h.fala(), "DE NOVO");
  await h.avancar(200);
  assert.equal(h.fala(), null);
});

test("gracinha: uma por vez, sai em 2,1 s; nada com movimento reduzido", async () => {
  const h = await carregar({ modo: "painel" });
  h.api.antic("pulo");
  assert.ok(h.cl.classList.contains("acao-pulo"));
  h.api.antic("vira");
  assert.ok(!h.cl.classList.contains("acao-pulo") && h.cl.classList.contains("acao-vira"));
  await h.avancar(2100);
  assert.ok(!h.cl.classList.contains("acao-vira"));
  const r = await carregar({ modo: "painel", reduzido: true });
  r.api.antic("pulo");
  assert.ok(!r.cl.classList.contains("acao-pulo"));
});

test("evento 'bravo' do painel: fala e faz a cara de bravo", async () => {
  let resp = { v: 1 };
  const h = await carregar({ modo: "painel", respostas: () => resp });
  resp = { v: 2, eventos: [{ v: 2, tipo: "bravo" }] };
  await h.avancar(3000);
  assert.equal(h.fala(), "QUE ISSO, PÁRA!");
  assert.ok(h.cl.classList.contains("acao-bravo"));
});

// ---------- modo painel × modo Wake Center ----------

test("fora do Wake Center: só desenho + sincronia (sem status, sem passeio, sem falas soltas)", async () => {
  const h = await carregar({ modo: "painel" });
  h.rand = () => 0;
  await h.avancar(60000);
  assert.ok(h.fetches.every((f) => f.url.startsWith("/claudinho")));
  assert.equal(h.fala(), null);
  assert.equal(h.cl.style.transform, undefined);
});

test("Wake Center é o modo padrão: diz oi em 1,6 s e consulta /api/status", async () => {
  const h = await carregar({});
  h.rand = () => 0;
  await h.avancar(1600);
  assert.equal(h.fala(), FRASES.ola[0]);
  assert.ok(h.fetches.some((f) => f.url === "/api/status"));
});

test("frases: toda fala de ligou/desligou tem um {N}; nenhuma outra tem", () => {
  for (const f of [...FRASES.ligou, ...FRASES.desligou]) assert.equal(f.split("{N}").length, 2, f);
  for (const [k, l] of Object.entries(FRASES)) if (k !== "ligou" && k !== "desligou") for (const f of l) assert.ok(!f.includes("{N}"), f);
  for (const f of TODAS) assert.ok(f.length > 0 && f.length <= 60, `fala vazia ou longa demais para o balão: ${f}`);
});

test("Wake: PC que liga e que desliga viram fala com o nome (sem 'PC ')", async () => {
  let st = { a: { online: false, name: "PC EXEMPLO" }, b: { online: true, name: "PC OUTRO" }, c: { online: false } };
  const h = await carregar({ largura: 700, respostas: (url) => (url === "/api/status" ? st : { v: 0 }) });
  h.rand = () => 0.99;
  await h.avancar(2000);
  const ola = h.fala();
  st = { a: { online: true, name: "PC EXEMPLO" }, b: { online: true, name: "PC OUTRO" }, c: { online: false } };
  h.rand = () => 0;
  await h.avancar(10000);  // 12 s
  assert.equal(h.fala(), FRASES.ligou[0].replace("{N}", "EXEMPLO"));
  assert.notEqual(h.fala(), ola);
  assert.ok(h.cl.classList.contains("acao-pulo"));
  st = { a: { online: false, name: "PC EXEMPLO" }, b: { online: true, name: "PC OUTRO" }, c: { online: true } };
  h.rand = () => 0.999;
  await h.avancar(12000);
  // dois mudaram na mesma rodada: vale a última fala (c, sem nome → ALGUÉM)
  assert.equal(h.fala(), FRASES.ligou.at(-1).replace("{N}", "ALGUÉM"));
});

test("Wake: PC desligou → fala de desligou e vira de costas", async () => {
  let st = { a: { online: true, name: "PC EXEMPLO" } };
  const h = await carregar({ largura: 700, respostas: (url) => (url === "/api/status" ? st : { v: 0 }) });
  await h.avancar(2000);
  st = { a: { online: false, name: "PC EXEMPLO" } };
  h.rand = () => 0;
  await h.avancar(10000);
  assert.equal(h.fala(), FRASES.desligou[0].replace("{N}", "EXEMPLO"));
  assert.ok(h.cl.classList.contains("acao-vira"));
});

test("Wake: fala espontânea escolhe o banco pelo número de PCs ligados", async () => {
  const casos = [
    [null, "idle"],
    [{ a: { online: false }, b: { online: false } }, "nenhum"],
    [{ a: { online: true }, b: { online: false } }, "um"],
    [{ a: { online: true }, b: { online: true } }, "todos"],
  ];
  for (const [st, banco] of casos) {
    const h = await carregar({ largura: 700, respostas: (url) => (url === "/api/status" ? (st || "erro") : { v: 0 }) });
    h.rand = () => 0.99;
    await h.avancar(16999);
    const seq = [0.1, 0.1, 0];  // fala agora · usa o banco (não o idle) · 1ª frase
    h.rand = () => (seq.length ? seq.shift() : 0.99);
    await h.avancar(1);
    assert.equal(h.fala(), FRASES[banco][0], banco);
  }
});

test("Wake: com movimento reduzido não fala sozinho nem passeia", async () => {
  const h = await carregar({ reduzido: true });
  h.rand = () => 0;
  await h.avancar(1700);
  h.cl.classList.remove("fala");
  await h.avancar(60000);
  assert.equal(h.fala(), null);
  assert.equal(h.cl.style.transform, undefined);
});

// ---------- passeio ----------

test("passeio: anda até um ponto da tela, com duração entre 1,2 e 3,4 s", async () => {
  const h = await carregar({ largura: 1400 });
  h.rand = () => 0.99;
  await h.avancar(14999);
  h.rand = () => 0.4;  // passeia · destino = 0,4 × (1400 − 240) = 464 px
  await h.avancar(1);
  assert.equal(h.cl.style.transform, "translateX(-464px)");
  assert.equal(h.cl.style.transition, "transform 3.09s cubic-bezier(.45,.05,.3,1)");
  assert.ok(h.cl.classList.contains("andando"));
  h.rand = () => 0.99;
  await h.avancar(3094 + 70);
  assert.ok(!h.cl.classList.contains("andando"));
  // longe de casa (pos > 60), sorteio < 0,3 → volta para o canto
  h.rand = () => 0.2;
  await h.avancar(15000 - 3164);
  assert.equal(h.cl.style.transform, "translateX(-0px)");
  assert.match(h.cl.style.transition, /^transform 3\.09s/);  // 464 px / 150 = 3,09 s
});

test("passeio: limites (máximo 3,4 s, nunca fora da tela)", async () => {
  const h = await carregar({ largura: 2400 });
  h.rand = () => 0.99;
  await h.avancar(14999);
  h.rand = () => 0.49;  // destino = 0,49 × 2160 = 1058 px → 7 s, cortado em 3,4
  await h.avancar(1);
  assert.equal(h.cl.style.transform, "translateX(-1058px)");
  assert.match(h.cl.style.transition, /^transform 3\.40s/);
});

test("passeio: no celular (tela < 760 px ou lado menor < 641) não anda", async () => {
  for (const [l, a] of [[700, 900], [1000, 600]]) {
    const h = await carregar({ largura: l, altura: a });
    h.rand = () => 0.1;
    await h.avancar(30000);
    assert.equal(h.cl.style.transform, undefined, `${l}x${a}`);
  }
});

test("resize: virou celular → volta para o canto; tela encolheu → recua", async () => {
  const h = await carregar({ largura: 1400 });
  h.rand = () => 0.99;
  await h.avancar(14999);
  h.rand = () => 0.9;  // < 0,5? não: 0,9 não passeia
  await h.avancar(1);
  assert.equal(h.cl.style.transform, undefined);
  h.rand = () => 0.45;  // passeia até 0,45 × 1160 = 522 px
  await h.avancar(15000);
  h.rand = () => 0.99;
  await h.avancar(4000);
  assert.equal(h.cl.style.transform, "translateX(-522px)");
  h.resize(1000);  // maxX = 760 → ainda cabe
  assert.equal(h.cl.style.transform, "translateX(-522px)");
  h.resize(780);   // maxX = 540 → ainda cabe
  h.resize(760, 700);  // maxX = 520 < 522 → recua até a borda
  assert.equal(h.cl.style.transform, "translateX(-520px)");
  await h.avancar(2000);
  h.resize(600);
  assert.equal(h.cl.style.transform, "none");
  assert.equal(h.cl.style.transition, "none");
  assert.ok(!h.cl.classList.contains("andando"));
});
