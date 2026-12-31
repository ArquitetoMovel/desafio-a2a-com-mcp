"""F08, TC05–TC10. A ponte com os dois processos reais e agenda nova por cenário."""

import asyncio
import json
import secrets
import tempfile
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx2
from test_a2a import PORAO, ContratoA2A, consulta, pedido
from test_fundacao import MCP, servidor
from test_host_mcp import ARGUMENTOS, exemplo
from test_tarefas import envio

LORRAINE = dict(
    ARGUMENTOS,
    sala="sala-fusca",
    inicio="2026-11-03T16:00:00-03:00",
    fim="2026-11-03T17:00:00-03:00",
    responsavel="Lorraine",
)
LINHA_GARAGEM = "alternativas: sala-fusca, sala-mirante"
LINHA_FUSCA = "alternativas: sala-garagem, sala-mirante"
OCUPADA = (
    "Sala escolhida indisponivel: sala-fusca deixou de estar disponivel no intervalo"
)
REJEITADA = "MCP -32602: Parâmetros inválidos ou retomada rejeitada."
RODADAS = ["tools/list", "resources/read", "tools/call", "tools/call"]

# Carregado só pelo processo MCP, pelo PYTHONPATH do teste de expiração.
RELOGIO = """import os
import time

_real = time.time


def _adiantado():
    with open(os.environ["A_PONTE_RELOGIO"]) as arquivo:
        return _real() + float(arquivo.read() or 0)


time.time = _adiantado
"""


@contextmanager
def registros():
    """Guarda stdout e stderr crus dos processos que `servidor` iniciar."""
    brutos = []
    original = asyncio.create_subprocess_exec

    async def iniciar(*args, **kwargs):
        processo = await original(*args, **kwargs)
        comunicar = processo.communicate

        async def comunicar_e_guardar():
            saidas = await comunicar()
            brutos.extend(saidas)
            return saidas

        processo.communicate = comunicar_e_guardar
        return processo

    with patch.object(asyncio, "create_subprocess_exec", iniciar):
        yield brutos


class PonteProcessos(ContratoA2A):
    @asynccontextmanager
    async def ambiente(self, **ambiente_mcp):
        """Entrega o log do MCP, preenchido quando os processos encerram."""
        self.brutas, self.diretas = [], set()

        async def guardar(resposta):
            await resposta.aread()
            self.brutas.append(resposta.text)

        async with (
            servidor(self, MCP, **ambiente_mcp) as (mcp, chamadas),
            servidor(self, MCP_URL=mcp + "/mcp") as (base, _),
            httpx2.AsyncClient(
                base_url=base, trust_env=False, event_hooks={"response": [guardar]}
            ) as self.cliente,
        ):
            self.mcp_url = mcp + "/mcp"
            yield chamadas

    def do_agente(self, chamadas):
        return [c for c in chamadas if c["id"] not in self.diretas]

    async def mcp(self, ferramenta, **argumentos):
        """Chamada direta do teste ao MCP, descontada do log do agente."""
        modelo = exemplo("02")["request"]
        corpo = modelo["body"]
        corpo["id"] = uuid4().hex
        corpo["params"].update(name=ferramenta, arguments=argumentos)
        del corpo["params"]["_meta"]["traceparent"]
        headers = dict(modelo["headers"], **{"Mcp-Name": ferramenta})
        self.diretas.add(corpo["id"])
        async with httpx2.AsyncClient(trust_env=False) as cliente:
            resposta = await cliente.post(self.mcp_url, headers=headers, json=corpo)
        self.assertEqual(resposta.status_code, 200)
        return resposta.json()["result"]

    async def agenda(self, sala, intervalo=ARGUMENTOS):
        resultado = await self.mcp(
            "consultar_disponibilidade",
            sala=sala,
            inicio=intervalo["inicio"],
            fim=intervalo["fim"],
        )
        return resultado["structuredContent"]

    async def livre(self, sala):
        self.assertEqual(
            await self.agenda(sala), {"sala": sala, "livre": True, "conflitos": []}
        )

    def conferir_pausa(self, tarefa, linha):
        self.assertEqual(tarefa["status"]["state"], "TASK_STATE_INPUT_REQUIRED")
        self.assertEqual(tarefa["status"]["message"]["parts"], [{"text": linha}])
        self.assertEqual(tarefa["artifacts"], [])

    async def pausar(self, argumentos=ARGUMENTOS, linha=LINHA_GARAGEM, **opcoes):
        tarefa = await self.rpc(pedido(argumentos), **opcoes)
        self.conferir_pausa(tarefa, linha)
        return tarefa

    async def continuar(self, anterior, texto):
        tarefa = await self.rpc(envio(texto, anterior["id"]))
        self.assertEqual(tarefa["id"], anterior["id"])
        self.assertEqual(tarefa["contextId"], anterior["contextId"])
        self.assertEqual(tarefa["history"][:-2], anterior["history"])
        self.assertEqual(len(tarefa["history"]), len(anterior["history"]) + 2)
        return tarefa


class TestPonteIntegracao(PonteProcessos):
    async def test_escolha_invalida_e_valida(self):
        async with self.ambiente() as chamadas:
            tarefa = await self.pausar()
            for texto in (
                "escolha=sala-aquario",
                "escolha=sala-garagem",
                "escolha=",
                "pode ser a Fusca",
                "escolha=sala-fusca ",
            ):
                tarefa = await self.continuar(tarefa, texto)
                self.conferir_pausa(tarefa, LINHA_GARAGEM)
            final = await self.continuar(tarefa, "escolha=sala-fusca")
            self.confirmar(final, dict(ARGUMENTOS, sala="sala-fusca"))
            self.assertEqual(await self.rpc(consulta(final["id"])), final)
        agente = self.do_agente(chamadas)
        self.assertEqual([c["method"] for c in agente], RODADAS)
        self.assertEqual(len({c["id"] for c in agente}), len(RODADAS))

    async def test_recusa_sem_reserva(self):
        async with self.ambiente() as chamadas:
            pausa = await self.pausar()
            final = await self.continuar(pausa, "escolha=recusar")
            self.assertEqual(final["status"]["state"], "TASK_STATE_CANCELED")
            self.assertEqual(final["artifacts"], [])
            self.assertEqual(await self.rpc(consulta(final["id"])), final)
            for sala in ("sala-fusca", "sala-mirante"):
                await self.livre(sala)
            reservada = await self.rpc(pedido(PORAO))
            self.confirmar(reservada, PORAO, reserva="res-0003")
        self.assertEqual(
            [c["method"] for c in self.do_agente(chamadas)], RODADAS + RODADAS[:3]
        )

    async def test_duas_tasks(self):
        george = dict(ARGUMENTOS, responsavel="George")
        async with self.ambiente():
            pausa_a = await self.pausar(LORRAINE, LINHA_FUSCA)
            pausa_b = await self.pausar(george)
            self.assertNotEqual(pausa_a["id"], pausa_b["id"])
            final_b = await self.continuar(pausa_b, "escolha=sala-mirante")
            self.assertEqual(await self.rpc(consulta(pausa_a["id"])), pausa_a)
            final_a = await self.continuar(pausa_a, "escolha=sala-mirante")

            def conferir(*tarefas):
                for tarefa, argumentos in zip(tarefas, (LORRAINE, george)):
                    self.confirmar(tarefa, dict(argumentos, sala="sala-mirante"))

            conferir(final_a, final_b)
            consultadas = [
                await self.rpc(consulta(final["id"])) for final in (final_a, final_b)
            ]
            self.assertEqual(consultadas, [final_a, final_b])
            reservas = {
                json.loads(t["artifacts"][0]["parts"][0]["text"])["reserva"]
                for t in consultadas
            }
            self.assertEqual(len(reservas), 2)
            # A mesma conferência precisa reprovar os artefatos trocados.
            with self.assertRaises(AssertionError):
                conferir(
                    dict(final_a, artifacts=final_b["artifacts"]),
                    dict(final_b, artifacts=final_a["artifacts"]),
                )

    async def test_pausa_deterministica(self):
        async with self.ambiente():
            primeira = await self.pausar()
            segunda = await self.pausar()
        self.assertNotEqual(primeira["id"], segunda["id"])
        textos = [
            tarefa["status"]["message"]["parts"][0]["text"].encode("utf-8")
            for tarefa in (primeira, segunda)
        ]
        self.assertEqual(textos, [LINHA_GARAGEM.encode("utf-8")] * 2)

    async def test_alternativa_ocupada(self):
        async with self.ambiente() as chamadas:
            pausa = await self.pausar()
            outra = await self.mcp(
                "reservar_sala",
                **dict(ARGUMENTOS, sala="sala-fusca", responsavel="Biff"),
            )
            outra = outra["structuredContent"]
            self.assertEqual((outra["reservado"], outra["sala"]), (True, "sala-fusca"))

            falha = await self.continuar(pausa, "escolha=sala-fusca")
            await self.conferir_falha(falha, OCUPADA)
            self.assertEqual(falha["history"][-1]["parts"], [{"text": OCUPADA}])
            await self.rpc(envio("escolha=sala-mirante", pausa["id"]), -32602)
            self.assertEqual(await self.rpc(consulta(pausa["id"])), falha)

            (conflito,) = (await self.agenda("sala-fusca"))["conflitos"]
            self.assertEqual(
                (conflito["id"], conflito["responsavel"]), (outra["reserva"], "Biff")
            )
            await self.livre("sala-mirante")
        self.assertEqual([c["method"] for c in self.do_agente(chamadas)], RODADAS)

    async def test_token_expirado(self):
        traces = [secrets.token_hex(16) for _ in range(2)]
        primeiro, segundo = (
            {"traceparent": f"00-{trace}-{secrets.token_hex(8)}-01"} for trace in traces
        )
        with tempfile.TemporaryDirectory() as diretorio, registros() as logs:
            pasta = Path(diretorio)
            (pasta / "sitecustomize.py").write_text(RELOGIO, encoding="utf-8")
            avanco = pasta / "avanco"
            avanco.write_text("0")
            relogio = {"PYTHONPATH": str(pasta), "A_PONTE_RELOGIO": str(avanco)}
            async with self.ambiente(**relogio) as chamadas:
                controle = await self.pausar(LORRAINE, LINHA_FUSCA, headers=primeiro)
                vencida = await self.pausar(headers=segundo)
                # Confirma o prefixo procurado nos tokens desta execução do MCP.
                amostra = await self.mcp("reservar_sala", **ARGUMENTOS)
                self.assertTrue(amostra["requestState"].startswith("v1."))

                avanco.write_text("890")
                concluida = await self.continuar(controle, "escolha=sala-mirante")
                self.confirmar(concluida, dict(LORRAINE, sala="sala-mirante"))

                avanco.write_text("901")
                falha = await self.continuar(vencida, "escolha=sala-mirante")
                await self.conferir_falha(falha, REJEITADA)
                await self.rpc(envio("escolha=sala-mirante", vencida["id"]), -32602)
                self.assertEqual(await self.rpc(consulta(vencida["id"])), falha)
                self.assertEqual(await self.rpc(consulta(controle["id"])), concluida)
                await self.livre("sala-mirante")

        agente = self.do_agente(chamadas)
        self.assertEqual(len(agente), 2 * len(RODADAS))
        for trace in traces:
            self.assertEqual(
                [
                    c["method"]
                    for c in agente
                    if c["traceparent"].split("-")[1] == trace
                ],
                RODADAS,
            )
        self.assertTrue(any(b'"chamada"' in log for log in logs))
        for texto in (*self.brutas, *(log.decode("utf-8") for log in logs)):
            for proibido in ("requestState", "inputResponses", "v1."):
                self.assertNotIn(proibido, texto)
