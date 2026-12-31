# Potential ADR: Cliente MCP explícito, sem callback de elicitação

**Module**: HOST  
**Category**: Architecture  
**Priority**: Must Document (Score: 120)  
**Date Identified**: 2026-12-31  
**Formal ADR**: [ADR-006](../../../generated/HOST/ADR-006-cliente-mcp-explicito-sem-callback-de-elicitacao.md)

---

## Existing ADR Context

Não havia ADRs no repositório na data da identificação.

---

## What Was Identified

Cliente MCP explícito, sem callback de elicitação. Introduzida em 2026-12-30
pelo commit `b4931ca` (feat(F06): implementa host MCP com descoberta, pausa e
propagação de traceparent).

Pontuação: base 75 (Passo 0, categoria 4 (protocolo)), escopo 15, custo de mudança 10, conhecimento 20.

## Why This Might Deserve an ADR

- **Impact**: toda comunicação do agente com o MCP passa por este módulo.
- **Trade-offs**: controle da pausa em troca de manter o cliente HTTP no
  projeto.
- **Complexity**: 3 opções comparadas no ADR formal.
- **Team Knowledge**: 20 de 25 pontos.
- **Future Implications**: O `traceparent` válido é repassado inteiro, com o
  mesmo identificador de span recebido, e a pausa conserva o da primeira
  rodada mesmo que a continuação traga outro.

## Evidence Found in Codebase

### Key Files

- `agente/host_mcp.py:22-48`
- `agente/host_mcp.py:59-105`
- `agente/host_mcp.py:157-182`
- `agente/host_mcp.py:185-266`
- `docs/F06-host-mcp/spec.md:24-34`

### Code Evidence

`agente/host_mcp.py:252-258`

```python
                    match resultado.get("resultType"):
                        case "complete":
                            return _concluir(resultado, politica)
                        case "input_required":
                            return _pausar(resultado, argumentos, trace, politica)
                        case _:
                            raise ValueError
```

### Impact Analysis

- Introduced: 2026-12-30 (`b4931ca`)
- Modified: 1 commit(s) nos arquivos de produção citados
- Affects: 1 arquivo(s) de produção citado(s)

## Questions to Address in ADR (if created)

- Por que não usar o cliente de alto nível do SDK?
- O que fazer quando o resultado da escrita é incerto?

## Related Potential ADRs

- [Dois processos HTTP com projetos uv independentes](../INFRA/dois-processos-http-com-projetos-uv-independentes.md)
- [SDK MCP de baixo nível com validação ASGI na borda](../TRANSPORTE/sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md)
- [Conflito de sala resolvido por MRTR sem sessão](../MRTR/conflito-resolvido-por-mrtr-sem-sessao.md)
- [Pausa MRTR traduzida em Task com estado privado](../A2A/pausa-mrtr-como-task-com-estado-privado.md)
