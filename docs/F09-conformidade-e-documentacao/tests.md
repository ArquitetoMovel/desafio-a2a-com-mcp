# Casos de teste: F09 Conformidade End-to-End e Documentação de Entrega

## Resumo de cobertura

| Tipo | Casos | Objetivo |
|---|---|---|
| Unitário (auditoria) | 4 | 100% das regras de estrutura do `README.md`, segurança estática, isolamento sem LLM e integridade do starter |
| Integração | 5 | Auxiliar de reinício de subprocessos, isolamento de F06, passos 7–13 do avaliador e critério cross-feature `F05 + F08 → F09` |
| E2E | 2 | Execução completa do `validador/validar.py` (36/36 + `stderr`) e reprodutibilidade integral em clone limpo local |

## Rastreabilidade

Numeração alinhada ao [PRD §9, F09](../PRD.md) e à seção *Cross-Feature Integration*.

| Critério de aceite / requisito | Casos de teste |
|---|---|
| AC01 — `validador/validar.py` (Python 3.10+, processos recém-iniciados) passa nas 36 verificações (`36 passaram, 0 falharam`) com código de saída `0` | TC10, TC11 |
| AC02 — Executar os 13 passos em clone limpo conforme F09, restaurando a agenda antes dos passos 7 e 9 e reiniciando apenas o MCP entre as rodadas do passo 12; conferir logs e testes complementares | TC06, TC07, TC08, TC09, TC10, TC11 |
| AC03 — Entrega reproduzível em clone limpo com estrutura original preservada, `git diff` com código `0` e `git status` vazio em `dados/`, `validador/` e `exemplos/` (ver nota de publicação remota na `main` em *Fora do escopo automatizado*) | TC04, TC11 |
| AC04 — `README.md` contém as quatro seções obrigatórias (`Como rodar`, `Onde a ponte acontece`, `Decisões técnicas` e `Saída do validador` com bloco 36/36) e nenhum valor real de `REQUEST_STATE_SECRET` | TC01, TC02 |
| I01 (`F05 + F08 → F09`) — Pausar uma Task pelo A2A, reiniciar apenas o MCP com a mesma chave, retomar antes da expiração e confirmar por `GetTask` o artifact da alternativa escolhida | TC05, TC09 |
| R01 (PRD §6) — Ausência de segredos hardcoded no código/README, ausência de dependências de SDK de LLM e ausência de importação de `servidor-mcp/` em `agente/` | TC03 |
| R02 (PRD §6, passos 5–6) — Execução isolada de F06 confirmando `tools/list` e `resources/read` antes do primeiro `tools/call`, mesmo `trace-id` em todas as chamadas da Task (incluindo retomada sem reenvio de `traceparent`) e IDs JSON-RPC distintos | TC06, TC10 |
| E01 (Passo 11) — `requestState` com um caractere adulterado recebe HTTP `400` e `-32602` sem gravar reserva | TC08 |
| E02 (Passo 13) — Conflito com `clientCapabilities: {}` recebe HTTP `400`, `-32021` e `data.requiredCapabilities` | TC08 |
| E03 (Borda negativa de reinício) — Reiniciar apenas o MCP com outra `REQUEST_STATE_SECRET` entre pausa e retomada via A2A rejeita *fail-closed* (`TASK_STATE_FAILED`) sem gravação nem vazamento | TC09 |
| E04 (Passo 10) — `SendMessage` com `sala=sala-inexistente` termina a Task em `TASK_STATE_FAILED` com `Sala inexistente: sala-inexistente` em `status.message` e `history` | TC07 |
| E05 (Validação dos auditores) — Auditores de `README.md`, segredos, LLM e import cruzado rejeitam amostras sintéticas inválidas | TC02, TC03 |

## Casos de teste unitários e de auditoria

### TC01 — Auditoria estrutural e factual do `README.md` de entrega
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_auditoria_readme_obrigatorio`
- **Tipo:** unit
- **Pré-condições:** `README.md` final gravado na raiz do repositório junto ao código real de `servidor-mcp/` e `agente/`.
- **Passos:** Ler `README.md`, verificar a existência e a ordem das seções `Como rodar`, `Onde a ponte acontece`, `Decisões técnicas` e `Saída do validador`, conferir se os caminhos e símbolos apontados existem nos arquivos reais do repositório, conferir menções às decisões obrigatórias (`900`, `RequestStateSecurity`, `RequestStateBoundary`, `central-de-salas`, `Tarefas._tarefas`, `Tarefas._pausas`, `A2A-Version`, `result.task` e `result`), conferir o bloco de saída com `PASS 01` a `PASS 36` e o resumo 36/36, e varrer o documento em busca de segredo hexadecimal real.
- **Resultado esperado:** Todas as quatro seções obrigatórias estão presentes e preenchidas, todos os arquivos/símbolos da ponte existem no código real, todas as 36 linhas `PASS` e o resumo `resumo: 36 passaram, 0 falharam, de 36 verificacoes` aparecem sem nenhuma linha `FAIL`, e nenhum literal hexadecimal >= 64 caracteres de `REQUEST_STATE_SECRET` aparece no arquivo.
- **Cobre:** AC04

### TC02 — Rejeição de `README.md` incompleto ou com segredo exposto
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_auditoria_readme_obrigatorio`
- **Tipo:** unit
- **Pré-condições:** Função auxiliar de auditoria do `README.md` disponível para receber texto em memória.
- **Passos:** Submeter ao auditor amostras sintéticas defeituosas: (a) omitindo a seção `Onde a ponte acontece`, (b) contendo um valor hexadecimal sintético de 64 caracteres atribuído a `REQUEST_STATE_SECRET`, e (c) contendo saída parcial do validador com menos de 36 `PASS` ou com uma linha `FAIL`.
- **Resultado esperado:** O auditor reprova explicitamente cada uma das três variantes defeituosas indicando a violação detectada.
- **Cobre:** AC04, E05

### TC03 — Auditoria estática de segurança, isolamento de processos e ausência de LLM
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_auditoria_seguranca_isolamento_e_sem_llm`
- **Tipo:** unit
- **Pré-condições:** Arquivos `pyproject.toml`, `uv.lock` e módulos `.py` de produção presentes em `servidor-mcp/` e `agente/`.
- **Passos:** Inspecionar `pyproject.toml` e `uv.lock` de ambos os projetos contra a lista de SDKs/provedores de LLM proibidos; analisar o AST dos módulos de produção de `agente/` para descartar imports de `servidor`, `transporte`, `dominio`, `consultas`, `reservas` ou `mrtr`; varrer o código de produção contra segredos hardcoded de `REQUEST_STATE_SECRET`; em seguida, exercitar os verificadores sobre amostras sintéticas contendo uma dependência de LLM, um import cruzado e um segredo hexadecimal hardcoded.
- **Resultado esperado:** O repositório real passa em todas as verificações sem violações e cada amostra sintética inválida é detectada e rejeitada pelo respectivo verificador.
- **Cobre:** R01, E05

### TC04 — Integridade do starter contra o commit original e estrutura obrigatória
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_integridade_starter_e_estrutura`
- **Tipo:** unit
- **Pré-condições:** Repositório Git com o commit starter `263f17e202fd861d14aa7a5e6a539d13a62857c3` acessível no histórico.
- **Passos:** Executar `git diff --exit-code 263f17e202fd861d14aa7a5e6a539d13a62857c3 HEAD -- dados/ validador/ exemplos/` e `git status --porcelain --untracked-files=all -- dados/ validador/ exemplos/` na raiz do repositório, além de conferir a presença dos arquivos/diretórios obrigatórios do starter (`README.md`, `dados/salas.json`, `dados/reservas.json`, `dados/politica-de-uso.md`, `validador/validar.py`, `exemplos/wire/`, `servidor-mcp/` e `agente/`).
- **Resultado esperado:** O `git diff` encerra com código `0`, o `git status` retorna saída estritamente vazia e toda a estrutura obrigatória do starter está preservada.
- **Cobre:** AC03

## Casos de teste de integração

### TC05 — Reinício controlado do servidor MCP com porta e chave explícitas no auxiliar de processos
- **Alvo:** `agente/tests/test_fundacao.py::test_servidor_porta_e_chave_explicitas`
- **Tipo:** integration
- **Pré-condições:** Ambiente `.venv` de `servidor-mcp/` sincronizado e uma porta local livre obtida para o teste.
- **Passos:** Iniciar o processo MCP via `servidor(self, MCP, porta=porta_fixa, REQUEST_STATE_SECRET=chave_fixa)`, enviar uma consulta simples, encerrar o processo, reiniciar imediatamente na mesma `porta_fixa` com a mesma `chave_fixa` e validar também a chamada sem parâmetros extras.
- **Resultado esperado:** Ambas as inicializações anunciam `{"evento": "pronto", "porta": porta_fixa, "endpoint": "/mcp"}` em `stderr`, mantêm `stdout` vazio, nunca expõem `chave_fixa` nos logs e preservam o comportamento retrocompatível quando `porta` e `REQUEST_STATE_SECRET` são omitidos.
- **Cobre:** I01

### TC06 — Isolamento de F06: descoberta, propagação de `trace-id` sem reenvio e IDs distintos
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_isolamento_f06_descoberta_trace_e_ids`
- **Tipo:** integration
- **Pré-condições:** Dois processos reais recém-iniciados (MCP e agente) sem nenhuma requisição paralela externa.
- **Passos:** Gerar um `trace-id` exclusivo de 32 caracteres hexadecimais, enviar `SendMessage` pedindo `sala-garagem` 14h–15h (`Marty`) com header `traceparent`, continuar com `escolha=sala-fusca` **omitindo** o header `traceparent`, encerrar os processos e inspecionar todos os eventos `chamada` no `stderr` do servidor MCP.
- **Resultado esperado:** O `stderr` registra exatamente a sequência `tools/list`, `resources/read`, `tools/call` (pausa) e `tools/call` (retry), todos carregando o mesmo `trace-id` original e quatro valores distintos de `id` JSON-RPC, confirmando a descoberta antes do primeiro `tools/call` e a persistência do rastreamento na retomada.
- **Cobre:** AC02, R02

### TC07 — Passos 7 a 10 do avaliador com restauração de agenda antes dos passos 7 e 9
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_passos_7_a_10_avaliador`
- **Tipo:** integration
- **Pré-condições:** Agente conectado ao servidor MCP iniciado em porta fixa com agenda inicial restaurada; payload base lido de `exemplos/wire/08-a2a-send-message.json`.
- **Passos:** No passo 7, enviar `SendMessage` de `sala-garagem` 14h–15h (`Marty`) e conferir a pausa; no passo 8, continuar com `escolha=sala-mirante` e consultar por `GetTask`; reiniciar o processo MCP na mesma porta para restaurar a agenda inicial antes do passo 9; repetir o pedido do passo 7, responder `escolha=recusar` e consultar disponibilidade; no passo 10, enviar nova Task com `sala=sala-inexistente` e consultar `GetTask`.
- **Resultado esperado:** Passos 7 e 9 pausam em `TASK_STATE_INPUT_REQUIRED` com exatamente `alternativas: sala-fusca, sala-mirante`; passo 8 termina em `TASK_STATE_COMPLETED` e `GetTask` devolve o artifact `reserva` com `sala: "sala-mirante"` e `politica: "2026-11-01"`; passo 9 termina em `TASK_STATE_CANCELED` sem gravar reserva em `sala-fusca` nem `sala-mirante`; passo 10 termina em `TASK_STATE_FAILED` com `Sala inexistente: sala-inexistente` em `status.message` e `history`, confirmado em `GetTask`.
- **Cobre:** AC02, E04

### TC08 — Passos 11, 12 (MCP direto) e 13 do avaliador contra o servidor MCP real
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_passos_11_a_13_mcp_direto`
- **Tipo:** integration
- **Pré-condições:** Servidor MCP iniciado com chave fixa conhecida `REQUEST_STATE_SECRET` e agenda inicial; payloads base lidos de `exemplos/wire/03-tools-call-conflito-input-required.json` e `exemplos/wire/06-erro-32021-sem-elicitation.json`.
- **Passos:** No passo 11, obter `requestState` do conflito em `sala-garagem` 14h–15h, alterar um caractere e reenviar o retry, consultando depois a disponibilidade; no passo 12 direto, obter novo `requestState` intacto, reiniciar o servidor MCP mantendo a mesma chave, enviar o retry com novo `id` JSON-RPC aceitando `sala-mirante` e consultar a agenda; no passo 13 (com agenda limpa garantindo alternativa disponível), enviar o conflito em `sala-garagem` 14h–15h com `clientCapabilities: {}`.
- **Resultado esperado:** Passo 11 devolve HTTP `400` e erro JSON-RPC `-32602` sem gravar reserva; passo 12 devolve `resultType: "complete"`, `isError: false`, `sala: "sala-mirante"` e reserva visível em `consultar_disponibilidade`; passo 13 devolve HTTP `400`, erro JSON-RPC `-32021` e `data.requiredCapabilities` igual a `{"elicitation": {"form": {}}}`.
- **Cobre:** AC02, E01, E02

### TC09 — Cross-Feature `F05 + F08 → F09` (Passo 12 via A2A) e cenário negativo com chave divergente
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_reinicio_mcp_via_a2a_e_chave_divergente`
- **Tipo:** integration
- **Pré-condições:** Dois processos reais (MCP em porta fixa com chave `K1`, agente apontando para essa `MCP_URL` e mantido vivo durante todo o cenário).
- **Passos:** (a) Caminho principal: enviar `SendMessage` para `sala-garagem` 14h–15h pausando a Task (`alternativas: sala-fusca, sala-mirante`); encerrar e reiniciar **apenas o processo MCP** na mesma porta com a mesma chave `K1`; enviar `SendMessage` de continuação com `escolha=sala-mirante` antes da expiração; consultar `GetTask` no agente e `consultar_disponibilidade` no MCP reiniciado. (b) Cenário negativo: pausar nova Task para `sala-fusca` 16h–17h; reiniciar **apenas o processo MCP** na mesma porta usando uma chave diferente `K2`; enviar continuação com `escolha=sala-garagem`; consultar `GetTask` e a agenda do MCP.
- **Resultado esperado:** Em (a), a Task conclui em `TASK_STATE_COMPLETED`, `GetTask` retorna o artifact `reserva` com `sala: "sala-mirante"` e `politica: "2026-11-01"`, a reserva existe na agenda do MCP reiniciado e nenhum `requestState` aparece nas respostas A2A ou nos logs; em (b), a retomada falha *fail-closed* encerrando a Task em `TASK_STATE_FAILED` com `MCP -32602: Parâmetros inválidos ou retomada rejeitada.`, a pausa privada é descartada, `sala-garagem` 16h–17h permanece livre e nenhum token ou segredo vaza.
- **Cobre:** AC02, I01, E03

## Casos de teste E2E

### TC10 — Conformidade integral com `validador/validar.py` (36/36 `PASS`) e auditoria de `stderr`
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_validador_36_pass_e_stderr`
- **Tipo:** e2e
- **Pré-condições:** Dois processos reais (`servidor` e `agente_salas`) recém-iniciados em portas livres com agenda limpa.
- **Passos:** Consultar `GET /.well-known/agent-card.json` conferindo conformidade com `exemplos/wire/07-a2a-agent-card.json`; executar `validador/validar.py --agente <url_agente> --mcp <url_mcp>` usando `sys.executable` (Python 3.10+); extrair o `trace-id` da primeira linha da saída; encerrar os processos e auditar o `stderr` coletado do servidor MCP.
- **Resultado esperado:** Agent Card responde HTTP `200` com interface JSONRPC v1.0 e skill `reservar-sala`; o validador termina com código `0`, imprime todas as 36 verificações `PASS 01` a `PASS 36` e o resumo `resumo: 36 passaram, 0 falharam, de 36 verificacoes`; o `stderr` do MCP comprova `tools/list` anterior ao primeiro `tools/call` do agente, o `trace-id` do validador propagado nas chamadas da Task e o par de `tools/call` de pausa/retomada com IDs JSON-RPC distintos, sem vazamento de segredo ou `requestState`.
- **Cobre:** AC01, AC02, R02

### TC11 — Reprodutibilidade completa em clone limpo local
- **Alvo:** `agente/tests/test_conformidade_e2e.py::test_clone_limpo_local_end_to_end`
- **Tipo:** e2e
- **Pré-condições:** Repositório local com o código de `servidor-mcp/`, `agente/` e arquivos do starter commitados em `HEAD`, e `uv` disponível no ambiente.
- **Passos:** Criar diretório temporário, executar `git clone --no-hardlinks` do repositório local para o diretório temporário (confirmando ausência prévia de `.venv/`), rodar `uv sync --locked` em `servidor-mcp/` e `agente/` dentro do clone limpo, subir os dois processos a partir do clone limpo com `REQUEST_STATE_SECRET` gerada em ambiente, validar `GET /.well-known/agent-card.json` e executar `validador/validar.py` do próprio clone limpo contra os processos recém-iniciados.
- **Resultado esperado:** Ambas as sincronizações `uv sync --locked` encerram com `0`, ambos os processos inicializam com `pronto` sem depender de nenhum arquivo não rastreado do workspace original, o Agent Card responde HTTP `200` e o validador termina com `36 passaram, 0 falharam, de 36 verificacoes` e código de saída `0`.
- **Cobre:** AC01, AC02, AC03

## Fora do escopo automatizado

- **Publicação e conferência remota na branch `main` do fork público no GitHub:** o merge de `feature/dev` para `main`, o `git push origin main` e o clone externo via URL pública (`https://github.com/ArquitetoMovel/desafio-a2a-com-mcp.git`, branch `main`) permanecem como etapa manual final de entrega, pois testes automatizados não devem modificar branches remotas, executar push nem depender de conectividade externa.
- **Captura inicial da saída 36/36 nas portas padrão fixas `7300` e `7301` em terminais separados:** a suíte automatizada (`TC10`, `TC11`) usa portas livres dinâmicas para evitar colisão com serviços locais; a execução real nas portas padrão `7300`/`7301` seguindo literalmente o `README.md` é feita na Fase 2 da implementação para colar a saída real na seção `Saída do validador` (cuja presença, integridade e completude são então verificadas automaticamente por `TC01`).
