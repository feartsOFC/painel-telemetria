# Informações de São Paulo para a Homepage (widgets customapi do grupo "São Paulo").
# Roda no container homepage-sp (docker-compose do CT207) e atualiza tudo a cada 5 minutos
# em segundo plano; se uma fonte falhar, continua servindo o último dado bom.
#   /transito  lentidão por região (site da CET, sem API oficial)
#   /metro     situação das linhas do Metrô (site do Metrô, sem API oficial; CPTM bloqueia robôs)
#   /rodizio   rodízio municipal de hoje (calculado, considera feriados)
#   /extras    dólar (AwesomeAPI) e próximo feriado (BrasilAPI + feriados de SP)
#   /saude     ok=false se alguma fonte está sem atualizar (monitor no Uptime Kuma)
import datetime as dt
import html
import json
import re
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UA = "Mozilla/5.0 (X11; Linux x86_64) homelab-homepage"
CET = "https://www.cetsp.com.br/transito-agora/transito-nas-principais-vias.aspx"
METRO = "https://www.metro.sp.gov.br/wp-content/themes/metrosp/direto-metro.php"
DOLAR = "https://economia.awesomeapi.com.br/json/last/USD-BRL"
FERIADOS = "https://brasilapi.com.br/api/feriados/v1/{}"
INTERVALO = 300
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
RODIZIO = {0: "1 e 2", 1: "3 e 4", 2: "5 e 6", 3: "7 e 8", 4: "9 e 0"}

dados = {}      # nome -> dict servido
sucesso = {}    # nome -> time.time() da última atualização boa
feriados = {}   # date -> nome
trava = threading.Lock()


def baixar(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def hora():
    return time.strftime("%H:%M")


def br(valor, casas=2):
    return f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pascoa(ano):
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return dt.date(ano, mes, dia)


def transito():
    pagina = baixar(CET)
    regioes = re.findall(r"<h3>(\w+)</h3>\s*<p>Lentidão:\s*<strong>(\d+)\s*km\s*\((\d+)%\)</strong>"
                         r"(?:\s*<img[^>]*src=\"[^\"]*/([A-Z_]+)\.gif\")?", pagina)
    if len(regioes) < 5:
        raise ValueError(f"CET: esperava 5 regiões, achou {len(regioes)}")
    seta = lambda t: "↑" if t.startswith(("SUB", "AUM", "CRES")) else "↓" if t.startswith(("DESC", "DIM", "BAIX")) else ""
    d = {"total": f"{sum(int(km) for _, km, _, _ in regioes)} km", "atualizado": hora()}
    for nome, km, pct, tend in regioes:
        d[nome.lower()] = f"{km} km ({pct}%) {seta(tend or '')}".strip()
    return d


def metro():
    pagina = baixar(METRO)
    linhas = re.findall(r'linha-numero"[^>]*>\s*(\d+)\s*<.*?linha-nome">\s*([^<]+?)\s*<.*?'
                        r'linha-situacao"[^>]*>\s*([^<]+?)\s*<', pagina, re.S)
    if len(linhas) < 5:
        raise ValueError(f"Metrô: esperava as linhas, achou {len(linhas)}")
    itens = [{"nome": f"{n} · {html.unescape(nome)}", "situacao": html.unescape(sit)} for n, nome, sit in linhas]
    anormais = [i for i in itens if i["situacao"] not in ("Operação Normal", "Operação Encerrada")]
    # No cartão só aparecem as linhas com problema; sem problema, uma linha de resumo
    if anormais:
        lista = [{"nome": i["nome"], "situacao": f"⚠️ {i['situacao']}"} for i in anormais]
        lista.append({"nome": "Demais linhas", "situacao": "normal"})
        resumo = f"{len(anormais)} com problema"
    elif all(i["situacao"] == "Operação Encerrada" for i in itens):
        lista, resumo = [{"nome": "Todas as linhas", "situacao": "🌙 fora do horário"}], "Fora do horário"
    else:
        lista, resumo = [{"nome": "Todas as linhas", "situacao": "✅ operação normal"}], "Todas normais"
    return {"linhas": lista, "todas": itens, "resumo": resumo, "atualizado": hora()}


def atualizar_feriados():
    hoje = dt.date.today()
    novos = {}
    for ano in (hoje.year, hoje.year + 1):
        for f in json.loads(baixar(FERIADOS.format(ano))):
            novos[dt.date.fromisoformat(f["date"])] = f["name"]
        # Feriados de SP (cidade e estado) que a BrasilAPI não traz
        novos.setdefault(dt.date(ano, 1, 25), "Aniversário de São Paulo")
        novos.setdefault(dt.date(ano, 7, 9), "Revolução Constitucionalista")
        novos.setdefault(pascoa(ano) + dt.timedelta(days=60), "Corpus Christi")
    if len(novos) < 10:
        raise ValueError("BrasilAPI: lista de feriados vazia")
    feriados.clear()
    feriados.update(novos)


def rodizio():
    agora = dt.datetime.now()
    hoje = agora.date()
    if hoje in feriados:
        return {"hoje": "Sem rodízio", "horario": f"feriado: {feriados[hoje]}", "agora": "liberado", "amanha": proximo_rodizio(hoje)}
    if hoje.weekday() >= 5:
        return {"hoje": "Sem rodízio", "horario": f"{DIAS[hoje.weekday()]}", "agora": "liberado", "amanha": proximo_rodizio(hoje)}
    minutos = agora.hour * 60 + agora.minute
    em_vigor = 7 * 60 <= minutos < 10 * 60 or 17 * 60 <= minutos < 20 * 60
    return {"hoje": f"Finais {RODIZIO[hoje.weekday()]}", "horario": "7h–10h e 17h–20h",
            "agora": "🚫 em vigor" if em_vigor else "liberado", "amanha": proximo_rodizio(hoje)}


def proximo_rodizio(hoje):
    dia = hoje + dt.timedelta(days=1)
    while dia.weekday() >= 5 or dia in feriados:
        dia += dt.timedelta(days=1)
    quando = "amanhã" if dia == hoje + dt.timedelta(days=1) else DIAS[dia.weekday()]
    return f"{quando}: finais {RODIZIO[dia.weekday()]}"


def extras():
    usd = json.loads(baixar(DOLAR))["USDBRL"]
    var = float(usd["pctChange"])
    hoje = dt.date.today()
    data, nome = min((d, n) for d, n in feriados.items() if d > hoje)
    faltam = (data - hoje).days
    return {"dolar": f"R$ {br(float(usd['bid']))}",
            "variacao": f"{'+' if var >= 0 else ''}{br(var)}%",
            "feriado": f"{nome} · {data:%d/%m} ({DIAS[data.weekday()][:3]})",
            "faltam": "amanhã" if faltam == 1 else f"{faltam} dias"}


def ciclo():
    ultimo_feriado = 0
    while True:
        if time.time() - ultimo_feriado > 12 * 3600 or not feriados:
            try:
                atualizar_feriados()
                ultimo_feriado = sucesso["feriados"] = time.time()
            except Exception as e:
                print("ERRO feriados:", e, flush=True)
        for nome, func in (("transito", transito), ("metro", metro), ("rodizio", rodizio), ("extras", extras)):
            try:
                novo = func()
                with trava:
                    dados[nome] = novo
                    sucesso[nome] = time.time()
            except Exception as e:
                print(f"ERRO {nome}:", e, flush=True)
        time.sleep(INTERVALO)


def saude():
    limites = {"transito": 1800, "metro": 1800, "rodizio": 1800, "extras": 1800, "feriados": 2 * 86400}
    atrasados = [n for n, lim in limites.items() if time.time() - sucesso.get(n, 0) > lim]
    return {"ok": not atrasados, "atrasados": atrasados}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        nome = self.path.strip("/").split("?")[0]
        with trava:
            corpo = saude() if nome == "saude" else dados.get(nome)
        if corpo is None:
            self.send_response(503 if nome in ("transito", "metro", "rodizio", "extras") else 404)
            self.end_headers()
            return
        bruto = json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(bruto)))
        self.end_headers()
        self.wfile.write(bruto)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=ciclo, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8099), Handler).serve_forever()
