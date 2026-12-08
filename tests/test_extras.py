"""Testes do host/homelab-painel-extras.py sem rede, sem lxc-attach real e sem gravar fora de pastas temporárias.

    python3 -m unittest discover -s tests -t .

O script não é um módulo: no fim ele coleta, lê o token e faz o POST assim que é carregado. Por isso os testes
executam só a parte de cima do arquivo (até `dados = coletar()`) num dicionário, e o teste de ponta a ponta executa o
arquivo inteiro com o cache e o token trocados por arquivos temporários e com subprocess/urlopen falsos.
Os trechos que rodam dentro dos CTs (KUMA, SPEEDTEST, LUCKY, ASF) são executados aqui contra bancos SQLite
temporários com o esquema mínimo, com os caminhos trocados no texto.
"""
import contextlib
import datetime as dt
import gc
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import warnings
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARQ = os.path.join(RAIZ, "host", "homelab-painel-extras.py")
with open(ARQ, encoding="utf-8") as _f:
    FONTE = _f.read()
CORTE = "\ndados = coletar()\n"
assert CORTE in FONTE, "o ponto de corte dos testes sumiu do homelab-painel-extras.py"


def carregar(cache):
    """Parte de cima do script (constantes e funções), com o CACHE apontando para um arquivo temporário."""
    ns = {"__name__": "extras_teste", "__file__": ARQ}
    exec(compile(FONTE.split(CORTE)[0], ARQ, "exec"), ns)
    ns["CACHE"] = cache
    return ns


def sem_aviso_de_arquivo(caso):
    """O script abre arquivos sem `with` (roda e sai); no teste isso só vira ResourceWarning: silencia no teste."""
    w = warnings.catch_warnings()
    w.__enter__()
    caso.addCleanup(w.__exit__, None, None, None)
    warnings.simplefilter("ignore", ResourceWarning)


def resultado(rc=0, out="", err=""):
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=out, stderr=err)


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="extras-teste-")
        self.addCleanup(self.tmp.cleanup)
        self.cache = os.path.join(self.tmp.name, "sub", "extras-cache.json")
        self.E = carregar(self.cache)
        sem_aviso_de_arquivo(self)


class TestLimpar(Temp):
    """O que sai dos CTs não é confiável: só passam as chaves esperadas, com o tipo certo."""

    def test_tudo_certo_passa(self):
        r = self.E["limpar"]({"Pi-hole": 99.5, "Caddy": 100},
                             [{"quando": "2026-12-08 10:00:00", "ping": 12.3, "down": 500, "up": 300}],
                             {"conectado": True, "pausado": False, "titulo": "Musica", "artista": "Banda", "duracao": 180000,
                              "capa": "https://exemplo/capa.jpg", "atualizado": "2026-12-08 10:00:00", "fila": 2},
                             {"online": 30, "ativas": 35, "total": 35, "gratis_hoje": 2, "licencas_hoje": 70})
        self.assertEqual(r["kuma"], {"Pi-hole": 99.5, "Caddy": 100})
        self.assertEqual(r["speedtest"][0]["down"], 500)
        self.assertEqual(r["lucky"]["titulo"], "Musica")
        self.assertTrue(r["lucky"]["conectado"])
        self.assertEqual(r["asf"]["licencas_hoje"], 70)

    def test_tipos_errados_viram_none(self):
        r = self.E["limpar"]([1, 2], "x", "y", 5)
        self.assertEqual(r, {"kuma": None, "speedtest": None, "lucky": None, "asf": None})
        self.assertEqual(self.E["limpar"](None, None, None, None)["kuma"], None)

    def test_kuma_so_numeros_e_nome_curto(self):
        r = self.E["limpar"]({"a" * 300: 50, "texto": "99", "bool": True, "nulo": None}, [], {}, {})["kuma"]
        self.assertEqual(r, {"a" * 80: 50})  # bool não conta como número; nome cortado em 80

    def test_speedtest_limite_e_itens_ruins(self):
        lista = [{"quando": "2026-12-08 10:00:00.123456", "ping": "1", "down": True, "up": 3}] + ["x", 7] * 5 + \
                [{"quando": "q", "ping": 1, "down": 2, "up": 3}] * 100
        r = self.E["limpar"]({}, lista, {}, {})["speedtest"]
        self.assertEqual(len(r), 48 - 10)  # corta a lista em 48 ANTES de jogar fora o que não é dict
        self.assertEqual(r[0], {"quando": "2026-12-08 10:00:00", "ping": None, "down": None, "up": 3})
        self.assertEqual(set(r[1]), {"quando", "ping", "down", "up"})

    def test_lucky_chaves_extras_somem_e_textos_cortados(self):
        r = self.E["limpar"]({}, [], {"conectado": "sim", "pausado": 1, "titulo": "t" * 999, "capa": "c" * 999,
                                      "atualizado": "a" * 99, "comando": "rm -rf /", "fila": "3"}, {})["lucky"]
        self.assertFalse(r["conectado"])  # só True de verdade conta
        self.assertFalse(r["pausado"])
        self.assertEqual(len(r["titulo"]), 200)
        self.assertEqual(len(r["capa"]), 500)
        self.assertEqual(len(r["atualizado"]), 40)
        self.assertIsNone(r["artista"])
        self.assertIsNone(r["fila"])
        self.assertNotIn("comando", r)

    def test_asf_so_as_cinco_chaves(self):
        r = self.E["limpar"]({}, [], {}, {"online": 1, "extra": 2, "total": "35"})["asf"]
        self.assertEqual(r, {"online": 1, "ativas": None, "total": None, "gratis_hoje": None, "licencas_hoje": None})


class TestNoCt(Temp):
    def test_comando_e_json(self):
        with mock.patch("subprocess.run", return_value=resultado(0, '{"a": 1}\n')) as run:
            self.assertEqual(self.E["no_ct"](205, "print(1)"), {"a": 1})
        args, kw = run.call_args
        self.assertEqual(args[0], ["lxc-attach", "-n", "205", "--clear-env", "--", "python3", "-c", "print(1)"])
        self.assertEqual(kw["timeout"], 40)

    def test_falhas_viram_none(self):
        for efeito in (resultado(1, '{"a": 1}'), resultado(0, ""), resultado(0, "   \n"), resultado(0, "não é json"),
                       subprocess.TimeoutExpired("lxc-attach", 40), FileNotFoundError("lxc-attach")):
            with self.subTest(efeito=efeito):
                kw = {"side_effect": efeito} if isinstance(efeito, Exception) else {"return_value": efeito}
                with mock.patch("subprocess.run", **kw):
                    self.assertIsNone(self.E["no_ct"](201, "x"))

    def test_energia(self):
        with mock.patch("subprocess.run", return_value=resultado(0, '{"watts": 20}')) as run:
            self.assertEqual(self.E["energia"](), {"watts": 20})
        self.assertEqual(run.call_args[0][0], ["/usr/local/bin/homelab-energia.py"])
        for efeito in (resultado(2, "{}"), resultado(0, ""), subprocess.TimeoutExpired("x", 60)):
            kw = {"side_effect": efeito} if isinstance(efeito, Exception) else {"return_value": efeito}
            with mock.patch("subprocess.run", **kw):
                self.assertIsNone(self.E["energia"]())


class TestColetar(Temp):
    CT = {205: "KUMA", 208: "SPEEDTEST", 201: "LUCKY", 200: "ASF"}

    def preparar(self, respostas=None, energia={"watts": 20}):
        """Troca no_ct/energia por falsos que registram as chamadas."""
        self.chamadas = []
        resp = {"KUMA": {"Pi-hole": 99.9}, "SPEEDTEST": [{"quando": "q", "ping": 1, "down": 2, "up": 3}],
                "LUCKY": {"conectado": True, "titulo": "t"}, "ASF": {"online": 1}}
        resp.update(respostas or {})
        trava = threading.Lock()

        def no_ct(ct, codigo):
            nome = self.CT[ct]
            self.assertIs(codigo, self.E[nome])  # cada CT recebe o trecho certo
            with trava:
                self.chamadas.append(nome)
            return resp[nome]

        def ener():
            with trava:
                self.chamadas.append("ENERGIA")
            return energia
        self.E["no_ct"] = no_ct
        self.E["energia"] = ener

    def gravar_cache(self, conteudo):
        os.makedirs(os.path.dirname(self.cache), exist_ok=True)
        with open(self.cache, "w") as f:
            f.write(conteudo if isinstance(conteudo, str) else json.dumps(conteudo))

    def ler_cache(self):
        with open(self.cache) as f:
            return json.load(f)

    def test_sem_cache_le_tudo_e_grava(self):
        self.preparar()
        r = self.E["coletar"]()
        self.assertEqual(sorted(self.chamadas), ["ASF", "ENERGIA", "KUMA", "LUCKY", "SPEEDTEST"])
        self.assertEqual(set(r), {"kuma", "speedtest", "lucky", "asf", "energia"})
        self.assertEqual(r["kuma"], {"Pi-hole": 99.9})
        self.assertEqual(r["energia"], {"watts": 20})
        c = self.ler_cache()
        self.assertEqual(set(c), {"kuma", "speedtest"})  # só o que tem VALIDADE vai para o cache
        self.assertAlmostEqual(c["kuma"]["em"], time.time(), delta=5)
        self.assertFalse(os.path.exists(self.cache + ".tmp"))

    def test_cache_valido_evita_kuma_e_speedtest(self):
        agora = time.time()
        self.gravar_cache({"kuma": {"em": agora - 100, "valor": {"Velho": 50}},
                           "speedtest": {"em": agora - 100, "valor": [{"quando": "v", "ping": 9, "down": 9, "up": 9}]}})
        antes = os.stat(self.cache).st_mtime_ns
        self.preparar()
        r = self.E["coletar"]()
        self.assertEqual(sorted(self.chamadas), ["ASF", "ENERGIA", "LUCKY"])
        self.assertEqual(r["kuma"], {"Velho": 50})
        self.assertEqual(r["speedtest"][0]["quando"], "v")
        self.assertEqual(os.stat(self.cache).st_mtime_ns, antes)  # nada novo: o cache não é regravado

    def test_validade_separada(self):
        agora = time.time()
        # kuma vale 30 min, speedtest 10 min: com 15 min, só o speedtest é lido de novo
        self.gravar_cache({"kuma": {"em": agora - 900, "valor": {"Velho": 50}},
                           "speedtest": {"em": agora - 900, "valor": []}})
        self.preparar()
        r = self.E["coletar"]()
        self.assertIn("SPEEDTEST", self.chamadas)
        self.assertNotIn("KUMA", self.chamadas)
        self.assertEqual(r["kuma"], {"Velho": 50})
        c = self.ler_cache()
        self.assertEqual(c["kuma"]["valor"], {"Velho": 50})
        self.assertEqual(c["speedtest"]["valor"][0]["quando"], "q")

    def test_falha_nao_apaga_o_cache(self):
        agora = time.time()
        self.gravar_cache({"kuma": {"em": agora - 4000, "valor": {"Velho": 50}}})
        self.preparar({"KUMA": None})
        r = self.E["coletar"]()
        self.assertIn("KUMA", self.chamadas)
        self.assertIsNone(r["kuma"])  # comportamento atual: rodada que falhou manda None, não o valor velho
        self.assertEqual(self.ler_cache()["kuma"], {"em": agora - 4000, "valor": {"Velho": 50}})

    def test_valor_none_no_cache_nao_vale(self):
        self.gravar_cache({"kuma": {"em": time.time(), "valor": None}})
        self.preparar()
        self.E["coletar"]()
        self.assertIn("KUMA", self.chamadas)

    def test_cache_corrompido_e_ignorado(self):
        self.gravar_cache("{meio arquivo")
        self.preparar()
        self.assertEqual(self.E["coletar"]()["kuma"], {"Pi-hole": 99.9})
        self.assertEqual(set(self.ler_cache()), {"kuma", "speedtest"})

    def test_cache_json_que_nao_e_objeto(self):
        # Corrigido na v1.3.4: cache que é JSON válido mas fora do formato ("[]", "null", entrada que não é objeto ou
        # sem "em" numérico) é ignorado como o corrompido, em vez de derrubar a coleta com TypeError.
        for conteudo in ("[]", "null", '{"kuma": 5}', '{"kuma": {"valor": {"x": 1}, "em": "ontem"}}'):
            self.gravar_cache(conteudo)
            self.preparar()
            self.assertEqual(self.E["coletar"]()["kuma"], {"Pi-hole": 99.9})

    def test_dados_dos_cts_passam_pelo_limpar(self):
        self.preparar({"LUCKY": {"conectado": "sim", "titulo": 5, "x": 1}, "ASF": ["lista"]})
        r = self.E["coletar"]()
        self.assertEqual(r["lucky"]["conectado"], False)
        self.assertIsNone(r["lucky"]["titulo"])
        self.assertIsNone(r["asf"])

    def test_consultas_ao_mesmo_tempo(self):
        self.preparar()
        lento_ct, lento_en = self.E["no_ct"], self.E["energia"]
        self.E["no_ct"] = lambda ct, c: (time.sleep(0.3), lento_ct(ct, c))[1]
        self.E["energia"] = lambda: (time.sleep(0.3), lento_en())[1]
        t = time.monotonic()
        self.E["coletar"]()
        self.assertLess(time.monotonic() - t, 1.0)  # 5 x 0,3 s em série seria 1,5 s


class TestTrechosDosCts(unittest.TestCase):
    """Executa os trechos que vão para dentro dos CTs contra bancos temporários (caminhos trocados no texto)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="extras-ct-")
        self.addCleanup(self.tmp.cleanup)
        self.E = carregar(os.path.join(self.tmp.name, "cache.json"))

    def rodar(self, nome, trocas):
        codigo = self.E[nome]
        for velho, novo in trocas.items():
            self.assertIn(velho, codigo)
            codigo = codigo.replace(velho, novo)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)  # os trechos abrem arquivos sem `with` (rodam e saem)
            exec(compile(codigo, nome, "exec"), {"__name__": "__main__"})
            gc.collect()
        return json.loads(saida.getvalue())

    def banco(self, nome, sql, linhas=()):
        p = os.path.join(self.tmp.name, nome)
        c = sqlite3.connect(p)
        c.executescript(sql)
        for q, args in linhas:
            c.execute(q, args)
        c.commit()
        c.close()
        return p

    def test_kuma(self):
        agora = int(time.time())
        p = self.banco("kuma.db", "create table monitor (id integer primary key, name text);"
                                  "create table stat_daily (monitor_id int, timestamp int, up int, down int);",
                       [("insert into monitor values (1, 'Pi-hole'), (2, 'Caddy'), (3, 'Sem dado')", ()),
                        ("insert into stat_daily values (1, ?, 1430, 10), (1, ?, 1440, 0), (1, ?, 0, 9999)",
                         (agora - 86400, agora - 2 * 86400, agora - 40 * 86400)),
                        ("insert into stat_daily values (2, ?, 0, 0), (3, ?, 5, 0)", (agora - 3600, agora - 31 * 86400))])
        r = self.rodar("KUMA", {"/opt/monitoring/uptime-kuma/data/kuma.db": p})
        # dia de 40 dias atrás fica de fora; monitor sem nenhuma checagem no período não aparece
        self.assertEqual(r, {"Pi-hole": round(100 * 2870 / 2880, 2)})

    def test_speedtest(self):
        sql = "create table results (id integer primary key, created_at text, ping real, download int, upload int, status text);"
        linhas = [("insert into results (created_at, ping, download, upload, status) values (?, ?, ?, ?, ?)",
                   (f"2026-12-08 {h:02d}:00:00", 10.04 + h, 62_500_000, 12_500_000, "completed" if h != 20 else "failed"))
                  for h in range(30)]
        linhas.append(("insert into results (created_at, ping, download, upload, status) values ('x', null, null, null, 'completed')", ()))
        p = self.banco("speed.db", sql, linhas)
        r = self.rodar("SPEEDTEST", {"/opt/speedtest-tracker/config/database.sqlite": p})
        self.assertEqual(len(r), 24)
        self.assertEqual(r[-1], {"quando": "x", "ping": 0, "down": 0, "up": 0})  # nulos viram 0; mais nova por último
        self.assertEqual(r[-2]["quando"], "2026-12-08 29:00:00")
        self.assertEqual(r[-2]["down"], 500)  # bytes/s → Mbps
        self.assertEqual(r[-2]["up"], 100)
        self.assertEqual(r[-2]["ping"], 39.0)
        self.assertNotIn("2026-12-08 20:00:00", [x["quando"] for x in r])  # só os completos
        self.assertEqual(r[0]["quando"], "2026-12-08 06:00:00")

    def test_lucky(self):
        sql = ("create table player_state (connected int, paused int, current_title text, current_author text,"
               " current_length_ms int, current_artwork_url text, updated_at text); create table queue_entries (id int);")
        vazio = self.banco("vazio.db", sql)
        self.assertIsNone(self.rodar("LUCKY", {"/opt/discord/lucky/data/player.db": vazio}))
        p = self.banco("player.db", sql, [
            ("insert into player_state values (1, 0, 'Velha', 'A', 1, null, '2026-12-08 09:00')", ()),
            ("insert into player_state values (1, 1, 'Nova', 'B', 200000, 'http://capa', '2026-12-08 10:00')", ()),
            ("insert into queue_entries values (1), (2), (3)", ())])
        r = self.rodar("LUCKY", {"/opt/discord/lucky/data/player.db": p})
        self.assertEqual(r, {"conectado": True, "pausado": True, "titulo": "Nova", "artista": "B", "duracao": 200000,
                             "capa": "http://capa", "atualizado": "2026-12-08 10:00", "fila": 3})

    def asf(self, agora, linhas_log):
        """Roda o trecho do ASF com config, API, `docker logs`, relógio e estado falsos. Devolve (saída, chamadas)."""
        cfg = os.path.join(self.tmp.name, "ASF.json")
        with open(cfg, "w") as f:
            json.dump({"IPCPassword": "senha-de-teste"}, f)
        bots = {"Result": {"b1": {"IsConnectedAndLoggedOn": True, "KeepRunning": True},
                           "b2": {"IsConnectedAndLoggedOn": False, "KeepRunning": True},
                           "b3": {"IsConnectedAndLoggedOn": False, "KeepRunning": False}}}
        chamadas = []

        def urlopen(req, timeout=None):
            chamadas.append(("api", req.full_url, req.get_header("Authentication")))
            return io.BytesIO(json.dumps(bots).encode())

        def run(cmd, **kw):
            desde = cmd[cmd.index("--since") + 1].replace("T", " ")
            chamadas.append(("docker", cmd))
            # como o docker: só as linhas a partir do segundo pedido (inclusive)
            return resultado(0, "\n".join(l for l in linhas_log if l[:19] >= desde), "")

        class Relogio(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return agora
        falso = types.SimpleNamespace(datetime=Relogio, date=dt.date)
        with mock.patch.dict(sys.modules, {"datetime": falso}), mock.patch("urllib.request.urlopen", urlopen), \
                mock.patch("subprocess.run", run):
            r = self.rodar("ASF", {"/opt/asf/config/ASF.json": cfg, "/var/tmp/painel-asf.json": self.est})
        return r, chamadas

    def test_asf(self):
        self.est = os.path.join(self.tmp.name, "painel-asf.json")
        log = ["2026-12-07 23:59:00|ASF|INFO|b1|ClaimFreeApp() ID: 111, Status: OK",
               "2026-12-08 08:00:00|ASF|INFO|b1|ClaimFreeApp() ID: 111, Status: OK",
               "2026-12-08 08:00:01|ASF|INFO|b2|ClaimFreeApp() ID: 111, Status: OK",
               "2026-12-08 08:00:02|ASF|INFO|b1|ClaimFreeApp() ID: 222, Status: OK",
               "2026-12-08 08:00:03|ASF|INFO|b2|ClaimFreeApp() ID: 333, Status: Fail",
               "2026-12-08 08:00:04|ASF|INFO|b2|outra coisa"]
        r, ch = self.asf(dt.datetime(2026, 12, 8, 9, 0, 0), log)
        self.assertEqual(r, {"online": 1, "ativas": 2, "total": 3, "gratis_hoje": 2, "licencas_hoje": 3})
        self.assertEqual(ch[0], ("api", "http://127.0.0.1:1242/Api/Bot/ASF", "senha-de-teste"))
        self.assertEqual(ch[1][1][:5], ["docker", "logs", "asf", "--since", "2026-12-08T00:00:00"])
        with open(self.est) as f:
            est = json.load(f)
        self.assertEqual((est["dia"], est["desde"], est["licencas"]), ("2026-12-08", "2026-12-08T09:00:00", 3))

        # próxima rodada: lê só do ponto onde parou e soma
        log.append("2026-12-08 09:01:00|ASF|INFO|b3|ClaimFreeApp() ID: 444, Status: OK")
        r, ch = self.asf(dt.datetime(2026, 12, 8, 9, 2, 0), log)
        self.assertEqual(ch[1][1][4], "2026-12-08T09:00:00")
        self.assertEqual((r["gratis_hoje"], r["licencas_hoje"]), (3, 4))

        # virada do dia zera
        r, ch = self.asf(dt.datetime(2026, 12, 9, 0, 1, 0), log)
        self.assertEqual((r["gratis_hoje"], r["licencas_hoje"]), (0, 0))
        self.assertEqual(ch[1][1][4], "2026-12-09T00:00:00")

    def test_asf_linha_no_segundo_do_corte_conta_uma_vez(self):
        # Corrigido na v1.3.4: o corte vai só até o segundo e o `docker logs --since` devolve o segundo inteiro; o
        # estado guarda quantas licenças daquele segundo já contaram ("no_corte"), então a linha não conta 2×.
        self.est = os.path.join(self.tmp.name, "painel-asf.json")
        log = ["2026-12-08 09:00:00|ASF|INFO|b1|ClaimFreeApp() ID: 111, Status: OK"]
        self.asf(dt.datetime(2026, 12, 8, 9, 0, 0, 900000), log)
        r, _ = self.asf(dt.datetime(2026, 12, 8, 9, 2, 0), log)
        self.assertEqual(r["licencas_hoje"], 1)

    def test_asf_linha_nova_no_segundo_do_corte_ainda_conta(self):
        # a correção acima não pode perder a licença gravada depois da leitura, ainda no mesmo segundo
        self.est = os.path.join(self.tmp.name, "painel-asf.json")
        log = ["2026-12-08 09:00:00|ASF|INFO|b1|ClaimFreeApp() ID: 111, Status: OK"]
        self.asf(dt.datetime(2026, 12, 8, 9, 0, 0, 500000), log)
        log.append("2026-12-08 09:00:00|ASF|INFO|b2|ClaimFreeApp() ID: 111, Status: OK")
        log.append("2026-12-08 09:00:00|ASF|INFO|b2|ClaimFreeApp() ID: 222, Status: OK")
        r, _ = self.asf(dt.datetime(2026, 12, 8, 9, 2, 0), log)
        self.assertEqual((r["gratis_hoje"], r["licencas_hoje"]), (2, 3))
        r, _ = self.asf(dt.datetime(2026, 12, 8, 9, 4, 0), log)  # e não conta de novo depois
        self.assertEqual((r["gratis_hoje"], r["licencas_hoje"]), (2, 3))


class TestScriptInteiro(unittest.TestCase):
    """Executa o arquivo todo como o cron faz, com tudo de fora trocado por falsos."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="extras-script-")
        self.addCleanup(self.tmp.cleanup)
        self.tok_arq = os.path.join(self.tmp.name, "token")
        with open(self.tok_arq, "w") as f:
            f.write("token-de-teste\n")
        self.cache = os.path.join(self.tmp.name, "lib", "cache.json")
        self.enviados = []
        sem_aviso_de_arquivo(self)

    def falso_run(self, cmd, **kw):
        if cmd[0] == "lxc-attach":
            ct = cmd[2]
            return resultado(0, json.dumps({"205": {"Pi-hole": 100}, "208": [], "201": None, "200": {"online": 3}}[ct]))
        if cmd[0] == "/usr/local/bin/homelab-energia.py":
            return resultado(0, '{"watts": 21.5}')
        raise AssertionError(f"comando inesperado: {cmd}")

    def executar(self, argv=("extras",), erro_no_post=None):
        codigo = FONTE.replace('"/var/lib/homelab-painel/extras-cache.json"', repr(self.cache)) \
                      .replace('"/etc/homelab-painel.token"', repr(self.tok_arq))
        self.assertNotIn("/etc/homelab-painel.token", codigo)

        def urlopen(req, timeout=None):
            self.enviados.append(req)
            if erro_no_post:
                raise erro_no_post
        saida = io.StringIO()
        with mock.patch("subprocess.run", self.falso_run), mock.patch("urllib.request.urlopen", urlopen), \
                mock.patch.object(sys, "argv", list(argv)), \
                mock.patch.dict(os.environ, {"PAINEL_EXTRAS_URL": "http://teste.invalid/extras"}), \
                contextlib.redirect_stdout(saida):
            # __file__ no namespace: o `trace` do Python só conta as linhas do nível do módulo com ele
            exec(compile(codigo, ARQ, "exec"), {"__name__": "__main__", "__file__": ARQ})
        return saida.getvalue()

    def test_post_com_token(self):
        self.assertEqual(self.executar(), "")
        req, = self.enviados
        self.assertEqual(req.full_url, "http://teste.invalid/extras")
        self.assertEqual(req.get_header("X-token"), "token-de-teste")  # sem o \n do arquivo
        self.assertEqual(req.get_header("Content-type"), "application/json")
        corpo = json.loads(req.data)
        self.assertEqual(corpo["kuma"], {"Pi-hole": 100})
        self.assertEqual(corpo["speedtest"], [])
        self.assertIsNone(corpo["lucky"])
        self.assertEqual(corpo["asf"]["online"], 3)
        self.assertEqual(corpo["energia"], {"watts": 21.5})
        self.assertTrue(os.path.exists(self.cache))

    def test_painel_fora_do_ar_nao_quebra(self):
        self.executar(erro_no_post=OSError("connection refused"))
        self.assertEqual(len(self.enviados), 1)

    def test_modo_verboso(self):
        saida = self.executar(argv=("extras", "-v"))
        self.assertEqual(json.loads(saida)["energia"], {"watts": 21.5})


if __name__ == "__main__":
    unittest.main()
