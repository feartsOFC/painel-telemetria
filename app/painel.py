# Painel do homelab (homepage.home / http://192.168.0.38) — servidor de dados + página.
# Roda no container homepage-sp (compose do CT207). Junta tudo do lado do servidor, com as
# credenciais do /opt/homepage/.env (nada de senha vai para o navegador), e serve:
#   /                 a página (www/index.html)
#   /api/tudo         JSON único que a página lê a cada 30 s
#   /avisos (POST)    o host manda o fim do /var/log/homelab-avisos.log (cron homelab-painel)
#   /oracle (POST)    o host manda o status do caçador da Oracle (CT209) e as tentativas de 24 h (mesmo cron)
#   /extras (POST)    o host manda o que fica dentro de outros CTs: disponibilidade 30 dias (Kuma), histórico do Speedtest,
#                     música do Lucky (só para o Claudinho) e contas/jogos grátis do ASF (/usr/local/bin/homelab-painel-extras.py, mesmo cron)
#   (FURIA)           jogos de CS2 e chave do campeonato (Liquipedia) + placar/cronômetro ao vivo (Cito) vão no /api/tudo
#   /api/economia     aba ECONOMIA: cotações, gráficos (1D/1M/1A), pregões e indicadores; a página lê a cada 60 s
#   /api/widget       resumo pequeno para o widget do iPhone (Scriptable; script em /www/widget.js)
#   /www/...          arquivos de www/ (ícones, manifest, widget.js); só os tipos do dicionário em do_GET, .html sai como download
#   /apple-touch-icon.png e -precomposed.png   o ícone de 180 px na raiz, que o Safari pede ao criar o atalho na tela de início
#   /claudinho        GET: hora do servidor, skin do dia e cliques novos; POST: um clique no mascote (vale para todos)
#   /transito /metro /rodizio /extras /saude   os endpoints antigos do sp.py (monitor do Kuma)
# Cada coleta roda em segundo plano no seu ritmo e guarda o último dado bom.
import datetime as dt
import gzip
import hmac
import html
import html.parser
import json
import os
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import sp  # trânsito, metrô, rodízio, dólar e feriados (mesmo diretório)

ENV = os.environ.get
WWW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "www")
SEM_TLS = ssl.create_default_context()
SEM_TLS.check_hostname = False
SEM_TLS.verify_mode = ssl.CERT_NONE  # só para checar se o serviço responde (nada de credencial)
PVE_TLS = ssl.create_default_context(cafile=os.path.join(os.path.dirname(os.path.abspath(__file__)), "pve-root-ca.pem"))  # token do Proxmox só vai para o host de verdade
PUB_TLS = ssl.create_default_context()  # notícias e clima: certificado verificado
UA = "homelab-painel"

# Serviços (mesma lista do services.yaml da Homepage): nome, descrição, grupo, link .home, link por IP, URL de checagem
SERVICOS = [
    ("Proxmox", "Host iMac · 10.0.77.18", "Infraestrutura", "https://proxmox.home", "https://10.0.77.18:8006", "https://10.0.77.18:8006"),
    ("Pi-hole", "DNS e nomes .home · CT203", "Infraestrutura", "http://pihole.home:8081/admin", "http://10.0.77.33:8081/admin", "http://10.0.77.33:8081/admin/"),
    ("Wake Center", "Ligar os PCs · CT204", "Infraestrutura", "https://wake.home", "http://10.0.77.34:8080", "http://10.0.77.34:8080/api/health"),
    ("Afiliados", "Painel admin · CT202", "Infraestrutura", "https://afiliado.home", "http://10.0.77.32:8088", "http://10.0.77.32:8088/health"),
    ("MDM", "Celulares gerenciados · CT211", "Infraestrutura", "https://mdm.home", "http://10.0.77.42:8080", "http://10.0.77.42:8080/"),
    ("Uptime Kuma", "Alertas · CT205", "Monitoramento", "https://kuma.home", "http://10.0.77.35:3001", "http://10.0.77.35:3001"),
    ("Beszel", "CPU, RAM e discos · CT205", "Monitoramento", "https://beszel.home", "http://10.0.77.35:8090", "http://10.0.77.35:8090"),
    ("Grafana", "Métricas dos afiliados · CT202", "Monitoramento", "https://grafana.home", "http://10.0.77.32:3000", "http://10.0.77.32:3000/api/health"),
    ("Speedtest", "Velocidade da internet · CT208", "Monitoramento", "https://speedtest.home", "http://10.0.77.39", "http://10.0.77.39/api/healthcheck"),
    ("Jellyfin", "Filmes e séries · CT206", "Mídia", "https://jellyfin.home", "http://10.0.77.36:8096", "http://10.0.77.36:8096/health"),
    ("Seerr", "Pedidos", "Mídia", "https://seerr.home", "http://10.0.77.36:5055", "http://10.0.77.36:5055"),
    ("Radarr", "Filmes", "Mídia", "https://radarr.home", "http://10.0.77.36:7878", "http://10.0.77.36:7878/ping"),
    ("Sonarr", "Séries", "Mídia", "https://sonarr.home", "http://10.0.77.36:8989", "http://10.0.77.36:8989/ping"),
    ("Prowlarr", "Indexadores", "Mídia", "https://prowlarr.home", "http://10.0.77.36:9696", "http://10.0.77.36:9696/ping"),
    ("Bazarr", "Legendas", "Mídia", "https://bazarr.home", "http://10.0.77.36:6767", "http://10.0.77.36:6767"),
    ("qBittorrent", "Downloads", "Mídia", "https://qbit.home", "http://10.0.77.36:8080", "http://10.0.77.36:8080"),
    ("Minerva", "Pedidos de jogos · CT210", "Mídia", "https://minerva.home", "http://10.0.77.41:8000", "http://10.0.77.41:8000/api/saude"),
    ("Lucky", "Bot de música · CT201", "Bots e páginas", "https://lucky.home", "http://10.0.77.31:3000", "http://10.0.77.31:3000"),
    ("ASF", "ArchiSteamFarm · CT200", "Bots e páginas", "https://asf.home", "http://10.0.77.30:1242", "http://10.0.77.30:1242"),
    ("Apto 19", "Planta 3D · CT204", "Bots e páginas", "https://apto19.home", "http://10.0.77.34:8091", "http://10.0.77.34:8091"),
    ("Mapa", "IPs, portas e serviços · CT204", "Bots e páginas", "https://mapa.home", "http://10.0.77.34:8092", "http://10.0.77.34:8092"),
    ("Comparativo", "iMac × Xeon 2680 v4 · CT204", "Bots e páginas", "https://comparativo.home", "http://10.0.77.34/comparativo/", "http://10.0.77.34/comparativo/"),
    ("Celular", "Testes do suporte remoto · CT204", "Bots e páginas", "https://celular.home", "http://10.0.77.34/celular/", "http://10.0.77.34/celular/"),
]
GRUPOS = ["Infraestrutura", "Monitoramento", "Mídia", "Bots e páginas"]
NOTICIAS = [("TECNOBLOG", "https://tecnoblog.net/feed/"), ("G1 SP", "https://g1.globo.com/rss/g1/sao-paulo/")]
CLIMA = ("https://api.open-meteo.com/v1/forecast?latitude=-23.55&longitude=-46.63&timezone=America/Sao_Paulo"
         "&current=temperature_2m,weather_code&daily=temperature_2m_min,temperature_2m_max&forecast_days=1")
TEMPO = {0: "Céu limpo", 1: "Quase limpo", 2: "Parcialmente nublado", 3: "Nublado", 45: "Neblina", 48: "Neblina",
         51: "Garoa fraca", 53: "Garoa", 55: "Garoa forte", 61: "Chuva fraca", 63: "Chuva", 65: "Chuva forte",
         80: "Pancadas fracas", 81: "Pancadas", 82: "Pancadas fortes", 95: "Trovoadas", 96: "Trovoadas", 99: "Trovoadas"}
# Em qual CT cada IP de checagem mora (para saber quem está em backup)
CT_DO_IP = {"10.0.77.30": "200", "10.0.77.31": "201", "10.0.77.32": "202", "10.0.77.33": "203", "10.0.77.34": "204",
            "10.0.77.35": "205", "10.0.77.36": "206", "10.0.77.38": "207", "10.0.77.39": "208", "10.0.77.41": "210"}
JANELA_LOGS = 24 * 3600  # a faixa LOG só mostra eventos das últimas 24 h
# Monitor do Uptime Kuma de cada serviço (para a disponibilidade de 30 dias)
KUMA_MON = {"Proxmox": "Proxmox Web", "Pi-hole": "CT203 - Pi-hole Web", "Wake Center": "CT204 - Wake Web",
            "Afiliados": "CT202 - Admin Panel", "Uptime Kuma": "CT205 - Uptime Kuma", "Beszel": "CT205 - Beszel",
            "Grafana": "CT202 - Grafana", "Speedtest": "CT208 - Speedtest Web", "Jellyfin": "CT206 - Jellyfin Web",
            "Seerr": "CT206 - Seerr", "Radarr": "CT206 - Radarr", "Sonarr": "CT206 - Sonarr", "Prowlarr": "CT206 - Prowlarr",
            "Bazarr": "CT206 - Bazarr", "qBittorrent": "CT206 - qBittorrent", "Lucky": "CT201 - Lucky Web",
            "ASF": "CT200 - ASF TCP", "Apto 19": "CT204 - Apto 19", "Mapa": "CT204 - Mapa",
            "Minerva": "CT210 - Minerva Web"}
# Storages do Proxmox no quadro DISCOS: nome, rótulo e disco físico (para a temperatura do SMART)
DISCOS = (("local", "SISTEMA", "/dev/sda"), ("local-lvm", "HD · CTS", "/dev/sda"), ("local-ssd", "SSD", "/dev/nvme0n1"))
# Aba ECONOMIA: cotações e séries do Yahoo Finance (API não oficial, sem chave; se mudar, ajustar coletar_cotacoes)
# e indicadores do Banco Central (SGS). Símbolo do Yahoo, chave, nome, prefixo da moeda, casas decimais
ATIVOS = [("BRL=X", "usd", "DÓLAR", "R$", 3), ("EURBRL=X", "eur", "EURO", "R$", 3), ("BTC-USD", "btc", "BITCOIN", "US$", 0),
          ("^BVSP", "ibov", "IBOVESPA", "", 0), ("^GSPC", "sp500", "S&P 500", "", 2), ("^IXIC", "nasdaq", "NASDAQ", "", 0),
          ("^DJI", "dow", "DOW JONES", "", 0)]
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range={}&interval={}"
FAIXAS_ECO = {"1d": ("1d", "5m"), "1m": ("1mo", "60m"), "1a": ("1y", "1d")}
PONTOS_ECO = 160  # pontos por série no gráfico (o resto é descartado, para o JSON ficar leve)
SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{}/dados/ultimos/3?formato=json"
INDICADORES = {"selic": 432, "cdi": 4389, "ipca": 13522}  # Selic meta, CDI anualizado (base 252), IPCA acumulado em 12 meses
NOMES_CT = {"200": "asf", "201": "discord", "202": "affiliate", "203": "pihole", "204": "caddy-wake",
            "205": "monitoring", "206": "jellyfin", "207": "homepage", "208": "speedtest", "209": "oracle"}

estado = {"servicos": {}, "host": {}, "backup": {}, "logs_pve": [], "logs_midia": [], "avisos": [], "noticias": [], "clima": {}, "oracle": {},
          "discos": [], "downloads": [], "extras": {}, "rede": {}}
eco = {"ativos": {}, "series": {}, "pregoes": {}, "indicadores": {}, "sucesso": 0}
trava = threading.Lock()
LIGADO = time.time()  # o status da Oracle só chega no próximo envio do host (até 6 min): a página mostra AGUARDANDO até lá


# ---------- utilidades ----------
def pedir(url, headers=None, dados=None, tempo=8, bruto=False, ctx=PUB_TLS):
    req = urllib.request.Request(url, data=dados, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=tempo, context=ctx) as r:
        corpo = r.read()
        if corpo[:2] == b"\x1f\x8b":  # alguns feeds mandam gzip mesmo sem pedir
            corpo = gzip.decompress(corpo)
        return corpo if bruto else json.loads(corpo)


def br(n):
    return f"{n:,}".replace(",", ".")


def guardar(chave, valor):
    with trava:
        estado[chave] = valor


# Modo ocioso (14/12/2026): sem a página aberta (nenhum /api/tudo ou /api/economia há OCIOSO_APOS s), os coletores da
# LAN rodam no ritmo "ocioso" (mais lento) em vez de consultar ~20 serviços a cada 30 s para ninguém ver. O primeiro
# pedido da página acorda todos na hora; a página pega o dado novo na consulta seguinte (30 s). O widget do iPhone
# não acorda nada (lê o último dado guardado, no máximo alguns minutos velho).
OCIOSO_APOS = 600
_ultimo_uso = 0.0  # time.monotonic() do último pedido da página
_despertar = []    # um Event por coletor com ritmo ocioso


def em_uso():
    return time.monotonic() - _ultimo_uso < OCIOSO_APOS


def marcar_uso():
    global _ultimo_uso
    estava_ocioso = not em_uso()
    _ultimo_uso = time.monotonic()
    if estava_ocioso:
        for ev in _despertar:
            ev.set()


def em_loop(nome, func, intervalo, ocioso=None):
    acordar = threading.Event()
    if ocioso:
        _despertar.append(acordar)

    def rodar():
        while True:
            try:
                func()
            except Exception as e:
                print(f"ERRO {nome}: {e}", flush=True)
            acordar.clear()
            acordar.wait(intervalo if not ocioso or em_uso() else ocioso)
    threading.Thread(target=rodar, daemon=True).start()


# ---------- status e números dos serviços ----------
def checar(url):
    inicio = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=6, context=SEM_TLS) as r:
            ok = r.status < 500
    except urllib.error.HTTPError as e:
        ok = e.code < 500  # 401/403/404 = o serviço respondeu
    except Exception:
        ok = False
    return ok, int((time.time() - inicio) * 1000)


def pve(caminho):
    tok = f"PVEAPIToken={ENV('HOMEPAGE_VAR_PROXMOX_USER')}={ENV('HOMEPAGE_VAR_PROXMOX_TOKEN')}"
    return pedir("https://10.0.77.18:8006/api2/json/" + caminho, {"Authorization": tok}, ctx=PVE_TLS)["data"]


# cluster/resources: numeros() (CTs, VMs, CPU e memória do host) e coletar_rede() (contadores de rede dos CTs) pediam
# a mesma lista ao Proxmox, cada um a cada 30 s. Desde 15/12/2026 uma leitura serve os dois por até RECURSOS_VALIDADE s.
RECURSOS_VALIDADE = 28
_recursos = {"t": 0.0, "v": None}  # t = time.time() da leitura
_trava_recursos = threading.Lock()


def recursos_pve():
    """(lista de cluster/resources, time.time() da leitura), reaproveitada por até RECURSOS_VALIDADE s."""
    with _trava_recursos:
        if _recursos["v"] is None or not 0 <= time.time() - _recursos["t"] < RECURSOS_VALIDADE:
            _recursos.update(v=pve("cluster/resources"), t=time.time())
        return _recursos["v"], _recursos["t"]


def numeros():
    # 10 serviços, cada um com timeout de 8 s: em série, 2–3 travados passavam dos 30 s do ciclo e os números
    # atrasavam. Em paralelo desde 02/12/2026 (a ordem do resultado continua a mesma).
    n, host = {}, {}

    def _t0():
        try:
            rec, _ = recursos_pve()
            cts = [r for r in rec if r["type"] == "lxc"]
            vms = [r for r in rec if r["type"] == "qemu"]
            no = next(r for r in rec if r["type"] == "node")
            host.update({"cts": sum(r["status"] == "running" for r in cts), "cts_total": len(cts),
                         "vms": sum(r["status"] == "running" for r in vms), "vms_total": len(vms),
                         "cpu": round(no["cpu"] * 100), "mem": round(no["mem"] / no["maxmem"] * 100), "uptime": no.get("uptime")})
            ativo = any(t["type"] == "vzdump" for t in pve("nodes/prox/tasks?source=active"))
            guardar("backup", {"ativo": ativo, "cts": sorted(str(r["vmid"]) for r in cts if r.get("lock") == "backup")})
            n["Proxmox"] = f"{host['cts']}/{host['cts_total']}|CTs"
        except Exception as e:
            print("ERRO proxmox:", e, flush=True)

    def _t1():
        try:
            s = pihole("stats/summary")
            host["dns"] = s["queries"]["total"]
            host["bloq"] = round(s["queries"]["percent_blocked"])
            n["Pi-hole"] = f"{br(s['queries']['total'])}|consultas"
        except Exception as e:
            print("ERRO pihole:", e, flush=True)

    def _t2():
        try:
            pagina = pedir("http://10.0.77.35:3001/api/status-page/heartbeat/home")["heartbeatList"]
            ultimos = [hb[-1]["status"] for hb in pagina.values() if hb]
            n["Uptime Kuma"] = f"{sum(s == 1 for s in ultimos)}/{len(ultimos)}|no ar"
        except Exception as e:
            print("ERRO kuma:", e, flush=True)

    def _t3():
        try:
            ses = pedir("http://10.0.77.36:8096/Sessions", jellyfin_auth())
            n["Jellyfin"] = f"{sum(1 for s in ses if s.get('NowPlayingItem'))}|assistindo"
        except Exception as e:
            print("ERRO jellyfin:", e, flush=True)

    def _t4():
        try:
            c = pedir("http://10.0.77.36:5055/api/v1/request/count", {"X-Api-Key": ENV("HOMEPAGE_VAR_SEERR_KEY")})
            n["Seerr"] = f"{c.get('pending', 0)}|pendentes"
        except Exception as e:
            print("ERRO seerr:", e, flush=True)

    def _t5():
        for nome, porta, var in (("Radarr", 7878, "RADARR"), ("Sonarr", 8989, "SONARR")):
            try:
                q = pedir(f"http://10.0.77.36:{porta}/api/v3/queue?pageSize=1", {"X-Api-Key": ENV(f"HOMEPAGE_VAR_{var}_KEY")})
                n[nome] = f"{q['totalRecords']}|na fila"
            except Exception as e:
                print(f"ERRO {nome}:", e, flush=True)

    def _t6():
        try:
            idx = pedir("http://10.0.77.36:9696/api/v1/indexer", {"X-Api-Key": ENV("HOMEPAGE_VAR_PROWLARR_KEY")})
            n["Prowlarr"] = f"{sum(1 for i in idx if i.get('enable'))}|indexadores"
        except Exception as e:
            print("ERRO prowlarr:", e, flush=True)

    def _t7():
        try:
            b = pedir("http://10.0.77.36:6767/api/badges", {"X-API-KEY": ENV("HOMEPAGE_VAR_BAZARR_KEY")})
            n["Bazarr"] = f"{b.get('episodes', 0) + b.get('movies', 0)}|sem legenda"
        except Exception as e:
            print("ERRO bazarr:", e, flush=True)

    def _t8():
        try:
            info = qbit("transfer/info")
            vel = info["dl_info_speed"]
            n["qBittorrent"] = (f"{vel / 1048576:.1f} MB/s" if vel >= 1048576 else f"{vel // 1024} KB/s") + "|baixando"
        except Exception as e:
            print("ERRO qbit:", e, flush=True)

    ts = [threading.Thread(target=f, daemon=True) for f in (_t0, _t1, _t2, _t3, _t4, _t5, _t6, _t7, _t8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    ordem = ("Proxmox", "Pi-hole", "Uptime Kuma", "Jellyfin", "Seerr", "Radarr", "Sonarr", "Prowlarr", "Bazarr", "qBittorrent")
    return {k: n[k] for k in ordem if k in n}, host


def jellyfin_auth():
    return {"Authorization": f'MediaBrowser Token="{ENV("HOMEPAGE_VAR_JELLYFIN_KEY")}"'}


_pihole_sid = {"v": None}


_trava_login = threading.Lock()  # números e mídia rodam em threads: dois re-logins juntos abriam sessões a mais


def _relogar(guardado, visto, func):
    """Faz login só se ninguém renovou enquanto esperava a trava (`visto` = valor que deu erro)."""
    with _trava_login:
        if guardado["v"] == visto:
            func()


def pihole(caminho):
    # Reaproveita a mesma sessão (o Pi-hole limita quantas sessões ficam abertas)
    def entrar():
        _pihole_sid["v"] = pedir("http://10.0.77.33:8081/api/auth", {"Content-Type": "application/json"},
                                 json.dumps({"password": ENV("HOMEPAGE_VAR_PIHOLE_KEY")}).encode())["session"]["sid"]
    if not _pihole_sid["v"]:
        _relogar(_pihole_sid, None, entrar)
    sid = _pihole_sid["v"]
    try:
        return pedir("http://10.0.77.33:8081/api/" + caminho, {"X-FTL-SID": sid})
    except urllib.error.HTTPError as e:
        if e.code != 401:
            raise
        _relogar(_pihole_sid, sid, entrar)
        return pedir("http://10.0.77.33:8081/api/" + caminho, {"X-FTL-SID": _pihole_sid["v"]})


_qbit_cookie = {"v": None}


def qbit(caminho):
    def entrar():
        dados = urllib.parse.urlencode({"username": ENV("HOMEPAGE_VAR_QBIT_USER"), "password": ENV("HOMEPAGE_VAR_QBIT_PASS")}).encode()
        req = urllib.request.Request("http://10.0.77.36:8080/api/v2/auth/login", data=dados,
                                     headers={"User-Agent": UA, "Referer": "http://10.0.77.36:8080"})
        with urllib.request.urlopen(req, timeout=8) as r:
            _qbit_cookie["v"] = (r.headers.get("Set-Cookie") or "").split(";")[0]
    if not _qbit_cookie["v"]:
        _relogar(_qbit_cookie, None, entrar)
    cookie = _qbit_cookie["v"]
    try:
        return pedir("http://10.0.77.36:8080/api/v2/" + caminho, {"Cookie": cookie})
    except urllib.error.HTTPError as e:
        if e.code != 403:
            raise
        _relogar(_qbit_cookie, cookie, entrar)
        return pedir("http://10.0.77.36:8080/api/v2/" + caminho, {"Cookie": _qbit_cookie["v"]})


_falhas = {}  # nome -> falhas seguidas
# Serviço cuja checagem custa mais que um GET simples: no máximo 1 vez a cada N s (os outros, a cada ciclo de 30 s);
# entre uma e outra vale o último resultado. Minerva: /api/saude soma o índice de arquivos (15/12/2026: 2 → 1 por minuto).
CHECAR_A_CADA = {"Minerva": 55}
_ultima_checagem = {}  # nome -> (time.monotonic(), (ok, ms))


def coletar_servicos():
    status = {}
    threads = []
    def um(s):
        status[s[0]] = checar(s[5])
        if s[0] in CHECAR_A_CADA:
            _ultima_checagem[s[0]] = (time.monotonic(), status[s[0]])
    for s in SERVICOS:
        ant = _ultima_checagem.get(s[0])
        if ant and time.monotonic() - ant[0] < CHECAR_A_CADA.get(s[0], 0):
            continue  # vale o resultado anterior (e não conta falha de novo)
        t = threading.Thread(target=um, args=(s,))
        t.start()
        threads.append(t)
    for t in threads:
        t.join(10)
    nums, host = numeros()
    with trava:
        bk = estado["backup"]
    lista = {}
    for nome, desc, grupo, link, link_ip, url in SERVICOS:
        if nome in status:
            ok, ms = status[nome]
            _falhas[nome] = 0 if ok else _falhas.get(nome, 0) + 1
        elif nome in _ultima_checagem:
            ok, ms = _ultima_checagem[nome][1]
        else:  # a thread não voltou a tempo
            ok, ms = False, 0
            _falhas[nome] = _falhas.get(nome, 0) + 1
        ct = CT_DO_IP.get(urllib.parse.urlsplit(url).hostname)
        # sem resposta: 1ª falha não conta (soluço); durante o backup fica amarelo em vez de vermelho
        if ok:
            situacao, motivo = "ok", ""
        elif ct in bk.get("cts", []):
            situacao, motivo = "backup", f"CT{ct} em backup"
        elif bk.get("ativo"):
            situacao, motivo = "backup", "lento pelo backup"
        elif _falhas[nome] < 2:
            situacao, motivo = "ok", ""
        else:
            situacao, motivo = "off", ""
        lista[nome] = {"nome": nome, "desc": desc, "grupo": grupo, "link": link, "link_ip": link_ip,
                       "ok": situacao != "off", "situacao": situacao, "motivo": motivo, "ms": ms if ok else None,
                       "num": nums.get(nome)}
    guardar("servicos", lista)
    if host:
        guardar("host", host)


# ---------- logs ----------
def hhmm(ts):
    return time.strftime("%d/%m %H:%M", time.localtime(ts))


def coletar_pve():
    tarefas = pve("nodes/prox/tasks?limit=300")
    textos = {"vzstart": "CT{id} {nome} ligado", "vzstop": "CT{id} {nome} desligado à força",
              "vzshutdown": "CT{id} {nome} desligado", "vzreboot": "CT{id} {nome} reiniciado",
              "vzdump": "backup diário", "aptupdate": "verificação de atualizações", "startall": "todos os CTs iniciados",
              "stopall": "todos os CTs desligados", "qmstart": "VM{id} ligada", "qmstop": "VM{id} desligada",
              "vzcreate": "CT{id} criado", "vzdestroy": "CT{id} destruído"}
    saida = []
    for t in tarefas:
        if t["type"] not in textos or "endtime" not in t:
            continue
        ok = t.get("status") == "OK"
        txt = textos[t["type"]].format(id=t.get("id", ""), nome=NOMES_CT.get(str(t.get("id", "")), "")).replace("  ", " ")
        if t["type"] == "vzdump":
            txt += " concluído" if ok else " FALHOU"
        elif not ok:
            txt += f" — erro: {t.get('status', '')[:60]}"
        saida.append({"t": t["starttime"], "quando": hhmm(t["starttime"]), "tag": "BACKUP" if t["type"] == "vzdump" else "PVE",
                      "tipo": "ok" if ok else "alerta", "txt": txt})
        if len(saida) >= 12:
            break
    guardar("logs_pve", saida)


def limpar_aviso(msg):
    msg = re.sub(r"\*\*|`", "", msg)
    msg = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", msg).strip()
    msg = re.sub(r"\(https?://[^)]*\)", "", msg)
    return msg.split(" | ")[0].strip()


# prefixo da linha no /var/log/homelab-avisos.log → etiqueta na faixa LOG (02/12/2026: os scripts novos apareciam com
# o prefixo cru, e "em cooldown, ignorado" virava evento)
AVISO_ORIGEM = {"enviado": "HOST", "boot avisado": "HOST", "trava": "HOST", "ytdlp": "HOST", "backup": "BACKUP",
                "copia-windows": "BACKUP", "rede-guarda": "REDE", "claude-diagnostico": "CLAUDE", "claude-novidades": "CLAUDE", "modo-copia": "CÓPIA",
                "minerva-entrega": "MINERVA", "pedidos-torrent": "DOWNLOAD"}
AVISO_RUIDO = ("em cooldown, ignorado", "já há um diagnóstico rodando")


def ler_avisos(texto):
    saida = []
    for linha in texto.splitlines():
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (.*)", linha)
        if not m:
            continue
        ts = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
        corpo, tag = m.group(2), "HOST"
        p = re.match(r"\[([a-z-]+)\] +|([a-z][a-z -]*?): ", corpo)  # "[copia-windows] …" (antigo) ou "nome: …"
        if p and (p.group(1) or p.group(2)) in AVISO_ORIGEM:
            tag = AVISO_ORIGEM[p.group(1) or p.group(2)]
            corpo = corpo[p.end():].strip()
        if any(r in corpo for r in AVISO_RUIDO):
            continue
        alerta = any(k in corpo for k in ("🔴", "⚠️", "ERRO", "inesperado", "atrasado", "unhealthy", "falhou", "FALHOU"))
        saida.append({"t": ts, "quando": hhmm(ts), "tag": tag, "tipo": "alerta" if alerta else "ok", "txt": limpar_aviso(corpo)})
    guardar("avisos", saida[-12:])


# Caçador da VM ARM da Oracle (CT209): o host manda o status + as tentativas das últimas 24 h (cron homelab-painel)
TIPO_TENTATIVA = (("sem capacidade", "cap"), ("desacelerar", "lento"), ("conexão", "rede"), ("VM criada", "ok"), ("ERRO", "erro"))


def ler_oracle(texto):
    linhas = texto.splitlines()
    try:
        status = json.loads(linhas[0]) if linhas else {}
    except ValueError:
        status = {}
    tent = []
    for linha in linhas[1:]:
        m = re.match(r"(\d+)(?:\.\d+)? .*?\] (.*)", linha)
        if m:
            k = next((k for chave, k in TIPO_TENTATIVA if chave in m.group(2)), "")
            if k:
                tent.append({"t": int(m.group(1)), "k": k})
    guardar("oracle", {"status": status, "recebido": time.time(), "dia": sum(x["k"] != "ok" and x["k"] != "erro" for x in tent),
                       "tent": tent[-60:]})


def coletar_midia():
    saida = []
    itens = pedir("http://10.0.77.36:8096/Items?Recursive=true&IncludeItemTypes=Movie,Episode&SortBy=DateCreated"
                  "&SortOrder=Descending&Limit=6&Fields=DateCreated", jellyfin_auth()).get("Items", [])
    for it in itens:
        iso = re.sub(r"(\.\d{6})\d*", r"\1", it["DateCreated"]).replace("Z", "+00:00")
        ts = dt.datetime.fromisoformat(iso).timestamp()
        nome = it["Name"]
        if it.get("Type") == "Episode":
            nome = f"{it.get('SeriesName', '')} T{it.get('ParentIndexNumber', 0)}E{it.get('IndexNumber', 0)} · {nome}"
        saida.append({"t": ts, "quando": hhmm(ts), "tag": "JELLYFIN", "tipo": "ok", "txt": "novo: " + nome})
    try:
        for tr in qbit("torrents/info?filter=completed&sort=completion_on&reverse=true&limit=6"):
            if tr.get("completion_on", 0) > 0:
                saida.append({"t": tr["completion_on"], "quando": hhmm(tr["completion_on"]), "tag": "DOWNLOAD", "tipo": "ok",
                              "txt": "concluído: " + tr["name"][:90]})
    except Exception as e:
        print("ERRO qbit log:", e, flush=True)
    guardar("logs_midia", saida)


def coletar_discos():
    # uso dos storages do Proxmox + temperatura e saúde de cada disco físico (SMART)
    usos = {s["storage"]: s for s in pve("nodes/prox/storage")}
    smart = {}
    for disco in {d for _, _, d in DISCOS}:
        try:
            sm = pve("nodes/prox/disks/smart?disk=" + disco)
            t = next((int(re.match(r"\d+", a["raw"]).group()) for a in sm.get("attributes", []) if "Temperature" in a.get("name", "")), None)
            if t is None and sm.get("text"):  # NVMe vem como texto
                m = re.search(r"Temperature:\s+(\d+)", sm["text"])
                t = int(m.group(1)) if m else None
            smart[disco] = {"temp": t, "saude": sm.get("health")}
        except Exception as e:
            print("ERRO smart:", disco, e, flush=True)
    saida = []
    for nome, rotulo, disco in DISCOS:
        u = usos.get(nome)
        if u and u.get("total"):
            saida.append({"nome": rotulo, "usado": u["used"], "total": u["total"], "pct": round(u["used"] / u["total"] * 100),
                          **smart.get(disco, {})})
    guardar("discos", saida)


def coletar_downloads():
    # filas do Sonarr e do Radarr; episódios do mesmo download (pacote de temporada) viram uma linha só
    itens = {}
    for app, porta, var in (("Sonarr", 8989, "SONARR"), ("Radarr", 7878, "RADARR")):
        extra = "includeSeries=true&includeEpisode=true" if app == "Sonarr" else "includeMovie=true"
        try:
            q = pedir(f"http://10.0.77.36:{porta}/api/v3/queue?pageSize=100&{extra}", {"X-Api-Key": ENV(f"HOMEPAGE_VAR_{var}_KEY")})
        except Exception as e:
            print(f"ERRO fila {app}:", e, flush=True)
            continue
        for r in q.get("records", []):
            if app == "Sonarr":
                temp = (r.get("episode") or {}).get("seasonNumber", r.get("seasonNumber"))
                nome = (r.get("series") or {}).get("title", "") + (f" · T{temp}" if temp is not None else "")
            else:
                f = r.get("movie") or {}
                nome = f"{f.get('title', '')} ({f.get('year', '')})"
            itens.setdefault(r.get("downloadId") or f"{app}{r.get('id')}", {
                "nome": nome, "app": app, "tamanho": r.get("size", 0), "falta": r.get("sizeleft", 0), "tempo": r.get("timeleft"),
                "estado": r.get("trackedDownloadState") or r.get("status"), "aviso": r.get("trackedDownloadStatus") == "warning"})
    lista = list(itens.values())
    for it in lista:
        it["pct"] = round((1 - it["falta"] / it["tamanho"]) * 100, 1) if it["tamanho"] else 0
    # o que está baixando primeiro (mais adiantado em cima), depois o que espera na fila do qBittorrent
    lista.sort(key=lambda x: (x["estado"] != "downloading", -x["pct"]))
    guardar("downloads", lista)


def ler_extras(texto):
    try:
        d = json.loads(texto)
    except ValueError:
        return
    if isinstance(d, dict):
        d["recebido"] = time.time()
        guardar("extras", d)


def coletar_noticias():
    saida = []
    for fonte, url in NOTICIAS:
        try:
            x = pedir(url, {"User-Agent": "Mozilla/5.0"}, bruto=True, tempo=10).decode("utf-8", "replace")
            for item in re.findall(r"<item>(.*?)</item>", x, re.S)[:8]:
                tit = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
                link = re.search(r"<link>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</link>", item, re.S)
                if tit:
                    saida.append({"fonte": fonte, "titulo": html.unescape(tit.group(1).strip()), "link": link.group(1).strip() if link else ""})
        except Exception as e:
            print(f"ERRO notícias {fonte}:", e, flush=True)
    # intercala as fontes
    por = [[n for n in saida if n["fonte"] == f] for f, _ in NOTICIAS]
    mistura = [n for grupo in zip(*por) for n in grupo] + [n for g in por for n in g[min(map(len, por)):]]
    if mistura:
        guardar("noticias", mistura)


def coletar_clima():
    c = pedir(CLIMA)
    guardar("clima", {"temp": f"{c['current']['temperature_2m']:.1f}".replace(".", ","),
                      "texto": TEMPO.get(c["current"]["weather_code"], "—"),
                      "min": round(c["daily"]["temperature_2m_min"][0]), "max": round(c["daily"]["temperature_2m_max"][0])})


_rede_antes = {}


def coletar_rede():
    # tráfego do host na última hora (média por minuto, RRD do Proxmox) e o CT que mais usa a rede agora
    # (diferença dos contadores netin/netout de cada CT entre duas leituras)
    serie = [{"t": p["time"], "down": round(p["netin"] * 8 / 1e6, 2), "up": round(p["netout"] * 8 / 1e6, 2)}
             for p in pve("nodes/prox/rrddata?timeframe=hour&cf=AVERAGE") if p.get("netin") is not None]
    rec, agora = recursos_pve()  # agora = hora da leitura (pode ter vindo do numeros() há alguns segundos)
    contadores = {str(r["vmid"]): (r.get("netin") or 0, r.get("netout") or 0)
                  for r in rec if r.get("type") in ("lxc", "qemu") and r.get("status") == "running"}
    if _rede_antes and agora - _rede_antes["t"] < 1:  # mesma leitura de antes (acordou cedo): mantém o top anterior
        guardar("rede", {"serie": serie[-60:], "top": _rede_antes.get("top")})
        return
    top = None
    if _rede_antes:
        passou = agora - _rede_antes["t"]
        taxas = []
        for vmid, (i, o) in contadores.items():
            a = _rede_antes["c"].get(vmid)
            if a and i >= a[0] and o >= a[1]:
                taxas.append((vmid, (i - a[0]) * 8 / 1e6 / passou, (o - a[1]) * 8 / 1e6 / passou))
        if taxas:
            v, i, o = max(taxas, key=lambda x: x[1] + x[2])
            top = {"ct": v, "nome": NOMES_CT.get(v, v), "down": round(i, 2), "up": round(o, 2)}
    _rede_antes.update(t=agora, c=contadores, top=top)
    guardar("rede", {"serie": serie[-60:], "top": top})


# ---------- economia ----------
def yahoo(simbolo, faixa):
    return pedir(YAHOO.format(urllib.parse.quote(simbolo), *FAIXAS_ECO[faixa]), {"User-Agent": "Mozilla/5.0"}, tempo=10)["chart"]["result"][0]


def enxugar(r):
    # [[t, valor], ...] sem buracos, com no máximo PONTOS_ECO pontos (sempre mantém o último)
    pts = [[t, round(v, 4)] for t, v in zip(r.get("timestamp") or [], r["indicators"]["quote"][0].get("close") or []) if v is not None]
    if len(pts) > PONTOS_ECO:
        passo = len(pts) / PONTOS_ECO
        pts = [pts[int(i * passo)] for i in range(PONTOS_ECO - 1)] + [pts[-1]]
    return pts


def coletar_cotacoes():
    # preço, fechamento anterior e o dia em 5 min; os pregões (B3 pelo Ibovespa, NYSE pelo S&P 500) saem do mesmo pedido
    agora = time.time()
    ativos, dia, pregoes = {}, {}, {}
    for simbolo, chave, nome, moeda, casas in ATIVOS:
        try:
            r = yahoo(simbolo, "1d")
        except Exception as e:
            print(f"ERRO economia {simbolo}:", e, flush=True)
            continue
        m = r["meta"]
        preco, ant = m.get("regularMarketPrice"), m.get("chartPreviousClose") or m.get("previousClose")
        if preco is None:
            continue
        ativos[chave] = {"nome": nome, "moeda": moeda, "casas": casas, "preco": preco, "ant": ant, "hora": m.get("regularMarketTime"),
                         "var": round((preco / ant - 1) * 100, 2) if ant else None}
        dia[chave] = enxugar(r)
        if chave in ("ibov", "sp500"):
            reg = (m.get("currentTradingPeriod") or {}).get("regular") or {}
            # aberto: dentro do horário E com negócio recente (feriado tem horário, mas não tem negócio)
            aberto = reg.get("start", 0) <= agora < reg.get("end", 0) and agora - (m.get("regularMarketTime") or 0) < 1800
            pregoes["b3" if chave == "ibov" else "nyse"] = {"aberto": aberto, "abre": reg.get("start"), "fecha": reg.get("end")}
    if not ativos:
        return
    with trava:
        eco["ativos"].update(ativos)
        eco["pregoes"].update(pregoes)
        for chave, pts in dia.items():
            eco["series"].setdefault(chave, {})["1d"] = pts
        eco["sucesso"] = agora


def coletar_historico():
    # 1 mês (de hora em hora) e 1 ano (por dia): muda devagar, uma vez por hora basta
    for simbolo, chave, *_ in ATIVOS:
        for faixa in ("1m", "1a"):
            try:
                pts = enxugar(yahoo(simbolo, faixa))
            except Exception as e:
                print(f"ERRO economia {simbolo} {faixa}:", e, flush=True)
                continue
            if pts:
                with trava:
                    eco["series"].setdefault(chave, {})[faixa] = pts
            time.sleep(1)


def coletar_indicadores():
    saida = {}
    for chave, serie in INDICADORES.items():
        try:
            # a API nem sempre devolve em ordem de data
            ult = max(pedir(SGS.format(serie), tempo=10), key=lambda x: dt.datetime.strptime(x["data"], "%d/%m/%Y"))
            saida[chave] = {"valor": float(ult["valor"]), "data": ult["data"]}
        except Exception as e:
            print(f"ERRO indicador {chave}:", e, flush=True)
    if "selic" in saida and "ipca" in saida:
        saida["real"] = {"valor": round(((1 + saida["selic"]["valor"] / 100) / (1 + saida["ipca"]["valor"] / 100) - 1) * 100, 2)}
    with trava:
        eco["indicadores"].update(saida)


def economia():
    with trava:
        e = json.loads(json.dumps(eco))
    # Yahoo sem responder há mais de 30 min: a página avisa e apaga os números (último dado bom continua)
    e["fora"] = time.time() - e["sucesso"] > 1800
    return e


# ---------- FURIA: jogos de CS2, chave do campeonato e placar ao vivo ----------
# Só CS2 (pedido do usuário em 05/11/2026). Duas fontes:
# - Liquipedia (API MediaWiki, sem chave): próximos jogos (quadro "Upcoming Matches" da página FURIA) e a chave do
#   campeonato do próximo jogo (página do campeonato). Regras deles: User-Agent próprio, gzip e no máximo 1 action=parse
#   a cada 30 s → os dois pedidos ficam 31 s separados, a cada 5 min. Se o HTML mudar, ajustar ler_furia / LeitorChave.
# - Cito API (chave CITO_API_KEY no /opt/homepage/.env): placar de rounds, round atual e cronômetro, só enquanto a
#   Liquipedia mostra jogo da FURIA já começado. Plano grátis: 500 pedidos/mês, 200/dia, dados ~60 s atrasados →
#   1 pedido a cada CITO_INTERVALO s durante o jogo, teto de CITO_TETO_DIA por dia e CITO_TETO_MES por mês, contados
#   em CITO_CONTA (pasta /dados, gravável: reiniciar o container não zera mais a conta — 02/12/2026). Sem chave, ou
#   com o teto atingido, o quadro fica só com a Liquipedia.
LIQUIPEDIA = "https://liquipedia.net/counterstrike/api.php?action=parse&page={}&prop=text&format=json"
LP_UA = {"Accept-Encoding": "gzip", "User-Agent": "homelab-painel/1.0 (painel pessoal, uso nao comercial)"}
CITO = "https://api.citoapi.com/api/v1/cs2"
CITO_TETO_DIA = 120
CITO_TETO_MES = 470          # dos 500 do plano grátis, com folga
CITO_INTERVALO = 120         # s entre pedidos durante o jogo (~60 por jogo de 2 h → ~7 jogos por mês)
CITO_CONTA = os.environ.get("CITO_CONTA", "/dados/cito.json")
furia = {"jogos": [], "quando": 0, "chave": None, "vivo": None,
         "cito": {"dia": "", "gastos": 0, "mes": "", "gastos_mes": 0, "id": None, "ultimo": 0}}


def _cito_ler():
    try:
        with open(CITO_CONTA) as f:
            furia["cito"].update({k: v for k, v in json.load(f).items() if k in ("dia", "gastos", "mes", "gastos_mes")})
    except (OSError, ValueError):
        pass


def _cito_gravar():
    ct = furia["cito"]
    try:
        tmp = CITO_CONTA + ".tmp"
        with open(tmp, "w") as f:
            json.dump({k: ct[k] for k in ("dia", "gastos", "mes", "gastos_mes")}, f)
        os.replace(tmp, CITO_CONTA)
    except OSError as e:
        print("ERRO cito (conta):", e, flush=True)


_cito_ler()


def ler_furia(pagina):
    jogos = []
    for bloco in re.split(r'<div class="match-info match-info--vertical">', pagina)[1:]:
        ts = re.search(r'data-timestamp="(\d+)"', bloco)
        if not ts:
            continue
        torneio = re.search(r'match-info-tournament-name"><a href="/counterstrike/([^"#]+)[^"]*"[^>]*><span>(.*?)</span>', bloco, re.S)
        fase = re.search(r'match-info-stage">(.*?)</span>', bloco, re.S)
        lados = []
        for lado in re.findall(r'<div class="match-info-opponent-row">(.*?)<span class="match-info-opponent-score">(.*?)</span>', bloco, re.S):
            nome = re.search(r'<span class="name"[^>]*>(.*?)</span>', lado[0], re.S)
            titulo = re.search(r'<span class="name"[^>]*><a [^>]*title="([^"]+)"', lado[0])
            curto = html.unescape(re.sub(r"<[^>]+>", "", nome.group(1))).strip() if nome else ""
            lados.append({"nome": html.unescape(titulo.group(1)) if titulo else curto or "A definir",
                          "furia": "selflink" in lado[0], "placar": html.unescape(re.sub(r"<[^>]+>", "", lado[1])).strip()})
        if len(lados) != 2:
            continue
        nos, eles = (lados[0], lados[1]) if lados[0]["furia"] or not lados[1]["furia"] else (lados[1], lados[0])
        jogos.append({"t": int(ts.group(1)), "contra": eles["nome"],
                      "torneio": html.unescape(re.sub(r"<[^>]+>", "", torneio.group(2))).strip() if torneio else "",
                      "pagina": html.unescape(torneio.group(1)) if torneio else "",
                      "fase": html.unescape(re.sub(r"<[^>]+>", "", fase.group(1))).strip() if fase else "",
                      "placar": [nos["placar"], eles["placar"]]})
    return jogos


class LeitorChave(html.parser.HTMLParser):
    # lê os chaveamentos (brkts-bracket) de uma página de campeonato da Liquipedia; a chave é uma árvore:
    # cada partida fica num brkts-round-center e as partidas que levam a ela ficam em brkts-round-lower mais fundos
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pilha, self.chaves, self.secao, self.cab, self.texto = [], [], "", None, None
        self.jogo = self.lado = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag in ("h2", "h3", "h4") and a.get("id"):
            self.secao = a["id"].replace("_", " ")
        if tag != "div":
            if tag == "span" and self.jogo is not None and a.get("data-timestamp") and not self.jogo["t"]:
                self.jogo["t"] = int(a["data-timestamp"])
            return
        self.pilha.append(cls)
        if "brkts-bracket" in cls:
            self.chaves.append({"secao": self.secao, "fases": [], "jogos": [], "nivel": len(self.pilha)})
        elif not self.chaves:
            return
        elif "brkts-header-div" in cls:
            self.cab, self.texto = len(self.pilha), ""
        elif "brkts-header-option" in cls and self.cab:
            self.chaves[-1]["fases"].append(self.texto.strip()); self.cab = None
        elif "brkts-match" in cls:
            fundo = sum("brkts-round-lower" in c for c in self.pilha[self.chaves[-1]["nivel"]:])
            self.jogo = {"fundo": fundo, "t": 0, "lados": [], "nivel": len(self.pilha)}
            self.chaves[-1]["jogos"].append(self.jogo)
        elif "brkts-opponent-entry" in cls and self.jogo is not None and len(self.jogo["lados"]) < 2:
            self.lado = {"nome": a.get("aria-label") or "", "curto": "", "placar": "", "venceu": False}
            self.jogo["lados"].append(self.lado)
        elif "brkts-popup" in cls:
            self.lado = None
        elif self.lado is not None and "brkts-opponent-win" in cls:
            self.lado["venceu"] = True
        elif self.lado is not None and ("team-shortname" in cls or "brkts-opponent-score-inner" in cls):
            self.campo, self.texto = ("curto" if "team-shortname" in cls else "placar"), ""

    def handle_endtag(self, tag):
        if tag != "div" or not self.pilha:
            return
        if self.lado is not None and getattr(self, "campo", None):
            self.lado[self.campo] = self.texto.strip(); self.campo = None
        n = len(self.pilha)
        if self.jogo is not None and n == self.jogo["nivel"]:
            self.jogo = self.lado = None
        self.pilha.pop()

    def handle_data(self, d):
        if self.texto is not None:
            self.texto += d


def ler_chaves(pagina):
    p = LeitorChave(); p.feed(pagina)
    saida = []
    for c in p.chaves:
        if not c["jogos"]:
            continue
        maior = max(j["fundo"] for j in c["jogos"])
        rodadas = [[] for _ in range(maior + 1)]
        for j in c["jogos"]:
            rodadas[maior - j["fundo"]].append({"t": j["t"], "lados": [{k: v for k, v in l.items()} for l in j["lados"]]})
        saida.append({"secao": c["secao"], "fases": c["fases"], "rodadas": rodadas})
    return saida


def escolher_chave(chaves):
    # a última chave da página com a FURIA (playoffs vêm depois dos grupos); se for grande demais (grupo em dupla
    # eliminação), fica só o caminho da FURIA, rodada por rodada
    com = [c for c in chaves if any("FURIA" in (l["nome"], l["curto"]) for r in c["rodadas"] for j in r for l in j["lados"])]
    if not com:
        return None
    c = com[-1]
    if max(len(r) for r in c["rodadas"]) > 4:
        c["rodadas"] = [[j for j in r if any("FURIA" in (l["nome"], l["curto"]) for l in j["lados"])] for r in c["rodadas"]]
        c["rodadas"] = [r for r in c["rodadas"] if r]
        c["caminho"] = True
    return c


def coletar_furia():
    d = pedir(LIQUIPEDIA.format("FURIA"), LP_UA, tempo=20)
    jogos = ler_furia(d["parse"]["text"]["*"])
    with trava:
        furia.update(jogos=jogos, quando=time.time())
    pagina = next((j["pagina"] for j in sorted(jogos, key=lambda j: j["t"]) if j["pagina"]), "")
    if not pagina:
        with trava:
            furia["chave"] = None
        return
    time.sleep(31)
    d = pedir(LIQUIPEDIA.format(urllib.parse.quote(pagina)), LP_UA, tempo=25)
    c = escolher_chave(ler_chaves(d["parse"]["text"]["*"]))
    torneio = next((j["torneio"] for j in jogos if j["pagina"] == pagina), pagina)
    with trava:
        furia["chave"] = c and {**c, "torneio": torneio.split(" - ")[0], "quando": time.time()}


def cito_sobra():
    """Pedidos que ainda cabem hoje (0 = teto do dia ou do mês atingido)."""
    ct = furia["cito"]
    hoje = dt.date.today()
    if ct["dia"] != hoje.isoformat():
        ct.update(dia=hoje.isoformat(), gastos=0)
    if ct["mes"] != hoje.strftime("%Y-%m"):
        ct.update(mes=hoje.strftime("%Y-%m"), gastos_mes=0)
    return max(0, min(CITO_TETO_DIA - ct["gastos"], CITO_TETO_MES - ct["gastos_mes"]))


def cito(caminho):
    ct = furia["cito"]
    if not cito_sobra():
        raise RuntimeError(f"teto da Cito atingido ({ct['gastos']} hoje, {ct['gastos_mes']} no mês)")
    ct["gastos"] += 1
    ct["gastos_mes"] += 1
    ct["ultimo"] = time.time()
    _cito_gravar()
    return pedir(CITO + caminho, {"x-api-key": ENV("CITO_API_KEY", "")}, tempo=15)


def achar(d, *nomes):
    # procura a primeira chave com um desses nomes no JSON (a resposta da Cito não tem exemplo completo na doc)
    if isinstance(d, dict):
        for n in nomes:
            if d.get(n) is not None:
                return d[n]
        for v in d.values():
            r = achar(v, *nomes)
            if r is not None:
                return r
    elif isinstance(d, list):
        for v in d:
            r = achar(v, *nomes)
            if r is not None:
                return r
    return None


def coletar_vivo():
    # só gasta pedido da Cito se a Liquipedia mostra jogo da FURIA já começado (até 6 h)
    agora_s = time.time()
    with trava:
        comecou = any(agora_s - 6 * 3600 < j["t"] <= agora_s + 120 for j in furia["jogos"])
    if not ENV("CITO_API_KEY") or not comecou:
        with trava:
            furia["vivo"] = None
            furia["cito"]["id"] = None
        return
    ct = furia["cito"]
    if time.time() - ct.get("ultimo", 0) < CITO_INTERVALO - 5 or not cito_sobra():
        return  # placar fica com o último recebido (o quadro mostra a idade dele)
    if not ct["id"]:
        lista = cito("/live")
        lista = lista.get("data", lista) if isinstance(lista, dict) else lista
        ct["id"] = next((achar(m, "id", "matchId") for m in (lista or []) if "furia" in json.dumps(m).lower()), None)
        if not ct["id"]:
            return
    e = cito(f"/live/{ct['id']}/state")
    e = e.get("data", e) if isinstance(e, dict) else e
    t1 = achar(e, "team1") or {}
    furia_1 = "furia" in json.dumps(t1).lower()
    rs = achar(e, "roundScore") or {}
    a, b = (achar(rs, "team1", "team1Score"), achar(rs, "team2", "team2Score")) if isinstance(rs, dict) else (rs + [None, None])[:2]
    mp = achar(e, "score") or {}
    ma, mb = (achar(mp, "team1"), achar(mp, "team2")) if isinstance(mp, dict) else (None, None)
    vivo = {"rounds": [a, b] if furia_1 else [b, a], "mapas": [ma, mb] if furia_1 else [mb, ma],
            "round": achar(e, "currentRound"), "tempo": achar(e, "roundTimeSeconds"), "bomba": bool(achar(e, "bombPlanted")),
            "mapa": achar(e, "mapName", "map", "currentMap"), "recebido": time.time()}
    if isinstance(vivo["mapa"], dict):
        vivo["mapa"] = achar(vivo["mapa"], "name")
    with trava:
        furia["vivo"] = vivo


def furia_resumo():
    # já começou e ainda está no quadro = ao vivo (a Liquipedia tira a partida quando termina); passou de 6 h, descarta
    agora_s = time.time()
    with trava:
        jogos = [dict(j) for j in furia["jogos"] if j["t"] > agora_s - 6 * 3600]
        chave, vivo = json.loads(json.dumps(furia["chave"])), dict(furia["vivo"] or {})
    jogos.sort(key=lambda j: j["t"])
    for j in jogos:
        j["ao_vivo"] = j["t"] <= agora_s
    if vivo and agora_s - vivo["recebido"] > 300:
        vivo = {}
    return {"jogos": jogos[:6], "fora": agora_s - furia["quando"] > 1800, "chave": chave, "vivo": vivo or None,
            "cito": bool(ENV("CITO_API_KEY"))}

# ---------- resposta única ----------
def tudo():
    with trava:
        e = json.loads(json.dumps(estado))
        spd = {k: sp.dados.get(k) for k in ("transito", "metro", "rodizio", "extras")}
        spd["cet_fora"] = time.time() - sp.sucesso.get("transito", 0) > 1800  # mesmo limite do /saude
    limite = time.time() - JANELA_LOGS
    logs = sorted((l for l in e["logs_pve"] + e["avisos"] + e["logs_midia"] if l["t"] >= limite), key=lambda x: -x["t"])[:20]
    grupos = [{"nome": g, "itens": [s for s in e["servicos"].values() if s["grupo"] == g]} for g in GRUPOS]
    kuma = e["extras"].get("kuma") or {}
    for g in grupos:
        for s in g["itens"]:
            s["up30"] = kuma.get(KUMA_MON.get(s["nome"], ""))
    agora = dt.datetime.now()
    return {"agora": agora.strftime("%H:%M:%S"), "data": agora.strftime("%Y-%m-%d"), "clima": e["clima"], "host": e["host"],
            "sp": spd, "grupos": grupos, "fora": [s["nome"] for s in e["servicos"].values() if not s["ok"]],
            "backup": e["backup"], "oracle": {**e["oracle"], "ligado": LIGADO},
            "logs": logs, "noticias": e["noticias"], "discos": e["discos"], "downloads": e["downloads"],
            "speedtest": e["extras"].get("speedtest") or [], "lucky": e["extras"].get("lucky"), "asf": e["extras"].get("asf"),
            "furia": furia_resumo(), "rede": e["rede"], "energia": e["extras"].get("energia") if time.time() - e["extras"].get("recebido", 0) < 600 else None}


def widget():
    # o essencial para o widget do iPhone (Scriptable): pequeno, sem listas longas
    t = tudo()
    st = t["speedtest"][-1] if t["speedtest"] else {}
    oc = t["oracle"].get("status") or {}
    return {"agora": t["agora"][:5], "fora": t["fora"], "total": sum(len(g["itens"]) for g in t["grupos"]),
            "backup": bool(t["backup"].get("ativo")), "host": t["host"], "clima": t["clima"],
            "discos": [{"nome": d["nome"], "pct": d["pct"], "temp": d.get("temp")} for d in t["discos"]],
            "downloads": [{"nome": d["nome"], "pct": d["pct"], "tempo": d["tempo"]} for d in t["downloads"][:3]],
            "internet": {"down": st.get("down"), "up": st.get("up"), "ping": st.get("ping")},
            "lucky": t["lucky"], "asf": t["asf"], "oracle": {"estado": oc.get("estado"), "tentativas": oc.get("tentativas")}}


# ---------- Claudinho compartilhado ----------
# Cada clique no mascote vira um evento numerado (v); as páginas consultam /claudinho a cada 3 s e repetem
# os eventos novos, então todos os navegadores trocam de skin juntos. Só em memória: a escolha vale até o fim do dia.
SKINS_CLIQUE = {"", "hacker", "astronauta", "chef", "pirata", "cowboy", "mago", "dj", "rei", "ninja", "mib", "mj", "ryu", "juice", "senna", "prateado"}
claudinho = {"v": 0, "dia": "", "skin": None, "eventos": []}


def claudinho_estado(desde):
    hoje = dt.date.today().isoformat()
    with trava:
        if claudinho["dia"] != hoje:
            claudinho.update(dia=hoje, skin=None)
        return {"agora": time.time() * 1000, "v": claudinho["v"], "skin": claudinho["skin"],
                "eventos": [e for e in claudinho["eventos"] if e["v"] > desde]}


def claudinho_clique(texto):
    try:
        pedido = json.loads(texto)
    except ValueError:
        return False
    if not isinstance(pedido, dict):
        return False
    tipo = pedido.get("tipo")
    if tipo not in ("skin", "bravo") or (tipo == "skin" and pedido.get("skin") not in SKINS_CLIQUE):
        return False
    hoje = dt.date.today().isoformat()
    with trava:
        claudinho["v"] += 1
        evento = {"v": claudinho["v"], "tipo": tipo}
        if tipo == "skin":
            evento["skin"] = pedido["skin"]
            claudinho.update(dia=hoje, skin=pedido["skin"])
        claudinho["eventos"] = (claudinho["eventos"] + [evento])[-20:]
    return True


# ícones, manifest e widget.js: 1 dia no cache do navegador (a página e a API continuam sem cache)
ESTATICO = "public, max-age=86400"


class Handler(sp.Handler):
    def enviar(self, codigo, corpo, tipo, cache="no-store"):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        caminho = self.path.split("?")[0]
        if caminho == "/claudinho":
            q = urllib.parse.parse_qs(self.path.partition("?")[2])
            desde = int(q["desde"][0]) if q.get("desde", [""])[0].isdigit() else 0
            return self.enviar(200, json.dumps(claudinho_estado(desde)).encode(), "application/json")
        if caminho in ("/api/tudo", "/api/economia"):
            marcar_uso()
        if caminho == "/api/tudo":
            return self.enviar(200, json.dumps(tudo(), ensure_ascii=False).encode(), "application/json; charset=utf-8")
        if caminho == "/api/economia":
            return self.enviar(200, json.dumps(economia(), ensure_ascii=False).encode(), "application/json; charset=utf-8")
        if caminho == "/api/widget":
            return self.enviar(200, json.dumps(widget(), ensure_ascii=False).encode(), "application/json; charset=utf-8")
        if caminho in ("/", "/index.html"):
            return self.enviar(200, open(os.path.join(WWW, "index.html"), "rb").read(), "text/html; charset=utf-8")
        if caminho in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
            # o iPad pede o ícone na raiz e ignora o do <link> quando aqui dá 404
            return self.enviar(200, open(os.path.join(WWW, "icone-180.png"), "rb").read(), "image/png", ESTATICO)
        if caminho.startswith("/www/"):
            nome = caminho[5:]
            f = os.path.join(WWW, nome)
            # só arquivos que estão direto em www/ (sem "/", "..", caminho absoluto ou link para fora)
            if nome and "/" not in nome and "\\" not in nome and nome not in (".", "..") \
                    and os.path.dirname(os.path.realpath(f)) == os.path.realpath(WWW) and os.path.isfile(f):
                tipo = {"svg": "image/svg+xml", "png": "image/png", "ico": "image/x-icon", "webmanifest": "application/manifest+json",
                        "js": "text/javascript; charset=utf-8"}.get(f.rsplit(".", 1)[-1], "application/octet-stream")
                return self.enviar(200, open(f, "rb").read(), tipo, ESTATICO)
        return super().do_GET()

    def do_POST(self):
        if self.path == "/claudinho":
            tam = max(0, int(self.headers.get("Content-Length", 0)))
            if not claudinho_clique(self.rfile.read(min(tam, 1000)).decode("utf-8", "replace")):
                return self.enviar(400, b"", "text/plain")
            return self.enviar(200, json.dumps(claudinho_estado(claudinho["v"] - 1)).encode(), "application/json")
        token = ENV("PAINEL_TOKEN") or ""
        if self.path not in ("/avisos", "/oracle", "/extras") or not token \
                or not hmac.compare_digest((self.headers.get("X-Token") or "").encode(), token.encode()):
            return self.enviar(403, b"", "text/plain")  # sem PAINEL_TOKEN configurado, ninguém escreve
        tam = max(0, int(self.headers.get("Content-Length", 0)))
        texto = self.rfile.read(min(tam, 200000)).decode("utf-8", "replace")
        {"/avisos": ler_avisos, "/oracle": ler_oracle, "/extras": ler_extras}[self.path](texto)
        self.enviar(204, b"", "text/plain")


if __name__ == "__main__":
    threading.Thread(target=sp.ciclo, daemon=True).start()
    # (nome, função, ritmo com a página aberta, ritmo ocioso) — ocioso = ninguém olhando há 10 min
    em_loop("serviços", coletar_servicos, 30, 120)
    em_loop("proxmox", coletar_pve, 60, 300)
    em_loop("mídia", coletar_midia, 120, 600)
    em_loop("notícias", coletar_noticias, 900)
    em_loop("clima", coletar_clima, 900)
    em_loop("discos", coletar_discos, 300, 900)  # SMART do HD e do SSD (smartctl no host)
    em_loop("downloads", coletar_downloads, 20, 120)
    em_loop("rede", coletar_rede, 30, 120)
    em_loop("cotações", coletar_cotacoes, 300, 900)
    em_loop("histórico", coletar_historico, 3600)
    em_loop("indicadores", coletar_indicadores, 6 * 3600)
    em_loop("furia", coletar_furia, 270)  # + 31 s entre os 2 pedidos = ~5 min
    em_loop("furia ao vivo", coletar_vivo, 60)
    # PAINEL_PORTAS="8180,8199" sobe uma cópia de teste sem mexer no painel no ar
    for porta in map(int, ENV("PAINEL_PORTAS", "8080,8099").split(",")):
        servidor = ThreadingHTTPServer(("0.0.0.0", porta), Handler)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
    while True:
        time.sleep(3600)
