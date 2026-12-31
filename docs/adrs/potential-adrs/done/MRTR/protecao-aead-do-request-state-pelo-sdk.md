# Potential ADR: Proteção AEAD do requestState pelo SDK

**Module**: MRTR  
**Category**: Security  
**Priority**: Must Document (Score: 110)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-005](../../../generated/MRTR/needs-input/ADR-005-protecao-aead-do-request-state-pelo-sdk.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

Proteção AEAD do requestState pelo SDK. Introduzida em 2026-12-30 pelo commit
`993fbcd` (feat(F05): implementa ciclo MRTR stateless com proteção de
requestState).

Pontuação: base 75 (Passo 0, categoria 5 (infraestrutura crítica de domínio)), escopo 15, custo de mudança 5, conhecimento 15.

## Why This Might Deserve an ADR

- **Impact**: protege a única entrada de estado que o servidor aceita do
  cliente.
- **Trade-offs**: criptografia mantida pelo SDK em troca de não haver uso
  único nem rotação configurada.
- **Complexity**: 3 opções comparadas no ADR formal.
- **Team Knowledge**: 15 de 25 pontos.
- **Future Implications**: Sem autenticação de usuários, o token não fica
  vinculado a uma identidade, e quem o possuir dentro do prazo pode usá-lo com
  os argumentos originais.

## Evidence Found in Codebase

### Key Files

- `servidor-mcp/transporte.py:33-42`
- `servidor-mcp/transporte.py:186-191`
- `servidor-mcp/servidor.py:22-34`
- `servidor-mcp/mrtr.py:87-112`
- `docs/F05-mrtr-request-state/spec.md:31-49`

### Code Evidence

`servidor-mcp/transporte.py:33-42`

```python
AUDIENCE = "central-de-salas"
TTL_REQUEST_STATE = 900.0


def criar_seguranca(chave: bytes) -> RequestStateSecurity:
    return RequestStateSecurity(
        keys=[chave],
        ttl=TTL_REQUEST_STATE,
        audience=AUDIENCE,
    )
```

### Impact Analysis

- Introduced: 2026-12-30 (`993fbcd`)
- Modified: 5 commit(s) nos arquivos de produção citados
- Affects: 3 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- A reutilização do token dentro do TTL é aceita?
- Como a chave será rotacionada?

## Related Potential ADRs

- [SDK MCP de baixo nível com validação ASGI na borda](../TRANSPORTE/sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md)
- [Conflito de sala resolvido por MRTR sem sessão](./conflito-resolvido-por-mrtr-sem-sessao.md)
