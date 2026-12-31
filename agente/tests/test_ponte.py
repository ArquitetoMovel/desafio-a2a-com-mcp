"""F08, TC01–TC04. A ponte com host real e MCP simulado, sem fila global."""

import asyncio
import io
import json
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from copy import deepcopy
from uuid import uuid4

import httpx2
from a2a import criar_app
from agente_salas import ConfigAgente
from host_mcp import HostMCP
from tarefas import Tarefas
from test_a2a import ContratoA2A, consulta, pedido, sucesso
from test_host_mcp import (
    ARGUMENTOS,
    LISTA,
    OUTRO,
    POLITICA,
    RECUSA,
    TRACE,
    URL,
    continuacao,
    pergunta,
)
from test_tarefas import envio

LORRAINE = dict(
    ARGUMENTOS,
    sala="sala-fusca",
    inicio="2026-11-03T16:00:00-03:00",
    fim="2026-11-03T17:00:00-03:00",
    responsavel="Lorraine",
)
GEORGE = dict(ARGUMENTOS, responsavel="George")
REJEITADA = "MCP -32602: Parâmetros inválidos ou retomada rejeitada."


def segredos():
    """Chave e token sintéticos, novos a cada execução."""
    return f"chave-{uuid4().hex}", f"v1.{uuid4().hex}+/="


def textos(valor):
    """Todas as chaves e textos, abrindo também o JSON embutido em strings."""
    if isinstance(valor, dict):
        for chave, item in valor.items():
            yield chave
            yield from textos(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from textos(item)
    elif isinstance(valor, str):
        yield valor
        try:
            interno = json.loads(valor)
        except ValueError:
            return
        if isinstance(interno, (dict, list)):
            yield from textos(interno)


def linha(tarefa):
    return tarefa["status"]["state"], tarefa["status"]["message"]["parts"]


def pausada(*salas):
    texto = "alternativas: " + ", ".join(salas)
    return "TASK_STATE_INPUT_REQUIRED", [{"text": texto}]


class PonteSimulada(ContratoA2A):
    def setUp(self):
        self.saida = io.StringIO()
        pilha = ExitStack()
        self.addCleanup(pilha.close)
        pilha.enter_context(redirect_stdout(self.saida))
        pilha.enter_context(redirect_stderr(self.saida))
        self.posts, self.brutas = [], []
        self.perguntas, self.retomadas, self.travas = {}, {}, {}
        host = HostMCP(
            URL, transporte=httpx2.MockTransport(self.responder), limite_s=10
        )
        self.tarefas = Tarefas(host)
        config = ConfigAgente(7300, URL)
        self.cliente = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(
                criar_app(config, self.tarefas), raise_app_exceptions=False
            ),
            base_url=config.url_base,
            event_hooks={"response": [self.guardar]},
        )
        self.addAsyncCleanup(self.cliente.aclose)

    async def guardar(self, resposta):
        await resposta.aread()
        self.brutas.append(resposta.text)

    def roteirizar(self, argumentos, *salas, depois=None):
        """A primeira rodada é escolhida pelos argumentos, a retomada pelo token."""
        chave, token = segredos()
        self.perguntas[argumentos["responsavel"]] = (
            argumentos,
            pergunta(chave, token, enum=list(salas)),
        )
        self.retomadas[token] = (argumentos, chave, depois)
        return chave, token

    async def responder(self, request):
        rpc = json.loads(request.content)
        self.posts.append(rpc)
        params = rpc["params"]
        envelope = {"jsonrpc": "2.0", "id": rpc["id"]}
        erro = {"code": -32602, "message": "pedido desconhecido"}
        resultado = None
        if rpc["method"] == "tools/list":
            resultado = LISTA
        elif rpc["method"] == "resources/read":
            resultado = POLITICA
        elif "requestState" not in params:
            argumentos, resposta = self.perguntas[params["arguments"]["responsavel"]]
            if params["arguments"] == argumentos:
                resultado = resposta
        else:
            token = params["requestState"]
            if token in self.travas:
                chegou, liberar = self.travas[token]
                chegou.set()
                await liberar.wait()
            argumentos, chave, depois = self.retomadas[token]
            respostas = params["inputResponses"]
            # Uma troca entre Tasks não casa argumentos, chave e token.
            if params["arguments"] == argumentos and set(respostas) == {chave}:
                if depois == "erro":
                    erro.update(message=token, data={"requestState": token})
                elif depois is not None:
                    resultado = depois
                elif respostas[chave]["action"] == "decline":
                    resultado = RECUSA
                else:
                    sala = respostas[chave]["content"]["sala"]
                    resultado = sucesso(dict(argumentos, sala=sala))
        if resultado is None:
            return httpx2.Response(400, json=dict(envelope, error=erro))
        return httpx2.Response(200, json=dict(envelope, result=resultado))

    def retomadas_enviadas(self):
        return [p["params"] for p in self.posts if "requestState" in p["params"]]

    def conferir_retomada(self, params, argumentos, chave, token, sala=None):
        self.assertEqual(params["arguments"], argumentos)
        esperado = continuacao(chave, token, sala)
        self.assertEqual({k: params[k] for k in esperado}, esperado)

    def sem_segredos(self, *privados):
        """Varre o texto bruto, o JSON em profundidade e a saída do agente."""
        self.assertTrue(self.brutas)
        percorridos = [t for bruto in self.brutas for t in textos(json.loads(bruto))]
        proibidos = ["requestState", "request_state", "inputResponses"]
        for chave, token in privados:
            proibidos += [chave, token[:20]]
        for proibido in proibidos:
            for texto in (*self.brutas, *percorridos, self.saida.getvalue()):
                self.assertNotIn(proibido, texto)
        return percorridos


class TestPonte(PonteSimulada):
    async def test_isolamento_e_sigilo(self):
        biff = dict(ARGUMENTOS, responsavel="Biff")
        a = self.roteirizar(LORRAINE, "sala-garagem", "sala-mirante")
        b = self.roteirizar(GEORGE, "sala-fusca", "sala-mirante")
        c = self.roteirizar(biff, "sala-porao", depois="erro")
        self.assertEqual(len({*a, *b, *c}), 6)

        headers = {"traceparent": TRACE}
        pausa_a = await self.rpc(pedido(LORRAINE), headers=headers)
        pausa_b = await self.rpc(pedido(GEORGE), headers=headers)
        self.assertEqual(linha(pausa_a), pausada("sala-garagem", "sala-mirante"))
        self.assertEqual(linha(pausa_b), pausada("sala-fusca", "sala-mirante"))

        # Cada Task recusa a sala que só foi oferecida à outra.
        invalida_a = await self.rpc(envio("escolha=sala-fusca", pausa_a["id"]))
        invalida_b = await self.rpc(envio("escolha=sala-garagem", pausa_b["id"]))
        self.assertEqual(linha(invalida_a), linha(pausa_a))
        self.assertEqual(linha(invalida_b), linha(pausa_b))
        self.assertEqual(self.retomadas_enviadas(), [])
        for tarefa in (invalida_a, invalida_b):
            self.assertEqual(await self.rpc(consulta(tarefa["id"])), tarefa)

        final_b = await self.rpc(envio("escolha=sala-fusca", pausa_b["id"]))
        self.confirmar(final_b, dict(GEORGE, sala="sala-fusca"))
        final_a = await self.rpc(envio("escolha=recusar", pausa_a["id"]))
        self.assertEqual(final_a["status"]["state"], "TASK_STATE_CANCELED")
        self.assertEqual(final_a["artifacts"], [])

        pausa_c = await self.rpc(pedido(biff), headers=headers)
        final_c = await self.rpc(envio("escolha=sala-porao", pausa_c["id"]))
        await self.conferir_falha(final_c, REJEITADA)

        retomadas = self.retomadas_enviadas()
        self.assertEqual(len(retomadas), 3)
        self.conferir_retomada(retomadas[0], GEORGE, *b, "sala-fusca")
        self.conferir_retomada(retomadas[1], LORRAINE, *a)
        self.assertEqual(retomadas[1]["inputResponses"], {a[0]: {"action": "decline"}})
        self.conferir_retomada(retomadas[2], biff, *c, "sala-porao")
        self.assertEqual(len(self.posts), 12)

        card = await self.cliente.get("/.well-known/agent-card.json")
        self.assertEqual(card.status_code, 200)
        await self.rpc(consulta("task-ausente"), -32001)
        for final in (final_a, final_b, final_c):
            await self.rpc(envio("escolha=sala-fusca", final["id"]), -32602)
            self.assertEqual(await self.rpc(consulta(final["id"])), final)
        self.assertEqual(len(self.posts), 12)

        percorridos = self.sem_segredos(a, b, c)
        # A chave do artefato só é alcançada quando o JSON embutido é aberto.
        self.assertIn("responsavel", percorridos)

    async def test_continuacoes_concorrentes(self):
        a = self.roteirizar(LORRAINE, "sala-garagem", "sala-mirante")
        b = self.roteirizar(GEORGE, "sala-fusca", "sala-mirante")
        pausa_a = await self.rpc(pedido(LORRAINE))
        pausa_b = await self.rpc(pedido(GEORGE))
        for _, token in (a, b):
            self.travas[token] = asyncio.Event(), asyncio.Event()
        (chegou_a, liberar_a), (chegou_b, liberar_b) = self.travas.values()

        rodadas = [
            asyncio.create_task(self.rpc(envio("escolha=" + sala, tarefa["id"])))
            for tarefa, sala in ((pausa_a, "sala-garagem"), (pausa_b, "sala-fusca"))
        ]
        try:
            await asyncio.wait_for(asyncio.gather(chegou_a.wait(), chegou_b.wait()), 2)
            em_espera = await self.rpc(consulta(pausa_a["id"]))
            self.assertEqual(em_espera["status"], {"state": "TASK_STATE_WORKING"})
            posts = len(self.posts)
            segunda = envio("escolha=sala-mirante", pausa_a["id"])
            await asyncio.wait_for(self.rpc(segunda, -32602), 2)
            self.assertEqual(len(self.posts), posts)
            self.assertEqual(await self.rpc(consulta(pausa_a["id"])), em_espera)

            liberar_b.set()
            final_b = await asyncio.wait_for(rodadas[1], 2)
            self.assertEqual(await self.rpc(consulta(pausa_a["id"])), em_espera)
            liberar_a.set()
            final_a = await asyncio.wait_for(rodadas[0], 2)
        finally:
            liberar_a.set()
            liberar_b.set()
            await asyncio.wait_for(asyncio.gather(*rodadas, return_exceptions=True), 5)

        retomadas = self.retomadas_enviadas()
        self.assertEqual(
            sorted(p["requestState"] for p in retomadas), sorted([a[1], b[1]])
        )
        for pausa, final, argumentos, sala in (
            (pausa_a, final_a, LORRAINE, "sala-garagem"),
            (pausa_b, final_b, GEORGE, "sala-fusca"),
        ):
            self.assertEqual(final["id"], pausa["id"])
            self.confirmar(final, dict(argumentos, sala=sala))
            self.assertEqual(await self.rpc(consulta(final["id"])), final)
        self.assertEqual(self.tarefas._pausas, {})

    async def test_nova_pergunta(self):
        nova_chave, novo_token = segredos()
        nova = pergunta(nova_chave, novo_token, enum=["sala-mirante"])
        primeira = self.roteirizar(
            ARGUMENTOS, "sala-fusca", "sala-mirante", depois=nova
        )
        self.retomadas[novo_token] = (ARGUMENTOS, nova_chave, None)

        pausa = await self.rpc(pedido(ARGUMENTOS), headers={"traceparent": TRACE})
        self.assertEqual(linha(pausa), pausada("sala-fusca", "sala-mirante"))
        outra = await self.rpc(envio("escolha=sala-fusca", pausa["id"]))
        self.assertEqual(outra["id"], pausa["id"])
        self.assertEqual(outra["contextId"], pausa["contextId"])
        self.assertEqual(outra["history"][:-2], pausa["history"])
        self.assertEqual(linha(outra), pausada("sala-mirante"))
        self.assertEqual(await self.rpc(consulta(pausa["id"])), outra)

        posts = len(self.posts)
        antiga = await self.rpc(envio("escolha=sala-fusca", pausa["id"]))
        self.assertEqual(linha(antiga), linha(outra))
        self.assertEqual(len(self.posts), posts)

        final = await self.rpc(
            envio("escolha=sala-mirante", pausa["id"]),
            headers={"traceparent": OUTRO},
        )
        self.assertEqual(final["id"], pausa["id"])
        self.assertEqual(final["contextId"], pausa["contextId"])
        self.confirmar(final, dict(ARGUMENTOS, sala="sala-mirante"))
        self.assertEqual(await self.rpc(consulta(pausa["id"])), final)

        retomadas = self.retomadas_enviadas()
        self.assertEqual(len(retomadas), 2)
        self.conferir_retomada(retomadas[0], ARGUMENTOS, *primeira, "sala-fusca")
        self.conferir_retomada(
            retomadas[1], ARGUMENTOS, nova_chave, novo_token, "sala-mirante"
        )
        self.assertEqual(
            [p["method"] for p in self.posts],
            ["tools/list", "resources/read"] + ["tools/call"] * 3,
        )
        self.assertEqual(len({p["id"] for p in self.posts}), 5)
        for post in self.posts:
            self.assertEqual(post["params"]["_meta"]["traceparent"], TRACE)
        self.assertEqual(self.tarefas._pausas, {})
        self.sem_segredos(primeira, (nova_chave, novo_token))

    def ilegiveis(self, task_id):
        """Um corpo por campo, com MARCA no lugar do texto não representável."""
        texto = envio("MARCA", task_id)
        inicial = pedido(dict(ARGUMENTOS, responsavel="MartyMARCA"))
        ids_de_mensagem = pedido(ARGUMENTOS), envio("escolha=sala-fusca", task_id)
        for corpo in ids_de_mensagem:
            corpo["params"]["message"]["messageId"] += "MARCA"
        envios = pedido(ARGUMENTOS), envio("escolha=sala-fusca", task_id)
        obter = consulta(task_id)
        for corpo in (*envios, obter):
            corpo["id"] = "MARCA"
        ignorado = consulta(task_id)
        ignorado["params"]["extra"] = {"MARCA": 1}
        return {
            "texto da continuação": texto,
            "pedido inicial": inicial,
            "messageId do pedido": ids_de_mensagem[0],
            "messageId da continuação": ids_de_mensagem[1],
            "id do pedido": envios[0],
            "id da continuação": envios[1],
            "id de GetTask": obter,
            "chave ignorada": ignorado,
        }

    async def recusar_ilegiveis(self, task_id):
        for campo, corpo in self.ilegiveis(task_id).items():
            for sequencia in (b"\\ud800", b"\xed\xa0\x80"):
                with self.subTest(campo=campo, sequencia=sequencia, task=task_id):
                    bruto = json.dumps(corpo).encode()
                    self.assertIn(b"MARCA", bruto)
                    bruto = bruto.replace(b"MARCA", sequencia)
                    tarefas = deepcopy(self.tarefas._tarefas)
                    pausas = dict(self.tarefas._pausas)
                    posts = len(self.posts)
                    mensagem = await self.rpc(bruto, -32700)
                    self.assertEqual(mensagem, "JSON inválido.")
                    self.assertEqual(self.tarefas._tarefas, tarefas)
                    self.assertEqual(self.tarefas._pausas, pausas)
                    self.assertEqual(len(self.posts), posts)

    async def test_texto_nao_representavel(self):
        self.roteirizar(ARGUMENTOS, "sala-fusca", "sala-mirante")
        await self.recusar_ilegiveis("task-ausente")
        with self.subTest("repositório continua vazio"):
            self.assertEqual(self.tarefas._tarefas, {})
            self.assertEqual(self.posts, [])

        pausa = await self.rpc(pedido(ARGUMENTOS))
        await self.recusar_ilegiveis(pausa["id"])
        self.assertEqual(await self.rpc(consulta(pausa["id"])), pausa)
        final = await self.rpc(envio("escolha=sala-fusca", pausa["id"]))
        self.confirmar(final, dict(ARGUMENTOS, sala="sala-fusca"))
        self.assertEqual(await self.rpc(consulta(pausa["id"])), final)

        # Pares válidos, escapados ou em UTF-8 direto, continuam aceitos.
        argumentos = dict(ARGUMENTOS, responsavel="Marty\N{ROCKET}")
        for escapado in (True, False):
            with self.subTest(escapado=escapado):
                self.roteirizar(argumentos, "sala-fusca", "sala-mirante")
                corpo = pedido(argumentos)
                bruto = json.dumps(corpo, ensure_ascii=escapado).encode()
                self.assertEqual(rb"\ud83d\ude80" in bruto, escapado)
                resposta = await self.cliente.post("/a2a", content=bruto)
                self.assertEqual(resposta.status_code, 200)
                pausa = resposta.json()["result"]["task"]
                self.assertEqual(pausa["history"][0], corpo["params"]["message"])
                final = await self.rpc(envio("escolha=sala-fusca", pausa["id"]))
                self.confirmar(final, dict(argumentos, sala="sala-fusca"))
                self.assertEqual(await self.rpc(consulta(pausa["id"])), final)
