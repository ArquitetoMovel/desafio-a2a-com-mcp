"""Tasks A2A em memória com uma rodada MCP por envio válido."""

import json
import re
from copy import deepcopy
from uuid import uuid4

from host_mcp import Completo, FalhaMCP, HostMCP, Pausa

_SUBMETIDA = "TASK_STATE_SUBMITTED"
_EM_EXECUCAO = "TASK_STATE_WORKING"
_AGUARDANDO = "TASK_STATE_INPUT_REQUIRED"
_CONCLUIDA = "TASK_STATE_COMPLETED"
_CANCELADA = "TASK_STATE_CANCELED"
_FALHA = "TASK_STATE_FAILED"


class ErroA2A(Exception):
    def __init__(self, codigo: int, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


def _validar_id(valor: object) -> None:
    if not isinstance(valor, str) or not valor.strip():
        raise ErroA2A(-32602, "Identificador textual obrigatório.")


def _mensagem_publica(mensagem: dict) -> dict:
    match mensagem:
        case {
            "messageId": identificador,
            "role": "ROLE_USER",
            "parts": [{"text": str(texto)}],
        }:
            _validar_id(identificador)
        case _:
            raise ErroA2A(
                -32602, "Envie uma mensagem de usuário com uma parte textual."
            )

    publica = {
        "messageId": identificador,
        "role": "ROLE_USER",
        "parts": [{"text": texto}],
    }
    if "taskId" in mensagem:
        _validar_id(mensagem["taskId"])
        publica["taskId"] = mensagem["taskId"]
    return publica


def _pedido(texto: str) -> dict[str, str]:
    pedido = re.fullmatch(
        r"reservar sala=(?P<sala>\S+) inicio=(?P<inicio>\S+) "
        r"fim=(?P<fim>\S+) responsavel=(?P<responsavel>\S+(?: +\S+)*)",
        texto,
    )
    if not pedido:
        raise ErroA2A(
            -32602,
            "Formato esperado: reservar sala=<id> inicio=<iso8601> "
            "fim=<iso8601> responsavel=<nome>",
        )
    return pedido.groupdict()


class Tarefas:
    def __init__(self, host: HostMCP) -> None:
        self._host = host
        self._tarefas: dict[str, dict] = {}
        self._pausas: dict[str, Pausa] = {}

    def _buscar(self, task_id: str) -> dict:
        _validar_id(task_id)
        if task_id not in self._tarefas:
            raise ErroA2A(-32001, "Task não encontrada.")
        return self._tarefas[task_id]

    def obter(self, task_id: str) -> dict:
        return deepcopy(self._buscar(task_id))

    def _transicionar(self, task_id: str, estado: str) -> None:
        self._tarefas[task_id]["status"] = {"state": estado}
        if estado in (_CONCLUIDA, _CANCELADA, _FALHA):
            self._pausas.pop(task_id, None)

    def _responder(self, task_id: str, estado: str, texto: str) -> dict:
        tarefa = self._tarefas[task_id]
        resposta = {
            "messageId": f"msg-{uuid4().hex}",
            "role": "ROLE_AGENT",
            "parts": [{"text": texto}],
            "taskId": task_id,
            "contextId": tarefa["contextId"],
        }
        self._transicionar(task_id, estado)
        tarefa["status"]["message"] = resposta
        tarefa["history"].append(resposta)
        return self.obter(task_id)

    def _pausar(self, task_id: str, pausa: Pausa) -> dict:
        self._pausas[task_id] = pausa
        texto = "alternativas: " + ", ".join(pausa.alternativas)
        return self._responder(task_id, _AGUARDANDO, texto)

    def _concluir(self, task_id: str, resultado: Completo) -> dict:
        if resultado.erro is not None:
            return self._responder(task_id, _FALHA, resultado.erro)

        dados = resultado.dados
        # F06 já validou os dois formatos de sucesso da ferramenta.
        assert dados is not None
        if not dados["reservado"]:
            return self._responder(task_id, _CANCELADA, "Reserva recusada.")

        campos = ("reserva", "sala", "inicio", "fim", "responsavel")
        reserva = {campo: dados[campo] for campo in campos}
        reserva["politica"] = resultado.politica
        self._tarefas[task_id]["artifacts"].append(
            {
                "artifactId": f"art-{uuid4().hex}",
                "name": "reserva",
                "parts": [{"text": json.dumps(reserva, ensure_ascii=False)}],
            }
        )
        texto = f"Reserva {dados['reserva']} confirmada na {dados['sala']}."
        return self._responder(task_id, _CONCLUIDA, texto)

    async def enviar(self, mensagem: dict, traceparent: str | None = None) -> dict:
        usuario = _mensagem_publica(mensagem)
        texto = usuario["parts"][0]["text"]
        if "taskId" not in usuario:
            argumentos = _pedido(texto)
            task_id = f"task-{uuid4().hex}"
            self._tarefas[task_id] = {
                "id": task_id,
                "contextId": f"ctx-{uuid4().hex}",
                "history": [usuario],
                "artifacts": [],
            }
            self._transicionar(task_id, _SUBMETIDA)
            self._transicionar(task_id, _EM_EXECUCAO)
            rodada = self._host.reservar(argumentos, traceparent)
        else:
            task_id = usuario["taskId"]
            tarefa = self._buscar(task_id)
            if tarefa["status"]["state"] != _AGUARDANDO:
                raise ErroA2A(-32602, "A Task não está aguardando uma escolha.")
            tarefa["history"].append(usuario)
            pausa = self._pausas[task_id]
            comando, _, escolha = texto.partition("=")
            if texto == "escolha=recusar":
                escolha = None
            elif comando != "escolha" or escolha not in pausa.alternativas:
                return self._pausar(task_id, pausa)
            self._transicionar(task_id, _EM_EXECUCAO)
            rodada = self._host.retomar(pausa, escolha, traceparent)

        try:
            resultado = await rodada
        except FalhaMCP as falha:
            return self._responder(task_id, _FALHA, falha.mensagem)
        if isinstance(resultado, Pausa):
            return self._pausar(task_id, resultado)
        return self._concluir(task_id, resultado)
