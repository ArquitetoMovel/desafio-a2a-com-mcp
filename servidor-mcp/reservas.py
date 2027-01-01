"""Ferramenta MCP de reserva de sala no caminho livre e gancho de conflito."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING

from consultas import (
    ErroPolitica,
    ReservaOut,
    ReservarSala,
    buscar_conflitos,
    resposta_falha,
    resposta_sucesso,
    validar_intervalo,
)
from mcp import MCPError, types
from mcp.server import ServerRequestContext

if TYPE_CHECKING:
    from dominio import Dados
    from transporte import Registro

AoConflitar = Callable[
    [
        ServerRequestContext,
        types.CallToolRequestParams,
        ReservarSala,
        datetime,
        datetime,
        list[dict],
    ],
    Awaitable[types.CallToolResult | types.InputRequiredResult],
]
AoRetomar = Callable[
    [
        ServerRequestContext,
        types.CallToolRequestParams,
        ReservarSala,
    ],
    Awaitable[types.CallToolResult | types.InputRequiredResult],
]


def criar_reserva(
    dados: Dados, sala: str, inicio: str, fim: str, responsavel: str
) -> ReservaOut:
    reserva_id = dados.proximo_id()
    dados.reservas.append(
        {
            "id": reserva_id,
            "sala": sala,
            "inicio": inicio,
            "fim": fim,
            "responsavel": responsavel,
        }
    )
    return ReservaOut(
        reserva=reserva_id,
        reservado=True,
        sala=sala,
        inicio=inicio,
        fim=fim,
        responsavel=responsavel,
        politica=dados.versao,
        motivo=None,
    )


async def _conflito_indisponivel(
    ctx: ServerRequestContext,
    params: types.CallToolRequestParams,
    pedido: ReservarSala,
    inicio: datetime,
    fim: datetime,
    conflitos: list[dict],
) -> types.CallToolResult:
    return resposta_falha("Reserva ainda indisponivel")


def registrar_reservas(
    registro: Registro,
    dados: Dados,
    ao_conflitar: AoConflitar | None = None,
    ao_retomar: AoRetomar | None = None,
) -> None:
    tratar_conflito = ao_conflitar or _conflito_indisponivel

    async def reservar_sala(
        ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> types.CallToolResult | types.InputRequiredResult:
        try:
            pedido = ReservarSala.model_validate(params.arguments)
            if not pedido.responsavel.strip():
                raise ValueError("Responsável vazio.")
        except ValueError as erro:
            raise MCPError(types.INVALID_PARAMS, "Argumentos inválidos.") from erro

        if params.request_state is not None or params.input_responses is not None:
            if ao_retomar is None:
                raise MCPError(types.INVALID_PARAMS, "Retomada indisponível.")
            return await ao_retomar(ctx, params, pedido)

        try:
            inicio, fim = validar_intervalo(
                dados, pedido.sala, pedido.inicio, pedido.fim
            )
        except ValueError as erro:
            raise MCPError(types.INVALID_PARAMS, "Argumentos inválidos.") from erro
        except ErroPolitica as erro:
            return resposta_falha(str(erro))

        conflitos = buscar_conflitos(dados, pedido.sala, inicio, fim)
        if conflitos:
            return await tratar_conflito(ctx, params, pedido, inicio, fim, conflitos)

        return resposta_sucesso(
            criar_reserva(
                dados, pedido.sala, pedido.inicio, pedido.fim, pedido.responsavel
            )
        )

    registro.registrar_tool(
        types.Tool(
            name="reservar_sala",
            description="Reserva uma sala. Se o intervalo estiver ocupado, pergunta qual alternativa usar.",
            input_schema=ReservarSala.model_json_schema(),
            output_schema=ReservaOut.model_json_schema(),
        ),
        reservar_sala,
    )
