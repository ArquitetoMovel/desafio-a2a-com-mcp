# ADR-009: Pausa MRTR traduzida em Task com estado privado

**Status:** Accepted  
**Date:** 2026-12-30

**Depends on:**

- [ADR-004: Conflito de sala resolvido por MRTR sem sessão](../MRTR/ADR-004-conflito-resolvido-por-mrtr-sem-sessao.md)
- [ADR-006: Cliente MCP explícito, sem callback de elicitação](../HOST/ADR-006-cliente-mcp-explicito-sem-callback-de-elicitacao.md)
- [ADR-007: Servidor A2A próprio sobre Starlette](./ADR-007-servidor-a2a-proprio-sobre-starlette.md)

**Related to:**

- [ADR-003: Estado em memória por processo, sem banco de dados](../DOMINIO/ADR-003-estado-em-memoria-por-processo-sem-banco.md)
- [ADR-005: Proteção AEAD do requestState pelo SDK](../MRTR/ADR-005-protecao-aead-do-request-state-pelo-sdk.md)
- [ADR-008: Agente determinístico, sem LLM](./ADR-008-agente-deterministico-sem-llm.md)

## Context and Problem Statement

MCP e A2A não têm sessão, mas guardam a continuidade de formas diferentes. O
MCP entrega um `requestState` a quem chamou. O A2A mantém uma Task com
identidade e estado. O agente precisa ligar os dois quando uma reserva
encontra conflito.

Para retomar são necessários os argumentos originais, a chave de elicitação,
as alternativas, o token, o `traceparent` e a versão da política. Nada disso
cabe na Task pública: o enunciado proíbe expor o token, e o cliente A2A não
precisa saber que existe um servidor MCP.

Várias Tasks podem estar pausadas ao mesmo tempo. Uma troca de token entre
elas concluiria a reserva errada.

## Decision Drivers

- `input_required` deve virar `TASK_STATE_INPUT_REQUIRED` com texto exato e
  ordenado.
- O token não pode aparecer em respostas, artefatos ou logs.
- Tasks simultâneas devem concluir cada uma com a própria reserva.
- Escolha inválida repete a pergunta sem chamar o MCP.
- Estados terminais são definitivos.

## Considered Options

1. Pausa privada por `taskId`, separada da Task pública
2. Estado de retomada dentro da própria Task
3. Token devolvido ao cliente A2A para reenvio

## Decision Outcome

Chosen option: "Pausa privada por `taskId`, separada da Task pública", porque
torna o sigilo uma consequência da estrutura de dados, e não de um filtro na
saída. `Tarefas` mantém `_tarefas` com a representação pública e `_pausas` com
o contexto de retomada, ambos indexados por `taskId`.

## Pros and Cons of the Options

### Pausa privada por `taskId`, separada da Task pública

- Bom, porque a Task é copiada para a resposta sem conter dados internos, o
  que evita filtragem posterior.
- Bom, porque cada pausa é um objeto imutável, substituído por inteiro em uma
  nova pergunta.
- Bom, porque entrar em estado terminal remove o token da memória.
- Ruim, porque a pausa só existe no processo do agente.
- Ruim, porque os dois dicionários precisam mudar juntos, o que concentra as
  transições em `Tarefas`.

### Estado de retomada dentro da própria Task

- Bom, porque haveria uma estrutura única para consultar e atualizar.
- Observação: alternativa reconstruída nesta análise. Cada resposta dependeria
  de remover os campos privados, e um esquecimento vazaria o token.

### Token devolvido ao cliente A2A para reenvio

- Bom, porque o agente não precisaria guardar a pausa.
- Ruim, porque é proibido pelo enunciado e expõe o protocolo interno ao
  cliente.

## Consequences

O estado muda para `TASK_STATE_WORKING` antes de aguardar a chamada MCP. Uma
segunda continuação simultânea encontra a Task fora da pausa e é recusada, sem
consumir o token duas vezes. A garantia vale porque o agente usa um processo
com um único laço de eventos.

Uma Task pausada não expira no agente, embora o token expire em 900 segundos.
Depois desse prazo, a continuação é rejeitada pelo MCP e a Task termina em
`TASK_STATE_FAILED`. O mesmo ocorre em uma falha de comunicação durante a
retomada. Nos dois casos o usuário precisa fazer um pedido novo.

Se o servidor devolver outra pergunta na retomada, a mesma Task volta à pausa
com o novo token. O servidor atual não faz isso, mas o caminho é coberto por
teste com MCP simulado.

## References

- `agente/tarefas.py:69-106`
- `agente/tarefas.py:131-167`
- `agente/host_mcp.py:29-36`
- `agente/tests/test_ponte.py:170-353`
- `docs/F08-ponte-a2a-mcp/spec.md:18-33`
