"""Testes do host/homelab-painel-avisos.sh sem rede e sem lxc real.

    python3 -m unittest discover -s tests -t .

O script é copiado para uma pasta temporária com os caminhos fixos (/var/log/homelab-avisos.log e
/etc/homelab-painel.token) trocados por arquivos temporários, e roda com `sh` e um PATH onde curl, date, lxc-info e
lxc-attach são scripts falsos que só gravam o que receberam.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARQ = os.path.join(RAIZ, "host", "homelab-painel-avisos.sh")

FALSOS = {
    # cada chamada do curl vira chamadas/N.args (um argumento por linha) e chamadas/N.corpo (o que veio no stdin)
    "curl": '#!/bin/sh\nn=$(ls "$CHAMADAS" | grep -c args)\nfor a in "$@"; do echo "$a"; done > "$CHAMADAS/$n.args"\n'
            'cat > "$CHAMADAS/$n.corpo"\n',
    "date": '#!/bin/sh\n[ "$1" = "+%-M" ] || exit 9\necho "$MINUTO"\n',
    "lxc-info": '#!/bin/sh\necho "$*" > "$CHAMADAS/lxc-info"\necho "$ESTADO_CT"\n',
    "lxc-attach": '#!/bin/sh\necho "$*" > "$CHAMADAS/lxc-attach"\necho \'{"estado": "tentando"}\'\n'
                  'echo "1765000000.0 host x[1]: Tentativa 7: Out of host capacity"\n',
}


@unittest.skipUnless(shutil.which("sh"), "sem /bin/sh")
class TestAvisos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="avisos-teste-")
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.log = os.path.join(d, "homelab-avisos.log")
        self.chamadas = os.path.join(d, "chamadas")
        os.mkdir(self.chamadas)
        tok_arq = os.path.join(d, "token")
        with open(tok_arq, "w") as f:
            f.write("token-de-teste\n")
        with open(ARQ, encoding="utf-8") as f:
            texto = f.read()
        for velho, novo in (("/var/log/homelab-avisos.log", self.log), ("/etc/homelab-painel.token", tok_arq)):
            self.assertIn(velho, texto)
            texto = texto.replace(velho, novo)
        self.script = os.path.join(d, "avisos.sh")
        with open(self.script, "w") as f:
            f.write(texto)
        self.bin = os.path.join(d, "bin")
        os.mkdir(self.bin)
        for nome, corpo in FALSOS.items():
            p = os.path.join(self.bin, nome)
            with open(p, "w") as f:
                f.write(corpo)
            os.chmod(p, 0o755)

    def rodar(self, minuto=1, estado="RUNNING", **env):
        e = {"PATH": self.bin + os.pathsep + "/usr/bin:/bin", "CHAMADAS": self.chamadas, "MINUTO": str(minuto),
             "ESTADO_CT": estado, **env}
        r = subprocess.run(["sh", self.script], env=e, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        envios = []
        for n in range(len([x for x in os.listdir(self.chamadas) if x.endswith(".args")])):
            with open(os.path.join(self.chamadas, f"{n}.args")) as f:
                args = f.read().splitlines()
            with open(os.path.join(self.chamadas, f"{n}.corpo")) as f:
                envios.append((args, f.read()))
        return envios

    def escrever_log(self, linhas):
        with open(self.log, "w") as f:
            f.write("\n".join(linhas) + "\n")

    def test_sem_log_nao_envia(self):
        self.assertEqual(self.rodar(), [])

    def test_manda_so_linhas_com_data_e_as_ultimas_60(self):
        self.escrever_log(["lixo sem data", "  2026-12-08 10:00:00 com espaço antes"] +
                          [f"2026-12-08 10:{i // 60:02d}:{i % 60:02d} evento {i}" for i in range(100)] +
                          ["2026-12-08 sem hora? ainda passa: só a data com espaço é exigida", "Traceback (most recent call last):"])
        (args, corpo), = self.rodar(minuto=1)
        linhas = corpo.splitlines()
        self.assertEqual(len(linhas), 60)
        self.assertEqual(linhas[0], "2026-12-08 10:00:41 evento 41")
        self.assertTrue(linhas[-1].startswith("2026-12-08 sem hora"))
        self.assertNotIn("lixo", corpo)
        self.assertNotIn("Traceback", corpo)
        self.assertEqual(args[-1], "http://10.0.77.38:8099/avisos")
        self.assertIn("X-Token: token-de-teste", args)
        self.assertEqual(args[args.index("--data-binary") + 1], "@-")
        self.assertEqual(args[args.index("-m") + 1], "10")

    def test_bytes_nulos_de_queda_de_energia(self):
        # v1.5.3: a queda deixa bytes nulos no meio do log; nada pode ir ao stderr (o cron manda por e-mail)
        antes = [f"2026-12-29 10:00:{i:02d} evento {i}" for i in range(5)]
        depois = [f"2026-12-29 10:41:{i:02d} depois {i}" for i in range(5)]
        with open(self.log, "wb") as f:
            f.write(("\n".join(antes) + "\n").encode() + b"\0" * 98 + ("\n".join(depois) + "\n").encode())
        r = subprocess.run(["sh", self.script], capture_output=True, text=True, timeout=30, env={
            "PATH": self.bin + os.pathsep + "/usr/bin:/bin", "CHAMADAS": self.chamadas, "MINUTO": "1",
            "ESTADO_CT": "RUNNING"})
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        with open(os.path.join(self.chamadas, "0.corpo")) as f:
            self.assertEqual(f.read().splitlines(), antes + depois)

    def test_oracle_so_a_cada_6_min(self):
        self.escrever_log(["2026-12-08 10:00:00 oi"])
        for minuto, esperado in ((0, 2), (6, 2), (54, 2), (1, 1), (7, 1), (59, 1)):
            with self.subTest(minuto=minuto):
                for x in os.listdir(self.chamadas):
                    os.remove(os.path.join(self.chamadas, x))
                self.assertEqual(len(self.rodar(minuto=minuto)), esperado)

    def test_oracle_forcado_e_conteudo(self):
        self.escrever_log(["2026-12-08 10:00:00 oi"])
        envios = self.rodar(minuto=1, ORACLE_AGORA="1")
        self.assertEqual(len(envios), 2)
        args, corpo = envios[1]
        self.assertEqual(args[-1], "http://10.0.77.38:8099/oracle")
        self.assertIn("X-Token: token-de-teste", args)
        self.assertEqual(corpo.splitlines()[0], '{"estado": "tentando"}')
        with open(os.path.join(self.chamadas, "lxc-info")) as f:
            self.assertEqual(f.read().split(), ["-n", "209", "-s", "-H"])
        with open(os.path.join(self.chamadas, "lxc-attach")) as f:
            a = f.read()
        self.assertTrue(a.startswith("-n 209 --clear-env -- sh -c "))
        self.assertIn("oracle-arm-retry", a)

    def test_oracle_parado_nao_envia(self):
        self.escrever_log(["2026-12-08 10:00:00 oi"])
        for estado in ("STOPPED", ""):
            with self.subTest(estado=estado):
                for x in os.listdir(self.chamadas):
                    os.remove(os.path.join(self.chamadas, x))
                self.assertEqual(len(self.rodar(minuto=0, estado=estado)), 1)
                self.assertFalse(os.path.exists(os.path.join(self.chamadas, "lxc-attach")))

    def test_oracle_sem_log_de_avisos(self):
        # Corrigido na v1.3.4: sem /var/log/homelab-avisos.log (instalação nova) só a parte dos avisos é pulada; o
        # status do caçador Oracle continua indo ao painel.
        envios = self.rodar(minuto=0)
        self.assertEqual([a[-1] for a, _ in envios], ["http://10.0.77.38:8099/oracle"])


if __name__ == "__main__":
    unittest.main()
