"""Catálogo, agenda em memória e política de uso do servidor MCP."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Dados:
    salas: list[dict]
    reservas: list[dict]
    politica: str
    versao: str
    _ultimo_id: int = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._ultimo_id = max(
            (int(reserva["id"].removeprefix("res-")) for reserva in self.reservas),
            default=0,
        )

    def proximo_id(self) -> str:
        self._ultimo_id += 1
        return f"res-{self._ultimo_id:04d}"


def _ler(caminho: Path) -> str:
    try:
        return caminho.read_bytes().decode("utf-8")
    except OSError as erro:
        raise ValueError(f"{caminho}: erro de leitura ({erro.strerror})") from erro
    except UnicodeDecodeError as erro:
        raise ValueError(f"{caminho}: UTF-8 inválido na posição {erro.start}") from erro


def _ler_lista(caminho: Path, campos: set[str]) -> list[dict]:
    try:
        itens = json.loads(_ler(caminho))
    except json.JSONDecodeError as erro:
        raise ValueError(f"{caminho}: JSON inválido ({erro})") from erro
    if not isinstance(itens, list) or not all(
        isinstance(item, dict) and campos.issubset(item) for item in itens
    ):
        raise ValueError(f"{caminho}: esperada uma lista JSON de registros completos")
    return itens


def carregar_dados(diretorio: Path) -> Dados:
    salas = _ler_lista(
        diretorio / "salas.json", {"id", "nome", "capacidade", "recursos"}
    )
    agenda = diretorio / "reservas.json"
    reservas = _ler_lista(agenda, {"id", "sala", "inicio", "fim", "responsavel"})
    for reserva in reservas:
        if not isinstance(reserva["id"], str) or not re.fullmatch(
            r"res-[0-9]+", reserva["id"]
        ):
            raise ValueError(f"{agenda}: ID de reserva inválido")

    caminho = diretorio / "politica-de-uso.md"
    politica = _ler(caminho)
    rotulo, _, versao = politica.partition("\n")[0].partition(":")
    if rotulo != "versao" or not versao.strip():
        raise ValueError(f"{caminho}: primeira linha sem versão (versao:)")
    return Dados(salas, reservas, politica, versao.strip())
