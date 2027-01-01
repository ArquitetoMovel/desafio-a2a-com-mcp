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
async def servidor(caso, projeto=AGENTE, porta=None, **ambiente):
    """Devolve a URL base e a lista de chamadas preenchida ao encerrar."""
    projeto = Path(projeto)
    if porta is None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            porta = sock.getsockname()[1]
    else:
        porta = int(porta)
    segredo = None
    if (projeto / "servidor.py").is_file():
        modulo, endpoint = "servidor", "/mcp"
        ambiente["MCP_PORT"] = str(porta)
        segredo = ambiente.setdefault("REQUEST_STATE_SECRET", secrets.token_hex(32))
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
        pronto = await asyncio.wait_for(processo.stderr.readline(), 10)
        caso.assertTrue(pronto, f"{modulo} encerrou antes de anunciar prontidão")
        caso.assertEqual(
            json.loads(pronto),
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
    if segredo:
        segredo_bytes = segredo.encode()
        caso.assertNotIn(segredo_bytes, pronto)
        caso.assertNotIn(segredo_bytes, saida)
        caso.assertNotIn(segredo_bytes, log)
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

    async def test_servidor_porta_e_chave_explicitas(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            porta_fixa = sock.getsockname()[1]
        chave_fixa = secrets.token_hex(32)
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/list",
        }

        async def consultar(base, identificador):
            corpo = {
                "jsonrpc": "2.0",
                "id": identificador,
                "method": "tools/list",
                "params": {
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientInfo": {
                            "name": "agente-central-de-salas",
                            "version": "1.0.0",
                        },
                        "io.modelcontextprotocol/clientCapabilities": {
                            "elicitation": {"form": {}},
                        },
                    }
                },
            }
            async with httpx2.AsyncClient(base_url=base, trust_env=False) as cliente:
                resposta = await cliente.post("/mcp", headers=headers, json=corpo)
            self.assertEqual(resposta.status_code, 200)
            dados = resposta.json()
            self.assertEqual(dados["id"], identificador)
            self.assertEqual(dados["result"]["resultType"], "complete")
            self.assertEqual(len(dados["result"]["tools"]), 3)
            return dados

        esperada = f"http://127.0.0.1:{porta_fixa}"
        for rodada, projeto in ((1, MCP), (2, str(MCP))):
            async with servidor(
                self, projeto, porta=porta_fixa, REQUEST_STATE_SECRET=chave_fixa
            ) as (base, chamadas):
                self.assertEqual(base, esperada)
                await consultar(base, f"lista-{rodada}")
            self.assertEqual(
                chamadas,
                [
                    {
                        "evento": "chamada",
                        "method": "tools/list",
                        "id": f"lista-{rodada}",
                    }
                ],
            )
            self.assertNotIn(chave_fixa, json.dumps(chamadas))

        async with servidor(self, MCP) as (base_padrao, chamadas_padrao):
            self.assertTrue(base_padrao.startswith("http://127.0.0.1:"))
            await consultar(base_padrao, "lista-padrao")
        self.assertEqual(
            chamadas_padrao,
            [{"evento": "chamada", "method": "tools/list", "id": "lista-padrao"}],
        )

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
