"""F07, TC01–TC03. Estados e cópias públicas da Task."""

import asyncio
import json
from copy import deepcopy
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, call
from uuid import uuid4

from host_mcp import Completo, FalhaMCP, HostMCP, Pausa
from tarefas import ErroA2A, Tarefas
from test_host_mcp import ARGUMENTOS, PRIVADO, TOKEN, TRACE, exemplo

PAUSA = Pausa(ARGUMENTOS, "chave", ("sala-mirante", "sala-fusca"), TOKEN, TRACE, "v1")
NOVA = Pausa(ARGUMENTOS, "nova", ("sala-porao",), PRIVADO + "-novo", TRACE, "v1")
FIM = Completo(
    "v1", dict(ARGUMENTOS, reservado=True, reserva="res-42", sala="sala-porao")
)


def envio(texto=None, task_id=None):
    corpo = exemplo("08" if task_id is None else "10")["request"]["body"]
    corpo["id"] = uuid4().hex
    mensagem = corpo["params"]["message"]
    mensagem["messageId"] = uuid4().hex
    if texto is not None:
        mensagem["parts"][0]["text"] = texto
    if task_id is not None:
        mensagem["taskId"] = task_id
    return corpo


def mensagem(*args):
    return envio(*args)["params"]["message"]


class TestTarefas(IsolatedAsyncioTestCase):
    def setUp(self):
        self.host = Mock(spec=HostMCP)
        self.tarefas = Tarefas(self.host)
        self.transicao = Mock(wraps=self.tarefas._transicionar)
        self.tarefas._transicionar = self.transicao

    async def test_transicoes(self):
        ids, contextos = set(), set()
        for resposta, estado in ((FIM, "COMPLETED"), (PAUSA, "INPUT_REQUIRED")):
            self.transicao.reset_mock()
            iniciou = asyncio.Event()
            resultado = asyncio.get_running_loop().create_future()

            async def reservar(
                argumentos, traceparent, *, iniciou=iniciou, resultado=resultado
            ):
                iniciou.set()
                return await resultado

            self.host.reservar.side_effect = reservar
            rodada = asyncio.create_task(self.tarefas.enviar(mensagem(), TRACE))
            try:
                await asyncio.wait_for(iniciou.wait(), 2)
                task_id = self.transicao.call_args.args[0]
                etapas = [
                    call(task_id, "TASK_STATE_SUBMITTED"),
                    call(task_id, "TASK_STATE_WORKING"),
                ]
                self.assertEqual(self.transicao.call_args_list, etapas)
                antes = self.tarefas.obter(task_id)
                self.assertEqual(antes["status"]["state"], "TASK_STATE_WORKING")
                snapshot = deepcopy(antes)
                with self.assertRaises(ErroA2A) as erro:
                    await self.tarefas.enviar(mensagem("escolha=sala-porao", task_id))
                self.assertEqual(erro.exception.codigo, -32602)
                self.assertEqual(self.tarefas.obter(task_id), snapshot)
                self.host.retomar.assert_not_called()
            finally:
                resultado.set_result(resposta)
                tarefa = await asyncio.wait_for(rodada, 2)
            self.assertEqual(antes, snapshot)
            self.assertEqual(tarefa["id"], task_id)
            self.assertEqual(tarefa["contextId"], antes["contextId"])
            self.assertRegex(task_id, "^task-[0-9a-f]+$")
            self.assertRegex(tarefa["contextId"], "^ctx-[0-9a-f]+$")
            ids.add(task_id)
            contextos.add(tarefa["contextId"])
            self.assertEqual(tarefa["status"]["state"], "TASK_STATE_" + estado)
            self.assertEqual(
                self.transicao.call_args_list,
                etapas + [call(task_id, "TASK_STATE_" + estado)],
            )
            tarefa["history"].clear()
            self.assertTrue(self.tarefas.obter(task_id)["history"])
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(contextos), 2)

    async def test_pausa(self):
        self.host.reservar.return_value = PAUSA
        pedido = mensagem()
        pedido["requestState"] = TOKEN
        pedido["parts"][0]["privado"] = PRIVADO
        tarefa = await self.tarefas.enviar(pedido, TRACE)
        task_id = tarefa["id"]

        def conferir(pausa):
            self.assertEqual(self.tarefas._pausas[task_id], pausa)
            self.assertEqual(tarefa["status"]["state"], "TASK_STATE_INPUT_REQUIRED")
            agente = tarefa["status"]["message"]
            self.assertEqual(agente, tarefa["history"][-1])
            self.assertEqual(
                agente["parts"],
                [{"text": "alternativas: " + ", ".join(pausa.alternativas)}],
            )
            self.assertNotIn(PRIVADO, json.dumps(tarefa))
            self.assertNotIn("requestState", json.dumps(tarefa))

        conferir(PAUSA)
        for texto in ("quero a primeira", "escolha=sala-aquario"):
            anterior = deepcopy(tarefa["history"])
            usuario = mensagem(texto, task_id)
            tarefa = await self.tarefas.enviar(usuario)
            conferir(PAUSA)
            self.assertEqual(tarefa["history"][:-1], anterior + [usuario])
            self.host.retomar.assert_not_called()
            self.host.reservar.assert_called_once()

        async def retomar(pausa, escolha, traceparent=None):
            atual = self.tarefas.obter(task_id)
            self.assertEqual(atual["status"]["state"], "TASK_STATE_WORKING")
            self.assertEqual((pausa, escolha), (vigente, sala))
            return resposta

        self.host.retomar.side_effect = retomar
        for vigente, sala, resposta in (
            (PAUSA, "sala-fusca", NOVA),
            (NOVA, "sala-porao", FIM),
        ):
            anterior = tarefa
            tarefa = await self.tarefas.enviar(mensagem("escolha=" + sala, task_id))
            self.assertEqual(tarefa["id"], task_id)
            self.assertEqual(tarefa["contextId"], anterior["contextId"])
            self.assertEqual(tarefa["history"][:-2], anterior["history"])
            if resposta is NOVA:
                conferir(NOVA)
        self.assertEqual(self.host.retomar.await_count, 2)
        self.assertEqual(tarefa["status"]["state"], "TASK_STATE_COMPLETED")
        (artefato,) = tarefa["artifacts"]
        self.assertEqual(json.loads(artefato["parts"][0]["text"])["sala"], "sala-porao")
        self.assertNotIn(task_id, self.tarefas._pausas)

    async def test_terminais(self):
        self.host.reservar.return_value = NOVA
        recusa = Completo("v1", {"reservado": False, "motivo": "recusado"})
        for estado, resposta in (
            ("COMPLETED", FIM),
            ("CANCELED", recusa),
            ("FAILED", FalhaMCP("Falha")),
        ):
            with self.subTest(estado=estado):
                self.host.reset_mock()
                self.host.retomar.side_effect = [resposta]
                task_id = (await self.tarefas.enviar(mensagem(), TRACE))["id"]
                escolha = "recusar" if resposta is recusa else "sala-porao"
                tarefa = await self.tarefas.enviar(
                    mensagem("escolha=" + escolha, task_id)
                )
                self.host.retomar.assert_awaited_once()
                self.assertEqual(
                    self.host.retomar.await_args.args[:2],
                    (NOVA, None if resposta is recusa else escolha),
                )
                self.assertEqual(tarefa["status"]["state"], "TASK_STATE_" + estado)
                self.assertEqual(len(tarefa["artifacts"]), int(estado == "COMPLETED"))
                self.assertNotIn(task_id, self.tarefas._pausas)
                anterior = deepcopy(tarefa)
                self.host.reset_mock()
                self.transicao.reset_mock()
                with self.assertRaises(ErroA2A) as erro:
                    await self.tarefas.enviar(mensagem("escolha=sala-porao", task_id))
                self.assertEqual(erro.exception.codigo, -32602)
                self.assertEqual(self.host.mock_calls, [])
                self.transicao.assert_not_called()
                self.assertEqual(self.tarefas.obter(task_id), anterior)
