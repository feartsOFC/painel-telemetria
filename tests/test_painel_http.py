"""Rotas do servidor HTTP do painel (app/painel.py), num servidor de verdade em 127.0.0.1 (porta livre), sem rede.

    python3 -m unittest discover -s tests -t .

Os coletores não rodam aqui: o estado é preenchido à mão. Inclui os caminhos que tentam sair da pasta www/
(a auditoria de 22/10/2026 apontou "painel lê arquivos" como risco alto): todos têm que dar 404 sem conteúdo.
"""
import http.client
import json
import os
import tempfile
import threading
import time
import unittest
import warnings
from http.server import ThreadingHTTPServer
from unittest import mock

from tests.test_painel import APP, P
from tests.test_painel_coletores import Base

class Servidor(Base):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), P.Handler)
        cls.porta = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        super().setUp()
        self._sp = (dict(P.sp.dados), dict(P.sp.sucesso))
        self._claudinho = json.loads(json.dumps(P.claudinho))
        # o painel lê os arquivos com open().read() sem `with` (fecha sozinho no CPython): no teste vira só ResourceWarning
        w = warnings.catch_warnings()
        w.__enter__()
        self.addCleanup(w.__exit__, None, None, None)
        warnings.simplefilter("ignore", ResourceWarning)

    def tearDown(self):
        super().tearDown()
        P.sp.dados.clear(); P.sp.dados.update(self._sp[0])
        P.sp.sucesso.clear(); P.sp.sucesso.update(self._sp[1])
        P.claudinho.clear(); P.claudinho.update(self._claudinho)

    def pedir(self, caminho, metodo="GET", corpo=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        try:
            c.request(metodo, caminho, body=corpo, headers=headers or {})
            r = c.getresponse()
            return r.status, dict(r.getheaders()), r.read()
        finally:
            c.close()

    def json(self, caminho):
        st, h, corpo = self.pedir(caminho)
        self.assertEqual(st, 200)
        self.assertEqual(h["Cache-Control"], "no-store")
        return json.loads(corpo)


def ler(arq):
    with open(arq, "rb") as f:
        return f.read()


def servico(nome, grupo, ok=True):
    return {"nome": nome, "desc": "", "grupo": grupo, "link": "", "link_ip": "", "ok": ok, "situacao": "ok" if ok else "off",
            "motivo": "", "ms": 5, "num": None}


class TestApi(Servidor):
    def preencher(self):
        agora = time.time()
        P.estado.update(
            servicos={"Pi-hole": servico("Pi-hole", "Infraestrutura"), "Radarr": servico("Radarr", "Mídia", ok=False)},
            host={"cpu": 10}, backup={"ativo": False, "cts": []}, clima={"temp": "20,0"},
            logs_pve=[{"t": agora - 10, "txt": "pve"}, {"t": agora - 2 * 86400, "txt": "velho"}],
            avisos=[{"t": agora - 5, "txt": "aviso"}], logs_midia=[{"t": agora - 20, "txt": "midia"}],
            discos=[{"nome": "SSD", "pct": 50, "temp": 40, "usado": 1, "total": 2}],
            downloads=[{"nome": f"d{i}", "pct": i, "tempo": "1h"} for i in range(5)],
            extras={"kuma": {"CT203 - Pi-hole Web": 99.9}, "speedtest": [{"down": 1}, {"down": 300, "up": 30, "ping": 9}],
                    "energia": {"watts": 20}, "recebido": agora, "asf": {"online": 2}},
            oracle={"status": {"estado": "tentando", "tentativas": 4}})
        P.sp.dados["transito"] = {"total": "50 km"}
        P.sp.sucesso["transito"] = agora

    def test_tudo(self):
        self.preencher()
        t = self.json("/api/tudo")
        self.assertEqual([l["txt"] for l in t["logs"]], ["aviso", "pve", "midia"])  # mais novo em cima, >24 h some
        self.assertEqual(t["fora"], ["Radarr"])
        g = {x["nome"]: x["itens"] for x in t["grupos"]}
        self.assertEqual(list(g), P.GRUPOS)
        self.assertEqual(g["Infraestrutura"][0]["up30"], 99.9)
        self.assertIsNone(g["Mídia"][0]["up30"])
        self.assertEqual(t["sp"]["transito"], {"total": "50 km"})
        self.assertFalse(t["sp"]["cet_fora"])
        self.assertEqual(t["energia"], {"watts": 20})
        self.assertEqual(t["oracle"]["ligado"], P.LIGADO)
        self.assertIn("furia", t)

    def test_energia_velha_some(self):
        self.preencher()
        P.estado["extras"]["recebido"] = time.time() - 700
        self.assertIsNone(self.json("/api/tudo")["energia"])

    def test_widget(self):
        self.preencher()
        w = self.json("/api/widget?x=1")
        self.assertEqual(w["internet"], {"down": 300, "up": 30, "ping": 9})
        self.assertEqual(w["total"], 2)
        self.assertEqual(len(w["downloads"]), 3)
        self.assertEqual(w["discos"], [{"nome": "SSD", "pct": 50, "temp": 40}])
        self.assertEqual(w["oracle"], {"estado": "tentando", "tentativas": 4})
        self.assertRegex(w["agora"], r"^\d\d:\d\d$")

    def test_widget_sem_speedtest(self):
        self.preencher()
        P.estado["extras"] = {}
        self.assertEqual(self.json("/api/widget")["internet"], {"down": None, "up": None, "ping": None})

    def test_economia(self):
        P.eco.update(ativos={"usd": {"preco": 5}}, sucesso=time.time())
        e = self.json("/api/economia")
        self.assertEqual(e["ativos"], {"usd": {"preco": 5}})
        self.assertFalse(e["fora"])


class TestModoOcioso(Servidor):
    """Sem a página aberta os coletores da LAN vão para o ritmo lento; o 1º pedido da página acorda todos (14/12/2026)."""
    def setUp(self):
        self._uso, self._desp = P._ultimo_uso, list(P._despertar)
        P._despertar.clear()

    def tearDown(self):
        P._ultimo_uso = self._uso
        P._despertar[:] = self._desp

    def test_pagina_marca_uso_e_widget_nao(self):
        P._ultimo_uso = 0.0
        self.json("/api/widget")
        self.assertFalse(P.em_uso())
        self.json("/api/tudo")
        self.assertTrue(P.em_uso())
        P._ultimo_uso = 0.0
        P.eco.update(ativos={}, sucesso=time.time())
        self.json("/api/economia")
        self.assertTrue(P.em_uso())

    def test_ocioso_depois_de_10_min(self):
        P._ultimo_uso = time.monotonic() - P.OCIOSO_APOS - 1
        self.assertFalse(P.em_uso())

    def test_ritmo_ocioso_e_despertar(self):
        P._ultimo_uso = 0.0
        rodadas = []

        def conta():
            rodadas.append(1)
            if len(rodadas) >= 3:
                raise SystemExit  # encerra a thread do laço (SystemExit não é pego pelo em_loop)
        P.em_loop("teste", conta, 0.05, 30)
        time.sleep(0.3)
        self.assertEqual(len(rodadas), 1)      # ocioso: esperando 30 s
        P.marcar_uso()                          # a página abriu: roda na hora e volta ao ritmo normal (0,05 s)
        time.sleep(0.5)
        self.assertEqual(len(rodadas), 3)

    def test_sem_ritmo_ocioso_nao_desacelera(self):
        P._ultimo_uso = 0.0
        rodadas = []

        def conta():
            rodadas.append(1)
            if len(rodadas) >= 3:
                raise SystemExit  # encerra a thread do laço (SystemExit não é pego pelo em_loop)
        P.em_loop("teste2", conta, 0.05)
        time.sleep(0.5)
        self.assertEqual(len(rodadas), 3)
        self.assertEqual(P._despertar, [])


class TestClaudinho(Servidor):
    def test_get_e_clique(self):
        P.claudinho.update(v=0, dia="", skin=None, eventos=[])
        st, _, corpo = self.pedir("/claudinho", "POST", json.dumps({"tipo": "skin", "skin": "pirata"}))
        self.assertEqual(st, 200)
        r = json.loads(corpo)
        self.assertEqual((r["v"], r["skin"], r["eventos"]), (1, "pirata", [{"v": 1, "tipo": "skin", "skin": "pirata"}]))
        self.assertEqual(self.pedir("/claudinho", "POST", '{"tipo": "bravo"}')[0], 200)
        self.assertEqual(len(self.json("/claudinho")["eventos"]), 2)
        self.assertEqual(self.json("/claudinho?desde=1")["eventos"], [{"v": 2, "tipo": "bravo"}])
        self.assertEqual(len(self.json("/claudinho?desde=abc")["eventos"]), 2)  # desde inválido = 0

    def test_clique_invalido(self):
        for corpo in ("não é json", "[1]", '{"tipo": "skin", "skin": "<script>"}', '{"tipo": "apagar"}', ""):
            with self.subTest(corpo=corpo):
                self.assertEqual(self.pedir("/claudinho", "POST", corpo)[0], 400)

    def test_skin_de_ontem_some(self):
        P.claudinho.update(dia="2000-01-01", skin="mago")
        self.assertIsNone(self.json("/claudinho")["skin"])


class TestPostDoHost(Servidor):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(P.os.environ, {"PAINEL_TOKEN": "token-de-teste"})
        p.start()
        self.addCleanup(p.stop)

    def test_token_certo(self):
        st, _, _ = self.pedir("/extras", "POST", '{"asf": {"online": 7}}', {"X-Token": "token-de-teste"})
        self.assertEqual(st, 204)
        self.assertEqual(P.estado["extras"]["asf"], {"online": 7})
        linha = time.strftime("%Y-%m-%d %H:%M:%S") + " rede-guarda: ping alto"
        self.assertEqual(self.pedir("/avisos", "POST", linha, {"X-Token": "token-de-teste"})[0], 204)
        self.assertEqual(P.estado["avisos"][-1]["tag"], "REDE")
        self.assertEqual(self.pedir("/oracle", "POST", '{"estado": "ok"}', {"X-Token": "token-de-teste"})[0], 204)
        self.assertEqual(P.estado["oracle"]["status"], {"estado": "ok"})

    def test_sem_token_errado_ou_rota_desconhecida(self):
        P.estado["extras"] = {"antes": 1}
        for caminho, headers in (("/extras", {}), ("/extras", {"X-Token": "errado"}), ("/extras", {"X-Token": ""}),
                                 ("/outra", {"X-Token": "token-de-teste"})):
            with self.subTest(caminho=caminho, headers=headers):
                self.assertEqual(self.pedir(caminho, "POST", "{}", headers)[0], 403)
        self.assertEqual(P.estado["extras"], {"antes": 1})

    def test_sem_token_configurado_ninguem_escreve(self):
        with mock.patch.dict(P.os.environ, {"PAINEL_TOKEN": ""}):
            self.assertEqual(self.pedir("/extras", "POST", "{}", {"X-Token": ""})[0], 403)


class TestArquivos(Servidor):
    def test_pagina_e_icone(self):
        st, h, corpo = self.pedir("/")
        self.assertEqual((st, h["Content-Type"]), (200, "text/html; charset=utf-8"))
        self.assertEqual(corpo, ler(os.path.join(P.WWW, "index.html")))
        self.assertEqual(self.pedir("/index.html")[0], 200)
        for c in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
            st, h, corpo = self.pedir(c)
            self.assertEqual((st, h["Content-Type"], h["Cache-Control"]), (200, "image/png", P.ESTATICO))
            self.assertEqual(corpo[:4], b"\x89PNG")

    def test_www_tipos(self):
        for nome, tipo in (("widget.js", "text/javascript; charset=utf-8"), ("manifest.webmanifest", "application/manifest+json"),
                           ("icone-512.png", "image/png"), ("index.html", "application/octet-stream")):
            with self.subTest(nome=nome):
                st, h, corpo = self.pedir("/www/" + nome + "?v=2")
                self.assertEqual((st, h["Content-Type"], h["Cache-Control"]), (200, tipo, P.ESTATICO))
                self.assertEqual(corpo, ler(os.path.join(P.WWW, nome)))

    def test_kit_de_interacoes(self):
        # cópia do kit do homelab em www/ (v1.1.2): o .js sai como JavaScript; o .css a página lê por fetch (sai como
        # octet-stream, que o navegador recusaria num <link>) e põe num <style>
        pagina = ler(os.path.join(P.WWW, "index.html")).decode()
        for nome, tipo in (("interacoes.js", "text/javascript; charset=utf-8"), ("interacoes.css", "application/octet-stream")):
            with self.subTest(nome=nome):
                st, h, corpo = self.pedir("/www/" + nome + "?v=1.1.2")
                self.assertEqual((st, h["Content-Type"]), (200, tipo))
                self.assertIn(b"v1.1.2", corpo[:200])
                self.assertIn(f"/www/{nome}?v=1.1.2", pagina)
        self.assertIn("versao: '1.1.2'", ler(os.path.join(P.WWW, "interacoes.js")).decode())

    def test_fora_da_pasta_www_e_recusado(self):
        for caminho in ("/www/../painel.py", "/www/..", "/www/.", "/www/", "/www//etc/passwd", "/www/..%2fpainel.py",
                        "/www/%2e%2e/painel.py", "/www/..\\painel.py", "/www/naoexiste.js", "/../app/painel.py", "/painel.py",
                        "/www/../../app/painel.py", "/www/" + os.path.join(APP, "painel.py"), "/www/.%2e/sp.py"):
            with self.subTest(caminho=caminho):
                st, _, corpo = self.pedir(caminho)
                self.assertEqual(st, 404)
                self.assertNotIn(b"import", corpo)

    def test_link_e_subpasta_dentro_da_www(self):
        with tempfile.TemporaryDirectory(prefix="painel-www-") as tmp:
            www, fora = os.path.join(tmp, "www"), os.path.join(tmp, "segredo.js")
            os.makedirs(os.path.join(www, "sub"))
            for arq, txt in ((fora, "segredo"), (os.path.join(www, "sub", "x.js"), "sub"), (os.path.join(www, "ok.js"), "ok")):
                with open(arq, "w") as f:
                    f.write(txt)
            os.symlink(fora, os.path.join(www, "link.js"))
            os.symlink(os.path.join(www, "ok.js"), os.path.join(www, "link-dentro.js"))
            with mock.patch.object(P, "WWW", www):
                self.assertEqual(self.pedir("/www/ok.js")[2], b"ok")
                self.assertEqual(self.pedir("/www/link.js")[0], 404)       # link para fora da pasta
                self.assertEqual(self.pedir("/www/sub/x.js")[0], 404)      # só arquivos direto em www/
                self.assertEqual(self.pedir("/www/sub")[0], 404)           # pasta não é arquivo
                self.assertEqual(self.pedir("/www/link-dentro.js")[2], b"ok")

    def test_rotas_antigas_do_sp(self):
        P.sp.dados["metro"] = {"resumo": "Todas normais"}
        st, h, corpo = self.pedir("/metro")
        self.assertEqual((st, json.loads(corpo)["resumo"]), (200, "Todas normais"))
        P.sp.dados.pop("transito", None)
        self.assertEqual(self.pedir("/transito")[0], 503)
        self.assertEqual(self.pedir("/nada")[0], 404)
        self.assertIn("ok", json.loads(self.pedir("/saude")[2]))


if __name__ == "__main__":
    unittest.main()
