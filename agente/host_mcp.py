"""Cliente HTTP do MCP. Uma rodada termina na primeira resposta da ferramenta."""

import re
from dataclasses import dataclass, field
from uuid import uuid4

import anyio
import httpx2
from mcp import types

_PROTOCOLO = "2026-07-28"
_FERRAMENTA = "reservar_sala"
_POLITICA = "politica://uso"
_ERROS = {
    -32602: "Parâmetros inválidos ou retomada rejeitada.",
    -32020: "Cabeçalhos divergentes da requisição.",
    -32021: "Capacidade exigida pelo servidor ausente.",
    -32022: "Versão do protocolo incompatível.",
}


@dataclass(frozen=True)
class Completo:
    politica: str
    dados: dict | None = None
    erro: str | None = None


@dataclass(frozen=True)
class Pausa:
    argumentos: dict[str, str]
    chave: str
    alternativas: tuple[str, ...]
    request_state: str = field(repr=False)
    traceparent: str | None
    politica: str


class FalhaMCP(Exception):
    def __init__(
        self, mensagem: str, *, codigo: int | None = None, incerta: bool = False
    ) -> None:
        if incerta:
            mensagem += " O resultado da gravação é incerto."
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo
        self.incerta = incerta


def _trace(valor: str | None) -> str | None:
    padrao = r"00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}"
    partes = re.fullmatch(padrao, valor or "")
    if partes and all(int(parte, 16) for parte in partes.groups()):
        return valor
    return None


async def _post(
    cliente: httpx2.AsyncClient,
    url: str,
    trace: str | None,
    metodo: str,
    **params: object,
) -> dict:
    meta = {
        "io.modelcontextprotocol/protocolVersion": _PROTOCOLO,
        "io.modelcontextprotocol/clientInfo": {
            "name": "agente-central-de-salas",
            "version": "1.0.0",
        },
        "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}},
    }
    if trace:
        meta["traceparent"] = trace
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": _PROTOCOLO,
        "Mcp-Method": metodo,
    }
    if nome := params.get("name") or params.get("uri"):
        headers["Mcp-Name"] = str(nome)
    pedido = types.JSONRPCRequest(
        jsonrpc="2.0", id=uuid4().hex, method=metodo, params={"_meta": meta, **params}
    )
    resposta = await cliente.post(
        url, headers=headers, json=pedido.model_dump(by_alias=True)
    )
    if resposta.status_code >= 500 or resposta.is_redirect:
        raise ValueError
    corpo = resposta.json()
    if (
        not isinstance(corpo, dict)
        or corpo.get("id") != pedido.id
        or ("result" in corpo) == ("error" in corpo)
    ):
        raise ValueError
    if "error" in corpo:
        codigo = types.JSONRPCError.model_validate(corpo, strict=True).error.code
        descricao = _ERROS.get(codigo, "Erro de protocolo.")
        raise FalhaMCP(f"MCP {codigo}: {descricao}", codigo=codigo)
    if resposta.status_code != 200:
        raise ValueError
    return types.JSONRPCResponse.model_validate(corpo, strict=True).result


async def _descobrir(cliente: httpx2.AsyncClient, url: str, trace: str | None) -> str:
    lista = await _post(cliente, url, trace, "tools/list")
    if lista.get("resultType") != "complete":
        raise FalhaMCP("Falha na descoberta de ferramentas MCP.")
    catalogo = types.ListToolsResult.model_validate(lista, strict=True)
    if not any(item.name == _FERRAMENTA for item in catalogo.tools):
        raise FalhaMCP("Descoberta MCP: ferramenta reservar_sala ausente.")

    resultado = await _post(cliente, url, trace, "resources/read", uri=_POLITICA)
    if resultado.get("resultType") == "complete":
        try:
            recurso = types.ReadResourceResult.model_validate(resultado, strict=True)
        except ValueError:
            raise FalhaMCP("Recurso da política de uso inválido.") from None
        for item in recurso.contents:
            if isinstance(item, types.TextResourceContents) and item.uri == _POLITICA:
                primeira, *_ = item.text.splitlines() or [""]
                rotulo, _, versao = primeira.partition(":")
                if rotulo == "versao" and versao.strip():
                    return versao.strip()
                break
    raise FalhaMCP("Versão inválida ou ausente na política de uso.")


def _texto(valor: object) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _concluir(resultado: dict, politica: str) -> Completo:
    chamada = types.CallToolResult.model_validate(
        resultado, strict=True, by_alias=True, by_name=False
    )
    if chamada.is_error:
        for bloco in chamada.content:
            if isinstance(bloco, types.TextContent) and _texto(bloco.text):
                return Completo(politica, erro=bloco.text)
        raise ValueError
    dados = chamada.structured_content
    if not isinstance(dados, dict) or not isinstance(dados.get("reservado"), bool):
        raise TypeError
    if dados["reservado"]:
        campos = ("reserva", "sala", "inicio", "fim", "responsavel", "politica")
        if not all(_texto(dados.get(campo)) for campo in campos):
            raise ValueError
    elif dados.get("motivo") != "recusado":
        raise ValueError
    return Completo(politica, dados=dados)


def _pausar(
    resultado: dict, argumentos: dict[str, str], trace: str | None, politica: str
) -> Pausa:
    pausa = types.InputRequiredResult.model_validate(
        resultado, strict=True, by_alias=True, by_name=False
    )
    perguntas = pausa.input_requests
    if not pausa.request_state or not perguntas or len(perguntas) != 1:
        raise ValueError
    chave, pergunta = next(iter(perguntas.items()))
    # O SDK fornece valores padrão para method e mode mesmo se omitidos no fio.
    if (
        not chave.strip()
        or not isinstance(pergunta, types.ElicitRequest)
        or "method" not in pergunta.model_fields_set
        or not isinstance(pergunta.params, types.ElicitRequestFormParams)
        or "mode" not in pergunta.params.model_fields_set
    ):
        raise ValueError
    sala = pergunta.params.requested_schema["properties"]["sala"]
    if not isinstance(sala, dict) or ("enum" in sala) == ("const" in sala):
        raise ValueError
    opcoes = sala["enum"] if "enum" in sala else [sala["const"]]
    if not isinstance(opcoes, list) or not opcoes or not all(map(_texto, opcoes)):
        raise ValueError
    return Pausa(argumentos, chave, tuple(opcoes), pausa.request_state, trace, politica)


class HostMCP:
    def __init__(
        self,
        mcp_url: str,
        *,
        transporte: httpx2.AsyncBaseTransport | None = None,
        limite_s: float = 20.0,
    ) -> None:
        if not 0 < limite_s < 30:
            raise ValueError("O prazo deve ser positivo e inferior a 30 segundos.")
        self._url = mcp_url
        self._transporte = transporte
        self._limite_s = limite_s

    async def reservar(
        self, argumentos: dict[str, str], traceparent: str | None = None
    ) -> Completo | Pausa:
        return await self._rodada(argumentos.copy(), _trace(traceparent))

    async def retomar(
        self, pausa: Pausa, escolha: str | None, traceparent: str | None = None
    ) -> Completo | Pausa:
        return await self._rodada(
            pausa.argumentos.copy(),
            pausa.traceparent or _trace(traceparent),
            pausa,
            escolha,
        )

    async def _rodada(
        self,
        argumentos: dict[str, str],
        trace: str | None,
        pausa: Pausa | None = None,
        escolha: str | None = None,
    ) -> Completo | Pausa:
        escrita = False
        try:
            with anyio.fail_after(self._limite_s):
                async with httpx2.AsyncClient(
                    transport=self._transporte,
                    trust_env=False,
                    follow_redirects=False,
                    timeout=None,
                ) as cliente:
                    chamada = types.CallToolRequestParams(
                        name=_FERRAMENTA, arguments=argumentos
                    )
                    if pausa is None:
                        politica = await _descobrir(cliente, self._url, trace)
                    else:
                        politica = pausa.politica
                        resposta = (
                            types.ElicitResult(action="decline")
                            if escolha is None
                            else types.ElicitResult(
                                action="accept", content={"sala": escolha}
                            )
                        )
                        chamada.input_responses = {pausa.chave: resposta}
                        chamada.request_state = pausa.request_state

                    params = chamada.model_dump(by_alias=True, exclude_none=True)
                    escrita = True
                    resultado = await _post(
                        cliente, self._url, trace, "tools/call", **params
                    )
                    match resultado.get("resultType"):
                        case "complete":
                            return _concluir(resultado, politica)
                        case "input_required":
                            return _pausar(resultado, argumentos, trace, politica)
                        case _:
                            raise ValueError
        except (TimeoutError, httpx2.TimeoutException):
            mensagem = "Prazo de comunicação com o MCP esgotado."
        except (httpx2.HTTPError, httpx2.InvalidURL, OSError):
            mensagem = "Falha de comunicação com o MCP."
        except (ValueError, KeyError, TypeError, RecursionError):
            mensagem = "Resposta inválida do MCP."
        # Fora do except para não encadear exceções que incluam o corpo ou o token.
        raise FalhaMCP(mensagem, incerta=escrita)
