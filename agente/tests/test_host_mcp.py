"""F06, TC01–TC10. Contrato HTTP do host sem abrir conexões."""

import io
import json
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from copy import deepcopy
from inspect import signature
from pathlib import Path
from time import monotonic
from unittest import IsolatedAsyncioTestCase

import anyio
import httpx2
from host_mcp import Completo, FalhaMCP, HostMCP, Pausa
from mcp.types import JSONRPCRequest

WIRE = Path(__file__).resolve().parents[2] / "exemplos" / "wire"
URL = "http://salas.test:8421/mcp"
TRACE = f"00-{'a' * 32}-{'1' * 16}-01"
OUTRO = f"00-{'b' * 32}-{'2' * 16}-00"
PRIVADO = "marcador-privado"
TOKEN = f"  {PRIVADO}.opaco+/=  "


def exemplo(numero):
    (arquivo,) = WIRE.glob(f"{numero}-*.json")
    return json.loads(arquivo.read_text(encoding="utf-8"))


def resultado(numero):
    return exemplo(numero)["response"]["body"]["result"]


PARAMS = exemplo("03")["request"]["body"]["params"]
ARGUMENTOS = PARAMS["arguments"]
META = PARAMS["_meta"].copy()
del META["traceparent"]
LISTA = resultado("01")
LISTA["tools"].reverse()
POLITICA = resultado("05")
LIVRE = resultado("02")
RECUSA = resultado("11")


def politica(texto, uri="politica://uso"):
    recurso = deepcopy(POLITICA)
    recurso["contents"][0].update(text=texto, uri=uri)
    return recurso


def pergunta(chave="primeira", token=TOKEN, **opcoes):
    pausa = resultado("03")
    (pedido,) = pausa["inputRequests"].values()
    sala = pedido["params"]["requestedSchema"]["properties"]["sala"]
    del sala["enum"]
    sala.update(opcoes or {"enum": ["sala-mirante", "sala-fusca"]})
    pausa.update(inputRequests={chave: pedido}, requestState=token)
    return pausa


def continuacao(chave, token, sala=None):
    resposta = {"action": "decline"}
    if sala is not None:
        resposta = {"action": "accept", "content": {"sala": sala}}
    return {"inputResponses": {chave: resposta}, "requestState": token}


class TestHostMCP(IsolatedAsyncioTestCase):
    def setUp(self):
        self.ids = set()
        self.posts = []
        self.respostas = []
        self.host = HostMCP(URL, transporte=httpx2.MockTransport(self.responder))
        self.saida = io.StringIO()
        capturas = ExitStack()
        self.addCleanup(capturas.close)
        capturas.enter_context(redirect_stdout(self.saida))
        capturas.enter_context(redirect_stderr(self.saida))

    def tearDown(self):
        self.assertNotIn(PRIVADO, self.saida.getvalue())
        self.assertEqual(self.respostas, [])
        self.assertEqual(self.posts, [])

    async def responder(self, request):
        self.posts.append(request)
        resposta = self.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        if isinstance(resposta, httpx2.Response):
            return resposta
        if isinstance(resposta, tuple):
            atraso, resposta = resposta
            await anyio.sleep(atraso)
        rpc = JSONRPCRequest.model_validate_json(request.content)
        envelope = {"jsonrpc": "2.0", "id": rpc.id}
        if callable(resposta):
            return resposta(envelope)
        return httpx2.Response(200, json={**envelope, "result": resposta})

    def conferir(self, trace=None, argumentos=ARGUMENTOS, retry=None, quantidade=3):
        """Conferir inclusive o último POST se houve falha ou cancelamento."""
        etapas = [
            ("tools/list", None, {}),
            ("resources/read", "politica://uso", {"uri": "politica://uso"}),
            (
                "tools/call",
                "reservar_sala",
                {"name": "reservar_sala", "arguments": argumentos, **(retry or {})},
            ),
        ]
        esperados = etapas[-1:] if retry else etapas[:quantidade]
        self.assertEqual(len(self.posts), len(esperados))
        self.assertEqual(self.respostas, [])
        meta = META if trace is None else {**META, "traceparent": trace}
        for post, (metodo, nome, params) in zip(self.posts, esperados):
            self.assertEqual((post.method, str(post.url)), ("POST", URL))
            headers = post.headers
            self.assertNotIn("Authorization", headers)
            self.assertNotIn("Mcp-Session-Id", headers)
            self.assertEqual(headers["Content-Type"], "application/json")
            self.assertEqual(headers["Accept"], "application/json, text/event-stream")
            self.assertEqual(headers["MCP-Protocol-Version"], "2026-07-28")
            self.assertEqual(headers["Mcp-Method"], metodo)
            self.assertEqual(headers.get("Mcp-Name"), nome)
            corpo = json.loads(post.content)
            identificador = corpo.pop("id")
            self.assertIn(type(identificador), (str, int))
            self.assertNotIn(identificador, self.ids)
            self.ids.add(identificador)
            self.assertEqual(
                corpo,
                {
                    "jsonrpc": "2.0",
                    "method": metodo,
                    "params": {**params, "_meta": meta},
                },
            )
        self.posts.clear()

    def verificar_falha(self, erro, *, incerta, codigo=None):
        self.assertIs(erro.incerta, incerta)
        self.assertEqual(erro.codigo, codigo)
        self.assertTrue(erro.mensagem.strip())
        self.assertNotIn(PRIVADO, f"{erro.mensagem} {erro} {erro!r}")
        if incerta:
            self.assertRegex(erro.mensagem.lower(), "incert|não foi possível confirmar")

    async def test_descoberta(self):
        self.respostas = [LISTA, POLITICA, pergunta()]
        pausa = await self.host.reservar(ARGUMENTOS.copy(), TRACE)
        self.assertIsInstance(pausa, Pausa)
        self.conferir(TRACE)

        self.respostas = [{**LISTA, "tools": LISTA["tools"][1:]}]
        with self.assertRaises(FalhaMCP) as falha:
            await self.host.reservar(ARGUMENTOS.copy(), TRACE)
        self.verificar_falha(falha.exception, incerta=False)
        self.assertRegex(
            falha.exception.mensagem.lower(), "descoberta|ferramenta|reservar_sala"
        )
        self.conferir(TRACE, quantidade=1)

    async def test_politica(self):
        args = exemplo("02")["request"]["body"]["params"]["arguments"]
        for versao in ("2026-11-01", "outra-versao"):
            recurso = politica(f"versao:  {versao}  \nversao: ignorada")
            self.respostas = [LISTA, recurso, LIVRE]
            fim = await self.host.reservar(args.copy())
            self.assertIsInstance(fim, Completo)
            self.assertEqual(fim.politica, versao)
            self.assertEqual(fim.dados, LIVRE["structuredContent"])
            self.assertIsNone(fim.erro)
            self.conferir(argumentos=args)
        for recurso in (
            politica("versao:   "),
            politica(""),
            politica("texto\nversao: segunda"),
            politica("versao: errada", "politica://outra"),
            politica("versão: inválida"),
        ):
            with self.subTest(recurso=recurso):
                self.respostas = [LISTA, recurso]
                with self.assertRaises(FalhaMCP) as falha:
                    await self.host.reservar(args.copy())
                self.verificar_falha(falha.exception, incerta=False)
                self.assertRegex(
                    falha.exception.mensagem.lower(), "pol[ií]tica|vers[aã]o"
                )
                self.conferir(quantidade=2)

    async def test_negocio(self):
        texto = "Sem alternativas disponiveis no intervalo"
        erro = {
            "resultType": "complete",
            "isError": True,
            "content": [{"type": "text", "text": texto}],
        }
        self.respostas = [LISTA, POLITICA, erro]
        inicial = await self.host.reservar(ARGUMENTOS.copy())
        self.conferir()
        self.respostas = [LISTA, POLITICA, pergunta()]
        pausa = await self.host.reservar(ARGUMENTOS.copy())
        self.conferir()
        self.respostas = [erro]
        final = await self.host.retomar(pausa, "sala-fusca")
        self.conferir(retry=continuacao("primeira", TOKEN, "sala-fusca"))
        for fim in (inicial, final):
            self.assertIsInstance(fim, Completo)
            self.assertEqual(fim.erro, texto)
            self.assertIsNone(fim.dados)
            self.assertEqual(fim.politica, "2026-11-01")

    async def test_retomadas(self):
        self.respostas = [LISTA, POLITICA, pergunta()]
        primeira = await self.host.reservar(ARGUMENTOS.copy(), TRACE)
        self.conferir(TRACE)
        self.assertEqual(primeira.alternativas, ("sala-mirante", "sala-fusca"))
        self.assertEqual(primeira.chave, "primeira")
        self.assertEqual(primeira.request_state, TOKEN)

        novo = PRIVADO + "-novo"
        self.respostas = [pergunta("segunda", novo, const="sala-porao")]
        segunda = await self.host.retomar(primeira, "sala-fusca")
        self.conferir(TRACE, retry=continuacao("primeira", TOKEN, "sala-fusca"))
        self.assertIsInstance(segunda, Pausa)
        self.assertEqual(segunda.alternativas, ("sala-porao",))
        self.assertEqual(segunda.chave, "segunda")
        self.assertEqual(segunda.request_state, novo)
        self.assertEqual(segunda.traceparent, TRACE)
        self.assertEqual(segunda.politica, "2026-11-01")

        self.respostas = [RECUSA]
        fim = await self.host.retomar(segunda, None, OUTRO)
        self.conferir(TRACE, retry=continuacao("segunda", novo))
        self.assertIsInstance(fim, Completo)
        self.assertIsNone(fim.erro)
        self.assertIs(fim.dados["reservado"], False)
        self.assertEqual(fim.dados["motivo"], "recusado")
        self.assertEqual(fim.politica, "2026-11-01")

    async def test_isolamento(self):
        pausas = []
        for chave, trace in (("A", TRACE), ("B", OUTRO)):
            args = {**ARGUMENTOS, "responsavel": chave}
            token = PRIVADO + chave
            self.respostas = [
                LISTA,
                politica("versao: " + chave),
                pergunta(chave, token),
            ]
            pausa = await self.host.reservar(args, trace)
            self.conferir(trace, args)
            args.clear()
            self.assertNotIn(PRIVADO, repr(pausa))
            self.assertEqual(pausa.traceparent, trace)
            pausas.append((pausa, chave, trace, token))

        for pausa, chave, trace, token in reversed(pausas):
            originais = {**ARGUMENTOS, "responsavel": chave}
            self.assertEqual(pausa.argumentos, originais)
            self.respostas = [RECUSA]
            fim = await self.host.retomar(pausa, None)
            self.conferir(trace, originais, continuacao(chave, token))
            self.assertEqual(fim.politica, chave)

        for recebido, novo in (
            (None, TRACE),
            ("inválido", None),
            (TRACE.upper(), "inválido"),
            (TRACE.replace("a", "0"), None),
            (TRACE.replace("1" * 16, "0" * 16), None),
        ):
            with self.subTest(recebido=recebido):
                self.respostas = [LISTA, POLITICA, pergunta()]
                pausa = await self.host.reservar(ARGUMENTOS.copy(), recebido)
                self.assertIsNone(pausa.traceparent)
                self.conferir()
                self.respostas = [RECUSA]
                await self.host.retomar(pausa, None, novo)
                self.conferir(
                    TRACE if novo == TRACE else None,
                    retry=continuacao("primeira", TOKEN),
                )

    async def test_pergunta_invalida(self):
        sem_token = pergunta()
        del sem_token["requestState"]
        pedido = pergunta()["inputRequests"]["primeira"]
        sem_metodo, sem_modo = pergunta(), pergunta()
        del sem_metodo["inputRequests"]["primeira"]["method"]
        del sem_modo["inputRequests"]["primeira"]["params"]["mode"]
        metodo, modo = pergunta(), pergunta()
        metodo["inputRequests"]["primeira"]["method"] = "outro"
        modo["inputRequests"]["primeira"]["params"]["mode"] = "url"
        casos = {
            "sem token": sem_token,
            "token vazio": pergunta(token=""),
            "chave vazia": pergunta(chave=""),
            "sem pergunta": {**pergunta(), "inputRequests": {}},
            "duas perguntas": {
                **pergunta(),
                "inputRequests": {"a": pedido, "b": pedido},
            },
            "sem método": sem_metodo,
            "sem modo": sem_modo,
            "método": metodo,
            "modo": modo,
            "sem opções": pergunta(enum=[]),
            "enum textual": pergunta(enum="sala"),
            "ID vazio": pergunta(enum=["sala", ""]),
            "ID numérico": pergunta(enum=[1]),
            "const vazio": pergunta(const=""),
            "const numérico": pergunta(const=1),
            "ambígua": pergunta(enum=["sala"], const="sala"),
        }
        for caso, resposta in casos.items():
            with self.subTest(caso=caso):
                self.respostas = [LISTA, POLITICA, resposta]
                with self.assertRaises(FalhaMCP) as falha:
                    await self.host.reservar(ARGUMENTOS.copy())
                self.verificar_falha(falha.exception, incerta=True)
                self.conferir()

    async def test_protocolo(self):
        for codigo, http, descricao in (
            (-32602, 400, "parâmetro|retomada"),
            (-32020, 400, "cabeçalho|espelho"),
            (-32021, 400, "capacidade"),
            (-32022, 400, "versão"),
            (-32100, 200, "protocolo"),
        ):
            with self.subTest(codigo=codigo):
                erro = {"code": codigo, "message": PRIVADO, "data": {"token": TOKEN}}

                def rejeitar(envelope, http=http, erro=erro):
                    return httpx2.Response(http, json={**envelope, "error": erro})

                self.respostas = [LISTA, POLITICA, pergunta()]
                pausa = await self.host.reservar(ARGUMENTOS.copy(), TRACE)
                self.conferir(TRACE)
                self.respostas = [rejeitar]
                with self.assertRaises(FalhaMCP) as falha:
                    await self.host.retomar(pausa, "sala-fusca")
                self.verificar_falha(falha.exception, incerta=False, codigo=codigo)
                self.assertRegex(falha.exception.mensagem.lower(), descricao)
                self.conferir(TRACE, retry=continuacao("primeira", TOKEN, "sala-fusca"))

    async def test_resposta_invalida(self):
        sem_tipo = LIVRE.copy()
        del sem_tipo["resultType"]
        casos = {
            "JSON": httpx2.Response(200, text=PRIVADO),
            "id": lambda rpc: httpx2.Response(
                200, json={**rpc, "id": PRIVADO, "result": LIVRE}
            ),
            "versão": lambda rpc: httpx2.Response(
                200, json={**rpc, "jsonrpc": "1.0", "result": LIVRE}
            ),
            "vazio": lambda rpc: httpx2.Response(200, json=rpc),
            "ambíguo": lambda rpc: httpx2.Response(
                200,
                json={
                    **rpc,
                    "result": LIVRE,
                    "error": {"code": -32602, "message": PRIVADO},
                },
            ),
            "HTTP": lambda rpc: httpx2.Response(201, json={**rpc, "result": LIVRE}),
            "sem tipo": sem_tipo,
            "tipo desconhecido": {**LIVRE, "resultType": PRIVADO},
            "incompleto": {**LIVRE, "structuredContent": {"reservado": True}},
            "booleano": {
                **LIVRE,
                "structuredContent": {**LIVRE["structuredContent"], "reservado": 1},
            },
            "sem motivo": {**RECUSA, "structuredContent": {"reservado": False}},
            "erro sem texto": {
                "resultType": "complete",
                "isError": True,
                "content": [],
            },
        }
        for caso, resposta in casos.items():
            with self.subTest(caso=caso):
                self.respostas = [LISTA, POLITICA, resposta]
                with self.assertRaises(FalhaMCP) as falha:
                    await self.host.reservar(ARGUMENTOS.copy())
                self.verificar_falha(falha.exception, incerta=True)
                self.conferir()

    async def test_transporte(self):
        self.respostas = [httpx2.ConnectError(PRIVADO)]
        with self.assertRaises(FalhaMCP) as falha:
            await self.host.reservar(ARGUMENTOS.copy())
        self.verificar_falha(falha.exception, incerta=False)
        self.conferir(quantidade=1)

        for resposta in (
            httpx2.Response(307, headers={"Location": "/outro"}, text=PRIVADO),
            httpx2.Response(503, text=PRIVADO),
            httpx2.ReadError(PRIVADO),
        ):
            with self.subTest(resposta=repr(resposta)):
                self.respostas = [LISTA, POLITICA, resposta]
                with self.assertRaises(FalhaMCP) as falha:
                    await self.host.reservar(ARGUMENTOS.copy())
                self.verificar_falha(falha.exception, incerta=True)
                self.conferir()

                self.respostas = [LISTA, POLITICA, pergunta()]
                pausa = await self.host.reservar(ARGUMENTOS.copy())
                self.conferir()
                self.respostas = [resposta]
                with self.assertRaises(FalhaMCP) as falha:
                    await self.host.retomar(pausa, "sala-fusca")
                self.verificar_falha(falha.exception, incerta=True)
                self.conferir(retry=continuacao("primeira", TOKEN, "sala-fusca"))

    async def test_prazo_total(self):
        self.assertEqual(signature(HostMCP).parameters["limite_s"].default, 20.0)
        for invalido in (-1, 0, 30):
            with self.assertRaises(ValueError):
                HostMCP(URL, limite_s=invalido)

        limite = 0.4
        host = HostMCP(
            URL, transporte=httpx2.MockTransport(self.responder), limite_s=limite
        )
        # Cada etapa individual cabe no prazo, mas a soma ultrapassa o limite.
        for respostas in (
            [(0.22, LISTA), (0.32, POLITICA)],
            [(0.22, LISTA), POLITICA, (0.32, LIVRE)],
        ):
            quantidade = len(respostas)
            with self.subTest(quantidade=quantidade):
                self.respostas = respostas
                inicio = monotonic()
                with self.assertRaises(FalhaMCP) as falha:
                    await host.reservar(ARGUMENTOS.copy())
                self.assertGreaterEqual(monotonic() - inicio, limite * 0.9)
                self.verificar_falha(falha.exception, incerta=quantidade == 3)
                self.conferir(quantidade=quantidade)

        self.respostas = [LISTA, POLITICA, (0.24, pergunta())]
        pausa = await host.reservar(ARGUMENTOS.copy())
        self.conferir()
        self.respostas = [(0.24, pergunta("nova", PRIVADO))]
        nova = await host.retomar(pausa, "sala-fusca")
        self.conferir(retry=continuacao("primeira", TOKEN, "sala-fusca"))
        self.respostas = [(1.0, RECUSA)]
        inicio = monotonic()
        with self.assertRaises(FalhaMCP) as falha:
            await host.retomar(nova, None)
        self.assertGreaterEqual(monotonic() - inicio, limite * 0.9)
        self.verificar_falha(falha.exception, incerta=True)
        self.conferir(retry=continuacao("nova", PRIVADO))
