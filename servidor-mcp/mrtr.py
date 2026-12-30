"""Regras MRTR stateless para conflito, elicitação em formulário e retomada."""

from __future__ import annotations

import json
from collections.abc import Mapping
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
from pydantic import BaseModel
from reservas import AoConflitar, AoRetomar, criar_reserva

if TYPE_CHECKING:
    from dominio import Dados

CHAVE_ELICITACAO = "escolha_de_sala"
MENSAGEM_ELICITACAO = (
    "A sala pedida esta ocupada nesse intervalo. Escolha uma alternativa."
)
MENSAGEM_SEM_ALTERNATIVAS = "Sem alternativas disponiveis no intervalo"
CAPABILITY_FORM = {"elicitation": {"form": {}}}
_CAMPOS_ARGUMENTOS = {"sala", "inicio", "fim", "responsavel"}


def calcular_alternativas(
    dados: Dados, sala_pedida: str, inicio: datetime, fim: datetime
) -> list[str]:
    capacidade_pedida = next(
        item["capacidade"] for item in dados.salas if item["id"] == sala_pedida
    )
    candidatas = [
        item
        for item in dados.salas
        if item["id"] != sala_pedida
        and item["capacidade"] >= capacidade_pedida
        and not buscar_conflitos(dados, item["id"], inicio, fim)
    ]
    candidatas.sort(key=lambda item: (item["capacidade"], item["id"]))
    return [item["id"] for item in candidatas[:3]]


def suporta_elicitation_form(client_capabilities: object) -> bool:
    if isinstance(client_capabilities, BaseModel):
        client_capabilities = client_capabilities.model_dump(exclude_none=True)
    if not isinstance(client_capabilities, Mapping):
        return False
    elicitation = client_capabilities.get("elicitation")
    if isinstance(elicitation, BaseModel):
        elicitation = elicitation.model_dump(exclude_none=True)
    if not isinstance(elicitation, Mapping):
        return False
    if not elicitation:
        return True
    return isinstance(elicitation.get("form"), Mapping)


def _extrair_capacidades(ctx: ServerRequestContext) -> object:
    meta = ctx.params.get("_meta") if isinstance(ctx.params, Mapping) else None
    if isinstance(meta, Mapping):
        return meta.get(types.CLIENT_CAPABILITIES_META_KEY)
    extras = getattr(ctx.meta, "model_extra", None)
    if isinstance(extras, Mapping):
        return extras.get(types.CLIENT_CAPABILITIES_META_KEY)
    return None


def _argumentos_pedido(pedido: ReservarSala) -> dict[str, str]:
    return {
        "sala": pedido.sala,
        "inicio": pedido.inicio,
        "fim": pedido.fim,
        "responsavel": pedido.responsavel,
    }


def _decodificar_estado(
    request_state: str,
) -> tuple[str, dict[str, str], list[str]]:
    try:
        estado = json.loads(request_state)
    except (ValueError, TypeError) as erro:
        raise MCPError(types.INVALID_PARAMS, "Estado de retomada inválido.") from erro

    if not isinstance(estado, dict):
        raise MCPError(types.INVALID_PARAMS, "Estado de retomada inválido.")
    chave = estado.get("chave")
    argumentos = estado.get("argumentos")
    alternativas = estado.get("alternativas")
    if (
        estado.get("tool") != "reservar_sala"
        or not isinstance(chave, str)
        or not chave
        or not isinstance(argumentos, dict)
        or set(argumentos.keys()) != _CAMPOS_ARGUMENTOS
        or not all(isinstance(valor, str) for valor in argumentos.values())
        or not isinstance(alternativas, list)
        or not alternativas
        or not all(isinstance(item, str) for item in alternativas)
    ):
        raise MCPError(types.INVALID_PARAMS, "Estado de retomada inválido.")
    return chave, argumentos, alternativas


def criar_mrtr(dados: Dados) -> tuple[AoConflitar, AoRetomar]:
    async def ao_conflitar(
        ctx: ServerRequestContext,
        params: types.CallToolRequestParams,
        pedido: ReservarSala,
        inicio: datetime,
        fim: datetime,
        conflitos: list[dict],
    ) -> types.CallToolResult | types.InputRequiredResult:
        alternativas = calcular_alternativas(dados, pedido.sala, inicio, fim)
        if not alternativas:
            return resposta_falha(MENSAGEM_SEM_ALTERNATIVAS)

        if not suporta_elicitation_form(_extrair_capacidades(ctx)):
            raise MCPError(
                types.MISSING_REQUIRED_CLIENT_CAPABILITY,
                "Client does not support elicitation form mode.",
                data={"requiredCapabilities": CAPABILITY_FORM},
            )

        estado_json = json.dumps(
            {
                "tool": "reservar_sala",
                "chave": CHAVE_ELICITACAO,
                "argumentos": _argumentos_pedido(pedido),
                "alternativas": alternativas,
            },
            separators=(",", ":"),
        )
        solicitacao = types.ElicitRequest(
            params=types.ElicitRequestFormParams(
                mode="form",
                message=MENSAGEM_ELICITACAO,
                requested_schema={
                    "type": "object",
                    "required": ["sala"],
                    "properties": {
                        "sala": {
                            "type": "string",
                            "title": "Sala",
                            "description": "Sala alternativa escolhida",
                            "enum": alternativas,
                        }
                    },
                },
            )
        )
        return types.InputRequiredResult(
            input_requests={CHAVE_ELICITACAO: solicitacao},
            request_state=estado_json,
        )

    async def ao_retomar(
        ctx: ServerRequestContext,
        params: types.CallToolRequestParams,
        pedido: ReservarSala,
    ) -> types.CallToolResult | types.InputRequiredResult:
        if not isinstance(params.request_state, str) or not params.request_state:
            raise MCPError(types.INVALID_PARAMS, "requestState ausente ou inválido.")
        if not isinstance(params.input_responses, Mapping):
            raise MCPError(types.INVALID_PARAMS, "inputResponses ausente ou inválido.")

        chave, argumentos, alternativas = _decodificar_estado(params.request_state)
        if set(params.input_responses.keys()) != {chave}:
            raise MCPError(types.INVALID_PARAMS, "Chaves de inputResponses inválidas.")
        if argumentos != _argumentos_pedido(pedido):
            raise MCPError(
                types.INVALID_PARAMS, "Argumentos divergem do estado selado."
            )

        resposta = params.input_responses[chave]
        if not isinstance(resposta, types.ElicitResult):
            raise MCPError(types.INVALID_PARAMS, "Resposta de elicitação inválida.")
        if resposta.action in ("decline", "cancel"):
            return resposta_sucesso(ReservaOut(reservado=False, motivo="recusado"))
        if resposta.action != "accept":
            raise MCPError(types.INVALID_PARAMS, "Ação de elicitação inválida.")

        conteudo = resposta.content
        if not isinstance(conteudo, Mapping):
            raise MCPError(types.INVALID_PARAMS, "Conteúdo de elicitação ausente.")
        sala_escolhida = conteudo.get("sala")
        if not isinstance(sala_escolhida, str) or sala_escolhida not in alternativas:
            raise MCPError(types.INVALID_PARAMS, "Sala escolhida inválida.")

        try:
            inicio, fim = validar_intervalo(
                dados, sala_escolhida, argumentos["inicio"], argumentos["fim"]
            )
        except ValueError as erro:
            raise MCPError(types.INVALID_PARAMS, "Argumentos inválidos.") from erro
        except ErroPolitica as erro:
            return resposta_falha(str(erro))

        if buscar_conflitos(dados, sala_escolhida, inicio, fim):
            return resposta_falha(
                f"Sala escolhida indisponivel: {sala_escolhida} deixou de estar disponivel no intervalo"
            )

        return resposta_sucesso(
            criar_reserva(
                dados,
                sala_escolhida,
                argumentos["inicio"],
                argumentos["fim"],
                argumentos["responsavel"],
            )
        )

    return ao_conflitar, ao_retomar
