"""TC11 e TC12 — host real e MCP isolado, sem o endpoint A2A de F07."""

import asyncio
import json
import os
import secrets
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from agente_salas import configurar
from host_mcp import Completo, HostMCP, Pausa

RAIZ = Path(__file__).resolve().parents[2]
SERVIDOR = RAIZ / "servidor-mcp"


def exemplo(nome):
    caminho = RAIZ / "exemplos" / "wire" / nome
    return json.loads(caminho.read_text(encoding="utf-8"))["request"]


def envio(nome):
    pedido = exemplo(nome)
    corpo = pedido["body"]
    corpo["id"] = uuid4().hex
    corpo["params"]["message"]["messageId"] = uuid4().hex
    return pedido["headers"], corpo


def garagem():
    return exemplo("03-tools-call-conflito-input-required.json")["body"]["params"][
        "arguments"
    ]


class IntegracaoHost(IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def ambiente(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            porta = sock.getsockname()[1]

        processo = await asyncio.create_subprocess_exec(
            SERVIDOR / ".venv/bin/python",
            "servidor.py",
            cwd=SERVIDOR,
            env={"MCP_PORT": str(porta), "REQUEST_STATE_SECRET": secrets.token_hex(32)},
            stderr=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
        )
        chamadas = []
        try:
            linha = await asyncio.wait_for(processo.stderr.readline(), 10)
            self.assertTrue(linha, "MCP encerrou antes do evento pronto")
            pronto = json.loads(linha)
            self.assertEqual(pronto["evento"], "pronto")
            self.assertEqual(pronto["porta"], porta)
            with patch.dict(os.environ, MCP_URL=f"http://127.0.0.1:{porta}/mcp"):
                host = HostMCP(configurar().mcp_url)
            yield host, chamadas
        finally:
            if processo.returncode is None:
                processo.terminate()
            try:
                _, log = await asyncio.wait_for(processo.communicate(), 5)
            finally:
                if processo.returncode is None:
                    processo.kill()
                    await asyncio.wait_for(processo.wait(), 5)

        for linha in log.splitlines():
            evento = json.loads(linha)
            if evento["evento"] == "chamada":
                chamadas.append(evento)
        for modulo in tuple(sys.modules.values()):
            origem = getattr(modulo, "__file__", None)
            if origem:
                self.assertNotEqual(Path(origem).parent, SERVIDOR)

    async def test_trace_sem_header_na_retomada(self):
        trace = secrets.token_hex(16)
        pausas = {}

        async def enviar(headers, corpo):
            self.assertEqual(corpo["method"], "SendMessage")
            mensagem = corpo["params"]["message"]
            texto = mensagem["parts"][0]["text"]
            contexto = headers.get("traceparent")
            if "taskId" in mensagem:
                pausa = pausas[mensagem["taskId"]]
                escolha = texto.removeprefix("escolha=")
                self.assertIn(escolha, pausa.alternativas)
                return await host.retomar(pausa, escolha, contexto)

            argumentos = garagem()
            self.assertEqual(
                texto, "reservar " + " ".join(f"{k}={v}" for k, v in argumentos.items())
            )
            return await host.reservar(argumentos, contexto)

        async with self.ambiente() as (host, chamadas):
            headers, corpo = envio("08-a2a-send-message.json")
            headers["traceparent"] = f"00-{trace}-{secrets.token_hex(8)}-01"
            pausa = await enviar(headers, corpo)
            self.assertIsInstance(pausa, Pausa)
            self.assertEqual(pausa.alternativas, ("sala-fusca", "sala-mirante"))
            self.assertTrue(pausa.chave)
            self.assertTrue(pausa.request_state)

            task_id = uuid4().hex
            pausas[task_id] = pausa
            headers, corpo = envio("10-a2a-send-message-continuacao.json")
            headers.pop("traceparent")
            corpo["params"]["message"]["taskId"] = task_id
            resultado = await enviar(headers, corpo)
            self.assertIsInstance(resultado, Completo)
            self.assertIs(resultado.dados["reservado"], True)
            self.assertEqual(resultado.dados["sala"], "sala-mirante")
            self.assertEqual(resultado.politica, "2026-11-01")

        self.assertEqual(
            [c["method"] for c in chamadas],
            ["tools/list", "resources/read", "tools/call", "tools/call"],
        )
        self.assertEqual(len({c["id"] for c in chamadas}), 4)
        for chamada in chamadas:
            self.assertEqual(chamada["traceparent"].split("-")[1], trace)

    async def test_reserva_e_recusa(self):
        livre = exemplo("02-tools-call-livre.json")["body"]["params"]["arguments"]
        async with self.ambiente() as (host, chamadas):
            reserva = await host.reservar(dict(livre, sala="sala-porao"))
            self.assertIsInstance(reserva, Completo)
            self.assertEqual(reserva.politica, "2026-11-01")
            self.assertIs(reserva.dados["reservado"], True)
            self.assertEqual(reserva.dados["sala"], "sala-porao")

            pausa = await host.reservar(garagem())
            self.assertIsInstance(pausa, Pausa)
            recusa = await host.retomar(pausa, None)
            self.assertIsInstance(recusa, Completo)
            self.assertIs(recusa.dados["reservado"], False)
            self.assertEqual(recusa.dados["motivo"], "recusado")

            erro = await host.reservar(dict(livre, sala="sala-delorean"))
            self.assertIsInstance(erro, Completo)
            self.assertIsNone(erro.dados)
            self.assertEqual(erro.erro, "Sala inexistente: sala-delorean")

        self.assertEqual(len(chamadas), 10)
        for chamada in chamadas:
            self.assertNotIn("traceparent", chamada)
