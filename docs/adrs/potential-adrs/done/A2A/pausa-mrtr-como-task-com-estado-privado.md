# Potential ADR: Pausa MRTR traduzida em Task com estado privado

**Module**: A2A  
**Category**: Architecture  
**Priority**: Must Document (Score: 130)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-009](../../../generated/A2A/ADR-009-pausa-mrtr-como-task-com-estado-privado.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

Pausa MRTR traduzida em Task com estado privado. Introduzida em 2026-12-30
pelo commit `a5079f9` (feat(F07): publica servidor A2A e gerencia Tasks de
reserva em memória).

Pontuação: base 75 (Passo 0, categoria 4 (protocolo)), escopo 20, custo de mudança 10, conhecimento 25.

## Why This Might Deserve an ADR

- **Impact**: é a costura entre os dois protocolos, objetivo central do
  projeto.
- **Trade-offs**: sigilo e isolamento em troca de pausas que dependem da
  memória do agente.
- **Complexity**: 3 opções comparadas no ADR formal.
- **Team Knowledge**: 25 de 25 pontos.
- **Future Implications**: Se o servidor devolver outra pergunta na retomada,
  a mesma Task volta à pausa com o novo token.

## Evidence Found in Codebase

### Key Files

- `agente/tarefas.py:69-106`
- `agente/tarefas.py:131-167`
- `agente/host_mcp.py:29-36`
- `agente/tests/test_ponte.py:170-353`
- `docs/F08-ponte-a2a-mcp/spec.md:18-33`

### Code Evidence

`agente/tarefas.py:84-87`

```python
    def _transicionar(self, task_id: str, estado: str) -> None:
        self._tarefas[task_id]["status"] = {"state": estado}
        if estado in (_CONCLUIDA, _CANCELADA, _FALHA):
            self._pausas.pop(task_id, None)
```

### Impact Analysis

- Introduced: 2026-12-30 (`a5079f9`)
- Modified: 2 commit(s) nos arquivos de produção citados
- Affects: 2 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- O que acontece quando o token expira durante a pausa?
- Como evitar duas continuações da mesma Task?

## Related Potential ADRs

- [Estado em memória por processo, sem banco de dados](../DOMINIO/estado-em-memoria-por-processo-sem-banco.md)
- [Conflito de sala resolvido por MRTR sem sessão](../MRTR/conflito-resolvido-por-mrtr-sem-sessao.md)
- [Cliente MCP explícito, sem callback de elicitação](../HOST/cliente-mcp-explicito-sem-callback-de-elicitacao.md)
- [Servidor A2A próprio sobre Starlette](./servidor-a2a-proprio-sobre-starlette.md)
