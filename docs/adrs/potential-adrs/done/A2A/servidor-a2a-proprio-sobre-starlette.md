# Potential ADR: Servidor A2A próprio sobre Starlette

**Module**: A2A  
**Category**: Technology  
**Priority**: Must Document (Score: 125)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-007](../../../generated/A2A/needs-input/ADR-007-servidor-a2a-proprio-sobre-starlette.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

Servidor A2A próprio sobre Starlette. Introduzida em 2026-12-30 pelo commit
`a5079f9` (feat(F07): publica servidor A2A e gerencia Tasks de reserva em
memória).

Pontuação: base 75 (Passo 0, categoria 2 e 4 (framework e protocolo)), escopo 20, custo de mudança 10, conhecimento 20.

## Why This Might Deserve an ADR

- **Impact**: é o contrato público do agente.
- **Trade-offs**: controle do perfil e poucas dependências em troca de manter
  a conformidade A2A.
- **Complexity**: 2 opções comparadas no ADR formal.
- **Team Knowledge**: 20 de 25 pontos.
- **Future Implications**: O adaptador aceita só uma parte de texto por
  mensagem e recusa corpos que não possam ser codificados em UTF-8.

## Evidence Found in Codebase

### Key Files

- `agente/a2a.py:17-55`
- `agente/a2a.py:84-101`
- `agente/a2a.py:104-143`
- `agente/tarefas.py:30-51`
- `docs/F07-servidor-a2a/spec.md:23-34`

### Code Evidence

`agente/a2a.py:122-136`

```python
        # O starter omite o cabeçalho de versão nos dois métodos.
        versao = request.headers.get("A2A-Version")
        if versao is not None and versao != "1.0":
            return _erro(rpc_id, -32009, "Versão A2A não suportada.")

        try:
            resultado = await _despachar(
                tarefas,
                metodo,
                pedido.get("params"),
                request.headers.get("traceparent"),
            )
        except ErroA2A as erro:
            return _erro(rpc_id, erro.codigo, erro.mensagem)
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": resultado})
```

### Impact Analysis

- Introduced: 2026-12-30 (`a5079f9`)
- Modified: 2 commit(s) nos arquivos de produção citados
- Affects: 2 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- Um SDK A2A foi avaliado?
- Que recurso novo tornaria o SDK preferível?

## Related Potential ADRs

- [Agente determinístico, sem LLM](./agente-deterministico-sem-llm.md)
- [Pausa MRTR traduzida em Task com estado privado](./pausa-mrtr-como-task-com-estado-privado.md)
