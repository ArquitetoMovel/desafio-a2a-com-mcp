# ADR-004: Conflito de sala resolvido por MRTR sem sessão

**Status:** Accepted  
**Date:** 2026-12-30

**Depends on:**

- [ADR-002: SDK MCP de baixo nível com validação ASGI na borda](../TRANSPORTE/ADR-002-sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md)

**Used by:**

- [ADR-005: Proteção AEAD do requestState pelo SDK](./needs-input/ADR-005-protecao-aead-do-request-state-pelo-sdk.md)
- [ADR-006: Cliente MCP explícito, sem callback de elicitação](../HOST/ADR-006-cliente-mcp-explicito-sem-callback-de-elicitacao.md)
- [ADR-009: Pausa MRTR traduzida em Task com estado privado](../A2A/ADR-009-pausa-mrtr-como-task-com-estado-privado.md)

**Related to:**

- [ADR-003: Estado em memória por processo, sem banco de dados](../DOMINIO/ADR-003-estado-em-memoria-por-processo-sem-banco.md)

## Context and Problem Statement

Quando a sala pedida está ocupada, `reservar_sala` precisa perguntar qual
alternativa usar. No Streamable HTTP sem sessão não existe canal de volta, e o
servidor não consegue chamar o cliente durante a execução da ferramenta.

A resposta humana pode demorar minutos. Manter a requisição aberta ou guardar
a conversa na memória do servidor prenderia o fluxo a uma instância e o
perderia em um reinício. O PRD cita esses dois caminhos como soluções ingênuas
que quebram a pausa da Task A2A.

O enunciado exige que o servidor não guarde nada entre a pergunta e a retomada
e que um retry posterior ao reinício do processo funcione.

## Decision Drivers

- O transporte não tem sessão nem requisições iniciadas pelo servidor.
- A retomada precisa funcionar após o reinício isolado do servidor MCP.
- O cliente deve ter declarado elicitação em modo formulário na própria
  requisição.
- A disponibilidade pode mudar entre a pergunta e a resposta.
- O resultado precisa ser determinístico, com alternativas em ordem definida.

## Considered Options

1. MRTR com `input_required` e `requestState`
2. Conversa guardada na memória do servidor
3. Pergunta síncrona ao cliente durante a ferramenta

## Decision Outcome

Chosen option: "MRTR com `input_required` e `requestState`", porque é a única
opção avaliada que respeita o transporte sem sessão e sobrevive ao reinício.
`ao_conflitar` devolve a pergunta com o estado serializado, e `ao_retomar`
reconstrói o pedido a partir dele, confere a escolha e consulta a agenda atual
antes de gravar.

## Pros and Cons of the Options

### MRTR com `input_required` e `requestState`

- Bom, porque cada rodada é uma requisição HTTP completa, sem espera aberta.
- Bom, porque o token carrega o pedido, as alternativas e a chave, o que
  permite retomar após um reinício.
- Bom, porque é o mecanismo previsto pela revisão `2026-07-28` para pedir
  informação adicional.
- Ruim, porque o cliente precisa guardar e reenviar o token e os argumentos
  originais.
- Ruim, porque o estado passa por mãos não confiáveis e exige proteção
  criptográfica.

### Conversa guardada na memória do servidor

- Bom, porque o cliente reenviaria apenas um identificador curto.
- Ruim, porque perde a conversa no reinício e exige afinidade de sessão entre
  réplicas.
- Ruim, porque contraria o requisito de não manter estado entre as rodadas.

### Pergunta síncrona ao cliente durante a ferramenta

- Bom, porque o código da ferramenta ficaria linear, com a pergunta no meio da
  função.
- Ruim, porque não há canal de volta no transporte sem sessão, e a chamada
  falha.
- Ruim, porque bloquearia a requisição durante o tempo de decisão do usuário.

## Consequences

O conflito ocupa duas requisições independentes. A segunda valida os
argumentos reenviados contra os selados e rejeita divergências com `-32602`. A
escolha vem somente de `inputResponses` e deve pertencer às alternativas
oferecidas.

Se a alternativa escolhida for ocupada durante a pausa, a ferramenta devolve
`isError: true` e não abre outra rodada. A spec de F05 preferiu essa regra por
ser simples e sem risco de ciclos. O usuário precisa iniciar um pedido novo
para ver opções atualizadas, embora o agente já aceite uma nova pergunta caso
a regra mude.

Clientes sem elicitação em formulário recebem `-32021` com HTTP 400 quando há
alternativas a oferecer. Sem alternativas, a resposta é um erro de negócio
comum e a capacidade não é exigida.

## References

- `servidor-mcp/mrtr.py:36-50`
- `servidor-mcp/mrtr.py:116-165`
- `servidor-mcp/mrtr.py:167-222`
- `servidor-mcp/reservas.py:90-120`
- `docs/F05-mrtr-request-state/spec.md:31-40`
