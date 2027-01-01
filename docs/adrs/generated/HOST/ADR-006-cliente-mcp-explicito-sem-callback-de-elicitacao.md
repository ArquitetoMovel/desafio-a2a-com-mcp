# ADR-006: Cliente MCP explícito, sem callback de elicitação

**Status:** Accepted  
**Date:** 2026-12-30

**Depends on:**

- [ADR-002: SDK MCP de baixo nível com validação ASGI na borda](../TRANSPORTE/ADR-002-sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md)
- [ADR-004: Conflito de sala resolvido por MRTR sem sessão](../MRTR/ADR-004-conflito-resolvido-por-mrtr-sem-sessao.md)

**Used by:**

- [ADR-009: Pausa MRTR traduzida em Task com estado privado](../A2A/ADR-009-pausa-mrtr-como-task-com-estado-privado.md)

**Related to:**

- [ADR-001: Dois processos HTTP com projetos uv independentes](../INFRA/ADR-001-dois-processos-http-com-projetos-uv-independentes.md)

## Context and Problem Statement

O agente atua como host MCP e precisa descobrir a ferramenta, ler a política e
chamar `reservar_sala`. Quando recebe `input_required`, não pode responder
sozinho nem ficar esperando. A pergunta deve subir até o cliente A2A, e a
resposta chega em outra requisição, possivelmente minutos depois.

Um cliente de alto nível com callback automático tenta resolver a elicitação
dentro da própria chamada. Esse modelo não combina com uma Task que pausa e
devolve o controle ao cliente.

O host também precisa controlar os cabeçalhos espelhados, usar um `id` novo a
cada rodada, propagar o `traceparent` e responder antes dos 30 segundos de
espera do validador.

## Decision Drivers

- O `input_required` deve chegar intacto à camada de Tasks.
- O `requestState` é opaco: o agente guarda e devolve, sem interpretar.
- Cada chamada leva `_meta`, cabeçalhos coerentes e `id` JSON-RPC inédito.
- O mesmo `trace-id` deve aparecer em todas as chamadas MCP de uma Task.
- Uma escrita de resultado incerto não pode ser repetida automaticamente.

## Considered Options

1. Cliente próprio com `mcp.types` sobre `httpx2`
2. Cliente de alto nível do SDK com callback de elicitação
3. Sessão do SDK com `allow_input_required=True`

## Decision Outcome

Chosen option: "Cliente próprio com `mcp.types` sobre `httpx2`", porque
devolve `Completo` ou `Pausa` à camada de Tasks e deixa a retomada para uma
requisição posterior. `HostMCP` expõe apenas `reservar` e `retomar`, e a
descoberta ocorre a cada pedido inicial, sem cache compartilhado.

## Pros and Cons of the Options

### Cliente próprio com `mcp.types` sobre `httpx2`

- Bom, porque cada rodada termina na primeira resposta da ferramenta, e a
  pausa vira um valor de retorno.
- Bom, porque os modelos do SDK validam as mensagens sem impor um fluxo de
  sessão.
- Bom, porque um prazo único de 20 segundos cobre descoberta, leitura e
  chamada.
- Ruim, porque o projeto mantém a montagem de cabeçalhos e a correlação de
  respostas.
- Ruim, porque mudanças no protocolo exigem ajuste manual em `host_mcp.py`.

### Cliente de alto nível do SDK com callback de elicitação

- Bom, porque exige menos código para transporte, metadados e correlação.
- Ruim, porque o callback responde dentro da chamada, o que impede devolver a
  pausa ao cliente A2A.
- Ruim, porque o PRD proíbe registrar callback automático no agente.

### Sessão do SDK com `allow_input_required=True`

- Bom, porque devolve o `InputRequiredResult` sem callback e aceita retomada
  com estado persistido.
- Bom, porque deixaria transporte e metadados a cargo do SDK.
- Observação: alternativa reconstruída nesta análise. O SDK 2.0.0 a oferece,
  mas a spec de F06 não registra sua avaliação.
- Ruim, porque daria menos controle direto sobre cabeçalhos, `id` e parada em
  cada rodada, critérios citados pela spec.

## Consequences

Um pedido inicial custa três requisições: `tools/list`, `resources/read` e
`tools/call`. A retomada usa apenas uma e mantém a versão da política lida no
início. A spec de F06 dispensou o cache para não compartilhar contexto,
política ou falhas entre Tasks.

Falhas depois do início da escrita são marcadas como incertas e informadas na
mensagem, sem nova tentativa. A reserva pode existir mesmo com a Task em
falha, e cabe ao cliente consultar a disponibilidade antes de repetir o
pedido.

O `traceparent` válido é repassado inteiro, com o mesmo identificador de span
recebido, e a pausa conserva o da primeira rodada mesmo que a continuação
traga outro. Isso permite correlacionar os registros por `trace-id`, mas não
distingue as chamadas por span. Exportar spans está fora de escopo.

## References

- `agente/host_mcp.py:22-48`
- `agente/host_mcp.py:59-105`
- `agente/host_mcp.py:157-182`
- `agente/host_mcp.py:185-266`
- `docs/F06-host-mcp/spec.md:24-34`
