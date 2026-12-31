"""Interface HTTP da Central de Salas, no perfil textual de A2A 1.0."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from tarefas import ErroA2A, Tarefas

if TYPE_CHECKING:
    from agente_salas import ConfigAgente


def _card(url: str) -> dict:
    return {
        "name": "Central de Salas",
        "description": "Reserva salas de reuniao da Hill Valley Tech.",
        "provider": {
            "organization": "Hill Valley Tech",
            "url": "https://hillvalley.example",
        },
        "version": "1.0.0",
        "supportedInterfaces": [
            {"url": url, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}
        ],
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "extendedAgentCard": False,
        },
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {
                "id": "reservar-sala",
                "name": "Reservar sala",
                "description": (
                    "Reserva uma sala em um intervalo. "
                    "Se houver conflito, pergunta qual alternativa usar."
                ),
                "tags": ["salas", "agenda"],
                "inputModes": ["text/plain"],
                "outputModes": ["text/plain"],
                "examples": [
                    (
                        "reservar sala=sala-garagem inicio=2026-11-03T14:00:00-03:00 "
                        "fim=2026-11-03T15:00:00-03:00 responsavel=Marty"
                    )
                ],
            }
        ],
    }


def _erro(rpc_id: str | int | None, codigo: int, mensagem: str) -> JSONResponse:
    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "error": {"code": codigo, "message": mensagem},
        },
        status_code=400 if codigo in (-32700, -32600) else 200,
    )


def _exigir_utf8(corpo: object) -> None:
    # Surrogate isolado passa na leitura e quebra toda resposta que o ecoa.
    # A pilha explícita evita um limite de aninhamento menor que o da leitura.
    pendentes = [corpo]
    while pendentes:
        valor = pendentes.pop()
        if isinstance(valor, str):
            valor.encode()
        elif isinstance(valor, dict):
            pendentes.extend(valor)
            pendentes.extend(valor.values())
        elif isinstance(valor, list):
            pendentes.extend(valor)


async def _despachar(
    tarefas: Tarefas, metodo: str, params: object, traceparent: str | None
) -> dict:
    if metodo not in ("SendMessage", "GetTask"):
        raise ErroA2A(-32601, "Method not found")
    if not isinstance(params, dict):
        raise ErroA2A(-32602, "Informe params como objeto.")

    if metodo == "SendMessage":
        mensagem = params.get("message")
        if not isinstance(mensagem, dict):
            raise ErroA2A(-32602, "Informe params.message como objeto.")
        return {"task": await tarefas.enviar(mensagem, traceparent)}

    task_id = params.get("id")
    if not isinstance(task_id, str) or not task_id.strip():
        raise ErroA2A(-32602, "Informe params.id com o identificador da Task.")
    return tarefas.obter(task_id)


def criar_app(config: ConfigAgente, tarefas: Tarefas) -> Starlette:
    async def card(request: Request) -> JSONResponse:
        return JSONResponse(_card(config.url_a2a))

    async def rpc(request: Request) -> JSONResponse:
        try:
            pedido = await request.json()
            _exigir_utf8(pedido)
        except (ValueError, RecursionError):
            return _erro(None, -32700, "JSON inválido.")

        rpc_id = pedido.get("id") if isinstance(pedido, dict) else None
        if type(rpc_id) not in (str, int):
            return _erro(None, -32600, "Identificador JSON-RPC inválido.")
        metodo = pedido.get("method")
        if pedido.get("jsonrpc") != "2.0" or not isinstance(metodo, str):
            return _erro(rpc_id, -32600, "Requisição JSON-RPC inválida.")

        # O starter omite o cabeçalho de versão nos dois métodos.
        versao = request.headers.get("A2A-Version")
        if versao is not None and versao != "1.0":
            return _erro(rpc_id, -32009, "Versão A2A não suportada.")

        try:
            resultado = await _despachar(
                tarefas,
                metodo,
                pedido.get("params"),
                request.headers.get("traceparent"),
            )
        except ErroA2A as erro:
            return _erro(rpc_id, erro.codigo, erro.mensagem)
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": resultado})

    return Starlette(
        routes=[
            Route("/.well-known/agent-card.json", card, methods=["GET"]),
            Route(config.endpoint, rpc, methods=["POST"]),
        ]
    )
