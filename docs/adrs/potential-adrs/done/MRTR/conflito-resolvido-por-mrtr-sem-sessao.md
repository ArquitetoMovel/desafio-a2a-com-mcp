# Potential ADR: Conflito de sala resolvido por MRTR sem sessão

**Module**: MRTR  
**Category**: Architecture  
**Priority**: Must Document (Score: 140)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-004](../../../generated/MRTR/ADR-004-conflito-resolvido-por-mrtr-sem-sessao.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

Conflito de sala resolvido por MRTR sem sessão. Introduzida em 2026-12-30 pelo
commit `993fbcd` (feat(F05): implementa ciclo MRTR stateless com proteção de
requestState).

Pontuação: base 75 (Passo 0, categoria 4 (protocolo)), escopo 25, custo de mudança 15, conhecimento 25.

## Why This Might Deserve an ADR

- **Impact**: define o contrato de conflito entre servidor, host e Task.
- **Trade-offs**: servidor sem conversa em memória em troca de um token no
  cliente e uma segunda requisição.
- **Complexity**: 3 opções comparadas no ADR formal.
- **Team Knowledge**: 25 de 25 pontos.
- **Future Implications**: Clientes sem elicitação em formulário recebem
  `-32021` com HTTP 400 quando há alternativas a oferecer.

## Evidence Found in Codebase

### Key Files

- `servidor-mcp/mrtr.py:36-50`
- `servidor-mcp/mrtr.py:116-165`
- `servidor-mcp/mrtr.py:167-222`
- `servidor-mcp/reservas.py:90-120`
- `docs/F05-mrtr-request-state/spec.md:31-40`

### Code Evidence

`servidor-mcp/mrtr.py:135-143`

```python
        estado_json = json.dumps(
            {
                "tool": "reservar_sala",
                "chave": CHAVE_ELICITACAO,
                "argumentos": _argumentos_pedido(pedido),
                "alternativas": alternativas,
            },
            separators=(",", ":"),
        )
```

### Impact Analysis

- Introduced: 2026-12-30 (`993fbcd`)
- Modified: 2 commit(s) nos arquivos de produção citados
- Affects: 2 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- Por que não abrir nova rodada quando a alternativa é ocupada?
- Quem guarda o estado durante a pausa?

## Related Potential ADRs

- [SDK MCP de baixo nível com validação ASGI na borda](../TRANSPORTE/sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md)
- [Estado em memória por processo, sem banco de dados](../DOMINIO/estado-em-memoria-por-processo-sem-banco.md)
- [Proteção AEAD do requestState pelo SDK](./protecao-aead-do-request-state-pelo-sdk.md)
- [Cliente MCP explícito, sem callback de elicitação](../HOST/cliente-mcp-explicito-sem-callback-de-elicitacao.md)
- [Pausa MRTR traduzida em Task com estado privado](../A2A/pausa-mrtr-como-task-com-estado-privado.md)
