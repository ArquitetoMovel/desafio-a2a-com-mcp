"""Inicialização do servidor MCP da Central de Salas."""

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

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
        config, _dados = inicializar()
    except ValueError as erro:
        registrar("erro", mensagem=str(erro))
        return 1
    registrar("pronto", porta=config.porta, endpoint=config.endpoint)
    return 0


if __name__ == "__main__":
    sys.exit(main())
