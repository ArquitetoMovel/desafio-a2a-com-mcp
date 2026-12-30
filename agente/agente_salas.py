"""Configuração pública e inicialização do agente da Central de Salas."""

import json
import os
import re
import sys
from dataclasses import dataclass
from socket import socket


@dataclass(frozen=True)
class ConfigAgente:
    porta: int
    mcp_url: str
    endpoint: str = "/a2a"

    @property
    def url_base(self) -> str:
        return f"http://127.0.0.1:{self.porta}"

    @property
    def url_card(self) -> str:
        return f"{self.url_base}/.well-known/agent-card.json"

    @property
    def url_a2a(self) -> str:
        return self.url_base + self.endpoint


def configurar() -> ConfigAgente:
    porta = os.getenv("AGENTE_PORT", "7300").lstrip("0")
    if not re.fullmatch(r"[0-9]{1,5}", porta) or not 1 <= int(porta) <= 65535:
        raise ValueError("AGENTE_PORT deve ser um número decimal de 1 a 65535.")
    return ConfigAgente(
        porta=int(porta), mcp_url=os.getenv("MCP_URL", "http://127.0.0.1:7301/mcp")
    )


def registrar(evento: str, **campos: object) -> None:
    print(json.dumps({"evento": evento, **campos}, ensure_ascii=False), file=sys.stderr)


def main() -> int:
    try:
        config = configurar()
    except ValueError as erro:
        registrar("erro", mensagem=str(erro))
        return 1
    import uvicorn
    from a2a import criar_app
    from host_mcp import HostMCP
    from tarefas import Tarefas

    class ServidorHTTP(uvicorn.Server):
        async def startup(self, sockets: list[socket] | None = None) -> None:
            await super().startup(sockets)
            if self.started:
                registrar("pronto", porta=config.porta, endpoint=config.endpoint)

    app = criar_app(config, Tarefas(HostMCP(config.mcp_url)))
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
        registrar("erro", mensagem="Falha ao iniciar o agente A2A.", porta=config.porta)
        return 1
    if not servidor.started:
        registrar("erro", mensagem="Falha na inicialização do aplicativo A2A.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
