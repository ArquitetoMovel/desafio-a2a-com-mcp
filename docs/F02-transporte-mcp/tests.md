# Casos de teste do transporte MCP

## Cobertura

| Tipo | Casos | Objetivo |
|---|---|---|
| Integração em F02 | 13 | Processo, HTTP, callbacks do SDK, erros e logs |
| Integração futura | 3 | Serviços reais de F03, F04 e F05 |

## Rastreabilidade

| Ref. | Critério do [PRD §9](../PRD.md) | Casos |
|---|---|---|
| AC01 | O servidor MCP sobe na porta `7301` em Streamable HTTP (`/mcp`), declara capabilities de `tools` e `resources` e responde sem manter sessão entre requisições | TC01, TC02, TC03, TC05 |
| AC02 | `server/discover` anuncia a revisão `2026-07-28` e as capabilities `tools` e `resources`. Uma versão sem suporte, igual no corpo e no header, recebe `-32022` com as versões solicitada e suportadas. | TC02, TC09 |
| AC03 | **[Validador 04]** Requisição sem `io.modelcontextprotocol/protocolVersion` no `_meta` recebe erro JSON-RPC `-32602` e HTTP `400` | TC06 |
| AC04 | **[Validador 05]** Requisição sem `io.modelcontextprotocol/clientCapabilities` no `_meta` recebe erro JSON-RPC `-32602` e HTTP `400` | TC07 |
| AC05 | **[Validador 06]** `tools/call` para tool inexistente (`voar_delorean`) é recusado por erro JSON-RPC `-32602` ou por `isError: true` | TC10 |
| AC06 | Com `_meta` válido, um header espelhado obrigatório ausente ou divergente resulta em `-32020` e HTTP `400`. Testar `Mcp-Name` em `tools/call` e `resources/read` e confirmar que `tools/list` funciona sem ele. `Origin` inválido recebe HTTP `403`. | TC03, TC08, TC11 |
| AC07 | Cada requisição recebida pelo servidor MCP é registrada no `stderr` contendo, no mínimo, método, `id` JSON-RPC e o valor de `traceparent` quando presente em `_meta` | TC13 |
| I01 | **F01 → F02:** A porta MCP (`7301`) e o logger em `stderr` configurados em F01 são utilizados pelo transporte Streamable HTTP em F02 para atender `POST /mcp` e registrar método, `id` e `traceparent` | TC01, TC13 |
| I02 | **F01 + F02 → F03:** O catálogo de 5 salas, as 2 reservas iniciais e `dados/politica-de-uso.md` carregados em F01 são expostos pelo transporte stateless de F02 através de `listar_salas`, `consultar_disponibilidade` e `politica://uso` em F03 | TC14 |
| I03 | **F01 + F02 + F03 → F04:** A tool `reservar_sala` (F04), registrada no transporte de F02, reutiliza o validador de política/conflitos de F03 e muta o estado em memória de reservas de F01 tornando novas reservas imediatamente visíveis em `consultar_disponibilidade` | TC15 |
| I04 | **F01 + F02 + F04 → F05:** Quando `reservar_sala` (F04) detecta conflito, F05 consulta `clientCapabilities` fornecidas por F02, calcula alternativas sobre o catálogo/reservas de F01 e protege `requestState` com `REQUEST_STATE_SECRET` de F01, persistindo a reserva escolhida via F04 no retry | TC16 |

## Integração em F02

Usar chave aleatória por processo. O pedido base segue `request.body` e headers dos [exemplos](../../exemplos/wire/) 01, 02 e 05, com método e espelhos coerentes e ID novo. Variar IDs inteiros e strings, inclusive sem `clientInfo`, como em [validar.py](../../validador/validar.py). Nos erros JSON-RPC conferir a ausência de `result`, o ID quando válido, a mensagem e a ausência de efeitos. Executar TC01 e TC13 por HTTP real. Nos demais, admitir HTTP em memória com o ciclo de vida do aplicativo SDK ativo.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC01 | `test_boot_mcp` | Ambiente válido, porta livre | Iniciar sem `MCP_PORT` e repetir com porta alternativa. Aguardar prontidão com prazo, chamar `POST /mcp` e encerrar o filho mesmo em falha. | Porta 7301 e depois a configurada, evento `pronto` com `/mcp`, HTTP 200, processo vivo após resposta e `stdout` vazio. Manter os testes de inicialização inválida com saída imediata. | AC01, I01 |
| TC02 | `test_descoberta` | Processo novo | Enviar `server/discover` sem `Mcp-Name` e com capacidades vazias. | JSON 200, mesmo ID, `complete`, revisão `2026-07-28`, capacidades `tools` e `resources`, `_meta["io.modelcontextprotocol/serverInfo"]` com `central-de-salas` e `1.0.0`. Sem sessão. | AC01, AC02 |
| TC03 | `test_listagens` | Registro vazio isolado | Começar por `tools/list`, depois `resources/list`, sem `Mcp-Name`. | HTTP 200, `complete`, arrays vazios correspondentes, sem cookie, SSE ou `Mcp-Session-Id`. | AC01, AC06 |
| TC04 | `test_registro` | Tool e resource sintéticos apenas na fixture | Listar ambos e chamar cada um com seu espelho correto. | Definições anunciadas, um callback correspondente por operação, parâmetros e contexto corretos, JSON 200 com os resultados dos callbacks. | Registro F03–F05 |
| TC05 | `test_isolamento` | Mesmo aplicativo, callback observável | Alternar chamadas com formulário e trace, com `{}` sem trace e sem `_meta`. | Dois contextos distintos com valores exatos das chamadas e ID preservado. Terceira recebe 400 e `-32602` sem reutilizar contexto. | AC01, AC07 |
| TC06 | `test_meta` | Pedido de `listar_salas` com headers completos | Remover apenas versão de `_meta`. Repetir com valor não textual. | 400 e `-32602` identificando `protocolVersion`. | AC03, validador 04 |
| TC07 | `test_meta` | Mesmo pedido | Omitir capacidades e repetir com nulo, lista ou string. | 400 e `-32602` identificando `clientCapabilities`. | AC04, validador 05 |
| TC08 | `test_espelhos` | Corpo válido | Omitir, duplicar e divergir versão e método separadamente. Repetir para `Mcp-Name` em chamada e leitura, incluindo `=?base64?!!!?=`. Variar caixa do nome do header válido. | 400 e `-32020` para cada defeito, inclusive versão legada divergente. Alterar apenas a caixa do nome do header mantém o sucesso. | AC06 |
| TC09 | `test_versao` | Demais espelhos válidos | Enviar `2025-11-25` e depois `2099-01-01` no header e corpo. | Em ambos, 400 e `-32022`, `error.data.requested` igual ao valor enviado e `supported` igual a `["2026-07-28"]`. | AC02 |
| TC10 | `test_desconhecidos` | Registro vazio | Chamar `voar_delorean` e ler `politica://inexistente` com os espelhos corretos. | Ambos recebem 400 e `-32602`. | AC05, validador 06 |
| TC11 | `test_origem` | Listagem válida | Omitir `Origin`, enviar origem local válida, depois externa, vazia, repetida, `null`, com credenciais, caminho, porta inválida ou domínio `localhost.example`. | HTTP 200 nos dois primeiros casos. Demais recebem 403 antes do despacho. | AC06 |
| TC12 | `test_envelope` | Headers HTTP válidos | Enviar JSON truncado, depois array, objeto sem método, ID booleano e versão JSON-RPC errada. | HTTP 400 com `-32700` no primeiro e `-32600` nos demais. ID nulo quando ilegível. | Erros do §6 |
| TC13 | `test_log_http` | Processo com saídas capturadas | Enviar sucessos e recusas, inclusive JSON truncado, variando o trace. Incluir marcadores sintéticos em argumentos e token. | Uma linha JSON `chamada` por POST com método e ID ou nulos se ilegíveis, trace exato se enviado. Sem trace herdado, segredo, marcadores ou saída em `stdout`. | AC07, I01 |

## Integrações futuras

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC14 | HTTP → F03 | Agenda inicial e consultas registradas | Listar salas, consultar os dois horários ocupados e ler `politica://uso`. | Cinco salas, conflitos das duas reservas iniciais e Markdown integral. | I02 |
| TC15 | HTTP → F04 | Consulta e reserva registradas | Reservar intervalo livre válido e consultar o mesmo intervalo. | Confirmação e conflito imediato com o mesmo ID de reserva. | I03 |
| TC16 | HTTP → F05 | Agenda inicial e chave válida | Pedir Garagem às 14h de 03/11/2026 por uma hora sem e com formulário. Retomar com novo ID, chave de elicitação e token da rodada. | Sem suporte, 400 e `-32021` com `requiredCapabilities`. Com suporte, `input_required`, depois `complete` e reserva da alternativa escolhida confirmada por consulta. | I04 |
