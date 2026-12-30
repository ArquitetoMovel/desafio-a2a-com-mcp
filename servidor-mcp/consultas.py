"""Consultas MCP e regras da agenda compartilhadas com a reserva."""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta, timezone
from typing import TYPE_CHECKING

from mcp import MCPError, types
from mcp.server import ServerRequestContext
from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from dominio import Dados
    from transporte import Registro

FUSO = timezone(timedelta(hours=-3))


class ListarSalas(BaseModel):
    model_config = ConfigDict(strict=True, title="listar_salasArguments")


class ConsultarDisponibilidade(BaseModel):
    model_config = ConfigDict(strict=True, title="consultar_disponibilidadeArguments")

    sala: str
    inicio: str
    fim: str


class ReservarSala(ConsultarDisponibilidade):
    model_config = ConfigDict(title="reservar_salaArguments")

    responsavel: str


class SalaOut(BaseModel, strict=True):
    id: str
    nome: str
    capacidade: int
    recursos: list[str]


class ListaDeSalas(BaseModel, strict=True):
    salas: list[SalaOut]


class ConflitoOut(BaseModel, strict=True):
    id: str
    inicio: str
    fim: str
    responsavel: str


class Disponibilidade(BaseModel, strict=True):
    sala: str
    livre: bool
    conflitos: list[ConflitoOut]


class ReservaOut(BaseModel, strict=True):
    reserva: str | None = None
    reservado: bool = True
    sala: str | None = None
    inicio: str | None = None
    fim: str | None = None
    responsavel: str | None = None
    politica: str | None = None
    motivo: str | None = None


class ErroPolitica(Exception):
    """Violação de negócio, com texto público para o cliente."""


def _instante(valor: str) -> datetime:
    if valor.endswith("Z"):
        valor = valor[:-1] + "+00:00"
    # fromisoformat normaliza minutos de offset inválidos, como +01:60.
    if not re.search(r"[+-](?:[01][0-9]|2[0-3])(?::?[0-5][0-9])?\Z", valor):
        raise ValueError("Offset inválido.")
    instante = datetime.fromisoformat(valor)
    if instante.tzinfo is None:
        raise ValueError("Horário sem offset.")
    try:
        return instante.astimezone(FUSO)
    except OverflowError as erro:
        raise ValueError("Data fora do intervalo suportado.") from erro


def validar_intervalo(
    dados: Dados, sala: str, inicio: str, fim: str
) -> tuple[datetime, datetime]:
    if not any(item["id"] == sala for item in dados.salas):
        raise ErroPolitica(f"Sala inexistente: {sala}")
    de, ate = _instante(inicio), _instante(fim)
    if ate <= de:
        raise ErroPolitica("Intervalo invalido: fim deve ser posterior a inicio")
    if de.date() != ate.date() or de.time() < time(8) or ate.time() > time(20):
        raise ErroPolitica(
            "Fora da janela de uso: a politica permite reservas entre 08:00 e 20:00"
        )
    if ate - de > timedelta(hours=2):
        raise ErroPolitica(
            "Duracao acima do limite: a politica permite no maximo 2 horas"
        )
    return de, ate


def buscar_conflitos(
    dados: Dados, sala: str, inicio: datetime, fim: datetime
) -> list[dict]:
    return [
        reserva
        for reserva in dados.reservas
        if reserva["sala"] == sala
        and inicio < _instante(reserva["fim"])
        and _instante(reserva["inicio"]) < fim
    ]


def _sucesso(saida: BaseModel) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(text=saida.model_dump_json())],
        structured_content=saida.model_dump(mode="json"),
        is_error=False,
    )


def _falha(texto: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=texto)], is_error=True)


def registrar_consultas(registro: Registro, dados: Dados) -> None:
    async def listar_salas(
        ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        return _sucesso(ListaDeSalas.model_validate({"salas": dados.salas}))

    async def consultar_intervalo(
        ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        modelo = (
            ReservarSala if params.name == "reservar_sala" else ConsultarDisponibilidade
        )
        try:
            pedido = modelo.model_validate(params.arguments)
            inicio, fim = validar_intervalo(
                dados, pedido.sala, pedido.inicio, pedido.fim
            )
        except ValueError as erro:
            raise MCPError(types.INVALID_PARAMS, "Argumentos inválidos.") from erro
        except ErroPolitica as erro:
            return _falha(str(erro))

        if isinstance(pedido, ReservarSala):
            return _falha("Reserva ainda indisponivel")

        conflitos = buscar_conflitos(dados, pedido.sala, inicio, fim)
        return _sucesso(
            Disponibilidade(
                sala=pedido.sala,
                livre=not conflitos,
                conflitos=[ConflitoOut.model_validate(item) for item in conflitos],
            )
        )

    politica = types.Resource(
        name="Política de uso", uri="politica://uso", mime_type="text/markdown"
    )

    async def ler_politica(
        ctx: ServerRequestContext, params: types.ReadResourceRequestParams
    ) -> types.ReadResourceResult:
        return types.ReadResourceResult(
            contents=[
                types.TextResourceContents(
                    uri=politica.uri, mime_type=politica.mime_type, text=dados.politica
                )
            ]
        )

    registro.registrar_tool(
        types.Tool(
            name="listar_salas",
            description="Lista todas as salas com capacidade e recursos.",
            input_schema=ListarSalas.model_json_schema(),
            output_schema=ListaDeSalas.model_json_schema(),
        ),
        listar_salas,
    )
    registro.registrar_tool(
        types.Tool(
            name="consultar_disponibilidade",
            description="Diz se uma sala esta livre no intervalo, e quais reservas conflitam.",
            input_schema=ConsultarDisponibilidade.model_json_schema(),
            output_schema=Disponibilidade.model_json_schema(),
        ),
        consultar_intervalo,
    )
    registro.registrar_tool(
        types.Tool(
            name="reservar_sala",
            description="Reserva uma sala. Se o intervalo estiver ocupado, pergunta qual alternativa usar.",
            input_schema=ReservarSala.model_json_schema(),
            output_schema=ReservaOut.model_json_schema(),
        ),
        consultar_intervalo,
    )
    registro.registrar_resource(politica, ler_politica)
