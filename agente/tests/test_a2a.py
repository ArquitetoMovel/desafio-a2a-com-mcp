"""F07, TC04–TC11. Contrato público e host real com transporte MCP controlado."""

import asyncio
import io
import json
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from inspect import signature
from time import monotonic
from unittest import IsolatedAsyncioTestCase
from uuid import uuid4

import httpx2
from a2a import criar_app
from agente_salas import ConfigAgente
from host_mcp import HostMCP
from tarefas import Tarefas
from test_host_mcp import (
    ARGUMENTOS,
    LISTA,
    LIVRE,
    POLITICA,
    PRIVADO,
    TOKEN,
    TRACE,
    URL,
    continuacao,
    exemplo,
    pergunta,
    politica,
)
from test_tarefas import envio

PORAO = dict(exemplo("02")["request"]["body"]["params"]["arguments"], sala="sala-porao")
ERRO_SALA = "Sala inexistente: sala-delorean"
INCERTA = " O resultado da gravação é incerto."


def pedido(argumentos):
    return envio("reservar " + " ".join(f"{k}={v}" for k, v in argumentos.items()))


def consulta(task_id):
    corpo = exemplo("09")["request"]["body"]
    corpo.update(id=uuid4().hex, params={"id": task_id})
    return corpo


def sucesso(argumentos):
    dados = dict(
        argumentos, reservado=True, reserva=uuid4().hex, politica="da-ferramenta"
    )
    return dict(LIVRE, structuredContent=dados)


class ContratoA2A(IsolatedAsyncioTestCase):
    def sem_vazamento(self, texto):
        for campo in ("requestState", "request_state", PRIVADO, TRACE):
            self.assertNotIn(campo, texto)

    async def rpc(self, corpo, erro=None, headers=None):
        inicio = monotonic()
        dados = {"content": corpo} if isinstance(corpo, bytes) else {"json": corpo}
        resposta = await self.cliente.post("/a2a", headers=headers, **dados)
        self.assertLess(monotonic() - inicio, 30)
        self.sem_vazamento(resposta.text)
        self.assertEqual(resposta.status_code, 400 if erro in (-32700, -32600) else 200)
        envelope = resposta.json()
        chave = "error" if erro else "result"
        self.assertEqual(set(envelope), {"jsonrpc", "id", chave})
        self.assertEqual(envelope["jsonrpc"], "2.0")
        identificador = corpo.get("id") if isinstance(corpo, dict) else None
        if type(identificador) not in (str, int):
            identificador = None
        self.assertIs(type(envelope["id"]), type(identificador))
        self.assertEqual(envelope["id"], identificador)
        resultado = envelope[chave]
        if erro:
            self.assertEqual(resultado["code"], erro)
            self.assertTrue(resultado["message"].strip())
            return resultado["message"]
        if corpo["method"] == "GetTask":
            self.assertEqual(resultado["id"], corpo["params"]["id"])
            return resultado
        self.assertEqual(set(resultado), {"task"})
        tarefa = resultado["task"]
        usuario, agente = tarefa["history"][-2:]
        self.assertEqual(usuario, corpo["params"]["message"])
        self.assertEqual(agente, tarefa["status"]["message"])
        self.assertEqual(agente["role"], "ROLE_AGENT")
        self.assertTrue(agente["messageId"])
        self.assertNotEqual(agente["messageId"], usuario["messageId"])
        for campo, ref in (("taskId", "id"), ("contextId", "contextId")):
            self.assertTrue(tarefa[ref])
            self.assertEqual(agente[campo], tarefa[ref])
        return tarefa

    def confirmar(self, tarefa, argumentos, versao="2026-11-01", reserva=None):
        self.assertEqual(tarefa["status"]["state"], "TASK_STATE_COMPLETED")
        (artefato,) = tarefa["artifacts"]
        self.assertTrue(artefato["artifactId"])
        self.assertEqual(artefato["name"], "reserva")
        (parte,) = artefato["parts"]
        dados = json.loads(parte["text"])
        self.assertTrue(dados["reserva"])
        self.assertEqual(
            dados,
            dict(argumentos, reserva=reserva or dados["reserva"], politica=versao),
        )
        texto = tarefa["status"]["message"]["parts"][0]["text"]
        self.assertIn(dados["reserva"], texto)
        self.assertIn(dados["sala"], texto)

    async def conferir_falha(self, tarefa, mensagem):
        self.assertEqual(tarefa["status"]["state"], "TASK_STATE_FAILED")
        self.assertEqual(tarefa["status"]["message"]["parts"], [{"text": mensagem}])
        self.assertEqual(tarefa["artifacts"], [])
        self.assertEqual(await self.rpc(consulta(tarefa["id"])), tarefa)


class TestA2A(ContratoA2A):
    def setUp(self):
        self.saida = io.StringIO()
        pilha = ExitStack()
        self.addCleanup(pilha.close)
        pilha.enter_context(redirect_stdout(self.saida))
        pilha.enter_context(redirect_stderr(self.saida))
        self.respostas = []
        self.posts = []
        host = HostMCP(
            URL, transporte=httpx2.MockTransport(self.responder), limite_s=0.3
        )
        self.tarefas = Tarefas(host)
        self.cliente = self.aplicacao(7300)

    def aplicacao(self, porta):
        config = ConfigAgente(porta, URL)
        app = criar_app(config, self.tarefas)
        cliente = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app), base_url=config.url_base
        )
        self.addAsyncCleanup(cliente.aclose)
        return cliente

    def tearDown(self):
        self.sem_vazamento(self.saida.getvalue())
        self.assertEqual(self.respostas, [])

    async def responder(self, request):
        rpc = json.loads(request.content)
        self.posts.append(rpc)
        resposta = self.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        if isinstance(resposta, httpx2.Response):
            return resposta
        if resposta == "atraso":
            await asyncio.sleep(1)
        envelope = {"jsonrpc": "2.0", "id": rpc["id"]}
        if isinstance(resposta, int):
            erro = {
                "code": resposta,
                "message": PRIVADO,
                "data": {"requestState": TOKEN},
            }
            return httpx2.Response(400, json=dict(envelope, error=erro))
        return httpx2.Response(200, json=dict(envelope, result=resposta))

    async def test_card(self):
        for porta in (7300, 8456):
            esperado = exemplo("07")["response"]["body"]
            esperado["supportedInterfaces"][0]["url"] = f"http://127.0.0.1:{porta}/a2a"
            resposta = await self.aplicacao(porta).get("/.well-known/agent-card.json")
            self.assertEqual(resposta.status_code, 200)
            self.assertEqual(resposta.json(), esperado)
        self.assertEqual(self.posts, [])

    async def test_envelopes(self):
        for headers in ({"A2A-Version": "1.0"}, {}):
            resposta = sucesso(PORAO)
            self.respostas = [LISTA, POLITICA, resposta]
            corpo = pedido(PORAO)
            if headers:
                corpo["id"] = 42
            tarefa = await self.rpc(corpo, headers=headers)
            self.assertEqual(len(tarefa["history"]), 2)
            self.confirmar(
                tarefa, PORAO, reserva=resposta["structuredContent"]["reserva"]
            )
            obter = consulta(tarefa["id"])
            if not headers:
                obter["id"] = 43
            self.assertEqual(await self.rpc(obter, headers=headers), tarefa)
            self.assertEqual(len(self.posts), 3)
            self.posts.clear()

    async def test_erros_rpc(self):
        await self.rpc(b"{", -32700)
        for corpo in (
            [],
            {},
            dict(envio(), id=True),
            dict(envio(), jsonrpc="1"),
            dict(envio(), method=1),
        ):
            await self.rpc(corpo, -32600)
        await self.rpc(dict(envio(), method="Outro"), -32601)
        for corpo in (envio(), consulta("ausente")):
            await self.rpc(corpo, -32009, {"A2A-Version": "0.3"})
            for params in (None, [], {}, {"message": 0, "id": ""}):
                await self.rpc(dict(corpo, params=params), -32602)
        for corpo in (envio(task_id="ausente"), consulta("ausente")):
            await self.rpc(corpo, -32001)
        self.assertEqual(self.tarefas._tarefas, {})
        self.assertEqual(self.posts, [])

    async def test_formato(self):
        for campos in (
            {"role": "ROLE_AGENT"},
            {"taskId": ""},
            {"messageId": 2},
            {"messageId": " "},
            {"parts": []},
            {"parts": [{"text": 1}]},
            {"parts": [{"text": "a"}] * 2},
        ):
            corpo = envio()
            corpo["params"]["message"].update(campos)
            await self.rpc(corpo, -32602)
        invertido = dict(reversed(list(PORAO.items())))
        for corpo in (
            envio("Preciso de sala"),
            pedido(invertido),
            *(pedido({**PORAO, chave: ""}) for chave in PORAO),
        ):
            self.assertIn("reservar sala=", await self.rpc(corpo, -32602))
        self.assertEqual(self.tarefas._tarefas, {})
        self.assertEqual(self.posts, [])
        args = dict(
            PORAO,
            responsavel="Emmett Brown",
            inicio="2001-03-02T09:00:00+02:00",
            fim="2001-03-02T10:00:00+02:00",
        )
        self.respostas = [LISTA, POLITICA, sucesso(args)]
        self.confirmar(await self.rpc(pedido(args)), args)
        self.assertEqual(self.posts[-1]["params"]["arguments"], args)

    async def rodada(self, respostas, retomar):
        self.posts.clear()
        self.respostas = respostas.copy()
        tarefa = await self.rpc(envio(), headers={"traceparent": TRACE})
        if retomar:
            self.assertEqual(tarefa["status"]["state"], "TASK_STATE_INPUT_REQUIRED")
            self.assertEqual(await self.rpc(consulta(tarefa["id"])), tarefa)
            pausa = tarefa
            tarefa = await self.rpc(envio(task_id=pausa["id"]))
            self.assertEqual(tarefa["id"], pausa["id"])
            self.assertEqual(tarefa["contextId"], pausa["contextId"])
            self.assertEqual(tarefa["history"][:-2], pausa["history"])
            params = self.posts[-1]["params"]
            self.assertEqual(params["arguments"], ARGUMENTOS)
            for chave, valor in continuacao(PRIVADO, TOKEN, "sala-mirante").items():
                self.assertEqual(params[chave], valor)
        for post in self.posts:
            self.assertEqual(post["params"]["_meta"]["traceparent"], TRACE)
        metodos = ["tools/list", "resources/read", "tools/call", "tools/call"]
        self.assertEqual([p["method"] for p in self.posts], metodos[: len(respostas)])
        self.assertEqual(len({p["id"] for p in self.posts}), len(self.posts))
        return tarefa

    async def test_politica(self):
        for retomar, versao in ((False, "versao-A"), (True, "versao-B")):
            args = dict(ARGUMENTOS, sala="sala-mirante") if retomar else ARGUMENTOS
            resposta = sucesso(args)
            respostas = [LISTA, politica("versao: " + versao + "\nversao: ignorada")]
            if retomar:
                respostas.append(pergunta(PRIVADO))
            tarefa = await self.rodada([*respostas, resposta], retomar)
            self.confirmar(
                tarefa, args, versao, resposta["structuredContent"]["reserva"]
            )

    async def falhar(self, resposta, mensagem, *, retomar=False, descoberta=2):
        respostas = [LISTA, POLITICA][:descoberta]
        if retomar:
            respostas.append(pergunta(PRIVADO))
        tarefa = await self.rodada([*respostas, resposta], retomar)
        await self.conferir_falha(tarefa, mensagem)
        self.assertNotIn(tarefa["id"], self.tarefas._pausas)
        return tarefa

    async def test_negocio(self):
        for texto in (
            ERRO_SALA,
            "Fora da janela de uso: a politica permite reservas entre 08:00 e 20:00",
            "Duracao acima do limite: a politica permite no maximo 2 horas",
            "Intervalo invalido: fim deve ser posterior a inicio",
            "Sem alternativas disponiveis no intervalo",
            "  Não há alternativa.  ",
        ):
            erro = {
                "resultType": "complete",
                "isError": True,
                "content": [{"type": "text", "text": texto}],
            }
            for retomar in (False, True):
                with self.subTest(texto=texto, retomar=retomar):
                    tarefa = await self.falhar(erro, texto, retomar=retomar)
                    await self.rpc(envio(task_id=tarefa["id"]), -32602)
                    self.assertEqual(await self.rpc(consulta(tarefa["id"])), tarefa)

    async def test_falhas_mcp(self):
        self.assertEqual(signature(HostMCP).parameters["limite_s"].default, 20)
        for resposta, mensagem in (
            (httpx2.ConnectError(PRIVADO), "Falha de comunicação com o MCP."),
            (httpx2.Response(503, text=PRIVADO), "Resposta inválida do MCP."),
            ("atraso", "Prazo de comunicação com o MCP esgotado."),
        ):
            for etapa, retomar in ((0, False), (2, False), (2, True)):
                with self.subTest(falha=mensagem, etapa=etapa, retomar=retomar):
                    await self.falhar(
                        resposta,
                        mensagem + (INCERTA if etapa else ""),
                        retomar=retomar,
                        descoberta=etapa,
                    )

    async def test_protocolo_mcp(self):
        await self.falhar(
            dict(LISTA, tools=[]),
            "Descoberta MCP: ferramenta reservar_sala ausente.",
            descoberta=0,
        )
        await self.falhar(
            politica(PRIVADO),
            "Versão inválida ou ausente na política de uso.",
            descoberta=1,
        )
        for codigo, mensagem in (
            (-32020, "Cabeçalhos divergentes da requisição."),
            (-32021, "Capacidade exigida pelo servidor ausente."),
            (-32022, "Versão do protocolo incompatível."),
            (-32602, "Parâmetros inválidos ou retomada rejeitada."),
        ):
            await self.falhar(
                codigo, f"MCP {codigo}: {mensagem}", retomar=codigo == -32602
            )
        await self.falhar(
            httpx2.Response(200, text=PRIVADO), "Resposta inválida do MCP." + INCERTA
        )
