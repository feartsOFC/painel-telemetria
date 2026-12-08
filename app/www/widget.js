// HOMELAB // TELEMETRIA — widget do iPhone (app Scriptable)
// Como instalar: Scriptable → "+" → cole este arquivo inteiro → nome "Homelab". Na tela de início: segure → "+" →
// Scriptable → escolha o tamanho → toque no widget em edição → Script: Homelab. Também funciona na tela bloqueada.
// Dados: http://10.0.77.38/api/widget (painel do CT207). Pelo IP para não depender do certificado do Caddy;
// fora de casa precisa do Tailscale ligado. Tocar no widget abre o painel.
const API = "http://10.0.77.38/api/widget";
const PAINEL = "https://homepage.home";

const COR = {
  fundo: new Color("#0a0a0a"), celula: new Color("#141414"), texto: new Color("#e8e6e1"), apagado: new Color("#75726c"),
  verde: new Color("#4af626"), vermelho: new Color("#ff2a2a"), amarelo: new Color("#ffd23f"), linha: new Color("#262626"),
};
const mono = (t, peso = "regular") => (peso === "bold" ? Font.boldMonospacedSystemFont(t) : peso === "medium" ? Font.mediumMonospacedSystemFont(t) : Font.regularMonospacedSystemFont(t));

async function dados() {
  const r = new Request(API);
  r.timeoutInterval = 8;
  return await r.loadJSON();
}

function texto(pilha, t, tam, cor = COR.texto, peso = "regular") {
  const x = pilha.addText(String(t));
  x.font = mono(tam, peso);
  x.textColor = cor;
  x.lineLimit = 1;
  x.minimumScaleFactor = 0.6;
  return x;
}

// barra "tracejada" de texto, igual às do painel: ▮▮▮▮▯▯▯
function barra(pct, n = 12) {
  const cheio = Math.round(Math.max(0, Math.min(100, pct)) / 100 * n);
  return "▮".repeat(cheio) + "▯".repeat(n - cheio);
}
const corPct = (p) => (p >= 85 ? COR.vermelho : p >= 70 ? COR.amarelo : COR.verde);

function cabecalho(w, d) {
  const l = w.addStack();
  l.centerAlignContent();
  texto(l, "▮ HOMELAB", 10, COR.verde, "bold");
  l.addSpacer();
  texto(l, d ? d.agora : "--:--", 10, COR.apagado);
  w.addSpacer(6);
}

function estado(w, d, tam) {
  const fora = d.fora || [];
  if (fora.length) {
    texto(w, `${fora.length} FORA`, tam, COR.vermelho, "bold");
    texto(w, fora.slice(0, 3).join(", "), 10, COR.vermelho);
  } else {
    texto(w, d.backup ? "BACKUP" : "TUDO NO AR", tam, d.backup ? COR.amarelo : COR.verde, "bold");
    texto(w, `${d.total} serviços respondem`, 10, COR.apagado);
  }
}

function linhaHost(w, d) {
  const h = d.host || {};
  const l = w.addStack();
  texto(l, "CPU ", 10, COR.apagado); texto(l, `${h.cpu ?? "—"}%`, 10, COR.texto, "bold");
  texto(l, "  RAM ", 10, COR.apagado); texto(l, `${h.mem ?? "—"}%`, 10, COR.texto, "bold");
  texto(l, "  CT ", 10, COR.apagado); texto(l, `${h.cts ?? "—"}/${h.cts_total ?? "—"}`, 10, COR.texto, "bold");
}

function discos(w, d) {
  for (const x of d.discos || []) {
    const l = w.addStack();
    texto(l, x.nome.padEnd(8).slice(0, 8), 9, COR.apagado);
    texto(l, barra(x.pct, 10), 9, corPct(x.pct));
    texto(l, ` ${String(x.pct).padStart(2)}%`, 9, COR.texto, "bold");
  }
}

function internet(w, d) {
  const i = d.internet || {};
  const l = w.addStack();
  texto(l, "NET ", 10, COR.apagado);
  texto(l, i.down != null ? `↓${i.down} ↑${i.up} ${String(i.ping).replace(".", ",")}ms` : "—", 10, COR.texto, "bold");
}

function downloads(w, d, max) {
  const lista = (d.downloads || []).slice(0, max);
  if (!lista.length) { texto(w, "nada baixando", 10, COR.apagado); return; }
  for (const x of lista) {
    const l = w.addStack();
    texto(l, x.nome, 10, COR.texto, "medium");
    l.addSpacer();
    texto(l, x.pct ? `${Math.round(x.pct)}%` : "fila", 10, x.pct ? COR.verde : COR.apagado, "bold");
  }
}

function extras(w, d) {
  const lk = d.lucky, a = d.asf, oc = d.oracle || {};
  if (lk && lk.titulo) texto(w, `${lk.conectado && !lk.pausado ? "♪" : "■"} ${lk.titulo} · ${lk.artista || ""}`, 10, lk.conectado && !lk.pausado ? COR.verde : COR.apagado);
  if (a) texto(w, `ASF ${a.online}/${a.ativas} online · ${a.gratis_hoje} grátis hoje`, 10, COR.apagado);
  if (oc.estado) texto(w, `ORACLE ${oc.estado.toUpperCase()}${oc.tentativas ? " · " + oc.tentativas + " tentativas" : ""}`, 10, COR.apagado);
}

function secao(w, nome) {
  w.addSpacer(7);
  texto(w, nome, 8, COR.apagado, "medium");
  w.addSpacer(2);
}

async function montar() {
  const w = new ListWidget();
  w.backgroundColor = COR.fundo;
  w.url = PAINEL;
  w.refreshAfterDate = new Date(Date.now() + 5 * 60 * 1000);
  const fam = config.widgetFamily || "large";
  let d = null;
  try { d = await dados(); } catch (e) { /* fora de casa sem Tailscale, ou painel fora do ar */ }

  // tela bloqueada
  if (fam.startsWith("accessory")) {
    if (!d) { texto(w, "HOMELAB: sem sinal", 12); return w; }
    // JSON parcial (sem host/internet) mostra "—" no lugar do número, em vez de quebrar o widget
    const fora = d.fora || [], h = d.host || {}, i = d.internet || {};
    const ok = !fora.length;
    if (fam === "accessoryInline") { texto(w, ok ? `● NO AR · CPU ${h.cpu ?? "—"}%` : `● ${fora.length} FORA`, 12); return w; }
    if (fam === "accessoryCircular") { texto(w, ok ? "OK" : String(fora.length), 18, Color.white(), "bold"); texto(w, ok ? "homelab" : "fora", 9); return w; }
    texto(w, ok ? "● HOMELAB NO AR" : `● ${fora.length} FORA: ${fora.join(", ")}`, 12, Color.white(), "bold");
    texto(w, `CPU ${h.cpu ?? "—"}% · RAM ${h.mem ?? "—"}%`, 11);
    const dl = (d.downloads || [])[0];
    texto(w, dl ? `↓ ${dl.nome} ${Math.round(dl.pct)}%` : `NET ↓${i.down ?? "—"} Mbps`, 11);
    return w;
  }

  w.setPadding(12, 14, 12, 14);
  cabecalho(w, d);
  if (!d) {
    texto(w, "SEM SINAL", 18, COR.vermelho, "bold");
    texto(w, "Fora de casa? Ligue o Tailscale.", 10, COR.apagado);
    return w;
  }
  if (fam === "small") {
    estado(w, d, 18);
    w.addSpacer();
    linhaHost(w, d);
    internet(w, d);
    return w;
  }
  if (fam === "medium") {
    const l = w.addStack();
    const esq = l.addStack(); esq.layoutVertically();
    estado(esq, d, 20);
    esq.addSpacer();
    linhaHost(esq, d);
    internet(esq, d);
    l.addSpacer(12);
    const dir = l.addStack(); dir.layoutVertically();
    texto(dir, "DISCOS", 8, COR.apagado, "medium");
    dir.addSpacer(2);
    discos(dir, d);
    dir.addSpacer(6);
    texto(dir, "BAIXANDO", 8, COR.apagado, "medium");
    downloads(dir, d, 1);
    return w;
  }
  // grande
  estado(w, d, 24);
  w.addSpacer(4);
  linhaHost(w, d);
  internet(w, d);
  secao(w, "DISCOS");
  discos(w, d);
  secao(w, "BAIXANDO");
  downloads(w, d, 3);
  secao(w, "LUCKY · ASF · ORACLE");
  extras(w, d);
  w.addSpacer();
  return w;
}

const widget = await montar();
if (config.runsInWidget) Script.setWidget(widget);
else await widget.presentLarge();
Script.complete();
