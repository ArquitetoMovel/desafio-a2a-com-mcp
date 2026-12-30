import io
import json
import os
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import agente_salas


class FundacaoAgente(TestCase):
    def test_enderecos(self):
        destino = "http://127.0.0.1:8401/mcp"
        for ambiente, porta, mcp in [
            ({}, 7300, "http://127.0.0.1:7301/mcp"),
            ({"AGENTE_PORT": "8400", "MCP_URL": destino}, 8400, destino),
        ]:
            with (
                self.subTest(porta=porta),
                patch.dict(os.environ, ambiente, clear=True),
            ):
                config = agente_salas.configurar()
                base = f"http://127.0.0.1:{porta}"
                self.assertEqual(config.porta, porta)
                self.assertEqual(config.endpoint, "/a2a")
                self.assertEqual(config.url_base, base)
                self.assertEqual(config.url_a2a, base + "/a2a")
                self.assertEqual(config.url_card, base + "/.well-known/agent-card.json")
                self.assertEqual(config.mcp_url, mcp)

    def test_log(self):
        saida, log = io.StringIO(), io.StringIO()
        campos = {"method": "tools/list", "id": 42, "traceparent": "teste"}
        with redirect_stdout(saida), redirect_stderr(log):
            agente_salas.registrar("chamada", **campos)
        self.assertEqual(saida.getvalue(), "")
        self.assertEqual(len(log.getvalue().splitlines()), 1)
        self.assertEqual(json.loads(log.getvalue()), {"evento": "chamada", **campos})

    def iniciar(self, evento, **ambiente):
        with TemporaryDirectory() as pasta:
            shutil.copy(agente_salas.__file__, pasta)
            processo = subprocess.run(
                [sys.executable, "-m", "agente_salas"],
                env=ambiente,
                cwd=pasta,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        self.assertEqual(processo.stdout, "")
        self.assertEqual(len(processo.stderr.splitlines()), 1)
        registro = json.loads(processo.stderr)
        self.assertEqual(registro["evento"], evento)
        self.assertEqual(processo.returncode == 0, evento == "pronto")
        return registro

    def test_boot_agente(self):
        for ambiente, porta in [({}, 7300), ({"AGENTE_PORT": "8400"}, 8400)]:
            with self.subTest(porta=porta):
                registro = self.iniciar("pronto", **ambiente)
                self.assertEqual(registro["porta"], porta)
                self.assertEqual(registro["endpoint"], "/a2a")

    def test_porta_invalida(self):
        for porta in ("0", "65536", "texto"):
            with self.subTest(porta=porta):
                erro = self.iniciar("erro", AGENTE_PORT=porta)
                self.assertRegex(erro["mensagem"], r"AGENTE_PORT.*\b1\b.*65535")
        for porta in ("1", "65535"):
            with patch.dict(os.environ, AGENTE_PORT=porta, clear=True):
                self.assertEqual(agente_salas.configurar().porta, int(porta))
