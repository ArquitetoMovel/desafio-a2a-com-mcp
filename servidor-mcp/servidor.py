"""Inicialização do servidor MCP da Central de Salas."""

import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from socket import socket

from dominio import Dados, carregar_dados


@dataclass(frozen=True)
class ConfigMCP:
    porta: int
    chave: bytes = field(repr=False)
    endpoint: str = "/mcp"


def configurar() -> ConfigMCP:
    segredo = os.getenv("REQUEST_STATE_SECRET")
    if not segredo:
        raise ValueError("A variável REQUEST_STATE_SECRET é obrigatória.")
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2}){32,}", segredo):
        raise ValueError(
            "REQUEST_STATE_SECRET deve ser hexadecimal em pares, com no mínimo 32 bytes."
        )

    porta = os.getenv("MCP_PORT", "7301").lstrip("0")
    if not re.fullmatch(r"[0-9]{1,5}", porta) or not 1 <= int(porta) <= 65535:
        raise ValueError("MCP_PORT deve ser um número decimal de 1 a 65535.")
    return ConfigMCP(porta=int(porta), chave=bytes.fromhex(segredo))


def inicializar(diretorio: Path | None = None) -> tuple[ConfigMCP, Dados]:
    config = configurar()
    if diretorio is None:
        diretorio = Path(__file__).resolve().parent.parent / "dados"
    return config, carregar_dados(diretorio)


def registrar(evento: str, **campos: object) -> None:
    print(json.dumps({"evento": evento, **campos}, ensure_ascii=False), file=sys.stderr)


def main() -> int:
    try:
        config, dados = inicializar()
    except ValueError as erro:
        registrar("erro", mensagem=str(erro))
        return 1
    import uvicorn

    class ServidorHTTP(uvicorn.Server):
        async def startup(self, sockets: list[socket] | None = None) -> None:
            await super().startup(sockets)
            if self.started:
                registrar("pronto", porta=config.porta, endpoint=config.endpoint)

    from consultas import registrar_consultas
    from mrtr import criar_mrtr
    from reservas import registrar_reservas
    from transporte import Registro, criar_app

    registro = Registro()
    registrar_consultas(registro, dados)
    ao_conflitar, ao_retomar = criar_mrtr(dados)
    registrar_reservas(
        registro, dados, ao_conflitar=ao_conflitar, ao_retomar=ao_retomar
    )
    app = criar_app(config, registro, registrar)
    # O SDK pode emitir diagnósticos com parâmetros de entrada. Usar só os eventos JSON.
    logging.getLogger("mcp").setLevel(logging.CRITICAL)
    servidor = ServidorHTTP(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=config.porta,
            lifespan="on",
            ws="none",
            access_log=False,
            log_config=None,
            log_level="critical",
        )
    )
    try:
        servidor.run()
    except (OSError, SystemExit):
        registrar(
            "erro", mensagem="Falha ao iniciar o servidor MCP.", porta=config.porta
        )
        return 1
    if not servidor.started:
        registrar("erro", mensagem="Falha na inicialização do aplicativo MCP.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
