# Potential ADR: Agente determinístico, sem LLM

**Module**: A2A  
**Category**: Architecture  
**Priority**: Must Document (Score: 125)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-008](../../../generated/A2A/ADR-008-agente-deterministico-sem-llm.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

Agente determinístico, sem LLM. Introduzida em 2026-12-30 pelo commit
`a5079f9` (feat(F07): publica servidor A2A e gerencia Tasks de reserva em
memória).

Pontuação: base 75 (Passo 0, categoria 5 (serviços de IA)), escopo 15, custo de mudança 10, conhecimento 25.

## Why This Might Deserve an ADR

- **Impact**: fixa a linguagem de entrada e a forma de decidir do agente.
- **Trade-offs**: reprodutibilidade em troca de flexibilidade na entrada.
- **Complexity**: 2 opções comparadas no ADR formal.
- **Team Knowledge**: 25 de 25 pontos.
- **Future Implications**: A entrada em linguagem natural pode ser oferecida
  por outro agente que traduza o texto livre para este formato e chame o
  endpoint A2A.

## Evidence Found in Codebase

### Key Files

- `agente/tarefas.py:54-66`
- `agente/tarefas.py:146-159`
- `agente/a2a.py:35-54`
- `agente/tests/test_conformidade_e2e.py:610-683`
- `docs/PRD.md:471-472`

### Code Evidence

`agente/tarefas.py:54-66`

```python
def _pedido(texto: str) -> dict[str, str]:
    pedido = re.fullmatch(
        r"reservar sala=(?P<sala>\S+) inicio=(?P<inicio>\S+) "
        r"fim=(?P<fim>\S+) responsavel=(?P<responsavel>\S+(?: +\S+)*)",
        texto,
    )
    if not pedido:
        raise ErroA2A(
            -32602,
            "Formato esperado: reservar sala=<id> inicio=<iso8601> "
            "fim=<iso8601> responsavel=<nome>",
        )
    return pedido.groupdict()
```

### Impact Analysis

- Introduced: 2026-12-30 (`a5079f9`)
- Modified: 2 commit(s) nos arquivos de produção citados
- Affects: 2 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- Onde encaixar linguagem natural no futuro?
- Quais auditorias protegem a decisão?

## Related Potential ADRs

- [Servidor A2A próprio sobre Starlette](./servidor-a2a-proprio-sobre-starlette.md)
