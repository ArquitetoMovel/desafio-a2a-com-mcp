"""F07, TC13 e TC14. Processos reais com agenda nova em cada cenário."""

import secrets
from contextlib import asynccontextmanager

import httpx2
from test_a2a import ERRO_SALA, PORAO, ContratoA2A, consulta, pedido
from test_fundacao import MCP, servidor
from test_host_mcp import ARGUMENTOS
from test_tarefas import envio


class IntegracaoA2A(ContratoA2A):
    @asynccontextmanager
    async def ambiente(self):
        trace = secrets.token_hex(16)
        async with (
            servidor(self, MCP) as (mcp, chamadas),
            servidor(self, MCP_URL=mcp + "/mcp") as (base, _),
            httpx2.AsyncClient(base_url=base, trust_env=False) as self.cliente,
        ):
            yield {"traceparent": f"00-{trace}-{secrets.token_hex(8)}-01"}, chamadas

    def conferir_trace(self, chamadas, headers, rodadas):
        metodos = ["tools/list", "resources/read"] + ["tools/call"] * rodadas
        self.assertEqual([c["method"] for c in chamadas], metodos)
        self.assertEqual(len({c["id"] for c in chamadas}), len(metodos))
        for chamada in chamadas:
            self.assertEqual(
                chamada["traceparent"].split("-")[1],
                headers["traceparent"].split("-")[1],
            )

    async def test_reserva_e_erro(self):
        async with self.ambiente() as (headers, chamadas):
            tarefa = await self.rpc(pedido(PORAO), headers=headers)
            self.confirmar(tarefa, PORAO)
            self.assertEqual(await self.rpc(consulta(tarefa["id"])), tarefa)

            falha = await self.rpc(pedido(dict(PORAO, sala="sala-delorean")))
            await self.conferir_falha(falha, ERRO_SALA)
            self.assertNotEqual(falha["id"], tarefa["id"])
        self.conferir_trace(chamadas[:3], headers, 1)
        self.assertEqual(len(chamadas), 6)
        for chamada in chamadas[3:]:
            self.assertNotIn("traceparent", chamada)

    async def test_retomada_http(self):
        for recusar in (False, True):
            with self.subTest(recusar=recusar):
                async with self.ambiente() as (headers, chamadas):
                    pausa = await self.rpc(envio(), headers=headers)
                    task_id = pausa["id"]
                    self.assertEqual(
                        pausa["status"]["state"], "TASK_STATE_INPUT_REQUIRED"
                    )
                    self.assertEqual(
                        pausa["status"]["message"]["parts"],
                        [{"text": "alternativas: sala-fusca, sala-mirante"}],
                    )
                    self.assertEqual(await self.rpc(consulta(task_id)), pausa)

                    texto = "escolha=recusar" if recusar else None
                    final = await self.rpc(envio(texto, task_id))
                    self.assertEqual(final["id"], task_id)
                    self.assertEqual(final["contextId"], pausa["contextId"])
                    self.assertEqual(final["history"][:-2], pausa["history"])
                    if recusar:
                        self.assertEqual(
                            final["status"]["state"], "TASK_STATE_CANCELED"
                        )
                        self.assertEqual(final["artifacts"], [])
                    else:
                        self.confirmar(final, dict(ARGUMENTOS, sala="sala-mirante"))
                    self.assertEqual(await self.rpc(consulta(task_id)), final)
                    await self.rpc(envio(task_id=task_id), erro=-32602)
                    self.assertEqual(await self.rpc(consulta(task_id)), final)
                self.conferir_trace(chamadas, headers, 2)
