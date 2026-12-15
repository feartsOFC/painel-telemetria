"""Testes dos coletores do painel (app/painel.py) com respostas falsas: nada sai para a rede.

    python3 -m unittest discover -s tests -t .

`pedir`, `pve`, `pihole`, `qbit` e `urllib.request.urlopen` são trocados por falsos que respondem pelo pedaço da URL
(porta + caminho). Cada coletor é testado com resposta boa e com os erros do dia a dia: HTTP 4xx/5xx, timeout, JSON
inválido e resposta vazia — o que vale é o painel continuar de pé e guardar o último dado bom.
"""
import contextlib
import copy
import datetime as dt
import gzip
import io
import json
import socket
import threading
import time
import types
import unittest
import urllib.error
from unittest import mock

from tests.test_painel import P


class Resp:
    """Resposta falsa do urlopen (context manager, read, status, headers)."""

    def __init__(self, corpo=b"", status=200, headers=None):
        self.corpo, self.status, self.headers = corpo, status, headers or {}

    def read(self):
        return self.corpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_erro(codigo, url="http://exemplo.invalid/"):
    return urllib.error.HTTPError(url, codigo, "erro", {}, io.BytesIO(b""))


def responder(tabela):
    """pedir falso: a primeira chave da tabela contida na URL decide; valor Exception = levanta."""
    chamadas = []

    def pedir(url, headers=None, dados=None, tempo=8, bruto=False, ctx=None):
        chamadas.append({"url": url, "headers": headers or {}, "dados": dados, "tempo": tempo, "bruto": bruto})
        for pedaco, valor in tabela.items():
            if pedaco in url:
                if isinstance(valor, BaseException):
                    raise valor
                return valor(url, headers or {}) if callable(valor) else copy.deepcopy(valor)
        raise AssertionError(f"URL inesperada: {url}")
    pedir.chamadas = chamadas
    return pedir


class Base(unittest.TestCase):
    """Guarda e devolve o estado global do painel; a saída de ERRO no print fica num buffer."""

    def setUp(self):
        self._estado = copy.deepcopy(P.estado)
        self._eco = copy.deepcopy(P.eco)
        self._furia = copy.deepcopy(P.furia)
        P._recursos.update(v=None, t=0.0)  # cache do cluster/resources e checagens espaçadas não passam de um teste a outro
        P._ultima_checagem.clear()
        self.addCleanup(lambda: (P._recursos.update(v=None, t=0.0), P._ultima_checagem.clear()))
        self.saida = io.StringIO()
        r = contextlib.redirect_stdout(self.saida)
        r.__enter__()
        self.addCleanup(r.__exit__, None, None, None)

    def tearDown(self):
        P.estado.clear(); P.estado.update(self._estado)
        P.eco.clear(); P.eco.update(self._eco)
        P.furia.clear(); P.furia.update(self._furia)


# ---------- utilidades ----------
class TestPedir(Base):
    def urlopen(self, resp=None, erro=None):
        pedidos = []

        def falso(req, timeout=None, context=None):
            pedidos.append((req, timeout, context))
            if erro:
                raise erro
            return resp
        falso.pedidos = pedidos
        return mock.patch.object(P.urllib.request, "urlopen", falso), pedidos

    def test_json_cabecalhos_e_tempo(self):
        p, pedidos = self.urlopen(Resp(b'{"a": 1}'))
        with p:
            self.assertEqual(P.pedir("http://x.invalid/api", {"X-Api-Key": "k"}, b"corpo", tempo=3), {"a": 1})
        req, timeout, ctx = pedidos[0]
        self.assertEqual(req.get_header("User-agent"), P.UA)
        self.assertEqual(req.get_header("X-api-key"), "k")
        self.assertEqual(req.data, b"corpo")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(timeout, 3)
        self.assertIs(ctx, P.PUB_TLS)

    def test_cabecalho_proprio_troca_o_user_agent(self):
        p, pedidos = self.urlopen(Resp(b"[]"))
        with p:
            P.pedir("http://x.invalid/", {"User-Agent": "Mozilla/5.0"})
        self.assertEqual(pedidos[0][0].get_header("User-agent"), "Mozilla/5.0")

    def test_gzip_sem_pedir_e_bruto(self):
        p, _ = self.urlopen(Resp(gzip.compress("<rss>ç</rss>".encode())))
        with p:
            self.assertEqual(P.pedir("http://x.invalid/feed", bruto=True), "<rss>ç</rss>".encode())
        p, _ = self.urlopen(Resp(gzip.compress(b'{"ok": true}')))
        with p:
            self.assertEqual(P.pedir("http://x.invalid/"), {"ok": True})

    def test_erros_sobem_para_quem_chamou(self):
        for erro in (http_erro(500), http_erro(404), socket.timeout("timed out"), urllib.error.URLError("sem rota")):
            with self.subTest(erro=repr(erro)):
                p, _ = self.urlopen(erro=erro)
                with p, self.assertRaises(type(erro)):
                    P.pedir("http://x.invalid/")

    def test_json_invalido_e_vazio(self):
        for corpo in (b"<html>manutencao</html>", b""):
            with self.subTest(corpo=corpo):
                p, _ = self.urlopen(Resp(corpo))
                with p, self.assertRaises(ValueError):
                    P.pedir("http://x.invalid/")


class TestUtilidades(Base):
    def test_br(self):
        self.assertEqual(P.br(0), "0")
        self.assertEqual(P.br(999), "999")
        self.assertEqual(P.br(1234567), "1.234.567")

    def test_jellyfin_auth(self):
        with mock.patch.dict(P.os.environ, {"HOMEPAGE_VAR_JELLYFIN_KEY": "chave-falsa"}):
            self.assertEqual(P.jellyfin_auth(), {"Authorization": 'MediaBrowser Token="chave-falsa"'})

    def test_em_loop_segue_depois_de_erro(self):
        chamadas, pronto = [], threading.Event()

        def func():
            chamadas.append(1)
            if len(chamadas) == 1:
                raise RuntimeError("primeira falhou")
            pronto.set()
            threading.Event().wait()  # para aqui: a thread é daemon e fica parada até o fim dos testes
        P.em_loop("teste", func, 0.01)
        self.assertTrue(pronto.wait(5))
        self.assertEqual(len(chamadas), 2)
        self.assertIn("ERRO teste: primeira falhou", self.saida.getvalue())


class TestChecar(Base):
    def checar(self, resp=None, erro=None):
        args = {}

        def falso(req, timeout=None, context=None):
            args.update(req=req, timeout=timeout, context=context)
            if erro:
                raise erro
            return resp
        with mock.patch.object(P.urllib.request, "urlopen", falso):
            r = P.checar("https://servico.invalid/health")
        return r, args

    def test_respondeu(self):
        (ok, ms), args = self.checar(Resp(status=200))
        self.assertTrue(ok)
        self.assertIsInstance(ms, int)
        self.assertGreaterEqual(ms, 0)
        self.assertEqual(args["timeout"], 6)
        self.assertIs(args["context"], P.SEM_TLS)  # só checagem: certificado não importa

    def test_status_5xx_sem_excecao(self):
        self.assertFalse(self.checar(Resp(status=503))[0][0])

    def test_4xx_conta_como_no_ar(self):
        for codigo in (401, 403, 404):
            with self.subTest(codigo=codigo):
                self.assertTrue(self.checar(erro=http_erro(codigo))[0][0])

    def test_5xx_timeout_e_recusa_contam_como_fora(self):
        for erro in (http_erro(502), socket.timeout("timed out"), ConnectionRefusedError(), urllib.error.URLError("x")):
            with self.subTest(erro=repr(erro)):
                self.assertFalse(self.checar(erro=erro)[0][0])


class TestPve(Base):
    def test_token_url_e_tls(self):
        args = {}

        def pedir(url, headers=None, ctx=None, **kw):
            args.update(url=url, headers=headers, ctx=ctx)
            return {"data": [{"vmid": 200}]}
        with mock.patch.object(P, "pedir", pedir), \
                mock.patch.dict(P.os.environ, {"HOMEPAGE_VAR_PROXMOX_USER": "painel@pve!ro", "HOMEPAGE_VAR_PROXMOX_TOKEN": "abc"}):
            self.assertEqual(P.pve("cluster/resources"), [{"vmid": 200}])
        self.assertTrue(args["url"].endswith(":8006/api2/json/cluster/resources"))
        self.assertEqual(list(args["headers"]), ["Authorization"])
        self.assertEqual(args["headers"]["Authorization"].split("=", 1), ["PVEAPIToken", "painel@pve!ro=abc"])
        self.assertIs(args["ctx"], P.PVE_TLS)  # token só vai com o certificado do Proxmox

    def test_resposta_sem_data(self):
        with mock.patch.object(P, "pedir", return_value={"errors": "x"}), self.assertRaises(KeyError):
            P.pve("x")


# ---------- sessões (Pi-hole e qBittorrent) ----------
class TestPihole(Base):
    def setUp(self):
        super().setUp()
        P._pihole_sid["v"] = None
        self.addCleanup(P._pihole_sid.update, v=None)
        self.logins = 0
        self.vencida = set()

    def falso(self, erro_api=None):
        def auth(url, headers):
            self.logins += 1
            return {"session": {"sid": f"sid{self.logins}"}}

        def api(url, headers):
            if erro_api:
                raise erro_api
            if headers["X-FTL-SID"] in self.vencida:
                raise http_erro(401)
            return {"queries": {"total": 10}, "sid": headers["X-FTL-SID"]}
        return responder({":8081/api/auth": auth, ":8081/api/": api})

    def test_login_uma_vez_e_reaproveita(self):
        pedir = self.falso()
        with mock.patch.object(P, "pedir", pedir), mock.patch.dict(P.os.environ, {"HOMEPAGE_VAR_PIHOLE_KEY": "senha-falsa"}):
            self.assertEqual(P.pihole("stats/summary")["sid"], "sid1")
            self.assertEqual(P.pihole("stats/summary")["sid"], "sid1")
        self.assertEqual(self.logins, 1)
        self.assertEqual(json.loads(pedir.chamadas[0]["dados"]), {"password": "senha-falsa"})

    def test_sessao_vencida_reloga_e_repete(self):
        P._pihole_sid["v"] = "sid-velha"
        self.vencida.add("sid-velha")
        with mock.patch.object(P, "pedir", self.falso()):
            self.assertEqual(P.pihole("stats/summary")["sid"], "sid1")
        self.assertEqual(P._pihole_sid["v"], "sid1")

    def test_outros_erros_nao_relogam(self):
        P._pihole_sid["v"] = "sid-boa"
        for erro in (http_erro(500), socket.timeout("timed out"), ValueError("json inválido")):
            with self.subTest(erro=repr(erro)), mock.patch.object(P, "pedir", self.falso(erro)):
                with self.assertRaises(type(erro)):
                    P.pihole("stats/summary")
        self.assertEqual(self.logins, 0)
        self.assertEqual(P._pihole_sid["v"], "sid-boa")

    def test_login_falhou(self):
        with mock.patch.object(P, "pedir", responder({":8081/api/auth": http_erro(429)})), self.assertRaises(urllib.error.HTTPError):
            P.pihole("stats/summary")
        self.assertIsNone(P._pihole_sid["v"])


class TestQbit(Base):
    def setUp(self):
        super().setUp()
        P._qbit_cookie["v"] = None
        self.addCleanup(P._qbit_cookie.update, v=None)
        self.logins = []

    def urlopen(self, cookie="SID=abc123; HttpOnly; path=/"):
        def falso(req, timeout=None, context=None):
            self.logins.append(req)
            return Resp(b"Ok.", headers={"Set-Cookie": cookie} if cookie else {})
        return mock.patch.object(P.urllib.request, "urlopen", falso)

    def test_login_com_formulario_e_cookie(self):
        pedir = responder({":8080/api/v2/": {"dl_info_speed": 0}})
        with self.urlopen(), mock.patch.object(P, "pedir", pedir), \
                mock.patch.dict(P.os.environ, {"HOMEPAGE_VAR_QBIT_USER": "bruno", "HOMEPAGE_VAR_QBIT_PASS": "x y"}):
            self.assertEqual(P.qbit("transfer/info"), {"dl_info_speed": 0})
            P.qbit("transfer/info")
        req, = self.logins
        self.assertTrue(req.full_url.endswith(":8080/api/v2/auth/login"))
        self.assertEqual(req.data, b"username=bruno&password=x+y")
        self.assertTrue(req.get_header("Referer"))
        self.assertEqual([c["headers"]["Cookie"] for c in pedir.chamadas], ["SID=abc123", "SID=abc123"])

    def test_403_reloga_e_repete(self):
        P._qbit_cookie["v"] = "SID=velho"

        def api(url, headers):
            if headers["Cookie"] == "SID=velho":
                raise http_erro(403)
            return ["ok"]
        with self.urlopen("SID=novo"), mock.patch.object(P, "pedir", responder({":8080/api/v2/": api})):
            self.assertEqual(P.qbit("torrents/info"), ["ok"])
        self.assertEqual(len(self.logins), 1)
        self.assertEqual(P._qbit_cookie["v"], "SID=novo")

    def test_outros_erros_nao_relogam(self):
        P._qbit_cookie["v"] = "SID=bom"
        for erro in (http_erro(500), http_erro(401), socket.timeout("t"), ValueError("json")):
            with self.subTest(erro=repr(erro)), self.urlopen(), \
                    mock.patch.object(P, "pedir", responder({":8080/api/v2/": erro})), self.assertRaises(type(erro)):
                P.qbit("transfer/info")
        self.assertEqual(self.logins, [])

    def test_login_sem_cookie(self):
        with self.urlopen(cookie=None), mock.patch.object(P, "pedir", responder({":8080/api/v2/": {}})) as pedir:
            P.qbit("transfer/info")
        self.assertEqual(P._qbit_cookie["v"], "")


# ---------- números dos serviços ----------
RECURSOS = [{"type": "node", "cpu": 0.257, "mem": 4, "maxmem": 16, "uptime": 3600},
            {"type": "lxc", "vmid": 200, "status": "running"}, {"type": "lxc", "vmid": 203, "status": "running", "lock": "backup"},
            {"type": "lxc", "vmid": 209, "status": "stopped"}, {"type": "qemu", "vmid": 103, "status": "stopped"},
            {"type": "storage"}]


class TestNumeros(Base):
    def falsos(self, qbit_vel=3 * 1048576, falhar=()):
        def pve(c):
            if "pve" in falhar:
                raise socket.timeout("timed out")
            return {"cluster/resources": RECURSOS, "nodes/prox/tasks?source=active": [{"type": "vzdump"}]}[c]

        def pihole(c):
            if "pihole" in falhar:
                raise http_erro(401)
            return {"queries": {"total": 123456, "percent_blocked": 12.6}}

        def qbit(c):
            if "qbit" in falhar:
                raise ValueError("json inválido")
            return {"dl_info_speed": qbit_vel}
        erro = http_erro(503)
        tabela = {":3001/api/status-page/heartbeat/home": {"heartbeatList": {"1": [{"status": 0}, {"status": 1}], "2": [{"status": 0}], "3": []}},
                  ":8096/Sessions": [{"NowPlayingItem": {"Name": "x"}}, {}],
                  ":5055/api/v1/request/count": {"pending": 4},
                  ":7878/api/v3/queue": {"totalRecords": 2}, ":8989/api/v3/queue": {"totalRecords": 7},
                  ":9696/api/v1/indexer": [{"enable": True}, {"enable": False}, {"enable": True}],
                  ":6767/api/badges": {"episodes": 3, "movies": 1}}
        if "http" in falhar:
            tabela = {k: erro for k in tabela}
        return [mock.patch.object(P, "pve", pve), mock.patch.object(P, "pihole", pihole), mock.patch.object(P, "qbit", qbit),
                mock.patch.object(P, "pedir", responder(tabela))]

    def rodar(self, **kw):
        with contextlib.ExitStack() as pilha:
            for p in self.falsos(**kw):
                pilha.enter_context(p)
            return P.numeros()

    def test_tudo_respondendo(self):
        n, host = self.rodar()
        self.assertEqual(list(n), ["Proxmox", "Pi-hole", "Uptime Kuma", "Jellyfin", "Seerr", "Radarr", "Sonarr", "Prowlarr",
                                   "Bazarr", "qBittorrent"])  # ordem fixa, mesmo em paralelo
        self.assertEqual(n["Proxmox"], "2/3|CTs")
        self.assertEqual(n["Pi-hole"], "123.456|consultas")
        self.assertEqual(n["Uptime Kuma"], "1/2|no ar")  # monitor sem batida não conta
        self.assertEqual(n["Jellyfin"], "1|assistindo")
        self.assertEqual(n["Seerr"], "4|pendentes")
        self.assertEqual((n["Radarr"], n["Sonarr"]), ("2|na fila", "7|na fila"))
        self.assertEqual(n["Prowlarr"], "2|indexadores")
        self.assertEqual(n["Bazarr"], "4|sem legenda")
        self.assertEqual(n["qBittorrent"], "3.0 MB/s|baixando")
        self.assertEqual(host, {"cts": 2, "cts_total": 3, "vms": 0, "vms_total": 1, "cpu": 26, "mem": 25, "uptime": 3600,
                                "dns": 123456, "bloq": 13})
        self.assertEqual(P.estado["backup"], {"ativo": True, "cts": ["203"]})

    def test_velocidade_em_kb(self):
        self.assertEqual(self.rodar(qbit_vel=5000)[0]["qBittorrent"], "4 KB/s|baixando")
        self.assertEqual(self.rodar(qbit_vel=0)[0]["qBittorrent"], "0 KB/s|baixando")

    def test_tudo_fora_nao_quebra(self):
        n, host = self.rodar(falhar=("pve", "pihole", "qbit", "http"))
        self.assertEqual((n, host), ({}, {}))
        log = self.saida.getvalue()
        for nome in ("proxmox", "pihole", "kuma", "jellyfin", "seerr", "Radarr", "Sonarr", "prowlarr", "bazarr", "qbit"):
            self.assertIn(f"ERRO {nome}", log)

    def test_um_fora_nao_derruba_os_outros(self):
        n, host = self.rodar(falhar=("pihole",))
        self.assertNotIn("Pi-hole", n)
        self.assertNotIn("dns", host)
        self.assertEqual(len(n), 9)


class TestRecursosPve(Base):
    def test_uma_leitura_serve_numeros_e_rede(self):
        pedidos = []

        def pve(c):
            pedidos.append(c)
            if c.startswith("nodes/prox/rrddata"):
                return []
            if c == "cluster/resources":
                return [{"type": "node", "cpu": 0.1, "mem": 1, "maxmem": 4},
                        {"type": "lxc", "vmid": 200, "status": "running", "netin": 5, "netout": 5}]
            return []
        with mock.patch.object(P, "pve", pve), mock.patch.object(P, "pihole", side_effect=ValueError), \
                mock.patch.object(P, "qbit", side_effect=ValueError), mock.patch.object(P, "pedir", side_effect=ValueError):
            n, host = P.numeros()
            P.coletar_rede()
        self.assertEqual(pedidos.count("cluster/resources"), 1)
        self.assertFalse([c for c in pedidos if "type=vm" in c])
        self.assertEqual((n["Proxmox"], host["cts"]), ("1/1|CTs", 1))

    def test_vence_e_pede_de_novo(self):
        with mock.patch.object(P, "pve", return_value=[1]) as pve:
            P.recursos_pve(); P.recursos_pve()
            self.assertEqual(pve.call_count, 1)
            P._recursos["t"] -= P.RECURSOS_VALIDADE
            P.recursos_pve()
            self.assertEqual(pve.call_count, 2)
            P._recursos["t"] += 3600  # relógio voltou: não confia no cache
            P.recursos_pve()
            self.assertEqual(pve.call_count, 3)

    def test_erro_nao_guarda(self):
        with mock.patch.object(P, "pve", side_effect=socket.timeout("timed out")), self.assertRaises(socket.timeout):
            P.recursos_pve()
        self.assertIsNone(P._recursos["v"])


class TestColetarServicos(Base):
    def setUp(self):
        super().setUp()
        self._falhas = dict(P._falhas)
        P._falhas.clear()
        self.addCleanup(lambda: (P._falhas.clear(), P._falhas.update(self._falhas)))

    def rodar(self, fora=(), backup=None, host=None):
        P.estado["backup"] = backup or {}

        def checar(url):
            nome = next(s[0] for s in P.SERVICOS if s[5] == url)
            return (nome not in fora, 12)
        with mock.patch.object(P, "checar", checar), \
                mock.patch.object(P, "numeros", return_value=({"Pi-hole": "1|consultas"}, host if host is not None else {"cpu": 5})):
            P.coletar_servicos()
        return P.estado["servicos"]

    def test_todos_no_ar(self):
        s = self.rodar()
        self.assertEqual(len(s), len(P.SERVICOS))
        self.assertTrue(all(x["situacao"] == "ok" and x["ms"] == 12 for x in s.values()))
        self.assertEqual(s["Pi-hole"]["num"], "1|consultas")
        self.assertIsNone(s["Mapa"]["num"])
        self.assertEqual(P.estado["host"], {"cpu": 5})

    def test_primeira_falha_e_soluco_segunda_e_fora(self):
        s = self.rodar(fora=("Radarr",))
        self.assertEqual((s["Radarr"]["situacao"], s["Radarr"]["ok"], s["Radarr"]["ms"]), ("ok", True, None))
        s = self.rodar(fora=("Radarr",))
        self.assertEqual((s["Radarr"]["situacao"], s["Radarr"]["ok"]), ("off", False))
        s = self.rodar()
        self.assertEqual(s["Radarr"]["situacao"], "ok")  # voltou: zera a conta

    def test_backup_fica_amarelo(self):
        self.rodar(fora=("Jellyfin", "Grafana"))
        s = self.rodar(fora=("Jellyfin", "Grafana"), backup={"ativo": True, "cts": ["206"]})
        self.assertEqual((s["Jellyfin"]["situacao"], s["Jellyfin"]["motivo"]), ("backup", "CT206 em backup"))
        self.assertEqual((s["Grafana"]["situacao"], s["Grafana"]["motivo"]), ("backup", "lento pelo backup"))
        self.assertTrue(s["Jellyfin"]["ok"])

    def test_minerva_no_maximo_uma_vez_por_minuto(self):
        urls = []
        minerva = next(s[5] for s in P.SERVICOS if s[0] == "Minerva")

        def checar(url):
            urls.append(url)
            return (url != minerva, 12)  # Minerva fora
        with mock.patch.object(P, "checar", checar), mock.patch.object(P, "numeros", return_value=({}, {})):
            P.coletar_servicos()
            P.coletar_servicos()  # 2º ciclo, 30 s depois: usa o resultado anterior e não conta falha de novo
            self.assertEqual(urls.count(minerva), 1)
            self.assertEqual(len(urls), 2 * len(P.SERVICOS) - 1)
            self.assertEqual((P._falhas["Minerva"], P.estado["servicos"]["Minerva"]["situacao"]), (1, "ok"))
            ant = P._ultima_checagem["Minerva"]
            P._ultima_checagem["Minerva"] = (ant[0] - P.CHECAR_A_CADA["Minerva"], ant[1])
            P.coletar_servicos()
        self.assertEqual(urls.count(minerva), 2)
        self.assertEqual((P._falhas["Minerva"], P.estado["servicos"]["Minerva"]["situacao"]), (2, "off"))

    def test_sem_host_mantem_o_anterior(self):
        P.estado["host"] = {"cpu": 99}
        self.rodar(host={})
        self.assertEqual(P.estado["host"], {"cpu": 99})


# ---------- logs ----------
class TestColetarPve(Base):
    def test_textos_e_limite(self):
        t0 = 1765000000
        tarefas = [{"type": "vzstart", "id": "206", "starttime": t0, "endtime": t0 + 1, "status": "OK"},
                   {"type": "vzdump", "starttime": t0 - 10, "endtime": t0, "status": "OK"},
                   {"type": "vzdump", "starttime": t0 - 20, "endtime": t0, "status": "job errors"},
                   {"type": "vzstop", "id": "999", "starttime": t0 - 30, "endtime": t0, "status": "OK"},
                   {"type": "qmstart", "id": "103", "starttime": t0 - 40, "endtime": t0, "status": "erro " + "x" * 100},
                   {"type": "vzstart", "id": "200", "starttime": t0 - 50},          # ainda rodando: fica de fora
                   {"type": "vncproxy", "starttime": t0 - 60, "endtime": t0}]       # tipo desconhecido: fora
        with mock.patch.object(P, "pve", return_value=tarefas):
            P.coletar_pve()
        logs = P.estado["logs_pve"]
        self.assertEqual([l["txt"] for l in logs][:4], ["CT206 jellyfin ligado", "backup diário concluído", "backup diário FALHOU",
                                                        "CT999 desligado à força"])
        self.assertEqual(logs[4]["txt"], "VM103 ligada — erro: erro " + "x" * 55)
        self.assertEqual([l["tag"] for l in logs], ["PVE", "BACKUP", "BACKUP", "PVE", "PVE"])
        self.assertEqual([l["tipo"] for l in logs], ["ok", "ok", "alerta", "ok", "alerta"])
        muitas = [{"type": "vzstart", "id": "200", "starttime": t0 - i, "endtime": t0, "status": "OK"} for i in range(30)]
        with mock.patch.object(P, "pve", return_value=muitas):
            P.coletar_pve()
        self.assertEqual(len(P.estado["logs_pve"]), 12)

    def test_erro_sobe_e_guarda_o_anterior(self):
        P.estado["logs_pve"] = ["anterior"]
        with mock.patch.object(P, "pve", side_effect=http_erro(500)), self.assertRaises(urllib.error.HTTPError):
            P.coletar_pve()
        self.assertEqual(P.estado["logs_pve"], ["anterior"])


class TestColetarMidia(Base):
    ITENS = {"Items": [{"Name": "Filme Teste", "Type": "Movie", "DateCreated": "2026-12-08T10:00:00.1234567Z"},
                       {"Name": "Piloto", "Type": "Episode", "SeriesName": "Série", "ParentIndexNumber": 1, "IndexNumber": 2,
                        "DateCreated": "2026-12-08T09:00:00Z"}]}

    def test_jellyfin_e_qbit(self):
        torrents = [{"name": "linux.iso" + "x" * 100, "completion_on": 1765000000}, {"name": "parado", "completion_on": -1}]
        with mock.patch.object(P, "pedir", responder({":8096/Items": self.ITENS})), mock.patch.object(P, "qbit", return_value=torrents):
            P.coletar_midia()
        m = P.estado["logs_midia"]
        self.assertEqual([x["txt"] for x in m[:2]], ["novo: Filme Teste", "novo: Série T1E2 · Piloto"])
        self.assertEqual(m[0]["t"], dt.datetime(2026, 12, 8, 10, 0, 0, 123456, tzinfo=dt.timezone.utc).timestamp())
        self.assertEqual(len(m), 3)
        self.assertEqual(m[2]["tag"], "DOWNLOAD")
        self.assertEqual(len(m[2]["txt"]), len("concluído: ") + 90)

    def test_qbit_fora_nao_apaga_o_jellyfin(self):
        with mock.patch.object(P, "pedir", responder({":8096/Items": self.ITENS})), \
                mock.patch.object(P, "qbit", side_effect=socket.timeout("t")):
            P.coletar_midia()
        self.assertEqual(len(P.estado["logs_midia"]), 2)
        self.assertIn("ERRO qbit log", self.saida.getvalue())

    def test_jellyfin_sem_itens_e_fora(self):
        with mock.patch.object(P, "pedir", responder({":8096/Items": {}})), mock.patch.object(P, "qbit", return_value=[]):
            P.coletar_midia()
        self.assertEqual(P.estado["logs_midia"], [])
        with mock.patch.object(P, "pedir", responder({":8096/Items": http_erro(401)})), self.assertRaises(urllib.error.HTTPError):
            P.coletar_midia()


class TestColetarDiscos(Base):
    def test_uso_temperatura_e_nvme(self):
        def pve(c):
            if c == "nodes/prox/storage":
                return [{"storage": "local", "used": 25, "total": 100}, {"storage": "local-lvm", "used": 1, "total": 3},
                        {"storage": "local-ssd", "used": 0, "total": 0}]
            if c.endswith("/dev/sda"):
                return {"health": "PASSED", "attributes": [{"name": "Raw_Read_Error_Rate", "raw": "0"},
                                                          {"name": "Temperature_Celsius", "raw": "38 (Min/Max 20/50)"}]}
            return {"health": "PASSED", "text": "Critical Warning: 0x00\nTemperature:                        41 Celsius\n"}
        with mock.patch.object(P, "pve", pve):
            P.coletar_discos()
        d = P.estado["discos"]
        self.assertEqual(d, [{"nome": "SISTEMA", "usado": 25, "total": 100, "pct": 25, "temp": 38, "saude": "PASSED"},
                             {"nome": "HD · CTS", "usado": 1, "total": 3, "pct": 33, "temp": 38, "saude": "PASSED"}])

    def test_smart_falhou_fica_sem_temperatura(self):
        def pve(c):
            if c == "nodes/prox/storage":
                return [{"storage": "local-ssd", "used": 50, "total": 100}]
            if "nvme" in c:
                raise http_erro(500)
            return {"text": "sem temperatura"}
        with mock.patch.object(P, "pve", pve):
            P.coletar_discos()
        self.assertEqual(P.estado["discos"], [{"nome": "SSD", "usado": 50, "total": 100, "pct": 50}])
        self.assertIn("ERRO smart: /dev/nvme0n1", self.saida.getvalue())


class TestColetarDownloads(Base):
    def test_agrupa_temporada_e_ordena(self):
        sonarr = {"records": [
            {"downloadId": "A", "series": {"title": "Série"}, "episode": {"seasonNumber": 2}, "size": 100, "sizeleft": 40,
             "timeleft": "00:10:00", "trackedDownloadState": "downloading"},
            {"downloadId": "A", "series": {"title": "Série"}, "episode": {"seasonNumber": 2}, "size": 100, "sizeleft": 40},
            {"id": 9, "series": {"title": "Outra"}, "seasonNumber": 1, "size": 0, "sizeleft": 0, "status": "queued",
             "trackedDownloadStatus": "warning"}]}
        radarr = {"records": [{"downloadId": "B", "movie": {"title": "Filme", "year": 2025}, "size": 10, "sizeleft": 1,
                               "trackedDownloadState": "downloading"}]}
        with mock.patch.object(P, "pedir", responder({":8989/api/v3/queue": sonarr, ":7878/api/v3/queue": radarr})):
            P.coletar_downloads()
        d = P.estado["downloads"]
        self.assertEqual([x["nome"] for x in d], ["Filme (2025)", "Série · T2", "Outra · T1"])
        self.assertEqual([x["pct"] for x in d], [90.0, 60.0, 0])
        self.assertTrue(d[2]["aviso"])
        self.assertEqual(d[2]["estado"], "queued")

    def test_um_app_fora(self):
        radarr = {"records": [{"downloadId": "B", "movie": {}, "size": 10, "sizeleft": 10}]}
        with mock.patch.object(P, "pedir", responder({":8989/": socket.timeout("t"), ":7878/": radarr})):
            P.coletar_downloads()
        self.assertEqual([x["nome"] for x in P.estado["downloads"]], [" ()"])
        self.assertIn("ERRO fila Sonarr", self.saida.getvalue())
        with mock.patch.object(P, "pedir", responder({":8989/": ValueError("json"), ":7878/": {}})):
            P.coletar_downloads()
        self.assertEqual(P.estado["downloads"], [])


class TestColetarNoticias(Base):
    @staticmethod
    def rss(*titulos):
        itens = "".join(f"<item><title><![CDATA[{t}]]></title><link>https://n.invalid/{i}</link></item>" for i, t in enumerate(titulos))
        return f"<rss><channel>{itens}<item><link>sem titulo</link></item></channel></rss>".encode()

    def test_intercala_as_fontes(self):
        tab = {"tecnoblog": self.rss("T1", "T2 &amp; cia", "T3"), "g1.globo": self.rss("G1")}
        with mock.patch.object(P, "pedir", responder(tab)) as p:
            P.coletar_noticias()
        n = P.estado["noticias"]
        self.assertEqual([x["titulo"] for x in n], ["T1", "G1", "T2 & cia", "T3"])
        self.assertEqual(n[0], {"fonte": "TECNOBLOG", "titulo": "T1", "link": "https://n.invalid/0"})
        self.assertTrue(all(c["bruto"] for c in p.chamadas))

    def test_no_maximo_8_por_fonte_e_fonte_fora(self):
        with mock.patch.object(P, "pedir", responder({"tecnoblog": self.rss(*[f"T{i}" for i in range(20)]), "g1.globo": http_erro(503)})):
            P.coletar_noticias()
        self.assertEqual(len(P.estado["noticias"]), 8)
        self.assertIn("ERRO notícias G1 SP", self.saida.getvalue())

    def test_tudo_fora_mantem_as_anteriores(self):
        P.estado["noticias"] = [{"titulo": "antiga"}]
        with mock.patch.object(P, "pedir", responder({"tecnoblog": socket.timeout("t"), "g1.globo": b"<html>sem itens</html>"})):
            P.coletar_noticias()
        self.assertEqual(P.estado["noticias"], [{"titulo": "antiga"}])


class TestColetarClima(Base):
    def test_clima(self):
        c = {"current": {"temperature_2m": 21.46, "weather_code": 63}, "daily": {"temperature_2m_min": [15.5], "temperature_2m_max": [27.4]}}
        with mock.patch.object(P, "pedir", responder({"open-meteo": c})):
            P.coletar_clima()
        self.assertEqual(P.estado["clima"], {"temp": "21,5", "texto": "Chuva", "min": 16, "max": 27})
        c["current"]["weather_code"] = 1234
        with mock.patch.object(P, "pedir", responder({"open-meteo": c})):
            P.coletar_clima()
        self.assertEqual(P.estado["clima"]["texto"], "—")

    def test_resposta_incompleta_sobe(self):
        with mock.patch.object(P, "pedir", responder({"open-meteo": {"current": {}}})), self.assertRaises(KeyError):
            P.coletar_clima()


class TestColetarRede(Base):
    def setUp(self):
        super().setUp()
        P._rede_antes.clear()
        self.addCleanup(P._rede_antes.clear)

    def rodar(self, contadores):
        rrd = [{"time": 1, "netin": 125000, "netout": 12500}, {"time": 2}] + [{"time": i, "netin": 0, "netout": 0} for i in range(3, 80)]
        recursos = [{"type": "lxc", "vmid": v, "status": "running", "netin": i, "netout": o} for v, (i, o) in contadores.items()]
        recursos.append({"type": "qemu", "vmid": 103, "status": "stopped", "netin": 1, "netout": 1})
        recursos.append({"type": "node", "node": "prox", "status": "online", "netin": 9, "netout": 9})
        P._recursos.update(v=None, t=0.0)  # leitura nova a cada rodada

        def pve(c):
            return rrd if c.startswith("nodes/prox/rrddata") else recursos
        with mock.patch.object(P, "pve", pve):
            P.coletar_rede()
        return P.estado["rede"]

    def test_primeira_leitura_sem_top_depois_com(self):
        r = self.rodar({200: (0, 0), 206: (1000, 0)})
        self.assertIsNone(r["top"])
        self.assertEqual(len(r["serie"]), 60)
        P._rede_antes["t"] -= 10  # 10 s entre as leituras
        r = self.rodar({200: (1250000, 0), 206: (500, 0)})  # 206 zerou o contador (reiniciou): fica de fora
        self.assertEqual((r["top"]["ct"], r["top"]["nome"]), ("200", "asf"))
        self.assertAlmostEqual(r["top"]["down"], 1.0, delta=0.05)

    def test_mesma_leitura_mantem_o_top(self):
        self.rodar({200: (0, 0)})
        P._rede_antes["t"] -= 10
        primeiro = self.rodar({200: (1250000, 0)})["top"]
        self.assertEqual(primeiro["ct"], "200")
        # acordou antes da validade do cache: mesma leitura → sem divisão por zero, top de antes
        with mock.patch.object(P, "pve", lambda c: [] if "rrd" in c else self.fail("não devia pedir de novo")):
            P.coletar_rede()
        self.assertEqual(P.estado["rede"]["top"], primeiro)

    def test_rrd_vira_mbps(self):
        P._rede_antes.clear()
        with mock.patch.object(P, "pve", lambda c: [{"time": 1, "netin": 125000, "netout": 12500}] if "rrd" in c else []):
            P.coletar_rede()
        self.assertEqual(P.estado["rede"]["serie"], [{"t": 1, "down": 1.0, "up": 0.1}])


# ---------- economia ----------
def chart(preco=5.0, ant=4.0, closes=(1.0, None, 2.0), hora=None, periodo=None):
    meta = {"regularMarketPrice": preco, "chartPreviousClose": ant, "regularMarketTime": hora or time.time()}
    if periodo:
        meta["currentTradingPeriod"] = {"regular": periodo}
    return {"meta": meta, "timestamp": list(range(len(closes))), "indicators": {"quote": [{"close": list(closes)}]}}


class TestEconomia(Base):
    def setUp(self):
        super().setUp()
        P.eco.update(ativos={}, series={}, pregoes={}, indicadores={}, sucesso=0)

    def test_yahoo_url(self):
        with mock.patch.object(P, "pedir", responder({"query1.finance.yahoo.com": {"chart": {"result": [{"x": 1}]}}})) as p:
            self.assertEqual(P.yahoo("^BVSP", "1m"), {"x": 1})
        self.assertIn("/chart/%5EBVSP?range=1mo&interval=60m", p.chamadas[0]["url"])

    def test_enxugar(self):
        self.assertEqual(P.enxugar(chart(closes=(1.23456, None, 2.0))), [[0, 1.2346], [2, 2.0]])
        self.assertEqual(P.enxugar({"indicators": {"quote": [{}]}}), [])
        pts = P.enxugar(chart(closes=[float(i) for i in range(1000)]))
        self.assertEqual(len(pts), P.PONTOS_ECO)
        self.assertEqual(pts[-1], [999, 999.0])  # o último ponto sempre fica

    def test_cotacoes(self):
        agora = time.time()

        def yahoo(simbolo, faixa):
            if simbolo == "BTC-USD":
                raise socket.timeout("t")
            if simbolo == "^DJI":
                return {"meta": {}}  # sem preço: pula
            if simbolo == "^BVSP":
                return chart(100, 0, periodo={"start": agora - 60, "end": agora + 60}, hora=agora - 10)
            if simbolo == "^GSPC":
                return chart(100, 50, periodo={"start": agora - 60, "end": agora + 60}, hora=agora - 3600)  # feriado
            return chart()
        with mock.patch.object(P, "yahoo", yahoo):
            P.coletar_cotacoes()
        a = P.eco["ativos"]
        self.assertEqual(set(a), {"usd", "eur", "ibov", "sp500", "nasdaq"})
        self.assertEqual(a["usd"]["var"], 25.0)
        self.assertIsNone(a["ibov"]["var"])  # sem fechamento anterior
        self.assertTrue(P.eco["pregoes"]["b3"]["aberto"])
        self.assertFalse(P.eco["pregoes"]["nyse"]["aberto"])
        self.assertEqual(P.eco["series"]["usd"]["1d"], [[0, 1.0], [2, 2.0]])
        self.assertIn("ERRO economia BTC-USD", self.saida.getvalue())
        self.assertFalse(P.economia()["fora"])

    def test_yahoo_fora_mantem_e_avisa(self):
        with mock.patch.object(P, "yahoo", side_effect=http_erro(429)):
            P.coletar_cotacoes()
        self.assertEqual(P.eco["ativos"], {})
        self.assertEqual(P.eco["sucesso"], 0)
        self.assertTrue(P.economia()["fora"])

    def test_historico(self):
        def yahoo(simbolo, faixa):
            if faixa == "1a" and simbolo == "BRL=X":
                raise ValueError("json")
            return chart(closes=(1.0,)) if simbolo != "EURBRL=X" else chart(closes=(None,))
        with mock.patch.object(P, "yahoo", yahoo), mock.patch.object(P, "time", types.SimpleNamespace(sleep=lambda s: None, time=time.time)):
            P.coletar_historico()
        s = P.eco["series"]
        self.assertEqual(s["usd"], {"1m": [[0, 1.0]]})
        self.assertNotIn("eur", s)  # série vazia não apaga nada
        self.assertEqual(s["ibov"]["1a"], [[0, 1.0]])

    def test_indicadores(self):
        def sgs(url, headers):
            if "432/" in url:
                return [{"data": "10/12/2026", "valor": "15.00"}, {"data": "09/11/2026", "valor": "14.75"}]
            if "13522/" in url:
                return [{"data": "01/10/2026", "valor": "4.5"}, {"data": "01/11/2026", "valor": "4.00"}]
            raise http_erro(500)
        with mock.patch.object(P, "pedir", responder({"api.bcb.gov.br": sgs})):
            P.coletar_indicadores()
        i = P.eco["indicadores"]
        self.assertEqual(i["selic"], {"valor": 15.0, "data": "10/12/2026"})
        self.assertEqual(i["ipca"], {"valor": 4.0, "data": "01/11/2026"})  # a mais nova, mesmo fora de ordem
        self.assertEqual(i["real"], {"valor": 10.58})
        self.assertNotIn("cdi", i)
        self.assertIn("ERRO indicador cdi", self.saida.getvalue())

    def test_indicadores_vazios_ou_invalidos(self):
        with mock.patch.object(P, "pedir", responder({"api.bcb.gov.br": []})):
            P.coletar_indicadores()  # max() de lista vazia: erro tratado
        self.assertEqual(P.eco["indicadores"], {})


# ---------- FURIA ----------
def bloco_jogo(ts, a, b, placar=("", ""), torneio=True):
    def lado(nome, nos, p):
        sel = ' class="selflink"' if nos else ""
        return (f'<div class="match-info-opponent-row"><span class="name"><a href="/x" title="{nome}"{sel}>{nome[:4]}</a></span>'
                f'<span class="match-info-opponent-score">{p}</span></div>')
    t = ('<div class="match-info-tournament-name"><a href="/counterstrike/BLAST/Premier/2026#Final" title="t"><span>'
         'BLAST Premier &amp; Final - Playoffs</span></a></div>') if torneio else ""
    return (f'<div class="match-info match-info--vertical"><span data-timestamp="{ts}"></span>{t}'
            f'<span class="match-info-stage">Grand <b>Final</b></span>{lado(*a, placar[0])}{lado(*b, placar[1])}</div>')


def partida(a, b, venceu=0, ts=None):
    def lado(nome, curto, p, v):
        win = '<div class="brkts-opponent-win"></div>' if v else ""
        return (f'<div class="brkts-opponent-entry" aria-label="{nome}">{win}<div class="team-shortname">{curto}</div>'
                f'<div class="brkts-opponent-score-inner">{p}</div></div>')
    pop = f'<div class="brkts-popup"><span data-timestamp="{ts}"></span></div>' if ts else ""
    return f'<div class="brkts-match">{lado(*a, venceu == 1)}{lado(*b, venceu == 2)}{pop}</div>'


def chave(final, semis, secao="Playoffs"):
    cab = ('<div class="brkts-header-div">Semifinais<div class="brkts-header-option"></div></div>'
           '<div class="brkts-header-div">Final<div class="brkts-header-option"></div></div>')
    baixo = "".join(f'<div class="brkts-round-lower"><div class="brkts-round-center">{s}</div></div>' for s in semis)
    return f'<h3 id="{secao}">x</h3><div class="brkts-bracket">{cab}<div class="brkts-round-center">{final}</div>{baixo}</div>'


class TestFuria(Base):
    def test_ler_furia(self):
        pagina = ("<p>cabeçalho</p>" + bloco_jogo(1765000000, ("FURIA", True), ("Team Vitality", False), ("1", "0"))
                  + bloco_jogo(1765100000, ("Team Spirit", False), ("FURIA", True), torneio=False)
                  + '<div class="match-info match-info--vertical">sem horário</div>'
                  + '<div class="match-info match-info--vertical"><span data-timestamp="5"></span>um lado só</div>')
        j = P.ler_furia(pagina)
        self.assertEqual(len(j), 2)
        self.assertEqual(j[0], {"t": 1765000000, "contra": "Team Vitality", "torneio": "BLAST Premier & Final - Playoffs",
                                "pagina": "BLAST/Premier/2026", "fase": "Grand Final", "placar": ["1", "0"]})
        self.assertEqual((j[1]["contra"], j[1]["torneio"], j[1]["pagina"]), ("Team Spirit", "", ""))

    def test_ler_e_escolher_chave(self):
        final = partida(("FURIA", "FUR", "2"), ("Team Spirit", "SPI", "1"), venceu=1, ts=1765000000)
        semis = [partida(("FURIA", "FUR", "2"), ("MOUZ", "MOU", "0"), 1), partida(("Team Spirit", "SPI", "2"), ("G2", "G2", "1"), 1)]
        outra = chave(partida(("A", "A", "1"), ("B", "B", "0")), [], secao="Grupo_A")
        cs = P.ler_chaves("<div>antes da chave</div>" + outra + chave(final, semis) + '<div class="brkts-bracket"></div>')
        self.assertEqual(len(cs), 2)  # chave sem partidas some
        c = cs[1]
        self.assertEqual((c["secao"], c["fases"]), ("Playoffs", ["Semifinais", "Final"]))
        self.assertEqual([len(r) for r in c["rodadas"]], [2, 1])
        f = c["rodadas"][1][0]
        self.assertEqual(f["t"], 1765000000)
        self.assertEqual(f["lados"][0], {"nome": "FURIA", "curto": "FUR", "placar": "2", "venceu": True})
        self.assertFalse(f["lados"][1]["venceu"])
        self.assertIs(P.escolher_chave(cs), cs[1])
        self.assertNotIn("caminho", cs[1])
        self.assertIsNone(P.escolher_chave(cs[:1]))

    def test_chave_grande_vira_caminho(self):
        semis = [partida((f"T{i}", f"T{i}", "1"), ("X", "X", "0")) for i in range(5)] + [partida(("FURIA", "FUR", "1"), ("Y", "Y", "0"))]
        c = P.escolher_chave(P.ler_chaves(chave(partida(("Z", "Z", ""), ("W", "W", "")), semis)))
        self.assertTrue(c["caminho"])
        self.assertEqual(len(c["rodadas"]), 1)  # a final ainda não tem a FURIA
        self.assertEqual(c["rodadas"][0][0]["lados"][0]["nome"], "FURIA")

    def tempo_falso(self):
        dormiu = []
        return mock.patch.object(P, "time", types.SimpleNamespace(time=time.time, sleep=dormiu.append)), dormiu

    def test_coletar_furia(self):
        agora = int(time.time())
        pag = bloco_jogo(agora + 3600, ("FURIA", True), ("MOUZ", False))
        lp = {"page=FURIA&": {"parse": {"text": {"*": pag}}},
              "page=BLAST/Premier/2026&": {"parse": {"text": {"*": chave(partida(("FURIA", "FUR", ""), ("MOUZ", "MOU", "")), [])}}}}
        t, dormiu = self.tempo_falso()
        with t, mock.patch.object(P, "pedir", responder(lp)) as p:
            P.coletar_furia()
        self.assertEqual(dormiu, [31])  # regra da Liquipedia: 1 parse a cada 30 s
        self.assertEqual(P.furia["jogos"][0]["contra"], "MOUZ")
        self.assertEqual(P.furia["chave"]["torneio"], "BLAST Premier & Final")
        self.assertTrue(all(c["headers"]["User-Agent"].startswith("homelab-painel/") for c in p.chamadas))

    def test_coletar_furia_sem_jogo(self):
        P.furia["chave"] = {"velha": 1}
        t, dormiu = self.tempo_falso()
        with t, mock.patch.object(P, "pedir", responder({"page=FURIA&": {"parse": {"text": {"*": "<p>nada</p>"}}}})):
            P.coletar_furia()
        self.assertEqual((P.furia["jogos"], P.furia["chave"], dormiu), ([], None, []))

    def test_coletar_furia_erros_sobem(self):
        for erro in (http_erro(429), socket.timeout("t"), ValueError("json")):
            with self.subTest(erro=repr(erro)), mock.patch.object(P, "pedir", responder({"liquipedia": erro})), self.assertRaises(type(erro)):
                P.coletar_furia()

    def test_achar(self):
        d = {"a": [{"b": None}, {"x": {"team1": 3}}], "c": 1}
        self.assertEqual(P.achar(d, "team1"), 3)
        self.assertEqual(P.achar(d, "nada", "c"), 1)
        self.assertIsNone(P.achar([1, "x"], "a"))


class TestVivo(Base):
    def setUp(self):
        super().setUp()
        P.furia["cito"].update(dia="", gastos=0, mes="", gastos_mes=0, id=None, ultimo=0)
        P.furia.update(jogos=[{"t": time.time() - 600}], vivo=None)
        p = mock.patch.dict(P.os.environ, {"CITO_API_KEY": "falsa"})
        p.start()
        self.addCleanup(p.stop)

    ESTADO = {"data": {"team1": {"name": "Team Vitality"}, "team2": {"name": "FURIA"}, "roundScore": {"team1": 5, "team2": 9},
                       "score": {"team1": 0, "team2": 1}, "currentRound": 15, "roundTimeSeconds": 80, "bombPlanted": True,
                       "map": {"name": "de_mirage"}}}

    def test_placar_do_lado_da_furia(self):
        tab = {"/live/77/state": self.ESTADO, "/live": {"data": [{"id": 1, "times": "A x B"}, {"matchId": 77, "times": "FURIA x Vitality"}]}}
        with mock.patch.object(P, "pedir", responder(tab)) as p:
            P.coletar_vivo()
        v = P.furia["vivo"]
        self.assertEqual((v["rounds"], v["mapas"], v["round"], v["tempo"], v["bomba"], v["mapa"]),
                         ([9, 5], [1, 0], 15, 80, True, "de_mirage"))
        self.assertEqual(P.furia["cito"]["gastos"], 2)
        self.assertEqual(p.chamadas[0]["headers"], {"x-api-key": "falsa"})
        with mock.patch.object(P, "pedir", side_effect=AssertionError("cedo demais")):
            P.coletar_vivo()  # menos de CITO_INTERVALO desde o último: não gasta pedido

    def test_rounds_em_lista_e_furia_time1(self):
        P.furia["cito"]["id"] = 5
        e = {"team1": {"name": "FURIA"}, "roundScore": [3, 4], "score": [1, 1], "mapName": "de_nuke"}
        with mock.patch.object(P, "pedir", responder({"/live/5/state": e})):
            P.coletar_vivo()
        self.assertEqual((P.furia["vivo"]["rounds"], P.furia["vivo"]["mapas"]), ([3, 4], [None, None]))

    def test_sem_jogo_da_furia_na_cito(self):
        with mock.patch.object(P, "pedir", responder({"/live": [{"id": 1, "times": "A x B"}]})):
            P.coletar_vivo()
        self.assertIsNone(P.furia["cito"]["id"])
        self.assertIsNone(P.furia["vivo"])

    def test_sem_chave_ou_sem_jogo_nao_pede(self):
        P.furia["vivo"] = {"velho": 1}
        with mock.patch.object(P, "pedir", side_effect=AssertionError("não devia pedir")):
            with mock.patch.dict(P.os.environ, {"CITO_API_KEY": ""}):
                P.coletar_vivo()
            self.assertIsNone(P.furia["vivo"])
            P.furia["jogos"] = [{"t": time.time() + 3600}]
            P.coletar_vivo()
            P.furia["jogos"] = [{"t": time.time() - 7 * 3600}]
            P.coletar_vivo()
        self.assertIsNone(P.furia["vivo"])

    def test_erro_da_cito_sobe(self):
        with mock.patch.object(P, "pedir", responder({"/live": http_erro(500)})), self.assertRaises(urllib.error.HTTPError):
            P.coletar_vivo()

    def test_resumo(self):
        agora = time.time()
        P.furia.update(jogos=[{"t": agora + 100}, {"t": agora - 100}, {"t": agora - 7 * 3600}], quando=agora, chave=None,
                       vivo={"recebido": agora - 400})
        r = P.furia_resumo()
        self.assertEqual([j["ao_vivo"] for j in r["jogos"]], [True, False])
        self.assertIsNone(r["vivo"])  # placar velho (>5 min) some
        self.assertFalse(r["fora"])
        self.assertTrue(r["cito"])


class TestAvisosLinhasRuins(Base):
    def test_linha_sem_data_e_ignorada(self):
        P.ler_avisos("sem data no começo\n\n2026-12-08 10:00 hora sem segundos\n" + time.strftime("%Y-%m-%d %H:%M:%S") + " ok")
        self.assertEqual([a["txt"] for a in P.estado["avisos"]], ["ok"])


class TestCitoGravar(Base):
    def test_pasta_sem_permissao_so_avisa(self):
        with mock.patch.object(P, "CITO_CONTA", "/caminho/que/nao/existe/cito.json"):
            P._cito_gravar()
        self.assertIn("ERRO cito (conta)", self.saida.getvalue())


if __name__ == "__main__":
    unittest.main()
