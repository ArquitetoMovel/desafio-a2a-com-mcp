# ADR-001: Dois processos HTTP com projetos uv independentes

**Status:** Accepted  
**Date:** 2026-12-29

**Related to:**

- [ADR-003: Estado em memória por processo, sem banco de dados](../DOMINIO/ADR-003-estado-em-memoria-por-processo-sem-banco.md)
- [ADR-006: Cliente MCP explícito, sem callback de elicitação](../HOST/ADR-006-cliente-mcp-explicito-sem-callback-de-elicitacao.md)
- [ADR-008: Agente determinístico, sem LLM](../A2A/ADR-008-agente-deterministico-sem-llm.md)

## Context and Problem Statement

A Hill Valley Tech controla cinco salas de reunião em uma planilha sem
validação de conflitos e quer oferecer a reserva como capacidade para outros
agentes. O enunciado do desafio já fixava a direção: as ferramentas de sala
viram um servidor MCP e a reserva vira um agente A2A que qualquer agente da
empresa pode descobrir e chamar.

O agente acumula dois papéis. Por fora é servidor A2A. Por dentro é host MCP.
Com tudo no mesmo repositório e na mesma linguagem, seria fácil importar a
função de reserva direto no agente, o que eliminaria a fronteira de protocolo
que o projeto existe para demonstrar.

Faltava definir como separar as duas partes na execução, nas dependências e no
código, de modo que cada uma pudesse ser instalada, iniciada e reiniciada sem
a outra.

## Decision Drivers

- O enunciado exige dois processos separados, com o agente falando com o
  servidor MCP por HTTP.
- Regras de sala, política, conflitos e alternativas pertencem somente ao
  servidor MCP.
- O servidor MCP precisa reiniciar sozinho entre a pausa e a retomada de uma
  Task.
- A instalação deve ser reproduzível a partir de um clone limpo, com versões
  travadas.
- O validador espera o agente na porta 7300 e o servidor MCP na 7301.

## Considered Options

1. Dois processos com projetos uv próprios
2. Dois processos com um ambiente uv único
3. Processo único com chamada direta às funções do servidor

## Decision Outcome

Chosen option: "Dois processos com projetos uv próprios", porque mantém a
fronteira entre protocolo e domínio verificável em execução e atende à
restrição de dois processos do enunciado. Os diretórios `servidor-mcp/` e
`agente/` têm manifesto, lock, ambiente e suíte de testes próprios, e o único
vínculo entre eles é a URL em `MCP_URL`.

## Pros and Cons of the Options

### Dois processos com projetos uv próprios

- Bom, porque a fronteira de rede impede que o agente use o domínio sem passar
  pelo protocolo.
- Bom, porque cada processo reinicia de forma independente, condição usada no
  passo 12 do avaliador.
- Bom, porque cada lado declara apenas o que usa. O agente não declara
  `pydantic`, e o servidor não declara `httpx2`.
- Ruim, porque há código repetido entre as entradas, como o registro de
  eventos, a validação de porta e a inicialização do Uvicorn.
- Ruim, porque o pin do SDK `mcp` precisa ser atualizado em dois manifestos e
  dois locks.

### Dois processos com um ambiente uv único

- Bom, porque um só manifesto e um só lock reduzem a manutenção de versões.
- Ruim, porque o agente teria os módulos e as dependências do servidor ao
  alcance de um import.
- Ruim, porque a spec de F01 descartou esta opção para manter as instalações
  independentes.

### Processo único com chamada direta às funções do servidor

- Bom, porque elimina a latência de rede e o tratamento de falhas de
  transporte.
- Ruim, porque viola uma restrição não negociável do enunciado.
- Ruim, porque um reinício derrubaria as Tasks e a agenda ao mesmo tempo.

## Consequences

O agente inicia sem o servidor MCP, sem a chave de estado e sem acesso a
`dados/`. O Agent Card e o `GetTask` continuam respondendo quando o MCP está
fora do ar, e só um novo envio percebe a falha.

A separação é auditada por teste: a suíte de conformidade analisa os imports
dos módulos de produção do agente e reprova qualquer referência aos módulos do
servidor. Quem evoluir o projeto deve aceitar a pequena duplicação entre
`servidor.py` e `agente_salas.py` em vez de criar um pacote compartilhado que
reabra o acoplamento.

Os dois processos escutam apenas em `127.0.0.1`. Publicar a solução em rede
exigiria rever essa escolha junto com autenticação, hoje fora de escopo.

## References

- `servidor-mcp/servidor.py:22-102`
- `agente/agente_salas.py:30-85`
- `servidor-mcp/pyproject.toml:1-15`
- `agente/pyproject.toml:1-15`
- `agente/tests/test_conformidade_e2e.py:610-683`
