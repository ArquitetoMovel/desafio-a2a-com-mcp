# Potential ADR: Estado em memória por processo, sem banco de dados

**Module**: DOMINIO  
**Category**: Architecture  
**Priority**: Must Document (Score: 120)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-003](../../../generated/DOMINIO/ADR-003-estado-em-memoria-por-processo-sem-banco.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

Estado em memória por processo, sem banco de dados. Introduzida em 2026-12-29
pelo commit `ff02c93` (feat(F01): inicializa os projetos uv e carrega a agenda
em memória).

Pontuação: base 75 (Passo 0, categoria 3 (acesso a dados)), escopo 15, custo de mudança 10, conhecimento 20.

## Why This Might Deserve an ADR

- **Impact**: determina durabilidade, escala e procedimento de reinício dos
  dois processos.
- **Trade-offs**: simplicidade e reinício limpo em troca de durabilidade e
  réplicas.
- **Complexity**: 3 opções comparadas no ADR formal.
- **Team Knowledge**: 20 de 25 pontos.
- **Future Implications**: A decisão limita cada lado a um único processo.

## Evidence Found in Codebase

### Key Files

- `servidor-mcp/dominio.py:9-25`
- `servidor-mcp/dominio.py:49-66`
- `servidor-mcp/reservas.py:46-68`
- `agente/tarefas.py:69-101`
- `docs/PRD.md:474-478`

### Code Evidence

`servidor-mcp/dominio.py:9-25`

```python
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
```

### Impact Analysis

- Introduced: 2026-12-29 (`ff02c93`)
- Modified: 4 commit(s) nos arquivos de produção citados
- Affects: 3 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- O que acontece com Tasks e reservas em um reinício?
- Qual requisito levaria a adotar um banco?

## Related Potential ADRs

- [Dois processos HTTP com projetos uv independentes](../INFRA/dois-processos-http-com-projetos-uv-independentes.md)
- [Conflito de sala resolvido por MRTR sem sessão](../MRTR/conflito-resolvido-por-mrtr-sem-sessao.md)
- [Pausa MRTR traduzida em Task com estado privado](../A2A/pausa-mrtr-como-task-com-estado-privado.md)
