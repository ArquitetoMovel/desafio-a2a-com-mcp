"""Entrada HTTP e registro de operações da Central de Salas."""

import json
import re
from collections.abc import Awaitable, Callable
from typing import NoReturn, Protocol

from mcp import MCPError, types
from mcp.server import Server, ServerRequestContext
from mcp.server.request_state import RequestStateBoundary, RequestStateSecurity
from mcp.server.streamable_http_manager import DEFAULT_MAX_REQUEST_BODY_SIZE
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.inbound import (
    InboundLadderRejection,
    classify_inbound_request,
    find_duplicated_routing_header,
)
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

Executar = Callable[
    [ServerRequestContext, types.CallToolRequestParams],
    Awaitable[types.CallToolResult | types.InputRequiredResult],
]
Ler = Callable[
    [ServerRequestContext, types.ReadResourceRequestParams],
    Awaitable[types.ReadResourceResult],
]


AUDIENCE = "central-de-salas"
TTL_REQUEST_STATE = 900.0


def criar_seguranca(chave: bytes) -> RequestStateSecurity:
    return RequestStateSecurity(
        keys=[chave],
        ttl=TTL_REQUEST_STATE,
        audience=AUDIENCE,
    )


class Configuracao(Protocol):
    @property
    def endpoint(self) -> str: ...

    @property
    def chave(self) -> bytes: ...


class Registro:
    def __init__(self) -> None:
        self._tools: dict[str, tuple[types.Tool, Executar]] = {}
        self._resources: dict[str, tuple[types.Resource, Ler]] = {}

    def registrar_tool(self, definicao: types.Tool, executar: Executar) -> None:
        self._tools[definicao.name] = (definicao, executar)

    def registrar_resource(self, definicao: types.Resource, ler: Ler) -> None:
        self._resources[definicao.uri] = (definicao, ler)

    async def on_list_tools(
        self, ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[tool for tool, _ in self._tools.values()])

    async def on_list_resources(
        self, ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListResourcesResult:
        return types.ListResourcesResult(
            resources=[resource for resource, _ in self._resources.values()]
        )

    async def on_call_tool(
        self, ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> types.CallToolResult | types.InputRequiredResult:
        if params.name not in self._tools:
            raise MCPError(types.INVALID_PARAMS, "Ferramenta desconhecida.")
        _, executar = self._tools[params.name]
        return await executar(ctx, params)

    async def on_read_resource(
        self, ctx: ServerRequestContext, params: types.ReadResourceRequestParams
    ) -> types.ReadResourceResult:
        if params.uri not in self._resources:
            raise MCPError(types.INVALID_PARAMS, "Recurso desconhecido.")
        _, ler = self._resources[params.uri]
        return await ler(ctx, params)


_HOSTS = ("localhost", "127.0.0.1", "[::1]")
_ORIGENS = tuple(f"http://{host}" for host in _HOSTS)


def _local(valores: list[str], permitidos: tuple[str, ...]) -> bool:
    if len(valores) != 1:
        return False
    valor = valores[0]
    if valor in permitidos:
        return True
    base, _, porta = valor.rpartition(":")
    return (
        base in permitidos
        and re.fullmatch(r"[0-9]{1,5}", porta) is not None
        and 1 <= int(porta) <= 65535
    )


def _constante_invalida(valor: str) -> NoReturn:
    # O decodificador padrão também aceitaria NaN e Infinity fora do JSON.
    raise ValueError(valor)


def _validar(
    corpo: bytes, headers: Headers, registrar: Callable[..., None]
) -> Response | None:
    try:
        mensagem = json.loads(corpo.decode("utf-8"), parse_constant=_constante_invalida)
    except (ValueError, RecursionError):
        mensagem = None
        malformado = True
    else:
        malformado = False

    pedido = mensagem if isinstance(mensagem, dict) else {}
    metodo = pedido.get("method")
    if not isinstance(metodo, str):
        metodo = None
    identificador = pedido.get("id")
    if type(identificador) not in (str, int):
        identificador = None
    params = pedido.get("params")
    meta = params.get("_meta") if isinstance(params, dict) else None
    trace = meta.get("traceparent") if isinstance(meta, dict) else None
    campos = {"traceparent": trace} if isinstance(trace, str) else {}
    registrar("chamada", method=metodo, id=identificador, **campos)

    def erro(codigo: int, texto: str, dados: object = None) -> JSONResponse:
        detalhe: dict[str, object] = {"code": codigo, "message": texto}
        if dados is not None:
            detalhe["data"] = dados
        return JSONResponse(
            {"jsonrpc": "2.0", "id": identificador, "error": detalhe}, status_code=400
        )

    if "origin" in headers and not _local(headers.getlist("origin"), _ORIGENS):
        return Response(status_code=403)
    if not _local(headers.getlist("host"), _HOSTS):
        return Response(status_code=421)
    if malformado:
        return erro(types.PARSE_ERROR, "JSON inválido.")
    if pedido.get("jsonrpc") != "2.0" or metodo is None or identificador is None:
        return erro(types.INVALID_REQUEST, "Requisição JSON-RPC inválida.")
    if not isinstance(meta, dict):
        return erro(types.INVALID_PARAMS, "params._meta deve ser um objeto.")
    if not isinstance(meta.get(types.PROTOCOL_VERSION_META_KEY), str):
        return erro(types.INVALID_PARAMS, "protocolVersion deve ser uma string.")
    if not isinstance(meta.get(types.CLIENT_CAPABILITIES_META_KEY), dict):
        return erro(types.INVALID_PARAMS, "clientCapabilities deve ser um objeto.")

    # Antes de o SDK selecionar o transporte pelo header, excluir o caminho legado.
    if duplicado := find_duplicated_routing_header(headers.items()):
        return erro(types.HEADER_MISMATCH, f"Cabeçalho repetido: {duplicado}.")
    rota = classify_inbound_request(pedido, headers=headers)
    if isinstance(rota, InboundLadderRejection):
        return erro(rota.code, rota.message, rota.data)
    return None


def criar_app(
    config: Configuracao,
    registro: Registro,
    registrar: Callable[..., None],
    seguranca: RequestStateSecurity | None = None,
) -> ASGIApp:
    servidor = Server(
        "central-de-salas",
        version="1.0.0",
        on_list_tools=registro.on_list_tools,
        on_call_tool=registro.on_call_tool,
        on_list_resources=registro.on_list_resources,
        on_read_resource=registro.on_read_resource,
    )
    servidor.middleware.append(
        RequestStateBoundary(
            seguranca if seguranca is not None else criar_seguranca(config.chave),
            default_audience=AUDIENCE,
        )
    )
    sdk = servidor.streamable_http_app(
        streamable_http_path=config.endpoint,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            allowed_hosts=[*_HOSTS, *(f"{host}:*" for host in _HOSTS)],
            allowed_origins=[*_ORIGENS, *(f"{origem}:*" for origem in _ORIGENS)],
        ),
    )

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await sdk(scope, receive, send)
            return
        if scope["path"] != config.endpoint:
            await Response(status_code=404)(scope, receive, send)
            return
        if scope["method"] != "POST":
            await Response(status_code=405, headers={"Allow": "POST"})(
                scope, receive, send
            )
            return

        request = Request(scope, receive)
        buffer = bytearray()
        async for parte in request.stream():
            if len(buffer) + len(parte) > DEFAULT_MAX_REQUEST_BODY_SIZE:
                registrar("chamada", method=None, id=None)
                await Response(status_code=413)(scope, receive, send)
                return
            buffer.extend(parte)
        corpo = bytes(buffer)
        recusa = _validar(corpo, request.headers, registrar)
        if recusa is not None:
            await recusa(scope, receive, send)
            return

        # O SDK recebe os bytes originais uma vez e ainda pode detectar desconexão.
        pendente = True

        async def receber() -> Message:
            nonlocal pendente
            if pendente:
                pendente = False
                return {"type": "http.request", "body": corpo, "more_body": False}
            return await receive()

        await sdk(scope, receber, send)

    return app
