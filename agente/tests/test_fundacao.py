import asyncio
import io
import json
import os
import secrets
import socket
import subprocess
from contextlib import asynccontextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import agente_salas
import httpx2

AGENTE = Path(__file__).resolve().parents[1]
MCP = AGENTE.parent / "servidor-mcp"


@asynccontextmanager
async def servidor(caso, projeto=AGENTE, **ambiente):
    """Devolve a URL base e a lista de chamadas preenchida ao encerrar."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        porta = sock.getsockname()[1]
    if projeto == MCP:
        modulo, endpoint = "servidor", "/mcp"
        ambiente.update(MCP_PORT=str(porta), REQUEST_STATE_SECRET=secrets.token_hex(32))
    else:
        modulo, endpoint = "agente_salas", "/a2a"
        ambiente["AGENTE_PORT"] = str(porta)
    processo = await asyncio.create_subprocess_exec(
        projeto / ".venv/bin/python",
        "-m",
        modulo,
        cwd=projeto,
        env=ambiente,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    chamadas = []
    try:
        linha = await asyncio.wait_for(processo.stderr.readline(), 10)
        caso.assertTrue(linha, f"{modulo} encerrou antes de anunciar prontidão")
        caso.assertEqual(
            json.loads(linha),
            {"evento": "pronto", "porta": porta, "endpoint": endpoint},
        )
        yield f"http://127.0.0.1:{porta}", chamadas
    finally:
        if processo.returncode is None:
            processo.terminate()
        try:
            saida, log = await asyncio.wait_for(processo.communicate(), 5)
        finally:
            if processo.returncode is None:
                processo.kill()
                await asyncio.wait_for(processo.wait(), 5)
    caso.assertEqual(saida, b"")
    caso.assertNotIn(b"requestState", log)
    for linha in log.splitlines():
        evento = json.loads(linha)
        if evento["evento"] == "chamada":
            chamadas.append(evento)


class FundacaoAgente(IsolatedAsyncioTestCase):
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

    async def test_boot_agente(self):
        async with (
            servidor(self) as (base, _),
            httpx2.AsyncClient(base_url=base, trust_env=False) as cliente,
        ):
            for _ in range(2):
                resposta = await cliente.get("/.well-known/agent-card.json")
                self.assertEqual(resposta.status_code, 200)
                interface = resposta.json()["supportedInterfaces"][0]
                self.assertEqual(interface["url"], base + "/a2a")

    def falha_de_boot(self, porta):
        processo = subprocess.run(
            [AGENTE / ".venv/bin/python", "-m", "agente_salas"],
            env={"AGENTE_PORT": str(porta)},
            cwd=AGENTE,
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertNotEqual(processo.returncode, 0)
        self.assertEqual(processo.stdout, "")
        self.assertEqual(len(processo.stderr.splitlines()), 1)
        registro = json.loads(processo.stderr)
        self.assertEqual(registro["evento"], "erro")
        return registro

    def test_porta_invalida(self):
        for porta in ("0", "65536", "texto"):
            with self.subTest(porta=porta):
                erro = self.falha_de_boot(porta)
                self.assertRegex(erro["mensagem"], r"AGENTE_PORT.*\b1\b.*65535")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            porta = sock.getsockname()[1]
            self.assertEqual(
                self.falha_de_boot(porta),
                {
                    "evento": "erro",
                    "mensagem": "Falha ao iniciar o agente A2A.",
                    "porta": porta,
                },
            )
        for porta in ("1", "65535"):
            with patch.dict(os.environ, AGENTE_PORT=porta, clear=True):
                self.assertEqual(agente_salas.configurar().porta, int(porta))
