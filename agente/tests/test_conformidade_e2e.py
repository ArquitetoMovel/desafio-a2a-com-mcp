"""F09, TC01–TC04 e TC06–TC11. Conformidade End-to-End, 13 passos e auditorias."""

from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx2

try:
    from test_fundacao import AGENTE, MCP, servidor
except ModuleNotFoundError:
    from tests.test_fundacao import AGENTE, MCP, servidor

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None

RAIZ = AGENTE.parent
WIRE = RAIZ / "exemplos" / "wire"
COMMIT_STARTER = "263f17e202fd861d14aa7a5e6a539d13a62857c3"
POLITICA_ESPERADA = "2026-11-01"
LINHA_GARAGEM = "alternativas: sala-fusca, sala-mirante"
LINHA_FUSCA = "alternativas: sala-garagem, sala-mirante"
ERRO_SALA_INEXISTENTE = "Sala inexistente: sala-inexistente"
ERRO_RETOMADA_REJEITADA = "MCP -32602: Parâmetros inválidos ou retomada rejeitada."
RESUMO_VALIDADOR = "resumo: 36 passaram, 0 falharam, de 36 verificacoes"
HEX_SEGREDO_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64,}(?![0-9a-fA-F])")

SECOES_README = (
    "## Como rodar",
    "## Onde a ponte acontece",
    "## Decisões técnicas",
    "## Saída do validador",
)

SIMBOLOS_PONTE = (
    ("agente/host_mcp.py", "HostMCP._rodada"),
    ("agente/host_mcp.py", "_pausar"),
    ("agente/host_mcp.py", "HostMCP.retomar"),
    ("agente/host_mcp.py", "_post"),
    ("agente/tarefas.py", "Tarefas.enviar"),
    ("agente/tarefas.py", "Tarefas._pausar"),
    ("agente/tarefas.py", "Tarefas._pausas"),
)

PACOTES_LLM_PROIBIDOS = frozenset(
    {
        "openai",
        "anthropic",
        "google-genai",
        "google-generativeai",
        "langchain",
        "langchain-core",
        "llamaindex",
        "llama-index",
        "litellm",
        "ollama",
        "cohere",
        "mistralai",
        "groq",
        "boto3",
        "bedrock",
        "vertexai",
        "transformers",
        "vllm",
    }
)

MODULOS_SERVIDOR_PROIBIDOS = frozenset(
    {"servidor", "transporte", "dominio", "consultas", "reservas", "mrtr"}
)


def _normalizar_pacote(nome: str) -> str:
    return re.sub(r"[-_.]+", "-", nome.strip().lower())


def _extrair_secoes_h2(texto: str) -> tuple[list[str], dict[str, str]]:
    """Extrai os títulos H2 fora de blocos de código e o corpo de cada seção."""
    linhas = texto.splitlines()
    em_bloco = False
    cabecalhos: list[tuple[str, int]] = []
    for indice, linha in enumerate(linhas):
        if linha.lstrip().startswith("```"):
            em_bloco = not em_bloco
            continue
        if not em_bloco and re.match(r"^##\s+\S", linha):
            cabecalhos.append((linha.strip(), indice))

    ordem = [titulo for titulo, _ in cabecalhos]
    secoes: dict[str, str] = {}
    for pos, (titulo, inicio) in enumerate(cabecalhos):
        fim = cabecalhos[pos + 1][1] if pos + 1 < len(cabecalhos) else len(linhas)
        secoes[titulo] = "\n".join(linhas[inicio + 1 : fim])
    return ordem, secoes


def _extrair_blocos_codigo(texto: str) -> list[str]:
    """Retorna o conteúdo de todos os blocos cercados por ``` no trecho."""
    blocos: list[str] = []
    atual: list[str] | None = None
    for linha in texto.splitlines():
        if linha.lstrip().startswith("```"):
            if atual is None:
                atual = []
            else:
                blocos.append("\n".join(atual))
                atual = None
        elif atual is not None:
            atual.append(linha)
    return blocos


def _simbolo_existe_no_arquivo(arquivo: Path, simbolo: str) -> bool:
    """Confere via AST se uma função, método ou atributo existe no arquivo Python."""
    if not arquivo.is_file():
        return False
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
    if "." not in simbolo:
        for no in arvore.body:
            if (
                isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and no.name == simbolo
            ):
                return True
        return False

    classe_alvo, membro = simbolo.split(".", 1)
    for no in arvore.body:
        if not isinstance(no, ast.ClassDef) or no.name != classe_alvo:
            continue
        for item in no.body:
            if (
                isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and item.name == membro
            ):
                return True
            if (
                isinstance(item, ast.AnnAssign)
                and isinstance(item.target, ast.Name)
                and item.target.id == membro
            ):
                return True
            if isinstance(item, ast.Assign):
                for alvo in item.targets:
                    if isinstance(alvo, ast.Name) and alvo.id == membro:
                        return True
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for sub in ast.walk(item):
                    if (
                        isinstance(sub, ast.Attribute)
                        and isinstance(sub.value, ast.Name)
                        and sub.value.id == "self"
                        and sub.attr == membro
                    ):
                        return True
    return False


def auditar_readme(texto: str, raiz: Path) -> list[str]:
    """Audita o README.md de entrega conforme F09 (§5.1) e retorna violações."""
    violacoes: list[str] = []
    ordem, secoes = _extrair_secoes_h2(texto)

    ausentes = [secao for secao in SECOES_README if secao not in secoes]
    for secao in ausentes:
        violacoes.append(f"Seção obrigatória ausente: {secao}")

    if not ausentes:
        posicoes = [ordem.index(secao) for secao in SECOES_README]
        if posicoes != sorted(posicoes):
            violacoes.append(
                "Seções obrigatórias fora da ordem esperada: "
                + " -> ".join(SECOES_README)
            )

    if "## Como rodar" in secoes:
        como_rodar = secoes["## Como rodar"]
        for obrigatorio in (
            "secrets.token_hex(32)",
            "7301",
            "7300",
            "REQUEST_STATE_SECRET",
            "validador/validar.py",
        ):
            if obrigatorio not in como_rodar:
                violacoes.append(
                    f"Seção '## Como rodar' não referencia '{obrigatorio}'"
                )

    if "## Onde a ponte acontece" in secoes:
        ponte = secoes["## Onde a ponte acontece"]
        for caminho_rel in ("agente/host_mcp.py", "agente/tarefas.py"):
            if caminho_rel not in ponte:
                violacoes.append(
                    f"Seção '## Onde a ponte acontece' não referencia '{caminho_rel}'"
                )
            elif not (raiz / caminho_rel).is_file():
                violacoes.append(
                    f"Arquivo referenciado na ponte não existe: '{caminho_rel}'"
                )

        for caminho_rel, simbolo in SIMBOLOS_PONTE:
            if simbolo == "_pausar":
                referenciado = bool(re.search(r"(?<!Tarefas\.)\b_pausar\b", ponte))
            elif simbolo == "_post":
                referenciado = bool(re.search(r"\b_post\b", ponte))
            else:
                referenciado = simbolo in ponte
            if not referenciado:
                violacoes.append(
                    f"Seção '## Onde a ponte acontece' não referencia '{simbolo}'"
                )
            if not _simbolo_existe_no_arquivo(raiz / caminho_rel, simbolo):
                violacoes.append(
                    f"Símbolo da ponte inexistente no repositório: "
                    f"{caminho_rel}::{simbolo}"
                )

    if "## Decisões técnicas" in secoes:
        decisoes = secoes["## Decisões técnicas"]
        if not re.search(r"(?<!\d)900(?!\d)", decisoes):
            violacoes.append(
                "Seção '## Decisões técnicas' não menciona validade de 900 segundos"
            )
        for termo in (
            "RequestStateSecurity",
            "RequestStateBoundary",
            "central-de-salas",
            "Tarefas._tarefas",
            "Tarefas._pausas",
            "A2A-Version",
            "result.task",
        ):
            if termo not in decisoes:
                violacoes.append(
                    f"Seção '## Decisões técnicas' não referencia '{termo}'"
                )
        if not re.search(r"\bresult\b(?!\.task)", decisoes):
            violacoes.append(
                "Seção '## Decisões técnicas' não referencia o envelope direto 'result'"
            )

    if "## Saída do validador" in secoes:
        blocos = _extrair_blocos_codigo(secoes["## Saída do validador"])
        if not blocos:
            violacoes.append(
                "Seção '## Saída do validador' sem bloco de código cercado"
            )
        else:
            conteudo = "\n".join(blocos)
            if not re.search(
                r"^trace-id desta execucao:\s+[0-9a-f]{32}\s*$",
                conteudo,
                re.MULTILINE,
            ):
                violacoes.append(
                    "Saída do validador sem linha 'trace-id desta execucao:' válida"
                )
            pass_nums = re.findall(r"^PASS (\d{2}) .+$", conteudo, re.MULTILINE)
            esperados = [f"{n:02d}" for n in range(1, 37)]
            if pass_nums != esperados:
                violacoes.append(
                    "Saída do validador não contém exatamente as 36 linhas "
                    f"PASS 01..PASS 36 (encontradas: {len(pass_nums)})"
                )
            if re.search(r"^FAIL\b", conteudo, re.MULTILINE):
                violacoes.append("Saída do validador contém linha FAIL")
            if not re.search(
                rf"^{re.escape(RESUMO_VALIDADOR)}\s*$", conteudo, re.MULTILINE
            ):
                violacoes.append(
                    f"Saída do validador sem resumo exato '{RESUMO_VALIDADOR}'"
                )

    if HEX_SEGREDO_RE.search(texto):
        violacoes.append(
            "README.md contém possível segredo literal hexadecimal (>= 64 chars) "
            "para REQUEST_STATE_SECRET"
        )

    return violacoes


def _extrair_nome_especificador(especificador: str) -> str | None:
    casamento = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", especificador)
    return _normalizar_pacote(casamento.group(1)) if casamento else None


def auditar_dependencias_pyproject(
    texto: str, origem: str = "pyproject.toml"
) -> list[str]:
    """Audita declarações de dependências em pyproject.toml contra pacotes LLM."""
    nomes: list[str] = []
    if tomllib is not None:
        dados = tomllib.loads(texto)
        projeto = dados.get("project") or {}
        for item in projeto.get("dependencies") or []:
            if isinstance(item, str) and (nome := _extrair_nome_especificador(item)):
                nomes.append(nome)
        for grupo in (projeto.get("optional-dependencies") or {}).values():
            for item in grupo or []:
                if isinstance(item, str) and (
                    nome := _extrair_nome_especificador(item)
                ):
                    nomes.append(nome)
        for grupo in (dados.get("dependency-groups") or {}).values():
            for item in grupo or []:
                if isinstance(item, str) and (
                    nome := _extrair_nome_especificador(item)
                ):
                    nomes.append(nome)
    else:
        for bloco in re.findall(r"\[([^\]]*)\]", texto, re.DOTALL):
            for literal in re.findall(r'["\']([^"\']+)["\']', bloco):
                if nome := _extrair_nome_especificador(literal):
                    nomes.append(nome)

    return [
        f"{origem}: dependência de LLM proibida detectada: {nome}"
        for nome in sorted(set(nomes))
        if nome in PACOTES_LLM_PROIBIDOS
    ]


def auditar_dependencias_uv_lock(texto: str, origem: str = "uv.lock") -> list[str]:
    """Audita pacotes resolvidos em uv.lock contra pacotes de LLM proibidos."""
    nomes: set[str] = set()
    if tomllib is not None:
        dados = tomllib.loads(texto)
        for pacote in dados.get("package") or []:
            if isinstance(pacote, dict):
                if isinstance(pacote.get("name"), str):
                    nomes.add(_normalizar_pacote(pacote["name"]))
                for dep in pacote.get("dependencies") or []:
                    if isinstance(dep, dict) and isinstance(dep.get("name"), str):
                        nomes.add(_normalizar_pacote(dep["name"]))
    else:
        for literal in re.findall(r'\bname\s*=\s*"([^"]+)"', texto):
            nomes.add(_normalizar_pacote(literal))

    return [
        f"{origem}: pacote de LLM proibido detectado no lockfile: {nome}"
        for nome in sorted(nomes)
        if nome in PACOTES_LLM_PROIBIDOS
    ]


def auditar_imports_agente(codigo: str, origem: str = "<mem>") -> list[str]:
    """Audita via AST que um módulo do agente não importa módulos do servidor MCP."""
    arvore = ast.parse(codigo, filename=origem)
    violacoes: list[str] = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for alias in no.names:
                partes = alias.name.split(".")
                if (
                    partes[0] in MODULOS_SERVIDOR_PROIBIDOS
                    or "servidor_mcp" in partes
                    or any(parte in MODULOS_SERVIDOR_PROIBIDOS for parte in partes)
                ):
                    violacoes.append(
                        f"{origem}:{no.lineno}: import proibido do servidor MCP: "
                        f"{alias.name}"
                    )
        elif isinstance(no, ast.ImportFrom):
            modulo = no.module or ""
            partes = [p for p in modulo.split(".") if p]
            if partes and (
                partes[0] in MODULOS_SERVIDOR_PROIBIDOS
                or "servidor_mcp" in partes
                or any(parte in MODULOS_SERVIDOR_PROIBIDOS for parte in partes)
            ):
                violacoes.append(
                    f"{origem}:{no.lineno}: from-import proibido do servidor MCP: "
                    f"{modulo}"
                )
        elif isinstance(no, ast.Call):
            func = no.func
            eh_import_module = (
                isinstance(func, ast.Attribute) and func.attr == "import_module"
            ) or (isinstance(func, ast.Name) and func.id == "import_module")
            if (
                eh_import_module
                and no.args
                and isinstance(no.args[0], ast.Constant)
                and isinstance(no.args[0].value, str)
            ):
                alvo = no.args[0].value
                partes = alvo.split(".")
                if partes[0] in MODULOS_SERVIDOR_PROIBIDOS or "servidor_mcp" in partes:
                    violacoes.append(
                        f"{origem}:{no.lineno}: import dinâmico proibido do servidor "
                        f"MCP: {alvo}"
                    )
    return violacoes


def auditar_segredos_codigo(codigo: str, origem: str = "<mem>") -> list[str]:
    """Audita código Python de produção contra segredos hardcoded ou literais >= 64 hex."""
    violacoes: list[str] = []
    if HEX_SEGREDO_RE.search(codigo):
        violacoes.append(
            f"{origem}: literal hexadecimal de 64+ caracteres detectado no código"
        )

    arvore = ast.parse(codigo, filename=origem)
    for no in ast.walk(arvore):
        if isinstance(no, ast.Assign):
            eh_constante_segredo = False
            for alvo in no.targets:
                if (
                    isinstance(alvo, ast.Name) and alvo.id == "REQUEST_STATE_SECRET"
                ) or (
                    isinstance(alvo, ast.Subscript)
                    and isinstance(alvo.slice, ast.Constant)
                    and alvo.slice.value == "REQUEST_STATE_SECRET"
                ):
                    eh_constante_segredo = True
            if (
                eh_constante_segredo
                and isinstance(no.value, ast.Constant)
                and isinstance(no.value.value, str)
                and no.value.value.strip()
            ):
                violacoes.append(
                    f"{origem}:{no.lineno}: atribuição literal de "
                    "REQUEST_STATE_SECRET detectada"
                )
        elif isinstance(no, ast.Call):
            eh_leitura_env = (
                isinstance(no.func, ast.Attribute)
                and no.func.attr in ("getenv", "get", "setdefault")
            ) or (isinstance(no.func, ast.Name) and no.func.id == "getenv")
            if (
                eh_leitura_env
                and no.args
                and isinstance(no.args[0], ast.Constant)
                and no.args[0].value == "REQUEST_STATE_SECRET"
            ):
                padrao = None
                if len(no.args) >= 2:
                    padrao = no.args[1]
                else:
                    for kw in no.keywords:
                        if kw.arg == "default":
                            padrao = kw.value
                if (
                    isinstance(padrao, ast.Constant)
                    and isinstance(padrao.value, str)
                    and padrao.value.strip()
                ):
                    violacoes.append(
                        f"{origem}:{no.lineno}: valor padrão literal para "
                        "REQUEST_STATE_SECRET detectado"
                    )
    return violacoes


def _porta_livre() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _carregar_exemplo(numero: str) -> dict:
    (arquivo,) = WIRE.glob(f"{numero}-*.json")
    return json.loads(arquivo.read_text(encoding="utf-8"))


def _adulterar_um_caractere(token: str) -> str:
    indice = len(token) // 2
    substituto = "B" if token[indice] == "A" else "A"
    return token[:indice] + substituto + token[indice + 1 :]


@contextmanager
def _capturar_logs():
    """Captura stdout e stderr brutos dos subprocessos iniciados via servidor(...)."""
    brutos: list[bytes] = []
    original = asyncio.create_subprocess_exec

    async def iniciar(*args, **kwargs):
        processo = await original(*args, **kwargs)
        if (
            len(args) >= 3
            and args[1] == "-m"
            and args[2] in ("servidor", "agente_salas")
        ):
            comunicar = processo.communicate

            async def comunicar_e_guardar():
                saidas = await comunicar()
                brutos.extend(saidas)
                return saidas

            processo.communicate = comunicar_e_guardar
        return processo

    with patch.object(asyncio, "create_subprocess_exec", iniciar):
        yield brutos


def _readme_sintetico_valido() -> str:
    linhas_pass = "\n".join(f"PASS {n:02d} verificacao {n:02d}" for n in range(1, 37))
    trace_sintetico = "0123456789abcdef0123456789abcdef"
    return f"""# A Ponte — Central de Salas

## Como rodar

Gere `REQUEST_STATE_SECRET` com `python3 -c 'import secrets; print(secrets.token_hex(32))'`.
Suba o servidor MCP na porta `7301` e o agente A2A na porta `7300`.
Execute `python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301`.

## Onde a ponte acontece

Em `agente/host_mcp.py`, `HostMCP._rodada` converte `input_required` em pausa por
`_pausar`, e `HostMCP.retomar` reenvia o token opaco em `_post` com novo `id`.
Em `agente/tarefas.py`, `Tarefas.enviar` e `Tarefas._pausar` registram o estado
privado em `Tarefas._pausas`.

## Decisões técnicas

- Proteção com `RequestStateBoundary` e `RequestStateSecurity`, audience
  `central-de-salas` e validade explícita de `900` segundos.
- Armazenamento em memória em `Tarefas._tarefas` e `Tarefas._pausas`.
- Cabeçalho `A2A-Version` opcional para compatibilidade; `SendMessage` devolve
  `result.task` e `GetTask` devolve a Task diretamente em `result`.

## Saída do validador

```text
trace-id desta execucao: {trace_sintetico}
procure esse valor no stderr do servidor MCP para conferir a propagacao do traceparent.

{linhas_pass}

{RESUMO_VALIDADOR}
```
"""


class TestAuditoriaEntrega(TestCase):
    def test_auditoria_readme_obrigatorio(self):
        base = _readme_sintetico_valido()
        self.assertEqual(auditar_readme(base, RAIZ), [])

        # TC02 (a): omite seção obrigatória '## Onde a ponte acontece'
        sem_ponte = re.sub(
            r"## Onde a ponte acontece.*?(?=## Decisões técnicas)",
            "",
            base,
            flags=re.DOTALL,
        )
        violacoes_sem_ponte = auditar_readme(sem_ponte, RAIZ)
        self.assertTrue(violacoes_sem_ponte)
        self.assertTrue(
            any("## Onde a ponte acontece" in v for v in violacoes_sem_ponte),
            violacoes_sem_ponte,
        )

        # TC02 (b): expõe literal hexadecimal de 64 chars em REQUEST_STATE_SECRET
        com_segredo = base.replace(
            "REQUEST_STATE_SECRET",
            f"REQUEST_STATE_SECRET={'ab' * 32}",
            1,
        )
        violacoes_segredo = auditar_readme(com_segredo, RAIZ)
        self.assertTrue(violacoes_segredo)
        self.assertTrue(
            any("segredo" in v.lower() for v in violacoes_segredo),
            violacoes_segredo,
        )

        # TC02 (c): saída parcial (< 36 PASS) e com linha FAIL
        saida_parcial = base.replace(
            "PASS 35 verificacao 35\nPASS 36 verificacao 36",
            "FAIL 36 verificacao 36: falhou",
        )
        violacoes_parcial = auditar_readme(saida_parcial, RAIZ)
        self.assertTrue(violacoes_parcial)
        self.assertTrue(
            any("PASS 01..PASS 36" in v for v in violacoes_parcial),
            violacoes_parcial,
        )
        self.assertTrue(
            any("FAIL" in v for v in violacoes_parcial),
            violacoes_parcial,
        )

        # TC01: audita o README.md real na raiz do repositório
        readme_real = (RAIZ / "README.md").read_text(encoding="utf-8")
        self.assertEqual(auditar_readme(readme_real, RAIZ), [])

    def test_auditoria_seguranca_isolamento_e_sem_llm(self):
        # Repositório real: dependências em pyproject.toml e uv.lock
        for projeto in (MCP, AGENTE):
            pyproject = projeto / "pyproject.toml"
            uv_lock = projeto / "uv.lock"
            self.assertTrue(pyproject.is_file(), f"Ausente: {pyproject}")
            self.assertTrue(uv_lock.is_file(), f"Ausente: {uv_lock}")
            self.assertEqual(
                auditar_dependencias_pyproject(
                    pyproject.read_text(encoding="utf-8"), str(pyproject)
                ),
                [],
            )
            self.assertEqual(
                auditar_dependencias_uv_lock(
                    uv_lock.read_text(encoding="utf-8"), str(uv_lock)
                ),
                [],
            )

        # Repositório real: AST dos módulos de produção do agente (sem imports do MCP)
        modulos_agente = sorted(AGENTE.glob("*.py"))
        self.assertGreaterEqual(len(modulos_agente), 4)
        for arquivo in modulos_agente:
            self.assertEqual(
                auditar_imports_agente(
                    arquivo.read_text(encoding="utf-8"), str(arquivo)
                ),
                [],
            )

        # Repositório real: zero segredos hardcoded nos módulos de produção
        modulos_mcp = sorted(MCP.glob("*.py"))
        self.assertGreaterEqual(len(modulos_mcp), 6)
        for arquivo in (*modulos_mcp, *modulos_agente):
            self.assertEqual(
                auditar_segredos_codigo(
                    arquivo.read_text(encoding="utf-8"), str(arquivo)
                ),
                [],
            )

        # E05: amostras sintéticas violadoras devem ser detectadas
        violacoes_pyproject = auditar_dependencias_pyproject(
            '[project]\nname = "teste"\ndependencies = ["openai==1.50.0"]\n',
            "sintetico/pyproject.toml",
        )
        self.assertTrue(violacoes_pyproject)
        self.assertTrue(any("openai" in v for v in violacoes_pyproject))

        violacoes_lock = auditar_dependencias_uv_lock(
            '[[package]]\nname = "anthropic"\nversion = "0.40.0"\n',
            "sintetico/uv.lock",
        )
        self.assertTrue(violacoes_lock)
        self.assertTrue(any("anthropic" in v for v in violacoes_lock))

        violacoes_import = auditar_imports_agente(
            "from reservas import criar_reserva\nimport transporte\n",
            "sintetico/agente.py",
        )
        self.assertEqual(len(violacoes_import), 2)

        violacoes_segredo_hex = auditar_segredos_codigo(
            f'REQUEST_STATE_SECRET = "{"cd" * 32}"\n',
            "sintetico/servidor.py",
        )
        self.assertTrue(violacoes_segredo_hex)

        violacoes_segredo_default = auditar_segredos_codigo(
            'import os\nCHAVE = os.getenv("REQUEST_STATE_SECRET", "chave-padrao")\n',
            "sintetico/servidor.py",
        )
        self.assertTrue(violacoes_segredo_default)

    def test_integridade_starter_e_estrutura(self):
        env = os.environ.copy()
        diff = subprocess.run(
            [
                "git",
                "diff",
                "--exit-code",
                COMMIT_STARTER,
                "HEAD",
                "--",
                "dados/",
                "validador/",
                "exemplos/",
            ],
            cwd=RAIZ,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(
            diff.returncode,
            0,
            f"Alteração detectada nos diretórios protegidos:\n{diff.stdout}\n{diff.stderr}",
        )
        self.assertEqual(diff.stdout, "")

        status = subprocess.run(
            [
                "git",
                "status",
                "--porcelain",
                "--untracked-files=all",
                "--",
                "dados/",
                "validador/",
                "exemplos/",
            ],
            cwd=RAIZ,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertEqual(
            status.stdout,
            "",
            f"Arquivos modificados ou não rastreados nos diretórios protegidos:\n{status.stdout}",
        )

        for arquivo_rel in (
            "README.md",
            "dados/salas.json",
            "dados/reservas.json",
            "dados/politica-de-uso.md",
            "validador/validar.py",
        ):
            self.assertTrue(
                (RAIZ / arquivo_rel).is_file(),
                f"Arquivo obrigatório ausente: {arquivo_rel}",
            )
        for dir_rel in ("exemplos/wire", "servidor-mcp", "agente"):
            self.assertTrue(
                (RAIZ / dir_rel).is_dir(),
                f"Diretório obrigatório ausente: {dir_rel}",
            )
        self.assertEqual(len(list(WIRE.glob("*.json"))), 11)


class TestConformidadeE2E(IsolatedAsyncioTestCase):
    async def _post_a2a(
        self,
        cliente: httpx2.AsyncClient,
        corpo: dict,
        *,
        headers: dict[str, str] | None = None,
        erro_esperado: int | None = None,
        brutas: list[str] | None = None,
    ) -> dict:
        resposta = await cliente.post("/a2a", headers=headers, json=corpo)
        if brutas is not None:
            brutas.append(resposta.text)
        self.assertNotIn("requestState", resposta.text)
        self.assertEqual(resposta.status_code, 200)
        envelope = resposta.json()
        self.assertEqual(envelope["jsonrpc"], "2.0")
        self.assertEqual(envelope["id"], corpo["id"])
        if erro_esperado is not None:
            self.assertIn("error", envelope)
            self.assertEqual(envelope["error"]["code"], erro_esperado)
            return envelope["error"]
        self.assertIn("result", envelope)
        resultado = envelope["result"]
        if corpo["method"] == "SendMessage":
            self.assertEqual(set(resultado), {"task"})
            return resultado["task"]
        if corpo["method"] == "GetTask":
            self.assertNotIn("task", resultado)
            self.assertEqual(resultado["id"], corpo["params"]["id"])
            return resultado
        return resultado

    def _send_message_corpo(
        self,
        texto: str | None = None,
        *,
        task_id: str | None = None,
    ) -> dict:
        modelo = _carregar_exemplo("08" if task_id is None else "10")["request"]["body"]
        modelo["id"] = uuid4().hex
        mensagem = modelo["params"]["message"]
        mensagem["messageId"] = f"msg-{uuid4().hex}"
        if texto is not None:
            mensagem["parts"][0]["text"] = texto
        if task_id is not None:
            mensagem["taskId"] = task_id
        return modelo

    def _get_task_corpo(self, task_id: str) -> dict:
        modelo = _carregar_exemplo("09")["request"]["body"]
        modelo["id"] = uuid4().hex
        modelo["params"] = {"id": task_id}
        return modelo

    def _conferir_artifact_reserva(
        self,
        tarefa: dict,
        *,
        sala: str,
        inicio: str,
        fim: str,
        responsavel: str,
        politica: str = POLITICA_ESPERADA,
    ) -> dict:
        self.assertEqual(tarefa["status"]["state"], "TASK_STATE_COMPLETED")
        (artefato,) = tarefa["artifacts"]
        self.assertEqual(artefato["name"], "reserva")
        self.assertTrue(artefato["artifactId"])
        dados = json.loads(artefato["parts"][0]["text"])
        self.assertTrue(dados["reserva"])
        self.assertEqual(dados["sala"], sala)
        self.assertEqual(dados["inicio"], inicio)
        self.assertEqual(dados["fim"], fim)
        self.assertEqual(dados["responsavel"], responsavel)
        self.assertEqual(dados["politica"], politica)
        return dados

    async def _consultar_disponibilidade(
        self,
        url_mcp: str,
        sala: str,
        inicio: str,
        fim: str,
    ) -> dict:
        modelo = _carregar_exemplo("02")["request"]
        corpo = modelo["body"]
        corpo["id"] = f"disp-{uuid4().hex}"
        corpo["params"]["name"] = "consultar_disponibilidade"
        corpo["params"]["arguments"] = {"sala": sala, "inicio": inicio, "fim": fim}
        corpo["params"]["_meta"].pop("traceparent", None)
        headers = dict(modelo["headers"], **{"Mcp-Name": "consultar_disponibilidade"})
        async with httpx2.AsyncClient(trust_env=False) as cliente:
            resposta = await cliente.post(url_mcp + "/mcp", headers=headers, json=corpo)
        self.assertEqual(resposta.status_code, 200)
        resultado = resposta.json()["result"]
        self.assertEqual(resultado["resultType"], "complete")
        self.assertFalse(resultado["isError"])
        return resultado["structuredContent"]

    async def _executar_validador(
        self,
        python_exe: Path | str,
        script: Path,
        url_agente: str,
        url_mcp: str,
        cwd: Path,
    ) -> tuple[int, str, str]:
        processo = await asyncio.create_subprocess_exec(
            str(python_exe),
            str(script),
            "--agente",
            url_agente,
            "--mcp",
            url_mcp,
            cwd=cwd,
            env=os.environ.copy(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await asyncio.wait_for(processo.communicate(), timeout=60)
        return (
            processo.returncode,
            stdout_b.decode("utf-8"),
            stderr_b.decode("utf-8"),
        )

    def _validar_saida_36_pass(self, codigo: int, stdout: str, stderr: str) -> str:
        self.assertEqual(
            codigo, 0, f"Validador falhou (exit={codigo}):\n{stdout}\n{stderr}"
        )
        self.assertEqual(stderr, "")
        linhas = stdout.splitlines()
        self.assertTrue(linhas, "Saída do validador vazia")
        casamento = re.fullmatch(r"trace-id desta execucao: ([0-9a-f]{32})", linhas[0])
        self.assertIsNotNone(casamento, f"Linha inicial inesperada: {linhas[0]}")
        pass_nums = re.findall(r"^PASS (\d{2}) .+$", stdout, re.MULTILINE)
        self.assertEqual(pass_nums, [f"{n:02d}" for n in range(1, 37)], stdout)
        self.assertIsNone(re.search(r"^FAIL\b", stdout, re.MULTILINE), stdout)
        self.assertIn(RESUMO_VALIDADOR, stdout)
        return casamento.group(1)

    async def test_isolamento_f06_descoberta_trace_e_ids(self):
        trace_id = secrets.token_hex(16)
        traceparent = f"00-{trace_id}-{secrets.token_hex(8)}-01"

        async with (
            servidor(self, MCP) as (url_mcp, chamadas_mcp),
            servidor(self, AGENTE, MCP_URL=url_mcp + "/mcp") as (url_agente, _),
            httpx2.AsyncClient(base_url=url_agente, trust_env=False) as cliente,
        ):
            pausa = await self._post_a2a(
                cliente,
                self._send_message_corpo(),
                headers={"traceparent": traceparent},
            )
            self.assertEqual(pausa["status"]["state"], "TASK_STATE_INPUT_REQUIRED")
            self.assertEqual(
                pausa["status"]["message"]["parts"], [{"text": LINHA_GARAGEM}]
            )

            # Retoma deliberadamente sem reenviar o header traceparent
            concluida = await self._post_a2a(
                cliente,
                self._send_message_corpo("escolha=sala-fusca", task_id=pausa["id"]),
            )
            self._conferir_artifact_reserva(
                concluida,
                sala="sala-fusca",
                inicio="2026-11-03T14:00:00-03:00",
                fim="2026-11-03T15:00:00-03:00",
                responsavel="Marty",
            )

        self.assertEqual(
            [c["method"] for c in chamadas_mcp],
            ["tools/list", "resources/read", "tools/call", "tools/call"],
        )
        for chamada in chamadas_mcp:
            self.assertEqual(chamada.get("traceparent"), traceparent)
            self.assertEqual(chamada["traceparent"].split("-")[1], trace_id)
        self.assertEqual(len({c["id"] for c in chamadas_mcp}), 4)

    async def test_passos_7_a_10_avaliador(self):
        porta_mcp = _porta_livre()
        chave_fixa = secrets.token_hex(32)
        inicio = "2026-11-03T14:00:00-03:00"
        fim = "2026-11-03T15:00:00-03:00"

        async with (
            servidor(self, AGENTE, MCP_URL=f"http://127.0.0.1:{porta_mcp}/mcp") as (
                url_agente,
                _,
            ),
            httpx2.AsyncClient(base_url=url_agente, trust_env=False) as cliente,
        ):
            # MCP 1 (agenda inicial restaurada antes do passo 7)
            async with servidor(
                self, MCP, porta=porta_mcp, REQUEST_STATE_SECRET=chave_fixa
            ):
                # Passo 7: SendMessage baseado no exemplo 08
                pausa_7 = await self._post_a2a(cliente, self._send_message_corpo())
                self.assertEqual(
                    pausa_7["status"]["state"], "TASK_STATE_INPUT_REQUIRED"
                )
                self.assertEqual(
                    pausa_7["status"]["message"]["parts"], [{"text": LINHA_GARAGEM}]
                )
                self.assertEqual(pausa_7["artifacts"], [])

                # Passo 8: continuação escolhendo sala-mirante e conferência via GetTask
                concluida_8 = await self._post_a2a(
                    cliente,
                    self._send_message_corpo(
                        "escolha=sala-mirante", task_id=pausa_7["id"]
                    ),
                )
                self.assertEqual(concluida_8["id"], pausa_7["id"])
                self.assertEqual(concluida_8["contextId"], pausa_7["contextId"])
                self._conferir_artifact_reserva(
                    concluida_8,
                    sala="sala-mirante",
                    inicio=inicio,
                    fim=fim,
                    responsavel="Marty",
                )

                obtida_8 = await self._post_a2a(
                    cliente, self._get_task_corpo(pausa_7["id"])
                )
                self.assertEqual(obtida_8["id"], pausa_7["id"])
                self.assertEqual(obtida_8["contextId"], pausa_7["contextId"])
                self._conferir_artifact_reserva(
                    obtida_8,
                    sala="sala-mirante",
                    inicio=inicio,
                    fim=fim,
                    responsavel="Marty",
                )

            # MCP 2 (reiniciado na mesma porta para restaurar a agenda antes do passo 9)
            async with servidor(
                self, MCP, porta=porta_mcp, REQUEST_STATE_SECRET=chave_fixa
            ) as (url_mcp_2, _):
                # Passo 9: repete o passo 7 e recusa a alternativa
                pausa_9 = await self._post_a2a(cliente, self._send_message_corpo())
                self.assertEqual(
                    pausa_9["status"]["state"], "TASK_STATE_INPUT_REQUIRED"
                )
                self.assertEqual(
                    pausa_9["status"]["message"]["parts"], [{"text": LINHA_GARAGEM}]
                )

                cancelada_9 = await self._post_a2a(
                    cliente,
                    self._send_message_corpo("escolha=recusar", task_id=pausa_9["id"]),
                )
                self.assertEqual(cancelada_9["status"]["state"], "TASK_STATE_CANCELED")
                self.assertEqual(cancelada_9["artifacts"], [])
                obtida_9 = await self._post_a2a(
                    cliente, self._get_task_corpo(pausa_9["id"])
                )
                self.assertEqual(obtida_9["status"]["state"], "TASK_STATE_CANCELED")

                for sala in ("sala-fusca", "sala-mirante"):
                    disp = await self._consultar_disponibilidade(
                        url_mcp_2, sala, inicio, fim
                    )
                    self.assertEqual(
                        disp, {"sala": sala, "livre": True, "conflitos": []}
                    )

                # Passo 10: sala inexistente termina em TASK_STATE_FAILED com mensagem exata
                falha_10 = await self._post_a2a(
                    cliente,
                    self._send_message_corpo(
                        f"reservar sala=sala-inexistente inicio={inicio} "
                        f"fim={fim} responsavel=Marty"
                    ),
                )
                self.assertEqual(falha_10["status"]["state"], "TASK_STATE_FAILED")
                self.assertEqual(
                    falha_10["status"]["message"]["parts"],
                    [{"text": ERRO_SALA_INEXISTENTE}],
                )
                self.assertEqual(
                    falha_10["history"][-1]["parts"],
                    [{"text": ERRO_SALA_INEXISTENTE}],
                )
                self.assertEqual(falha_10["artifacts"], [])

                obtida_10 = await self._post_a2a(
                    cliente, self._get_task_corpo(falha_10["id"])
                )
                self.assertEqual(obtida_10["status"]["state"], "TASK_STATE_FAILED")
                self.assertEqual(
                    obtida_10["status"]["message"]["parts"],
                    [{"text": ERRO_SALA_INEXISTENTE}],
                )
                self.assertEqual(
                    obtida_10["history"][-1]["parts"],
                    [{"text": ERRO_SALA_INEXISTENTE}],
                )

    async def test_passos_11_a_13_mcp_direto(self):
        porta_mcp = _porta_livre()
        chave_fixa = secrets.token_hex(32)
        inicio = "2026-11-03T14:00:00-03:00"
        fim = "2026-11-03T15:00:00-03:00"

        def montar_conflito(rpc_id: str) -> tuple[dict, dict]:
            modelo = _carregar_exemplo("03")["request"]
            corpo = modelo["body"]
            corpo["id"] = rpc_id
            return modelo["headers"], corpo

        def montar_retry(
            rpc_id: str, chave: str, sala_escolhida: str, token: str
        ) -> tuple[dict, dict]:
            headers, corpo = montar_conflito(rpc_id)
            corpo["params"]["inputResponses"] = {
                chave: {"action": "accept", "content": {"sala": sala_escolhida}}
            }
            corpo["params"]["requestState"] = token
            return headers, corpo

        async with httpx2.AsyncClient(trust_env=False) as cliente:
            # MCP 1: passo 11 + captura do token intacto para o passo 12
            async with servidor(
                self, MCP, porta=porta_mcp, REQUEST_STATE_SECRET=chave_fixa
            ) as (url_mcp, _):
                headers, corpo = montar_conflito("passo-11-pausa")
                resp_pausa = await cliente.post(
                    url_mcp + "/mcp", headers=headers, json=corpo
                )
                self.assertEqual(resp_pausa.status_code, 200)
                resultado = resp_pausa.json()["result"]
                self.assertEqual(resultado["resultType"], "input_required")
                (chave_11,) = resultado["inputRequests"].keys()
                token_11 = resultado["requestState"]

                adulterado = _adulterar_um_caractere(token_11)
                self.assertEqual(sum(a != b for a, b in zip(token_11, adulterado)), 1)
                headers_retry, corpo_retry = montar_retry(
                    "passo-11-retry", chave_11, "sala-fusca", adulterado
                )
                resp_adulterado = await cliente.post(
                    url_mcp + "/mcp", headers=headers_retry, json=corpo_retry
                )
                self.assertEqual(resp_adulterado.status_code, 400)
                self.assertEqual(resp_adulterado.json()["error"]["code"], -32602)

                disp_fusca = await self._consultar_disponibilidade(
                    url_mcp, "sala-fusca", inicio, fim
                )
                self.assertEqual(
                    disp_fusca, {"sala": "sala-fusca", "livre": True, "conflitos": []}
                )

                # Obtém novo requestState intacto antes de reiniciar o MCP (passo 12)
                id_pausa_12 = "passo-12-pausa"
                headers_12, corpo_12 = montar_conflito(id_pausa_12)
                resp_12 = await cliente.post(
                    url_mcp + "/mcp", headers=headers_12, json=corpo_12
                )
                self.assertEqual(resp_12.status_code, 200)
                res_12 = resp_12.json()["result"]
                self.assertEqual(res_12["resultType"], "input_required")
                (chave_12,) = res_12["inputRequests"].keys()
                token_12 = res_12["requestState"]

            # MCP 2: reiniciado na mesma porta com a mesma chave (passo 12 direto)
            async with servidor(
                self, MCP, porta=porta_mcp, REQUEST_STATE_SECRET=chave_fixa
            ) as (url_mcp, _):
                id_retomada_12 = "passo-12-retomada"
                self.assertNotEqual(id_retomada_12, id_pausa_12)
                headers_ret, corpo_ret = montar_retry(
                    id_retomada_12, chave_12, "sala-mirante", token_12
                )
                resp_ret = await cliente.post(
                    url_mcp + "/mcp", headers=headers_ret, json=corpo_ret
                )
                self.assertEqual(resp_ret.status_code, 200)
                res_ret = resp_ret.json()["result"]
                self.assertEqual(res_ret["resultType"], "complete")
                self.assertFalse(res_ret["isError"])
                dados = res_ret["structuredContent"]
                self.assertTrue(dados["reservado"])
                self.assertEqual(dados["sala"], "sala-mirante")
                self.assertEqual(dados["politica"], POLITICA_ESPERADA)

                disp_mirante = await self._consultar_disponibilidade(
                    url_mcp, "sala-mirante", inicio, fim
                )
                self.assertFalse(disp_mirante["livre"])
                self.assertEqual(len(disp_mirante["conflitos"]), 1)
                self.assertEqual(disp_mirante["conflitos"][0]["responsavel"], "Marty")

            # MCP 3: agenda restaurada para o passo 13 (conflito sem elicitation.form)
            async with servidor(
                self, MCP, porta=porta_mcp, REQUEST_STATE_SECRET=chave_fixa
            ) as (url_mcp, _):
                modelo_06 = _carregar_exemplo("06")["request"]
                corpo_13 = modelo_06["body"]
                corpo_13["id"] = "passo-13-sem-elicitation"
                self.assertEqual(
                    corpo_13["params"]["_meta"][
                        "io.modelcontextprotocol/clientCapabilities"
                    ],
                    {},
                )
                resp_13 = await cliente.post(
                    url_mcp + "/mcp", headers=modelo_06["headers"], json=corpo_13
                )
                self.assertEqual(resp_13.status_code, 400)
                erro_13 = resp_13.json()["error"]
                self.assertEqual(erro_13["code"], -32021)
                self.assertEqual(
                    erro_13["data"]["requiredCapabilities"],
                    {"elicitation": {"form": {}}},
                )

    async def test_reinicio_mcp_via_a2a_e_chave_divergente(self):
        porta_mcp = _porta_livre()
        chave_k1 = secrets.token_hex(32)
        chave_k2 = secrets.token_hex(32)
        while chave_k2 == chave_k1:
            chave_k2 = secrets.token_hex(32)

        inicio_14 = "2026-11-03T14:00:00-03:00"
        fim_14 = "2026-11-03T15:00:00-03:00"
        inicio_16 = "2026-11-03T16:00:00-03:00"
        fim_16 = "2026-11-03T17:00:00-03:00"
        respostas_a2a: list[str] = []

        with _capturar_logs() as logs_brutos:
            # Agente permanece vivo durante todas as reinicializações do MCP
            async with (
                servidor(self, AGENTE, MCP_URL=f"http://127.0.0.1:{porta_mcp}/mcp") as (
                    url_agente,
                    _,
                ),
                httpx2.AsyncClient(base_url=url_agente, trust_env=False) as cliente,
            ):
                # (a) Caminho principal (F05 + F08 -> F09): pausa no MCP 1 com chave K1
                async with servidor(
                    self, MCP, porta=porta_mcp, REQUEST_STATE_SECRET=chave_k1
                ):
                    pausa_a = await self._post_a2a(
                        cliente, self._send_message_corpo(), brutas=respostas_a2a
                    )
                    self.assertEqual(
                        pausa_a["status"]["state"], "TASK_STATE_INPUT_REQUIRED"
                    )
                    self.assertEqual(
                        pausa_a["status"]["message"]["parts"],
                        [{"text": LINHA_GARAGEM}],
                    )

                # Reinicia somente o MCP na mesma porta com a mesma chave K1
                async with servidor(
                    self, MCP, porta=porta_mcp, REQUEST_STATE_SECRET=chave_k1
                ) as (url_mcp_2, _):
                    concluida_a = await self._post_a2a(
                        cliente,
                        self._send_message_corpo(
                            "escolha=sala-mirante", task_id=pausa_a["id"]
                        ),
                        brutas=respostas_a2a,
                    )
                    self.assertEqual(concluida_a["id"], pausa_a["id"])
                    self._conferir_artifact_reserva(
                        concluida_a,
                        sala="sala-mirante",
                        inicio=inicio_14,
                        fim=fim_14,
                        responsavel="Marty",
                    )

                    obtida_a = await self._post_a2a(
                        cliente,
                        self._get_task_corpo(pausa_a["id"]),
                        brutas=respostas_a2a,
                    )
                    self._conferir_artifact_reserva(
                        obtida_a,
                        sala="sala-mirante",
                        inicio=inicio_14,
                        fim=fim_14,
                        responsavel="Marty",
                    )

                    disp_mirante = await self._consultar_disponibilidade(
                        url_mcp_2, "sala-mirante", inicio_14, fim_14
                    )
                    self.assertFalse(disp_mirante["livre"])
                    self.assertEqual(len(disp_mirante["conflitos"]), 1)
                    self.assertEqual(
                        disp_mirante["conflitos"][0]["responsavel"], "Marty"
                    )

                    # (b) Cenário negativo (E03): pausa nova Task ainda sob chave K1
                    pausa_b = await self._post_a2a(
                        cliente,
                        self._send_message_corpo(
                            f"reservar sala=sala-fusca inicio={inicio_16} "
                            f"fim={fim_16} responsavel=Jennifer"
                        ),
                        brutas=respostas_a2a,
                    )
                    self.assertEqual(
                        pausa_b["status"]["state"], "TASK_STATE_INPUT_REQUIRED"
                    )
                    self.assertEqual(
                        pausa_b["status"]["message"]["parts"],
                        [{"text": LINHA_FUSCA}],
                    )

                # Reinicia somente o MCP na mesma porta com chave divergente K2
                async with servidor(
                    self, MCP, porta=porta_mcp, REQUEST_STATE_SECRET=chave_k2
                ) as (url_mcp_3, _):
                    falha_b = await self._post_a2a(
                        cliente,
                        self._send_message_corpo(
                            "escolha=sala-garagem", task_id=pausa_b["id"]
                        ),
                        brutas=respostas_a2a,
                    )
                    self.assertEqual(falha_b["status"]["state"], "TASK_STATE_FAILED")
                    self.assertEqual(
                        falha_b["status"]["message"]["parts"],
                        [{"text": ERRO_RETOMADA_REJEITADA}],
                    )
                    self.assertEqual(falha_b["artifacts"], [])

                    obtida_b = await self._post_a2a(
                        cliente,
                        self._get_task_corpo(pausa_b["id"]),
                        brutas=respostas_a2a,
                    )
                    self.assertEqual(obtida_b["status"]["state"], "TASK_STATE_FAILED")
                    self.assertEqual(
                        obtida_b["status"]["message"]["parts"],
                        [{"text": ERRO_RETOMADA_REJEITADA}],
                    )

                    disp_garagem = await self._consultar_disponibilidade(
                        url_mcp_3, "sala-garagem", inicio_16, fim_16
                    )
                    self.assertEqual(
                        disp_garagem,
                        {"sala": "sala-garagem", "livre": True, "conflitos": []},
                    )

                    # Nova continuação na Task terminal deve ser recusada (pausa limpa)
                    await self._post_a2a(
                        cliente,
                        self._send_message_corpo(
                            "escolha=sala-mirante", task_id=pausa_b["id"]
                        ),
                        erro_esperado=-32602,
                        brutas=respostas_a2a,
                    )
                    self.assertEqual(
                        await self._post_a2a(
                            cliente,
                            self._get_task_corpo(pausa_b["id"]),
                            brutas=respostas_a2a,
                        ),
                        obtida_b,
                    )

        self.assertTrue(respostas_a2a)
        for corpo_a2a in respostas_a2a:
            for proibido in (
                "requestState",
                "request_state",
                "v1.",
                chave_k1,
                chave_k2,
            ):
                self.assertNotIn(proibido, corpo_a2a)

        self.assertTrue(any(b'"chamada"' in bloco for bloco in logs_brutos))
        for bloco in logs_brutos:
            texto_log = bloco.decode("utf-8")
            for proibido in (
                "requestState",
                "inputResponses",
                "v1.",
                chave_k1,
                chave_k2,
            ):
                self.assertNotIn(proibido, texto_log)

    async def test_validador_36_pass_e_stderr(self):
        with _capturar_logs() as logs_brutos:
            async with (
                servidor(self, MCP) as (url_mcp, chamadas_mcp),
                servidor(self, AGENTE, MCP_URL=url_mcp + "/mcp") as (url_agente, _),
            ):
                # Passo 3: confere Agent Card contra o exemplo 07
                async with httpx2.AsyncClient(
                    base_url=url_agente, trust_env=False
                ) as cliente:
                    resp_card = await cliente.get("/.well-known/agent-card.json")
                self.assertEqual(resp_card.status_code, 200)
                card = resp_card.json()
                esperado = _carregar_exemplo("07")["response"]["body"]
                esperado["supportedInterfaces"][0]["url"] = url_agente + "/a2a"
                self.assertEqual(card, esperado)
                self.assertEqual(card["name"], "Central de Salas")
                self.assertEqual(card["version"], "1.0.0")
                self.assertEqual(
                    card["capabilities"],
                    {
                        "streaming": False,
                        "pushNotifications": False,
                        "extendedAgentCard": False,
                    },
                )
                self.assertEqual(
                    card["supportedInterfaces"][0],
                    {
                        "url": url_agente + "/a2a",
                        "protocolBinding": "JSONRPC",
                        "protocolVersion": "1.0",
                    },
                )
                self.assertIn(
                    "reservar-sala", {skill["id"] for skill in card["skills"]}
                )

                # Passo 4: executa o cliente de conformidade oficial
                codigo, stdout, stderr = await self._executar_validador(
                    sys.executable,
                    RAIZ / "validador" / "validar.py",
                    url_agente,
                    url_mcp,
                    RAIZ,
                )
                trace_id = self._validar_saida_36_pass(codigo, stdout, stderr)

        # Passos 5 e 6: audita descoberta, trace-id e IDs no stderr do MCP
        com_trace = [
            chamada
            for chamada in chamadas_mcp
            if chamada.get("traceparent", "").split("-")[1:2] == [trace_id]
        ]
        self.assertTrue(com_trace, "Nenhuma chamada MCP com o trace-id do validador")

        # Separa chamadas do agente das chamadas diretas (verificação 13 do validador)
        indices_list = [
            idx for idx, c in enumerate(com_trace) if c["method"] == "tools/list"
        ]
        self.assertGreaterEqual(
            len(indices_list),
            2,
            f"Descoberta tools/list do agente ausente para trace-id {trace_id}: {com_trace}",
        )
        chamadas_agente = com_trace[indices_list[0] :]
        self.assertEqual(
            [c["method"] for c in chamadas_agente],
            [
                "tools/list",
                "resources/read",
                "tools/call",
                "tools/list",
                "resources/read",
                "tools/call",
                "tools/call",
            ],
        )
        self.assertEqual(len({c["id"] for c in com_trace}), len(com_trace))
        self.assertNotEqual(chamadas_agente[-2]["id"], chamadas_agente[-1]["id"])

        self.assertTrue(any(b'"chamada"' in bloco for bloco in logs_brutos))
        for bloco in logs_brutos:
            texto_log = bloco.decode("utf-8")
            for proibido in ("requestState", "inputResponses", "v1."):
                self.assertNotIn(proibido, texto_log)

    async def test_clone_limpo_local_end_to_end(self):
        env = os.environ.copy()
        with tempfile.TemporaryDirectory() as tmpdir:
            clone = Path(tmpdir) / "clone"
            proc_clone = await asyncio.create_subprocess_exec(
                "git",
                "clone",
                "--no-hardlinks",
                str(RAIZ),
                str(clone),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out_c, err_c = await asyncio.wait_for(proc_clone.communicate(), timeout=30)
            self.assertEqual(
                proc_clone.returncode,
                0,
                f"git clone falhou:\n{out_c.decode()}\n{err_c.decode()}",
            )

            self.assertFalse((clone / "servidor-mcp" / ".venv").exists())
            self.assertFalse((clone / "agente" / ".venv").exists())

            for subprojeto in (clone / "servidor-mcp", clone / "agente"):
                proc_sync = await asyncio.create_subprocess_exec(
                    "uv",
                    "sync",
                    "--locked",
                    cwd=subprojeto,
                    env=env,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                out_s, err_s = await asyncio.wait_for(
                    proc_sync.communicate(), timeout=120
                )
                self.assertEqual(
                    proc_sync.returncode,
                    0,
                    f"uv sync --locked falhou em {subprojeto}:\n"
                    f"{out_s.decode()}\n{err_s.decode()}",
                )
                self.assertTrue((subprojeto / ".venv" / "bin" / "python").is_file())

            async with (
                servidor(self, clone / "servidor-mcp") as (url_mcp, _),
                servidor(self, clone / "agente", MCP_URL=url_mcp + "/mcp") as (
                    url_agente,
                    _,
                ),
            ):
                async with httpx2.AsyncClient(
                    base_url=url_agente, trust_env=False
                ) as cliente:
                    resp_card = await cliente.get("/.well-known/agent-card.json")
                self.assertEqual(resp_card.status_code, 200)
                self.assertEqual(resp_card.json()["name"], "Central de Salas")

                codigo, stdout, stderr = await self._executar_validador(
                    clone / "agente" / ".venv" / "bin" / "python",
                    clone / "validador" / "validar.py",
                    url_agente,
                    url_mcp,
                    clone,
                )
                self._validar_saida_36_pass(codigo, stdout, stderr)
