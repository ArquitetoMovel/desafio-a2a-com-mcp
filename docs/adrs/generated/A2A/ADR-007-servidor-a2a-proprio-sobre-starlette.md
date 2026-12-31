# ADR-007: Servidor A2A próprio sobre Starlette

**Status:** Accepted  
**Date:** 2026-12-30

**Used by:**

- [ADR-009: Pausa MRTR traduzida em Task com estado privado](./ADR-009-pausa-mrtr-como-task-com-estado-privado.md)

**Related to:**

- [ADR-008: Agente determinístico, sem LLM](./ADR-008-agente-deterministico-sem-llm.md)

## Context and Problem Statement

O agente precisa publicar um Agent Card e atender `SendMessage` e `GetTask` no
binding JSON-RPC do A2A 1.0. Streaming, notificações, card estendido e
autenticação estão fora de escopo, o que reduz a superfície a duas rotas HTTP.

Os pedidos do starter e do validador omitem o cabeçalho `A2A-Version`. Além
disso, o exemplo 09 envolve a resposta de `GetTask` em `result.task`, enquanto
o contrato A2A 1.0 a devolve diretamente em `result`. O servidor precisava
acomodar o primeiro caso e escolher um lado no segundo.

O enunciado exige o SDK oficial para o MCP, mas não obriga nem proíbe um SDK
para o A2A. O agente implementa a interface com Starlette e Uvicorn, sem
dependência de um SDK A2A.

## Decision Drivers

- O perfil usado do A2A é pequeno: um card, dois métodos e mensagens de texto.
- Os pedidos sem `A2A-Version` enviados pelo starter devem ser aceitos.
- As respostas devem seguir o contrato A2A 1.0 e passar nas verificações 21 a
  36.
- O `requestState` não pode aparecer em nenhuma resposta.
- Starlette e Uvicorn já estavam resolvidos no lock do agente.

## Considered Options

1. Adaptador JSON-RPC próprio sobre Starlette
2. SDK A2A para Python

## Decision Outcome

Chosen option: "Adaptador JSON-RPC próprio sobre Starlette", porque a
superfície exigida é mínima (um Agent Card e dois métodos JSON-RPC sem
streaming) e o adaptador próprio deixa explícitas as exceções de
compatibilidade com o starter, reutilizando Starlette e Uvicorn já presentes
no ambiente do agente sem introduzir dependência adicional de protocolo.

## Pros and Cons of the Options

### Adaptador JSON-RPC próprio sobre Starlette

- Bom, porque controla a tolerância ao cabeçalho ausente e o formato de cada
  resposta.
- Bom, porque `a2a.py` traduz protocolo e `tarefas.py` mantém os estados, com
  responsabilidades separadas.
- Bom, porque não acrescenta pacotes à resolução existente.
- Ruim, porque o projeto assume a conformidade com o A2A e o acompanhamento de
  novas versões.
- Ruim, porque novos recursos, como streaming, exigiriam implementação do
  zero.

### SDK A2A para Python

- Bom, porque ofereceria tipos e tratamento de protocolo mantidos fora do
  projeto.
- Ruim, porque adicionaria uma nova dependência para uma superfície restrita a
  duas rotas textuais sem streaming, push ou autenticação.
- Ruim, porque exigiria adaptar ou contornar a validação estrita de cabeçalhos
  para aceitar pedidos do starter e do validador sem `A2A-Version`.

## Consequences

`SendMessage` devolve a Task em `result.task`, e `GetTask` a devolve
diretamente em `result`. O exemplo 09 serve apenas como referência para o
conteúdo da Task. Quem mantiver o código não deve alinhar os dois formatos
pelo exemplo.

O cabeçalho `A2A-Version` é opcional, uma tolerância do projeto e não uma
regra do protocolo. Quando presente, precisa ser `1.0`, e qualquer outro valor
recebe `-32009`. Erros JSON-RPC são devolvidos com HTTP 200, exceto JSON
inválido e envelope inválido, que usam HTTP 400. A spec de F07 trata essa
convenção como premissa local, e um cliente deve ler o campo `error` em vez de
confiar no status.

O adaptador aceita só uma parte de texto por mensagem e recusa corpos que não
possam ser codificados em UTF-8. Diferentemente da borda MCP, a rota `/a2a`
não impõe limite próprio de tamanho de corpo nem validação de `Origin` ou
`Host`, mantendo o endurecimento de borda restrito ao escopo local do desafio.
Ampliar o perfil do A2A ou publicar o agente em rede deve reabrir esta
decisão, porque o custo de manter a implementação própria cresce com cada
recurso.

## References

- `agente/a2a.py:17-55`
- `agente/a2a.py:84-101`
- `agente/a2a.py:104-143`
- `agente/tarefas.py:30-51`
- `docs/F07-servidor-a2a/spec.md:23-34`
