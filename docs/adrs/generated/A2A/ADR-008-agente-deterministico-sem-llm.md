# ADR-008: Agente determinístico, sem LLM

**Status:** Accepted  
**Date:** 2026-12-30

**Related to:**

- [ADR-001: Dois processos HTTP com projetos uv independentes](../INFRA/ADR-001-dois-processos-http-com-projetos-uv-independentes.md)
- [ADR-007: Servidor A2A próprio sobre Starlette](./ADR-007-servidor-a2a-proprio-sobre-starlette.md)
- [ADR-009: Pausa MRTR traduzida em Task com estado privado](./ADR-009-pausa-mrtr-como-task-com-estado-privado.md)

## Context and Problem Statement

O termo agente costuma sugerir um modelo de linguagem interpretando pedidos.
Neste projeto o cliente envia um texto e recebe uma Task, sem saber se há um
modelo, um grafo ou uma condição simples por trás. Essa opacidade é uma das
ideias que o A2A demonstra.

O enunciado proíbe LLM no caminho de execução e fixa a linguagem de entrada. O
pedido usa `reservar sala=<id> inicio=<iso8601> fim=<iso8601>
responsavel=<nome>`, e a resposta à pausa usa `escolha=<id>` ou
`escolha=recusar`.

O validador compara duas pausas equivalentes byte a byte. Qualquer variação de
redação, mesmo correta, reprovaria a entrega.

## Decision Drivers

- O mesmo pedido deve produzir sempre o mesmo resultado.
- SDKs de provedores de LLM são proibidos no manifesto.
- O agente traduz protocolo e não aplica regra de sala.
- As mensagens de pausa devem ser idênticas para alternativas idênticas.
- Os testes de conformidade precisam ser reproduzíveis e sem custo externo.
- O cliente A2A não deve depender de como o agente funciona por dentro.

## Considered Options

1. Parser de formato fixo e decisão por regra
2. LLM para interpretar o pedido

## Decision Outcome

Chosen option: "Parser de formato fixo e decisão por regra", porque cumpre a
restrição do enunciado e torna verificável cada transição da Task. Uma
expressão regular extrai os quatro campos do pedido, e a escolha é comparada
com a lista exata de alternativas recebida do servidor MCP.

## Pros and Cons of the Options

### Parser de formato fixo e decisão por regra

- Bom, porque produz resultado reproduzível, sem latência ou custo de um
  provedor.
- Bom, porque erros de formato são recusados com `-32602` antes de criar uma
  Task.
- Bom, porque a ausência de LLM pode ser auditada nos manifestos e locks.
- Ruim, porque o cliente precisa conhecer a sintaxe exata e a ordem dos
  campos.
- Ruim, porque pedidos em linguagem natural não são aceitos.
- Ruim, porque a mesma informação em outra ordem é recusada, mesmo sem
  ambiguidade.

### LLM para interpretar o pedido

- Bom, porque aceitaria linguagem natural e pedidos incompletos.
- Ruim, porque é proibido pelo enunciado e introduz variação nas respostas.
- Ruim, porque acrescentaria credenciais, latência e falhas de um serviço
  externo.
- Ruim, porque a comparação byte a byte do validador deixaria de ser
  confiável.

## Consequences

A skill publicada no Agent Card inclui um exemplo completo do formato, que
passa a fazer parte do contrato público. Alterar a sintaxe quebra os clientes
existentes. Os campos têm ordem fixa e um único espaço entre eles, e somente o
nome do responsável pode conter espaços. Uma escolha fora da lista não gera
erro: a Task repete a mesma pergunta e continua pausada.

O parser não valida sala, horário ou política. Um identificador inexistente
segue até o servidor MCP, que devolve a mensagem de negócio, e o agente a
preserva na Task. Isso evita duas fontes de regra, ao custo de uma viagem de
rede para erros simples.

A entrada em linguagem natural pode ser oferecida por outro agente que traduza
o texto livre para este formato e chame o endpoint A2A. A suíte de
conformidade procura pacotes conhecidos de LLM nos manifestos e nos locks e
reprova a entrega se encontrar algum. Mudar esta decisão exige alterar também
essa auditoria, que usa uma lista de nomes e não detecta chamadas HTTP diretas
a um provedor.

## References

- `agente/tarefas.py:54-66`
- `agente/tarefas.py:146-159`
- `agente/a2a.py:35-54`
- `agente/tests/test_conformidade_e2e.py:610-683`
- `docs/PRD.md:471-472`
