# Plano de implementação da ponte

## Pré-requisitos

- F01 a F07 concluídas e integradas em `feature/dev`.
- Python 3.10+, `uv` e os ambientes dos dois projetos sincronizados com os locks atuais. Nenhuma dependência nova.
- `MCP_URL` e `AGENTE_PORT` no agente. Somente o processo MCP recebe `REQUEST_STATE_SECRET`.

## Fase única — Pausa íntegra diante de texto inválido

A única mudança de produção fica em `agente/a2a.py`. O contrato do [§5 da especificação](spec.md) está fechado, então a autoria dos [casos](tests.md) pode ocorrer em paralelo, em arquivos novos e sem disputa com este passo.

**1. Entrada do endpoint A2A** - Recusar como JSON inválido o corpo que contenha texto impossível de representar em UTF-8, antes de consultar ou alterar qualquer Task. Preservar o tratamento atual dos demais pedidos e a pausa em andamento.
