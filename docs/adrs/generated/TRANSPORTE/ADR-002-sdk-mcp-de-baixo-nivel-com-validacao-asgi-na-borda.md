# ADR-002: SDK MCP de baixo nível com validação ASGI na borda

**Status:** Accepted  
**Date:** 2026-12-29

**Used by:**

- [ADR-004: Conflito de sala resolvido por MRTR sem sessão](../MRTR/ADR-004-conflito-resolvido-por-mrtr-sem-sessao.md)
- [ADR-005: Proteção AEAD do requestState pelo SDK](../MRTR/needs-input/ADR-005-protecao-aead-do-request-state-pelo-sdk.md)

**Related to:**

- [ADR-006: Cliente MCP explícito, sem callback de elicitação](../HOST/ADR-006-cliente-mcp-explicito-sem-callback-de-elicitacao.md)

## Context and Problem Statement

O servidor precisa atender à revisão `2026-07-28` do MCP em Streamable HTTP
sem sessão. Cada requisição deve trazer versão e capacidades em
`params._meta`, com cabeçalhos HTTP que espelham o corpo. A ausência de um
campo obrigatório exige HTTP 400 com `-32602`, sem inferir nada de requisições
anteriores.

A spec de F02 registra que o SDK `mcp==2.0.0` seleciona o caminho de
transporte legado quando falta o cabeçalho de versão ou quando ele indica uma
revisão antiga. Entregar toda requisição direto ao SDK abriria esse caminho,
fora do contrato do projeto.

Era preciso decidir quanto do protocolo delegar ao SDK e onde colocar as
validações que ele não garante sozinho.

## Decision Drivers

- O SDK oficial do MCP na v2 é obrigatório, alinhado à revisão `2026-07-28`.
- Nenhuma versão, capacidade ou contexto pode vir de sessão ou de requisição
  anterior.
- Toda requisição recebida deve ser registrada no `stderr` com método, `id` e
  `traceparent`, inclusive as recusadas na validação.
- Os erros precisam combinar o código JSON-RPC e o status HTTP esperados pelo
  validador.
- O enunciado pede para não contornar limitações do SDK reescrevendo o
  protocolo.

## Considered Options

1. `Server` de baixo nível do SDK com camada ASGI própria na entrada
2. SDK sem camada externa
3. Despacho JSON-RPC próprio

## Decision Outcome

Chosen option: "`Server` de baixo nível do SDK com camada ASGI própria na
entrada", porque aproveita o SDK para o protocolo e acrescenta somente as
garantias que ele não oferece na versão fixada. O servidor usa
`streamable_http_app` com `stateless_http=True` e `json_response=True`, e a
função `_validar` confere origem, host, envelope, `_meta` e cabeçalhos
espelhados antes do despacho.

## Pros and Cons of the Options

### `Server` de baixo nível do SDK com camada ASGI própria na entrada

- Bom, porque o SDK continua responsável por despacho, serialização e
  derivação de capacidades.
- Bom, porque a camada externa registra e recusa a requisição antes da seleção
  de transporte, o que fecha o caminho legado.
- Bom, porque o `Registro` de ferramentas e recursos deixa F03, F04 e F05
  acrescentarem operações sem tocar no transporte.
- Ruim, porque o corpo JSON é interpretado duas vezes, uma na validação e
  outra no SDK.
- Ruim, porque a camada usa funções de `mcp.shared.inbound`, que podem mudar
  entre versões do SDK.

### SDK sem camada externa

- Bom, porque exige menos código próprio na borda HTTP.
- Ruim, porque requisições sem o cabeçalho de versão cairiam no transporte
  legado.
- Ruim, porque o registro uniforme das requisições recusadas ficaria a cargo
  do SDK.

### Despacho JSON-RPC próprio

- Bom, porque dá controle total sobre códigos, status e registro.
- Ruim, porque reescreve o protocolo que o SDK oficial já implementa, contra a
  orientação do enunciado.
- Ruim, porque transfere ao projeto o custo de acompanhar cada revisão da
  especificação.

## Consequences

O transporte aceita apenas `POST` no endpoint configurado e só a revisão
`2026-07-28`. Clientes MCP que dependam do handshake antigo ou de SSE são
recusados de propósito.

A atualização do SDK pede atenção. A versão está fixada em `mcp==2.0.0`, e uma
troca deve reexecutar `test_transporte.py` e as verificações 01 a 20 do
validador, porque a camada de borda depende do comportamento interno observado
nessa versão.

Para impedir que o SDK registre parâmetros de entrada, o logger `mcp` foi
limitado a `CRITICAL`. O `stderr` fica só com eventos JSON do projeto, mas
diagnósticos úteis do SDK também desaparecem e precisam ser reativados
manualmente durante uma investigação.

## References

- `servidor-mcp/transporte.py:53-90`
- `servidor-mcp/transporte.py:116-169`
- `servidor-mcp/transporte.py:172-241`
- `servidor-mcp/servidor.py:63-88`
- `docs/F02-transporte-mcp/spec.md:23-37`
