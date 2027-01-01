# Plano de implementação das consultas e da política

## Pré-requisitos

- F01 e F02 concluídas, com dados carregados, registro e transporte disponíveis.
- Python 3.10+, `uv`, `mcp==2.0.0` e `REQUEST_STATE_SECRET` válido no processo MCP.

## Fase 1 — Consultas e descoberta no servidor MCP

**1. Contratos** - Preparar as definições das três ferramentas e da política conforme a [especificação](spec.md).

**2. Política de uso** - Disponibilizar a validação comum das solicitações de consulta e reserva com as mensagens de negócio previstas.

**3. Disponibilidade** - Identificar os conflitos de cada sala no estado atual da agenda.

**4. Operações MCP** - Disponibilizar o catálogo, a consulta de horários e o texto integral da política. Recusar explicitamente as reservas enquanto a escrita estiver indisponível.

**5. Inicialização** - Conectar as operações aos dados do processo e publicá-las pelo transporte existente.
