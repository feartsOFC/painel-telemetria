"""Testes do painel (app/painel.py) sem rede: faixa LOG, cota da Cito, re-login e leitura do que o host manda.

    python3 -m unittest discover -s tests -t .
"""
import glob
import importlib.util
import json
import os
import re
import ssl
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(RAIZ, "app")
SCRIPTS = os.path.join(os.path.dirname(RAIZ), "homelab-scripts", "bin")  # repositório vizinho, se existir


def carregar():
    tmp = tempfile.mkdtemp(prefix="painel-teste-")
    orig = ssl.create_default_context

    def ctx(*a, cafile=None, **kw):  # pve-root-ca.pem fica fora do git
        return orig(*a, **kw)
    sys.path.insert(0, APP)
    with mock.patch.object(ssl, "create_default_context", ctx), \
            mock.patch.dict(os.environ, {"CITO_CONTA": os.path.join(tmp, "cito.json")}):
        spec = importlib.util.spec_from_file_location("painel_teste", os.path.join(APP, "painel.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    return m


P = carregar()


def linha(quando, texto):
    return f"{quando:%Y-%m-%d %H:%M:%S} {texto}"


class TestFaixaLog(unittest.TestCase):
    def ler(self, *linhas):
        import datetime as dt
        agora = dt.datetime.now()
        P.ler_avisos("\n".join(linha(agora, l) for l in linhas))
        return P.estado["avisos"]

    def test_etiqueta_por_origem(self):
        r = self.ler("rede-guarda: ping alto 2x", "[copia-windows] 💾 cópia ok", "copia-windows: 💾 cópia ok",
                     "claude-diagnostico: rodando", "modo-copia: pausei 3 torrents", "minerva-entrega: #9 entregue",
                     "pedidos-torrent: copiado", "algo sem prefixo")
        self.assertEqual([x["tag"] for x in r], ["REDE", "BACKUP", "BACKUP", "CLAUDE", "CÓPIA", "MINERVA", "DOWNLOAD", "HOST"])
        self.assertEqual(r[1]["txt"], "cópia ok")  # prefixo e emoji saem do texto

    def test_ruido_some(self):
        r = self.ler("rede-guarda: alerta em cooldown, ignorado", "claude-diagnostico: já há um diagnóstico rodando",
                     "rede-guarda: ping normal")
        self.assertEqual(len(r), 1)

    def test_alerta(self):
        r = self.ler("🔴 **x** unhealthy", "copia-windows: FALHOU ao montar", "tudo certo")
        self.assertEqual([x["tipo"] for x in r], ["alerta", "alerta", "ok"])

    def test_so_as_ultimas_12(self):
        self.assertEqual(len(self.ler(*[f"evento {i}" for i in range(30)])), 12)

    @unittest.skipUnless(os.path.isdir(SCRIPTS), "repositório homelab-scripts não está ao lado")
    def test_todo_prefixo_dos_scripts_tem_etiqueta(self):
        """Script novo no host com log("...", "nome") aparecia com o prefixo cru como HOST (02/12/2026)."""
        achados = set()
        for f in glob.glob(os.path.join(SCRIPTS, "homelab*.py")):
            txt = open(f, encoding="utf-8").read()
            achados |= set(re.findall(r"\blog\([^()\n]*(?:\([^()\n]*\))?[^()\n]*,\s*\"([a-z][a-z-]+)\"\)", txt))
        self.assertEqual(achados - set(P.AVISO_ORIGEM) - {"teste"}, set())


class TestCito(unittest.TestCase):
    def setUp(self):
        P.furia["cito"].update(dia="", gastos=0, mes="", gastos_mes=0)

    def test_virada_de_dia_e_mes_zera(self):
        P.furia["cito"].update(dia="2000-01-01", gastos=999, mes="2000-01", gastos_mes=999)
        self.assertEqual(P.cito_sobra(), P.CITO_TETO_DIA)

    def test_teto_do_dia(self):
        P.cito_sobra()
        P.furia["cito"]["gastos"] = P.CITO_TETO_DIA
        self.assertEqual(P.cito_sobra(), 0)

    def test_teto_do_mes_vale_mesmo_com_dia_livre(self):
        P.cito_sobra()
        P.furia["cito"]["gastos_mes"] = P.CITO_TETO_MES - 3
        self.assertEqual(P.cito_sobra(), 3)

    def test_teto_nao_gasta_pedido(self):
        P.cito_sobra()
        P.furia["cito"]["gastos"] = P.CITO_TETO_DIA
        with mock.patch.object(P, "pedir", side_effect=AssertionError("não devia pedir")):
            with self.assertRaisesRegex(RuntimeError, "teto"):
                P.cito("/x")

    def test_conta_sobrevive_reinicio(self):
        """Antes de 02/12/2026 a conta ficava só na memória: reiniciar o container zerava e estourava o plano."""
        with mock.patch.object(P, "pedir", return_value={}):
            P.cito("/x")
            P.cito("/y")
        salvo = json.load(open(P.CITO_CONTA))
        self.assertEqual(salvo["gastos"], 2)
        P.furia["cito"].update(gastos=0, gastos_mes=0)
        P._cito_ler()
        self.assertEqual(P.furia["cito"]["gastos_mes"], 2)
        self.assertFalse(os.path.exists(P.CITO_CONTA + ".tmp"))

    def test_limites_cabem_no_plano(self):
        self.assertLessEqual(P.CITO_TETO_MES, 500)           # plano grátis
        self.assertGreaterEqual(P.CITO_INTERVALO, 60)


class TestRelogin(unittest.TestCase):
    def test_um_login_por_vez(self):
        """Duas threads com a sessão vencida abriam duas sessões no Pi-hole (P4)."""
        guardado, logins = {"v": "velha"}, []

        def login():
            time.sleep(0.05)
            logins.append(1)
            guardado["v"] = f"nova{len(logins)}"
        ts = [threading.Thread(target=P._relogar, args=(guardado, "velha", login)) for _ in range(5)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(len(logins), 1)


class TestDoHost(unittest.TestCase):
    def test_oracle(self):
        status = {"estado": "tentando", "tentativas": 10}
        texto = json.dumps(status) + "\n" + "\n".join([
            "1764720000 [2026-12-02 23:00:00] Tentativa 1: sem capacidade. Nova tentativa em 110s.",
            "1764720100 [2026-12-02 23:01:40] Tentativa 2: ERRO inesperado",
            "1764720200 [2026-12-02 23:03:20] Tentativa 3: VM criada"])
        P.ler_oracle(texto)
        o = P.estado["oracle"]
        self.assertEqual(o["status"], status)
        self.assertEqual([t["k"] for t in o["tent"]], ["cap", "erro", "ok"])
        self.assertEqual(o["dia"], 1)

    def test_oracle_status_quebrado(self):
        P.ler_oracle("{quebrado\n")
        self.assertEqual(P.estado["oracle"]["status"], {})

    def test_extras_invalido_ignorado(self):
        P.estado.pop("extras", None)
        P.ler_extras("não é json")
        self.assertNotIn("extras", P.estado)
        P.ler_extras('{"asf": {"online": 3}}')
        self.assertEqual(P.estado["extras"]["asf"], {"online": 3})


class TestConfig(unittest.TestCase):
    def test_ips_dos_cts_na_rede_certa(self):
        for ip in P.CT_DO_IP:
            self.assertRegex(ip, r"^(10\.0\.77|192\.168\.1)\.\d+$")

    def test_servicos_sem_nome_repetido(self):
        nomes = [s[0] for s in P.SERVICOS]
        self.assertEqual(len(nomes), len(set(nomes)))

    def test_grupos_conhecidos(self):
        for s in P.SERVICOS:
            with self.subTest(servico=s[0]):
                self.assertIn(s[2], P.GRUPOS)
                self.assertTrue(all(u.startswith(("http://", "https://")) for u in s[3:6]))


if __name__ == "__main__":
    unittest.main()
