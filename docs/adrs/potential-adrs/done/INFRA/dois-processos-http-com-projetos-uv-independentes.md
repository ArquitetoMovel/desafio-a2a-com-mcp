# Potential ADR: Dois processos HTTP com projetos uv independentes

**Module**: INFRA  
**Category**: Architecture  
**Priority**: Must Document (Score: 140)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-001](../../../generated/INFRA/ADR-001-dois-processos-http-com-projetos-uv-independentes.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

Dois processos HTTP com projetos uv independentes. Introduzida em 2026-12-29
pelo commit `ff02c93` (feat(F01): inicializa os projetos uv e carrega a agenda
em memória).

Pontuação: base 75 (Passo 0, categoria 2 (plataforma principal)), escopo 25, custo de mudança 15, conhecimento 25.

## Why This Might Deserve an ADR

- **Impact**: define a topologia de execução e o limite de responsabilidade de
  todo o sistema.
- **Trade-offs**: isolamento real em troca de código de inicialização e pins
  repetidos.
- **Complexity**: 3 opções comparadas no ADR formal.
- **Team Knowledge**: 25 de 25 pontos.
- **Future Implications**: Os dois processos escutam apenas em `127.0.0.1`.

## Evidence Found in Codebase

### Key Files

- `servidor-mcp/servidor.py:22-102`
- `agente/agente_salas.py:30-85`
- `servidor-mcp/pyproject.toml:1-15`
- `agente/pyproject.toml:1-15`
- `agente/tests/test_conformidade_e2e.py:610-683`

### Code Evidence

`agente/agente_salas.py:30-36`

```python
def configurar() -> ConfigAgente:
    porta = os.getenv("AGENTE_PORT", "7300").lstrip("0")
    if not re.fullmatch(r"[0-9]{1,5}", porta) or not 1 <= int(porta) <= 65535:
        raise ValueError("AGENTE_PORT deve ser um número decimal de 1 a 65535.")
    return ConfigAgente(
        porta=int(porta), mcp_url=os.getenv("MCP_URL", "http://127.0.0.1:7301/mcp")
    )
```

### Impact Analysis

- Introduced: 2026-12-29 (`ff02c93`)
- Modified: 6 commit(s) nos arquivos de produção citados
- Affects: 2 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- Por que não um pacote compartilhado para a inicialização?
- O que mudaria para expor os processos em rede?

## Related Potential ADRs

- [Estado em memória por processo, sem banco de dados](../DOMINIO/estado-em-memoria-por-processo-sem-banco.md)
- [Cliente MCP explícito, sem callback de elicitação](../HOST/cliente-mcp-explicito-sem-callback-de-elicitacao.md)
