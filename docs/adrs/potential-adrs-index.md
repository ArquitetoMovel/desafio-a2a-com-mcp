# Índice de decisões arquiteturais

Identificação realizada em 2026-12-31 sobre o commit `7702c41`. As nove decisões abaixo foram formalizadas, e nenhuma ficou na faixa `consider/` (75 a 99 pontos).

As pontuações são estimativas da análise segundo a escala do plugin, úteis apenas para priorização.

| ADR | Módulo | Pontos | Situação | Análise |
|---|---|---|---|---|
| [ADR-001: Dois processos HTTP com projetos uv independentes](./generated/INFRA/ADR-001-dois-processos-http-com-projetos-uv-independentes.md) | INFRA | 140 | Aceito | [evidências](./potential-adrs/done/INFRA/dois-processos-http-com-projetos-uv-independentes.md) |
| [ADR-002: SDK MCP de baixo nível com validação ASGI na borda](./generated/TRANSPORTE/ADR-002-sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md) | TRANSPORTE | 125 | Aceito | [evidências](./potential-adrs/done/TRANSPORTE/sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md) |
| [ADR-003: Estado em memória por processo, sem banco de dados](./generated/DOMINIO/ADR-003-estado-em-memoria-por-processo-sem-banco.md) | DOMINIO | 120 | Aceito | [evidências](./potential-adrs/done/DOMINIO/estado-em-memoria-por-processo-sem-banco.md) |
| [ADR-004: Conflito de sala resolvido por MRTR sem sessão](./generated/MRTR/ADR-004-conflito-resolvido-por-mrtr-sem-sessao.md) | MRTR | 140 | Aceito | [evidências](./potential-adrs/done/MRTR/conflito-resolvido-por-mrtr-sem-sessao.md) |
| [ADR-005: Proteção AEAD do requestState pelo SDK](./generated/MRTR/needs-input/ADR-005-protecao-aead-do-request-state-pelo-sdk.md) | MRTR | 110 | Aceito, com pergunta aberta | [evidências](./potential-adrs/done/MRTR/protecao-aead-do-request-state-pelo-sdk.md) |
| [ADR-006: Cliente MCP explícito, sem callback de elicitação](./generated/HOST/ADR-006-cliente-mcp-explicito-sem-callback-de-elicitacao.md) | HOST | 120 | Aceito | [evidências](./potential-adrs/done/HOST/cliente-mcp-explicito-sem-callback-de-elicitacao.md) |
| [ADR-007: Servidor A2A próprio sobre Starlette](./generated/A2A/needs-input/ADR-007-servidor-a2a-proprio-sobre-starlette.md) | A2A | 125 | Aceito, com pergunta aberta | [evidências](./potential-adrs/done/A2A/servidor-a2a-proprio-sobre-starlette.md) |
| [ADR-008: Agente determinístico, sem LLM](./generated/A2A/ADR-008-agente-deterministico-sem-llm.md) | A2A | 125 | Aceito | [evidências](./potential-adrs/done/A2A/agente-deterministico-sem-llm.md) |
| [ADR-009: Pausa MRTR traduzida em Task com estado privado](./generated/A2A/ADR-009-pausa-mrtr-como-task-com-estado-privado.md) | A2A | 130 | Aceito | [evidências](./potential-adrs/done/A2A/pausa-mrtr-como-task-com-estado-privado.md) |

## Perguntas abertas

- **ADR-005** — haverá rotação de `REQUEST_STATE_SECRET` sem interromper pausas ativas?
- **ADR-005** — a reutilização do token dentro do TTL é um risco aceito ou deve ser corrigida?
- **ADR-007** — um SDK A2A foi avaliado? Qual motivo levou à implementação própria?

## Candidatas descartadas ou consolidadas

| Candidata | Motivo |
|---|---|
| Logs JSON em `stderr` e propagação de `traceparent` | Sem a base do Passo 0, fica abaixo de 75 pontos. Tratada nas consequências dos ADRs 002 e 006. |
| Prazo único de 20 s e ausência de nova tentativa de escrita | Granularidade menor. Consolidada no ADR-006. |
| TTL de 900 s, audiência fixa e formato da chave | Parâmetros da proteção do token. Consolidados no ADR-005. |
| Pins exatos com marcadores por versão do Python | Consolidada no ADR-001. |
| Registro com callbacks `ao_conflitar` e `ao_retomar` | Afeta poucos arquivos e tem troca simples. |
| Schemas gerados por modelos Pydantic | Implementação localizada em `consultas.py`. |
| Fuso fixo `-03:00`, janela, duração e ordem das alternativas | Regras de negócio definidas no PRD. |
| Aceite condicionado aos 36 casos do validador | Critério de entrega do desafio, sem escolha arquitetural. |
