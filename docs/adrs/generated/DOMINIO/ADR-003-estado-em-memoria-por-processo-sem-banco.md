# ADR-003: Estado em memória por processo, sem banco de dados

**Status:** Accepted  
**Date:** 2026-12-29

**Related to:**

- [ADR-001: Dois processos HTTP com projetos uv independentes](../INFRA/ADR-001-dois-processos-http-com-projetos-uv-independentes.md)
- [ADR-004: Conflito de sala resolvido por MRTR sem sessão](../MRTR/ADR-004-conflito-resolvido-por-mrtr-sem-sessao.md)
- [ADR-009: Pausa MRTR traduzida em Task com estado privado](../A2A/ADR-009-pausa-mrtr-como-task-com-estado-privado.md)

## Context and Problem Statement

O sistema mantém dois conjuntos de estado. O servidor MCP guarda o catálogo, a
agenda e a política. O agente guarda as Tasks A2A com seu histórico e
artefatos. O starter entrega os dados do domínio em arquivos JSON e Markdown
que não podem ser alterados.

O enunciado permite reservas em memória, exige que elas sejam visíveis às
consultas seguintes do mesmo processo e dispensa a sobrevivência a um
reinício. Também avisa que uma entrega com ORM, banco e camada de serviços
trabalhou no lugar errado, porque o foco é protocolo.

A exceção é a conversa pausada no MCP, que deve continuar válida depois de um
reinício. Esse requisito é atendido pelo token descrito na decisão sobre MRTR,
e não por armazenamento no servidor.

## Decision Drivers

- O foco do projeto é a ponte entre protocolos, com domínio deliberadamente
  simples.
- Os arquivos de `dados/` são somente leitura.
- Novas reservas devem aparecer imediatamente nas consultas do mesmo processo.
- Persistência em disco e controle de concorrência de escrita estão fora de
  escopo.
- O avaliador reinicia os processos para voltar à agenda inicial.

## Considered Options

1. Estruturas em memória em cada processo
2. Banco de dados com ORM
3. Gravação das reservas em arquivo JSON

## Decision Outcome

Chosen option: "Estruturas em memória em cada processo", porque atende a todos
os requisitos de visibilidade com o menor custo e mantém os arquivos do
starter intactos. A agenda fica em `Dados`, carregada uma vez na
inicialização, e as Tasks ficam em `Tarefas`, com uma instância por aplicação.

## Pros and Cons of the Options

### Estruturas em memória em cada processo

- Bom, porque não acrescenta dependências, migrações nem serviço externo.
- Bom, porque reiniciar o processo restaura um estado conhecido, o que
  simplifica testes e avaliação.
- Bom, porque `Dados` e `Tarefas` são instâncias isoladas, criadas por
  processo ou por teste.
- Ruim, porque reservas e Tasks se perdem no encerramento.
- Ruim, porque não permite mais de uma réplica, pois cada uma teria a própria
  agenda.

### Banco de dados com ORM

- Bom, porque preservaria reservas e Tasks e permitiria transações entre
  réplicas.
- Ruim, porque está excluído pelo enunciado e pelo PRD, e deslocaria o esforço
  para fora do foco.

### Gravação das reservas em arquivo JSON

- Bom, porque preservaria a agenda sem um serviço externo.
- Observação: alternativa reconstruída nesta análise, sem registro nas specs.
  Exigiria outro arquivo, já que `dados/` é imutável, e tratamento de escrita
  parcial.

## Consequences

Reiniciar o servidor MCP descarta as reservas criadas e recomeça a sequência
de identificadores a partir do maior valor do arquivo. O mesmo `res-0003` pode
designar reservas diferentes antes e depois do reinício, e um cliente não deve
tratá-lo como identificador permanente.

Reiniciar o agente descarta as Tasks e as pausas. O `requestState` ainda seria
válido no servidor, mas ninguém mais o possuiria para retomar a conversa. As
Tasks também não são removidas durante a vida do processo, então o consumo de
memória cresce com o número de pedidos.

A decisão limita cada lado a um único processo. Se o produto precisar de
retenção ou réplicas, a agenda exige armazenamento compartilhado com escrita
atômica, e este ADR deve ser substituído.

## References

- `servidor-mcp/dominio.py:9-25`
- `servidor-mcp/dominio.py:49-66`
- `servidor-mcp/reservas.py:46-68`
- `agente/tarefas.py:69-101`
- `docs/PRD.md:474-478`
