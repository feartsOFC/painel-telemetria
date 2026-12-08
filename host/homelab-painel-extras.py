#!/usr/bin/env python3
# Junta dados que ficam dentro de outros CTs (o painel do CT207 não alcança) e manda para o painel
# (POST http://10.0.77.38:8099/extras). Cron em /etc/cron.d/homelab-painel, a cada 2 min.
# Tudo só leitura: os bancos SQLite são abertos com mode=ro dentro do próprio CT.
#   kuma      disponibilidade de 30 dias por monitor (CT205, stat_daily do Uptime Kuma)
#   speedtest últimas 24 medições (CT208, banco do Speedtest Tracker; horário já em São Paulo)
#   lucky     música atual do bot (CT201, player.db do Lucky)
#   asf       contas online (API IPC do ASF) e jogos grátis pegos hoje (log do container) (CT200)
#   energia   potência do iMac (SMC), preço da Tarifa Branca e custo de hoje/do mês (homelab-energia.py, no próprio host)
# Desde 02/12/2026: tudo é consultado ao mesmo tempo; Kuma (muda 1x por dia) e Speedtest (1 teste por hora) só a cada
# 30 e 10 min — nas outras rodadas vai o último valor guardado em CACHE. Os CTs são acessados com lxc-attach (o que o
# `pct exec` faz por baixo, sem os ~0,8 s de CPU do pct a cada chamada).
import json
import os
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PAINEL = os.environ.get("PAINEL_EXTRAS_URL", "http://10.0.77.38:8099/extras")  # outra URL só para testes
CACHE = "/var/lib/homelab-painel/extras-cache.json"
VALIDADE = {"kuma": 1800, "speedtest": 600}  # segundos; o que não está aqui é lido em toda rodada


def no_ct(ct, codigo):
    """Roda um trecho Python dentro do CT e devolve o JSON que ele imprimir (ou None)."""
    try:
        r = subprocess.run(["lxc-attach", "-n", str(ct), "--clear-env", "--", "python3", "-c", codigo],
                           capture_output=True, text=True, timeout=40)
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None
    except Exception:
        return None


KUMA = r'''
import json, sqlite3, time
c = sqlite3.connect("file:/opt/monitoring/uptime-kuma/data/kuma.db?mode=ro", uri=True)
desde = int(time.time()) - 30 * 86400
saida = {}
for mid, nome, up, down in c.execute("""select m.id, m.name, sum(s.up), sum(s.down) from monitor m join stat_daily s on s.monitor_id = m.id
                                         where s.timestamp >= ? group by m.id""", (desde,)):
    if (up or 0) + (down or 0):
        saida[nome] = round(100 * up / (up + down), 2)
print(json.dumps(saida))
'''

SPEEDTEST = r'''
import json, sqlite3
c = sqlite3.connect("file:/opt/speedtest-tracker/config/database.sqlite?mode=ro", uri=True)
r = c.execute("""select created_at, ping, download, upload from results where status = 'completed'
                 order by id desc limit 24""").fetchall()
print(json.dumps([{"quando": q, "ping": round(p or 0, 1), "down": round((d or 0) * 8 / 1e6), "up": round((u or 0) * 8 / 1e6)} for q, p, d, u in reversed(r)]))
'''

LUCKY = r'''
import json, sqlite3
c = sqlite3.connect("file:/opt/discord/lucky/data/player.db?mode=ro", uri=True)
r = c.execute("""select connected, paused, current_title, current_author, current_length_ms, current_artwork_url, updated_at
                 from player_state order by updated_at desc limit 1""").fetchone()
fila = c.execute("select count(*) from queue_entries").fetchone()[0]
print(json.dumps(None if not r else {"conectado": bool(r[0]), "pausado": bool(r[1]), "titulo": r[2], "artista": r[3],
                                     "duracao": r[4], "capa": r[5], "atualizado": r[6], "fila": fila}))
'''

ASF = r'''
import json, subprocess, urllib.request, datetime
senha = json.load(open("/opt/asf/config/ASF.json")).get("IPCPassword", "")
req = urllib.request.Request("http://127.0.0.1:1242/Api/Bot/ASF", headers={"Authentication": senha})
bots = json.load(urllib.request.urlopen(req, timeout=10))["Result"].values()
# "grátis hoje" = jogos DISTINTOS (antes contava conta × jogo: 35 contas pegando o mesmo jogo = 35). As licenças
# (conta × jogo) vão à parte. Lê o log só a partir de onde parou (estado no CT200), não o dia inteiro a cada 2 min.
import re
EST = "/var/tmp/painel-asf.json"
agora = datetime.datetime.now()
hoje = agora.date().isoformat()
try:
    est = json.load(open(EST))
except Exception:
    est = {}
if est.get("dia") != hoje:
    est = {"dia": hoje, "desde": hoje + "T00:00:00", "ids": [], "licencas": 0}
log = subprocess.run(["docker", "logs", "asf", "--since", est["desde"]], capture_output=True, text=True, timeout=30)
ids = set(est["ids"])
# O corte vai só até o segundo e o docker devolve o segundo do corte inteiro: "no_corte" guarda quantas licenças
# daquele segundo já foram contadas, para não contar de novo (e ainda contar as gravadas depois no mesmo segundo).
corte = est["desde"].replace("T", " ")
ja, vistas = est.get("no_corte", 0), {}
for l in (log.stdout + log.stderr).splitlines():
    if "ClaimFreeApp()" in l and "Status: OK" in l and l[:19] >= corte and re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", l):
        m = re.search(r"ClaimFreeApp\(\) ID: (\S+)", l)
        if m:
            vistas[l[:19]] = vistas.get(l[:19], 0) + 1
            if l[:19] == corte and vistas[corte] <= ja:
                continue
            ids.add(m.group(1))
            est["licencas"] += 1
novo = max([agora.strftime("%Y-%m-%d %H:%M:%S")] + list(vistas))
est.update(ids=sorted(ids), desde=novo.replace(" ", "T"), no_corte=vistas.get(novo, 0))
tmp = EST + ".tmp"
json.dump(est, open(tmp, "w"))
import os
os.replace(tmp, EST)
print(json.dumps({"online": sum(1 for b in bots if b.get("IsConnectedAndLoggedOn")),
                  "ativas": sum(1 for b in bots if b.get("KeepRunning")), "total": len(bots), "gratis_hoje": len(ids),
                  "licencas_hoje": est["licencas"]}))
'''

def energia():
    try:
        r = subprocess.run(["/usr/local/bin/homelab-energia.py"], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None
    except Exception:
        return None


# O que sai dos CTs é tratado como não confiável (quem é root num CT controla o python3 de lá):
# só passam as chaves esperadas, com o tipo certo, antes de ir com o token do host para o painel.
def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _txt(v, n=200):
    return v[:n] if isinstance(v, str) else None


def limpar(kuma, speedtest, lucky, asf):
    return {
        "kuma": {str(k)[:80]: _num(v) for k, v in kuma.items() if _num(v) is not None} if isinstance(kuma, dict) else None,
        "speedtest": [{"quando": _txt(x.get("quando"), 19), "ping": _num(x.get("ping")), "down": _num(x.get("down")), "up": _num(x.get("up"))}
                      for x in speedtest[:48] if isinstance(x, dict)] if isinstance(speedtest, list) else None,
        "lucky": {"conectado": lucky.get("conectado") is True, "pausado": lucky.get("pausado") is True, "titulo": _txt(lucky.get("titulo")),
                  "artista": _txt(lucky.get("artista")), "duracao": _num(lucky.get("duracao")), "capa": _txt(lucky.get("capa"), 500),
                  "atualizado": _txt(lucky.get("atualizado"), 40), "fila": _num(lucky.get("fila"))} if isinstance(lucky, dict) else None,
        "asf": {k: _num(asf.get(k)) for k in ("online", "ativas", "total", "gratis_hoje", "licencas_hoje")} if isinstance(asf, dict) else None,
    }


def coletar():
    try:
        cache = json.load(open(CACHE))
    except (OSError, ValueError):
        cache = {}
    # JSON válido mas fora do formato (lista, null, entrada que não é objeto) = cache inválido, como o corrompido
    if not isinstance(cache, dict):
        cache = {}
    cache = {k: v for k, v in cache.items() if isinstance(v, dict) and "valor" in v
             and isinstance(v.get("em"), (int, float)) and not isinstance(v.get("em"), bool)}
    agora = time.time()
    tarefas = {"kuma": lambda: no_ct(205, KUMA), "speedtest": lambda: no_ct(208, SPEEDTEST),
               "lucky": lambda: no_ct(201, LUCKY), "asf": lambda: no_ct(200, ASF), "energia": energia}
    usar_cache = {k for k, v in VALIDADE.items()
                  if k in cache and cache[k].get("valor") is not None and agora - cache[k].get("em", 0) < v}
    rodar = [k for k in tarefas if k not in usar_cache]
    with ThreadPoolExecutor(max_workers=len(rodar)) as pool:
        novos = dict(zip(rodar, pool.map(lambda k: tarefas[k](), rodar)))
    for k in VALIDADE:
        if k in novos and novos[k] is not None:
            cache[k] = {"em": agora, "valor": novos[k]}
    if any(k in novos for k in VALIDADE):
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE + ".tmp", "w") as f:
            json.dump(cache, f)
        os.replace(CACHE + ".tmp", CACHE)
    valor = lambda k: novos[k] if k in novos else cache[k]["valor"]  # noqa: E731
    return {**limpar(valor("kuma"), valor("speedtest"), valor("lucky"), valor("asf")), "energia": valor("energia")}


dados = coletar()
token = open("/etc/homelab-painel.token").read().strip()
req = urllib.request.Request(PAINEL, data=json.dumps(dados).encode(), headers={"X-Token": token, "Content-Type": "application/json"})
try:
    urllib.request.urlopen(req, timeout=10)
except Exception:
    pass  # painel fora do ar ou ainda sem /extras: tenta de novo no próximo cron
if __import__("sys").argv[1:] == ["-v"]:
    print(json.dumps(dados, ensure_ascii=False)[:1500])
