# Potential ADR: SDK MCP de baixo nível com validação ASGI na borda

**Module**: TRANSPORTE  
**Category**: Technology  
**Priority**: Must Document (Score: 125)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-002](../../../generated/TRANSPORTE/ADR-002-sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

SDK MCP de baixo nível com validação ASGI na borda. Introduzida em 2026-12-29
pelo commit `e4cd9a4` (feat(F02): atende MCP stateless com validação e
registro por requisição).

Pontuação: base 75 (Passo 0, categoria 2 e 4 (framework e protocolo)), escopo 20, custo de mudança 10, conhecimento 20.

## Why This Might Deserve an ADR

- **Impact**: todas as chamadas MCP passam por esta borda.
- **Trade-offs**: controle do contrato HTTP em troca de acoplamento a funções
  internas do SDK.
- **Complexity**: 3 opções comparadas no ADR formal.
- **Team Knowledge**: 20 de 25 pontos.
- **Future Implications**: Para impedir que o SDK registre parâmetros de
  entrada, o logger `mcp` foi limitado a `CRITICAL`.

## Evidence Found in Codebase

### Key Files

- `servidor-mcp/transporte.py:53-90`
- `servidor-mcp/transporte.py:116-169`
- `servidor-mcp/transporte.py:172-241`
- `servidor-mcp/servidor.py:63-88`
- `docs/F02-transporte-mcp/spec.md:23-37`

### Code Evidence

`servidor-mcp/transporte.py:163-169`

```python
    # Antes de o SDK selecionar o transporte pelo header, excluir o caminho legado.
    if duplicado := find_duplicated_routing_header(headers.items()):
        return erro(types.HEADER_MISMATCH, f"Cabeçalho repetido: {duplicado}.")
    rota = classify_inbound_request(pedido, headers=headers)
    if isinstance(rota, InboundLadderRejection):
        return erro(rota.code, rota.message, rota.data)
    return None
```

### Impact Analysis

- Introduced: 2026-12-29 (`e4cd9a4`)
- Modified: 5 commit(s) nos arquivos de produção citados
- Affects: 2 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- Que comportamento do SDK motivou a camada externa?
- O que revalidar ao atualizar o SDK?

## Related Potential ADRs

- [Conflito de sala resolvido por MRTR sem sessão](../MRTR/conflito-resolvido-por-mrtr-sem-sessao.md)
- [Proteção AEAD do requestState pelo SDK](../MRTR/protecao-aead-do-request-state-pelo-sdk.md)
- [Cliente MCP explícito, sem callback de elicitação](../HOST/cliente-mcp-explicito-sem-callback-de-elicitacao.md)
