import json
import secrets
import select
import socket
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from unittest import TestCase

from mcp import types
from starlette.testclient import TestClient

VERSAO = "2026-07-28"
PROTOCOLO = "io.modelcontextprotocol/protocolVersion"
CAPACIDADES = "io.modelcontextprotocol/clientCapabilities"
TRACE = f"00-{secrets.token_hex(16)}-{secrets.token_hex(8)}-01"
URI = "teste://texto"


def pedido(metodo, **params):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": VERSAO,
        "Mcp-Method": metodo,
    }
    if metodo in ("tools/call", "resources/read"):
        headers["Mcp-Name"] = params["name" if metodo == "tools/call" else "uri"]
    params["_meta"] = {PROTOCOLO: VERSAO, CAPACIDADES: {}}
    return {
        "jsonrpc": "2.0",
        "id": secrets.token_hex(6),
        "method": metodo,
        "params": params,
    }, headers


def porta_livre():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def servidor_http(teste, porta=None, chave: str | None = None):
    chave = secrets.token_hex(32) if chave is None else chave
    ambiente = {"REQUEST_STATE_SECRET": chave}
    if porta is not None:
        ambiente["MCP_PORT"] = str(porta)
    porta = porta or 7301
    registros = []
    with subprocess.Popen(
        [sys.executable, "-m", "servidor"],
        cwd=Path(__file__).resolve().parents[1],
        env=ambiente,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as filho:
        try:
            leitura, _, _ = select.select([filho.stderr], [], [], 10)
            teste.assertTrue(leitura, "Sem evento de prontidão em 10 s")
            linha = filho.stderr.readline()
            teste.assertFalse(chave in linha, "Chave exposta")
            pronto = json.loads(linha)
            teste.assertEqual(pronto["evento"], "pronto")
            teste.assertEqual(pronto["porta"], porta)
            teste.assertEqual(pronto["endpoint"], "/mcp")

            def enviar(corpo, headers):
                conexao = HTTPConnection("127.0.0.1", porta, timeout=5)
                try:
                    dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo)
                    conexao.request("POST", "/mcp", dados, headers)
                    resposta = conexao.getresponse()
                    mensagem = json.loads(resposta.read())
                    teste.assertIsNone(filho.poll())
                    return resposta.status, mensagem
                finally:
                    conexao.close()

            yield enviar, registros
        finally:
            filho.terminate()
            try:
                saida, log = filho.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                filho.kill()
                filho.communicate(timeout=5)
                raise
            teste.assertFalse(chave in saida + log, "Chave exposta")
            teste.assertEqual(saida, "")
            registros.extend(json.loads(item) for item in log.splitlines())


class ClienteMCP(TestCase):
    def abrir(self, registro):
        from servidor import ConfigMCP
        from transporte import criar_app

        config = ConfigMCP(7301, secrets.token_bytes(32))
        app = criar_app(config, registro, lambda evento, **campos: None)
        cliente = TestClient(app, base_url="http://127.0.0.1:7301")
        recursos = ExitStack()
        self.addCleanup(recursos.close)
        self.cliente = recursos.enter_context(cliente)

    def resposta(self, corpo, headers, status, identificador):
        dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo)
        resposta = self.cliente.post("/mcp", content=dados, headers=headers)
        self.assertEqual(resposta.status_code, status)
        self.assertNotIn("Mcp-Session-Id", resposta.headers)
        self.assertNotIn("Set-Cookie", resposta.headers)
        self.assertEqual(
            resposta.headers["Content-Type"].split(";")[0], "application/json"
        )
        rpc = resposta.json()
        self.assertEqual(rpc["jsonrpc"], "2.0")
        self.assertEqual(rpc["id"], identificador)
        self.assertIs(type(rpc["id"]), type(identificador))
        return rpc

    def sucesso(self, corpo, headers):
        rpc = self.resposta(corpo, headers, 200, corpo["id"])
        self.assertNotIn("error", rpc)
        self.assertEqual(rpc["result"]["resultType"], "complete")
        return rpc["result"]

    def erro(self, codigo, corpo, headers):
        identificador = corpo.get("id") if isinstance(corpo, dict) else None
        if type(identificador) not in (str, int):
            identificador = None
        rpc = self.resposta(corpo, headers, 400, identificador)
        self.assertNotIn("result", rpc)
        self.assertEqual(rpc["error"]["code"], codigo)
        self.assertIsInstance(rpc["error"]["message"], str)
        self.assertTrue(rpc["error"]["message"].strip())
        return rpc["error"]


class Transporte(ClienteMCP):
    def setUp(self):
        from transporte import Registro

        self.abrir(Registro())

    def test_descoberta(self):
        corpo, headers = pedido("server/discover")
        corpo["id"] = 7
        resultado = self.sucesso(corpo, headers)
        self.assertIn(VERSAO, resultado["supportedVersions"])
        for campo in ("tools", "resources"):
            self.assertIsInstance(resultado["capabilities"][campo], dict)
        info = resultado["_meta"]["io.modelcontextprotocol/serverInfo"]
        self.assertEqual(info["name"], "central-de-salas")
        self.assertEqual(info["version"], "1.0.0")

    def test_listagens(self):
        for campo in ("tools", "resources"):
            self.assertEqual(self.sucesso(*pedido(f"{campo}/list"))[campo], [])

    def test_desconhecidos(self):
        self.erro(-32602, *pedido("tools/call", name="voar_delorean", arguments={}))
        self.erro(-32602, *pedido("resources/read", uri="politica://inexistente"))

    def test_origem(self):
        local = "http://localhost:7300"
        for origem in (None, local, "http://127.0.0.1", "http://[::1]:7300"):
            corpo, headers = pedido("tools/list")
            if origem:
                headers["Origin"] = origem
            self.sucesso(corpo, headers)
        for origem in (
            "http://externo.example",
            "",
            "null",
            "http://a@localhost",
            local + "/",
            local + "?x",
            local + "#x",
            "http://localhost:65536",
            "http://localhost.example",
            local,
        ):
            with self.subTest(origem=origem):
                corpo, headers = pedido("tools/list")
                pares = list(headers.items()) + [("Origin", origem)] * (
                    2 if origem == local else 1
                )
                self.assertEqual(
                    self.cliente.post("/mcp", json=corpo, headers=pares).status_code,
                    403,
                )

    def test_envelope(self):
        corpo, headers = pedido("tools/list")
        self.erro(-32700, b'{"jsonrpc":', headers)
        for invalido in (
            [],
            {"jsonrpc": "2.0", "id": 99, "params": corpo["params"]},
            {**corpo, "id": True},
            {**corpo, "jsonrpc": "1.0"},
        ):
            with self.subTest(invalido=invalido):
                self.erro(-32600, invalido, headers)

    def test_log_http(self):
        with servidor_http(self, porta_livre()) as (enviar, registros):
            corpo, headers = pedido("tools/list")
            corpo["params"]["_meta"]["traceparent"] = TRACE
            self.assertEqual(enviar(corpo, headers)[0], 200)
            recusa, headers = pedido(
                "tools/call",
                name="voar_delorean",
                arguments={"x": "arg-privado"},
                requestState="token-privado",
            )
            recusa["id"] = 23
            del headers["Mcp-Name"]
            self.assertEqual(enviar(recusa, headers)[0], 400)
            self.assertEqual(enviar(b"{", headers)[0], 400)
        self.assertEqual(
            registros,
            [
                {
                    "evento": "chamada",
                    "id": corpo["id"],
                    "method": "tools/list",
                    "traceparent": TRACE,
                },
                {"evento": "chamada", "id": 23, "method": "tools/call"},
                {"evento": "chamada", "id": None, "method": None},
            ],
        )


class Despacho(ClienteMCP):
    def setUp(self):
        from transporte import Registro

        self.chamadas = []
        registro = Registro()
        registro.registrar_tool(
            types.Tool(name="listar_salas", input_schema={"type": "object"}),
            self.executar,
        )
        registro.registrar_resource(types.Resource(name="texto", uri=URI), self.ler)
        self.abrir(registro)

    async def executar(self, ctx, params):
        self.chamadas.append((ctx, params))
        return types.CallToolResult(content=[types.TextContent(text="executou")])

    async def ler(self, ctx, params):
        self.chamadas.append((ctx, params))
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=params.uri, text="leu")]
        )

    def test_registro(self):
        (tool,) = self.sucesso(*pedido("tools/list"))["tools"]
        (recurso,) = self.sucesso(*pedido("resources/list"))["resources"]
        self.assertEqual(tool["name"], "listar_salas")
        self.assertEqual(tool["inputSchema"], {"type": "object"})
        self.assertEqual(recurso["uri"], URI)
        self.assertEqual(recurso["name"], "texto")
        chamada = pedido("tools/call", name="listar_salas", arguments={"n": 2})
        leitura = pedido("resources/read", uri=URI)
        self.assertEqual(self.sucesso(*chamada)["content"][0]["text"], "executou")
        self.assertEqual(self.sucesso(*leitura)["contents"][0]["text"], "leu")
        (_, args), (_, recurso) = self.chamadas
        self.assertEqual(args.name, "listar_salas")
        self.assertEqual(args.arguments, {"n": 2})
        self.assertEqual(recurso.uri, URI)
        for (ctx, _), (corpo, _) in zip(self.chamadas, (chamada, leitura)):
            self.assertEqual(ctx.protocol_version, VERSAO)
            self.assertEqual(ctx.request_id, corpo["id"])
            self.assertEqual(ctx.params["_meta"], corpo["params"]["_meta"])

    def test_isolamento(self):
        primeiro, headers = pedido("tools/call", name="listar_salas", arguments={})
        primeiro["id"] = 19
        primeiro["params"]["_meta"].update(
            {CAPACIDADES: {"elicitation": {"form": {}}}, "traceparent": TRACE}
        )
        segundo, _ = pedido("tools/call", name="listar_salas", arguments={})
        for corpo in (primeiro, segundo):
            self.sucesso(corpo, headers)
            ctx, _ = self.chamadas[-1]
            self.assertEqual(ctx.request_id, corpo["id"])
            self.assertEqual(ctx.params["_meta"], corpo["params"]["_meta"])

        terceiro, _ = pedido("tools/call", name="listar_salas", arguments={})
        del terceiro["params"]["_meta"]
        self.erro(-32602, terceiro, headers)
        self.assertEqual(len(self.chamadas), 2)
        self.assertIsNot(self.chamadas[0][0], self.chamadas[1][0])

    def test_meta(self):
        for campo, valores in [(PROTOCOLO, [42]), (CAPACIDADES, [None, [], ""])]:
            for valor in [*valores, ...]:
                with self.subTest(campo=campo, valor=valor):
                    corpo, headers = pedido(
                        "tools/call", name="listar_salas", arguments={}
                    )
                    meta = corpo["params"]["_meta"]
                    if valor is ...:
                        del meta[campo]
                    else:
                        meta[campo] = valor
                    erro = self.erro(-32602, corpo, headers)
                    self.assertIn(campo.split("/")[-1], erro["message"])
        self.assertEqual(self.chamadas, [])

    def test_espelhos(self):
        for metodo, params in [
            ("tools/call", {"name": "listar_salas", "arguments": {}}),
            ("resources/read", {"uri": URI}),
        ]:
            for campo, diferente in [
                ("MCP-Protocol-Version", "2025-11-25"),
                ("Mcp-Method", "tools/list"),
                ("Mcp-Name", "outro"),
            ]:
                for defeito in ("ausente", "duplicado", diferente, "=?base64?!!!?="):
                    with self.subTest(metodo=metodo, campo=campo, defeito=defeito):
                        corpo, headers = pedido(metodo, **params)
                        valor = headers.pop(campo)
                        pares = list(headers.items())
                        if defeito == "duplicado":
                            pares.extend([(campo, valor)] * 2)
                        elif defeito != "ausente":
                            pares.append((campo, defeito))
                        self.erro(-32020, corpo, pares)
        self.assertEqual(self.chamadas, [])
        corpo, headers = pedido("tools/call", name="listar_salas", arguments={})
        self.sucesso(corpo, {nome.swapcase(): valor for nome, valor in headers.items()})

    def test_versao(self):
        for versao in ("2025-11-25", "2099-01-01"):
            corpo, headers = pedido("tools/call", name="listar_salas", arguments={})
            corpo["params"]["_meta"][PROTOCOLO] = headers["MCP-Protocol-Version"] = (
                versao
            )
            dados = self.erro(-32022, corpo, headers)["data"]
            self.assertEqual(dados["requested"], versao)
            self.assertEqual(dados["supported"], [VERSAO])
        self.assertEqual(self.chamadas, [])
