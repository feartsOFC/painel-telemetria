#!/usr/bin/env python3
# Junta dados que ficam dentro de outros CTs (o painel do CT207 não alcança) e manda para o painel
# (POST http://10.0.77.38:8099/extras). Cron em /etc/cron.d/homelab-painel, a cada 2 min.
# Tudo só leitura: os bancos SQLite são abertos com mode=ro dentro do próprio CT.
#   kuma      disponibilidade de 30 dias por monitor (CT205, stat_daily do Uptime Kuma)
#   speedtest últimas 24 medições (CT208, banco do Speedtest Tracker; horário já em São Paulo)
#   lucky     música atual do bot (CT201, player.db do Lucky)
#   asf       contas online (API IPC do ASF) e jogos grátis pegos hoje (log do container) (CT200)
#   energia   potência do iMac (SMC), preço da Tarifa Branca e custo de hoje/do mês (homelab-energia.py, no próprio host)
import json
import subprocess
import urllib.request

PAINEL = __import__("os").environ.get("PAINEL_EXTRAS_URL", "http://10.0.77.38:8099/extras")  # outra URL só para testes


def no_ct(ct, codigo):
    """Roda um trecho Python dentro do CT e devolve o JSON que ele imprimir (ou None)."""
    try:
        r = subprocess.run(["pct", "exec", str(ct), "--", "python3", "-c", codigo], capture_output=True, text=True, timeout=40)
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
hoje = datetime.date.today().isoformat() + "T00:00:00"
log = subprocess.run(["docker", "logs", "asf", "--since", hoje], capture_output=True, text=True, timeout=30)
gratis = sum(1 for l in (log.stdout + log.stderr).splitlines() if "ClaimFreeApp()" in l and "Status: OK" in l)
print(json.dumps({"online": sum(1 for b in bots if b.get("IsConnectedAndLoggedOn")),
                  "ativas": sum(1 for b in bots if b.get("KeepRunning")), "total": len(bots), "gratis_hoje": gratis}))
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
        "asf": {k: _num(asf.get(k)) for k in ("online", "ativas", "total", "gratis_hoje")} if isinstance(asf, dict) else None,
    }


dados = {**limpar(no_ct(205, KUMA), no_ct(208, SPEEDTEST), no_ct(201, LUCKY), no_ct(200, ASF)), "energia": energia()}
token = open("/etc/homelab-painel.token").read().strip()
req = urllib.request.Request(PAINEL, data=json.dumps(dados).encode(), headers={"X-Token": token, "Content-Type": "application/json"})
try:
    urllib.request.urlopen(req, timeout=10)
except Exception:
    pass  # painel fora do ar ou ainda sem /extras: tenta de novo no próximo cron
if __import__("sys").argv[1:] == ["-v"]:
    print(json.dumps(dados, ensure_ascii=False)[:1500])
