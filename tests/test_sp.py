"""Testes do app/sp.py (trânsito, metrô, rodízio e feriados) sem rede e com o relógio trocado.

    python3 -m unittest discover -s tests -t .

As páginas da CET e do Metrô são HTML mínimos no formato que as expressões regulares esperam; se o site mudar e o
teste continuar passando, é o HTML daqui que precisa ser atualizado junto com o sp.py.
"""
import contextlib
import datetime as dt
import http.client
import io
import json
import socket
import threading
import time
import types
import unittest
import urllib.error
from http.server import ThreadingHTTPServer
from unittest import mock

from tests.test_painel import P

sp = P.sp  # o mesmo módulo que o painel usa (painel.Handler herda de sp.Handler)


def relogio(quando):
    """Troca o `dt` do sp.py por um com hoje/agora fixos."""
    class Data(dt.date):
        @classmethod
        def today(cls):
            return quando.date()

    class DataHora(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return quando
    return mock.patch.object(sp, "dt", types.SimpleNamespace(date=Data, datetime=DataHora, timedelta=dt.timedelta))


class Base(unittest.TestCase):
    def setUp(self):
        guardado = (dict(sp.dados), dict(sp.sucesso), dict(sp.feriados))

        def voltar():
            for atual, antes in zip((sp.dados, sp.sucesso, sp.feriados), guardado):
                atual.clear()
                atual.update(antes)
        self.addCleanup(voltar)
        sp.feriados.clear()
        self.saida = io.StringIO()
        r = contextlib.redirect_stdout(self.saida)
        r.__enter__()
        self.addCleanup(r.__exit__, None, None, None)


class TestUtilidades(Base):
    def test_baixar(self):
        args = {}

        class Resp:
            def read(self):
                return "Lentidão ç".encode() + b"\xff"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout=None):
            args.update(req=req, timeout=timeout)
            return Resp()
        with mock.patch.object(sp.urllib.request, "urlopen", urlopen):
            self.assertEqual(sp.baixar("https://x.invalid/"), "Lentidão ç\ufffd")  # byte inválido não derruba
        self.assertEqual(args["timeout"], 20)
        self.assertEqual(args["req"].get_header("User-agent"), sp.UA)

    def test_baixar_erros_sobem(self):
        for erro in (urllib.error.HTTPError("u", 503, "x", {}, io.BytesIO()), socket.timeout("t")):
            with self.subTest(erro=repr(erro)), mock.patch.object(sp.urllib.request, "urlopen", side_effect=erro), \
                    self.assertRaises(type(erro)):
                sp.baixar("https://x.invalid/")

    def test_hora(self):
        self.assertRegex(sp.hora(), r"^\d\d:\d\d$")

    def test_br(self):
        self.assertEqual(sp.br(1234.5), "1.234,50")
        self.assertEqual(sp.br(1234567.891, 3), "1.234.567,891")
        self.assertEqual(sp.br(0.5, 0), "0")
        self.assertEqual(sp.br(-5.25), "-5,25")

    def test_pascoa(self):
        for ano, data in ((2025, dt.date(2025, 4, 20)), (2026, dt.date(2026, 4, 5)), (2027, dt.date(2027, 3, 28)),
                          (2024, dt.date(2024, 3, 31)), (2019, dt.date(2019, 4, 21)), (2038, dt.date(2038, 4, 25))):
            with self.subTest(ano=ano):
                self.assertEqual(sp.pascoa(ano), data)


def cet(regioes):
    partes = []
    for nome, km, pct, tend in regioes:
        img = f'<img alt="x" src="/imagens/{tend}.gif"' if tend else ""
        partes.append(f"<h3>{nome}</h3>\n<p>Lentidão: <strong>{km} km ({pct}%)</strong>{img}</p>")
    return "<html>" + "\n".join(partes) + "</html>"


class TestTransito(Base):
    def test_regioes_e_tendencia(self):
        pag = cet([("Norte", 10, 2, "SUBINDO"), ("Sul", 20, 4, "DESCENDO"), ("Leste", 5, 1, "ESTAVEL"), ("Oeste", 0, 0, None),
                   ("Centro", 15, 3, "AUMENTANDO")])
        with mock.patch.object(sp, "baixar", return_value=pag):
            d = sp.transito()
        self.assertEqual(d["total"], "50 km")
        self.assertEqual((d["norte"], d["sul"], d["leste"], d["oeste"], d["centro"]),
                         ("10 km (2%) ↑", "20 km (4%) ↓", "5 km (1%)", "0 km (0%)", "15 km (3%) ↑"))
        self.assertRegex(d["atualizado"], r"^\d\d:\d\d$")

    def test_pagina_mudou(self):
        for pag in ("", "<html>manutenção</html>", cet([("Norte", 1, 1, None)] * 4)):
            with self.subTest(pag=pag[:20]), mock.patch.object(sp, "baixar", return_value=pag), self.assertRaisesRegex(ValueError, "CET"):
                sp.transito()


def pagina_metro(situacoes):
    return "".join(f'<li><span class="linha-numero" data-x="1"> {n} </span><span class="linha-nome"> {nome} </span>'
                   f'<span class="linha-situacao" class="y"> {sit} </span></li>' for n, nome, sit in situacoes)


LINHAS = [("1", "Azul"), ("2", "Verde"), ("3", "Vermelha"), ("4", "Amarela"), ("5", "Lil&aacute;s")]


class TestMetro(Base):
    def rodar(self, *sits):
        with mock.patch.object(sp, "baixar", return_value=pagina_metro([(n, nome, s) for (n, nome), s in zip(LINHAS, sits)])):
            return sp.metro()

    def test_tudo_normal(self):
        d = self.rodar(*["Operação Normal"] * 4, "Operação Encerrada")
        self.assertEqual((d["resumo"], d["linhas"]), ("Todas normais", [{"nome": "Todas as linhas", "situacao": "✅ operação normal"}]))
        self.assertEqual(d["todas"][4], {"nome": "5 · Lilás", "situacao": "Operação Encerrada"})

    def test_com_problema(self):
        d = self.rodar("Operação Normal", "Velocidade Reduzida", "Operação Normal", "Paralisada", "Operação Normal")
        self.assertEqual(d["resumo"], "2 com problema")
        self.assertEqual(d["linhas"], [{"nome": "2 · Verde", "situacao": "⚠️ Velocidade Reduzida"},
                                       {"nome": "4 · Amarela", "situacao": "⚠️ Paralisada"},
                                       {"nome": "Demais linhas", "situacao": "normal"}])

    def test_madrugada(self):
        self.assertEqual(self.rodar(*["Operação Encerrada"] * 5)["resumo"], "Fora do horário")

    def test_pagina_mudou(self):
        with mock.patch.object(sp, "baixar", return_value=pagina_metro([("1", "Azul", "Operação Normal")])), \
                self.assertRaisesRegex(ValueError, "Metrô"):
            sp.metro()


def brasilapi(url):
    ano = int(url.rsplit("/", 1)[1])
    return json.dumps([{"date": f"{ano}-{m:02d}-{d:02d}", "name": f"Feriado {m}/{d}"}
                       for m, d in ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25))])


class TestFeriados(Base):
    def test_brasilapi_mais_os_de_sp(self):
        with relogio(dt.datetime(2026, 12, 8, 12, 0)), mock.patch.object(sp, "baixar", brasilapi) as b:
            sp.atualizar_feriados()
        f = sp.feriados
        self.assertEqual(f[dt.date(2026, 12, 25)], "Feriado 12/25")
        self.assertEqual(f[dt.date(2027, 1, 1)], "Feriado 1/1")  # ano que vem também
        self.assertEqual(f[dt.date(2026, 1, 25)], "Aniversário de São Paulo")
        self.assertEqual(f[dt.date(2027, 7, 9)], "Revolução Constitucionalista")
        self.assertEqual(f[dt.date(2026, 6, 4)], "Corpus Christi")   # Páscoa 05/04 + 60
        self.assertEqual(f[dt.date(2027, 5, 27)], "Corpus Christi")  # Páscoa 28/03 + 60
        self.assertEqual(len(f), 24)

    def test_brasilapi_tem_prioridade_no_nome(self):
        def api(url):
            return json.dumps(json.loads(brasilapi(url)) + [{"date": url[-4:] + "-01-25", "name": "Aniversário da cidade"}])
        with relogio(dt.datetime(2026, 12, 8)), mock.patch.object(sp, "baixar", api):
            sp.atualizar_feriados()
        self.assertEqual(sp.feriados[dt.date(2026, 1, 25)], "Aniversário da cidade")

    def test_falha_mantem_a_lista_anterior(self):
        sp.feriados[dt.date(2026, 12, 25)] = "Natal"
        for efeito in (lambda u: "[]", lambda u: "não é json", socket.timeout("t")):
            with self.subTest(efeito=repr(efeito)), relogio(dt.datetime(2026, 12, 8)), \
                    mock.patch.object(sp, "baixar", side_effect=efeito), \
                    self.assertRaises((ValueError, socket.timeout)):
                sp.atualizar_feriados()
        self.assertEqual(sp.feriados, {dt.date(2026, 12, 25): "Natal"})


class TestRodizio(Base):
    def rodizio(self, quando):
        with relogio(quando):
            return sp.rodizio()

    def test_final_por_dia(self):
        # 07/12/2026 é segunda-feira
        for dia, finais in zip(range(7, 12), ("1 e 2", "3 e 4", "5 e 6", "7 e 8", "9 e 0")):
            with self.subTest(dia=dia):
                self.assertEqual(self.rodizio(dt.datetime(2026, 12, dia, 12))["hoje"], f"Finais {finais}")

    def test_horario(self):
        for h, m, agora in ((6, 59, "liberado"), (7, 0, "🚫 em vigor"), (9, 59, "🚫 em vigor"), (10, 0, "liberado"),
                            (16, 59, "liberado"), (17, 0, "🚫 em vigor"), (19, 59, "🚫 em vigor"), (20, 0, "liberado")):
            with self.subTest(h=h, m=m):
                r = self.rodizio(dt.datetime(2026, 12, 8, h, m))
                self.assertEqual((r["agora"], r["horario"]), (agora, "7h–10h e 17h–20h"))

    def test_fim_de_semana(self):
        r = self.rodizio(dt.datetime(2026, 12, 12, 8))  # sábado
        self.assertEqual((r["hoje"], r["horario"], r["agora"], r["amanha"]), ("Sem rodízio", "sábado", "liberado", "segunda: finais 1 e 2"))
        self.assertEqual(self.rodizio(dt.datetime(2026, 12, 13, 8))["amanha"], "amanhã: finais 1 e 2")  # domingo
        self.assertEqual(self.rodizio(dt.datetime(2026, 12, 11, 8))["amanha"], "segunda: finais 1 e 2")  # sexta

    def test_feriado_sem_rodizio(self):
        sp.feriados[dt.date(2026, 12, 25)] = "Natal"
        r = self.rodizio(dt.datetime(2026, 12, 25, 8))  # sexta
        self.assertEqual((r["hoje"], r["horario"], r["agora"]), ("Sem rodízio", "feriado: Natal", "liberado"))

    def test_proximo_pula_feriado(self):
        sp.feriados[dt.date(2026, 12, 25)] = "Natal"
        self.assertEqual(self.rodizio(dt.datetime(2026, 12, 24, 8))["amanha"], "segunda: finais 1 e 2")
        sp.feriados[dt.date(2026, 12, 9)] = "Teste"
        self.assertEqual(sp.proximo_rodizio(dt.date(2026, 12, 8)), "quinta: finais 7 e 8")
        self.assertEqual(sp.proximo_rodizio(dt.date(2026, 12, 7)), "amanhã: finais 3 e 4")


class TestExtras(Base):
    def test_proximo_feriado(self):
        sp.feriados.update({dt.date(2026, 12, 25): "Natal", dt.date(2027, 1, 1): "Ano Novo", dt.date(2026, 11, 20): "Consciência Negra"})
        with relogio(dt.datetime(2026, 12, 8, 10)):
            self.assertEqual(sp.extras(), {"feriado": "Natal · 25/12 (sex)", "faltam": "17 dias"})
        with relogio(dt.datetime(2026, 12, 24, 10)):
            self.assertEqual(sp.extras()["faltam"], "amanhã")
        with relogio(dt.datetime(2026, 12, 25, 10)):  # no dia, já mostra o próximo
            self.assertEqual(sp.extras()["feriado"], "Ano Novo · 01/01 (sex)")

    def test_sem_feriados(self):
        with relogio(dt.datetime(2026, 12, 8)), self.assertRaises(ValueError):
            sp.extras()


class Parar(Exception):
    pass


class TestCiclo(Base):
    def rodar(self, feriados_ok=True, voltas=1):
        n = {"voltas": 0, "feriados": 0}

        def dormir(s):
            self.assertEqual(s, sp.INTERVALO)
            n["voltas"] += 1
            if n["voltas"] >= voltas:
                raise Parar

        def feriados():
            n["feriados"] += 1
            if not feriados_ok:
                raise ValueError("BrasilAPI fora")
            sp.feriados[dt.date(2099, 1, 1)] = "Teste"
        relogio_falso = types.SimpleNamespace(time=time.time, sleep=dormir, strftime=time.strftime)
        with mock.patch.object(sp, "time", relogio_falso), mock.patch.object(sp, "atualizar_feriados", feriados), \
                mock.patch.object(sp, "transito", return_value={"total": "1 km"}), \
                mock.patch.object(sp, "metro", side_effect=ValueError("Metrô: esperava as linhas, achou 0")), \
                mock.patch.object(sp, "rodizio", return_value={"hoje": "x"}), \
                mock.patch.object(sp, "extras", return_value={"feriado": "y"}), self.assertRaises(Parar):
            sp.ciclo()
        return n

    def test_uma_volta(self):
        sp.dados.clear(); sp.sucesso.clear()
        n = self.rodar(voltas=2)
        self.assertEqual(n["feriados"], 1)  # feriados só a cada 12 h
        self.assertEqual(set(sp.dados), {"transito", "rodizio", "extras"})
        self.assertNotIn("metro", sp.sucesso)
        self.assertIn("feriados", sp.sucesso)
        self.assertIn("ERRO metro: Metrô", self.saida.getvalue())

    def test_feriados_fora_tenta_de_novo(self):
        sp.sucesso.clear()
        n = self.rodar(feriados_ok=False, voltas=3)
        self.assertEqual(n["feriados"], 3)
        self.assertNotIn("feriados", sp.sucesso)
        self.assertIn("ERRO feriados: BrasilAPI fora", self.saida.getvalue())


class TestSaude(Base):
    def test_saude(self):
        sp.sucesso.clear()
        self.assertEqual(sp.saude(), {"ok": False, "atrasados": ["transito", "metro", "rodizio", "extras", "feriados"]})
        agora = time.time()
        sp.sucesso.update(transito=agora, metro=agora - 1700, rodizio=agora, extras=agora, feriados=agora - 86400)
        self.assertEqual(sp.saude(), {"ok": True, "atrasados": []})
        sp.sucesso["metro"] = agora - 1900
        self.assertEqual(sp.saude(), {"ok": False, "atrasados": ["metro"]})


class TestHandler(Base):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), sp.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def pedir(self, caminho):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=5)
        try:
            c.request("GET", caminho)
            r = c.getresponse()
            return r.status, r.getheader("Content-Type"), r.read()
        finally:
            c.close()

    def test_rotas(self):
        sp.dados.clear()
        sp.dados["metro"] = {"resumo": "Todas normais · ç"}
        st, tipo, corpo = self.pedir("/metro?x=1")
        self.assertEqual((st, tipo), (200, "application/json; charset=utf-8"))
        self.assertEqual(json.loads(corpo), {"resumo": "Todas normais · ç"})
        self.assertIn("ç".encode(), corpo)  # ensure_ascii=False
        for nome in ("transito", "rodizio", "extras"):
            self.assertEqual(self.pedir("/" + nome)[0], 503)  # ainda sem dado
        for caminho in ("/", "/nada", "/../etc/passwd", "/saude/../metro"):
            self.assertEqual(self.pedir(caminho)[0], 404)
        sp.sucesso.clear()
        st, _, corpo = self.pedir("/saude")
        self.assertEqual((st, json.loads(corpo)["ok"]), (200, False))


if __name__ == "__main__":
    unittest.main()
