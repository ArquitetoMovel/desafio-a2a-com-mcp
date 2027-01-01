# Casos de teste da reserva no caminho livre

## Cobertura

| Tipo | Casos | Objetivo |
|---|---|---|
| Unidade | 2 | Gravação em memória e contrato do gancho de conflito para F05 |
| Integração em F04 | 9 | Registro, SDK, HTTP, políticas, persistência em memória e processo real |
| Integração futura | 1 | Retomada MRTR em F05 sobre o gancho e a criação de reserva |

## Rastreabilidade

| Ref. | Critério do [PRD §9](../PRD.md) | Casos |
|---|---|---|
| AC01 | Validador 09, `reservar_sala` para `sala-delorean` devolve `isError: true` e `Sala inexistente: sala-delorean` | TC06, TC11 |
| AC02 | `reservar_sala` livre devolve `complete`, `isError: false`, `structuredContent` completo (`politica: "2026-11-01"`, `motivo: null`) e texto JSON idêntico | TC01, TC03, TC05, TC11 |
| AC03 | Reserva criada fica imediatamente visível em memória para `consultar_disponibilidade` e `reservar_sala` no mesmo processo | TC01, TC04, TC05, TC11 |
| AC04 | `reservar_sala` aplica as mensagens exatas para janela, duração acima de 2 horas e intervalo invertido/vazio | TC07 |
| I01 | F01 + F02 + F03 → F04, registro em F02 reutilizando validador/conflitos de F03 e mutando agenda de F01 com visibilidade imediata em `consultar_disponibilidade` | TC03, TC04, TC07, TC10, TC11 |
| I02 | F01 + F02 + F04 → F05, detecção de conflito aciona ponto de extensão com contexto de F02/F01 e F05 reutiliza gravação de F04 no retry | TC02, TC09, TC12 |

## Preparação

Em `servidor-mcp/tests/test_reservas.py`, usar `carregar_dados` com o diretório original `dados/`, com instância nova de `Dados` por teste. Horários abreviados referem-se a `2026-11-03` no offset `-03:00`. Manter `dados/`, `validador/` e `exemplos/` intactos.

Importar `ClienteMCP`, `pedido`, `servidor_http` e `porta_livre` de `test_transporte`, e `Contrato`, `local`, `argumentos` e `disponibilidade` de `test_consultas`. Para TC03–TC09, montar `Registro()`, chamar `registrar_consultas(registro, dados)` seguido de `registrar_reservas(registro, dados)` e abrir o cliente HTTP na fixture.

## Unidade

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC01 | `test_criar_reserva` | Instância isolada de `Dados` e cópia com `versao` alterada (`2099-01-01`) | Invocar `criar_reserva` duas vezes em salas diferentes, preservando strings de `inicio` e `fim`. | Devolve `ReservaOut` com `res-0003` e `res-0004`, `reservado: true`, `motivo: null` e `politica` igual a `dados.versao` em cada instância. `dados.reservas` cresce com dicionários contendo `id`, `sala`, `inicio`, `fim` e `responsavel`; `dados.salas` permanece inalterado. | AC02, AC03, §6 |
| TC02 | `test_gancho_conflito` | Registro com `registrar_reservas(registro, dados, ao_conflitar=capturar)` | Enviar `tools/call` de `reservar_sala` na Garagem às 14h–15h com `clientCapabilities` de elicitação e `traceparent` no `_meta`. | O gancho é invocado uma única vez recebendo `ctx` (com capacidades e rastreamento), `params`, `pedido`, instantes convertidos em `-03:00` e conflito `res-0001`. A resposta devolvida pelo gancho chega intacta ao cliente; agenda e `proximo_id()` (`res-0003`) não mudam. | I02, §6 |

## Integração em F04

- Nos cenários de confirmação, conferir HTTP 200, `resultType: "complete"`, `isError: false`, equivalência estrutural `json.loads(content[0]["text"]) == structuredContent` e validação de `structuredContent` contra o `outputSchema` de `reservar_sala` anunciado por `tools/list`.
- Nos cenários de erro de negócio ou conflito temporário, conferir HTTP 200, `resultType: "complete"`, `isError: true`, único bloco de texto exato, ausência de `structuredContent`, `inputRequests` e `requestState`, agenda inalterada e `proximo_id()` preservado.
- Nos cenários de argumento inválido, conferir HTTP 400, erro JSON-RPC `-32602`, ausência de `result`, agenda inalterada e `proximo_id()` preservado.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC03 | `test_reserva_livre` | Agenda inicial | Chamar `reservar_sala` em `sala-aquario`, 09h–10h, `Doc`, conforme o [exemplo 02](../../exemplos/wire/02-tools-call-livre.json). | Confirmação com `reserva: "res-0003"`, `reservado: true`, `sala: "sala-aquario"`, `inicio` e `fim` originais, `responsavel: "Doc"`, `politica: "2026-11-01"` e `motivo: null`, nos dois formatos equivalentes. | AC02, I01 |
| TC04 | `test_sequencia_e_visibilidade` | Agenda inicial | Reservar `sala-aquario` (09h–10h, `Doc`) e `sala-porao` (11h–12h, `Marty`); chamar `consultar_disponibilidade` para ambas e repetir `reservar_sala` em `sala-aquario` (09h30–10h30, `Biff`). | IDs sequenciais `res-0003` e `res-0004`. Consultas retornam `livre: false` expondo cada nova reserva em `conflitos` sem o campo `sala`. A reserva sobreposta cai em conflito (`Reserva ainda indisponivel`) sem criar `res-0005`. | AC03, I01, TC15 de F03 |
| TC05 | `test_bordas_e_adjacencias` | Agenda inicial (Garagem 14h–15h ocupada) | Reservar Garagem em 13h–14h e 15h–16h, Aquário em 08h–10h e 18h–20h de `2001-11-03`, e Fusca em `2026-11-03T11:00:00Z`–`13:00:00Z`; depois consultar Fusca às 08h30–09h30 locais. | Todas as cinco reservas confirmam com IDs consecutivos e strings `inicio`/`fim` originais preservados. A consulta local em Fusca detecta conflito com a reserva criada em `Z`. | AC02, AC03 |
| TC06 | `test_sala_inexistente` | Agenda inicial | Chamar `reservar_sala` para `sala-delorean` (09h–10h, `Validador`) e para `sala-X` com datas inválidas. | Erro de negócio com texto exato `Sala inexistente: sala-delorean` e `Sala inexistente: sala-X`, antes do parse de datas, sem mutação nem avanço de ID. | AC01, Validador 09 |
| TC07 | `test_erros_politica_reserva` | Agenda inicial | Chamar `reservar_sala` em Aquário violando janela (07h–08h, 19h–20h00m01s, 19h até 08h do dia seguinte), duração (09h–12h, 09h–11h00m01s), inversão (10h–09h) e intervalo vazio (10h–10h). | Cada chamada devolve erro de negócio com a mensagem exata (`ERRO_JANELA`, `ERRO_DURACAO`, `ERRO_INTERVALO`), sem criar reserva nem consumir `res-0003`. | AC04, I01 |
| TC08 | `test_argumentos_reserva` | Agenda inicial | Omitir cada campo obrigatório, enviar número/booleano/nulo nos campos de string, enviar `responsavel` vazio (`""`) ou só espaços (`"   "`), e enviar datas inválidas, sem offset ou fora de faixa. | Erro de protocolo `-32602` com HTTP 400 em todas as variações, sem mutação da agenda nem avanço de ID. | Erros §5, premissas |
| TC09 | `test_conflito_padrao_f04` | Agenda inicial | Chamar `reservar_sala` na Garagem em 14h–15h (conflito total) e 14h30–15h30 (parcial) usando o registro padrão de F04. | Erro de negócio `Reserva ainda indisponivel` em ambos os casos, sem elicitação, sem mutação da agenda e mantendo próximo ID `res-0003`. | Transição F04 → F05, I02 |
| TC10 | `test_consultas.py` (`test_descoberta`, `test_conflito_indisponivel`) | Registro com `registrar_consultas` e `registrar_reservas` | Executar `tools/list` e chamar `reservar_sala` em conflito na Garagem (14h–15h) pela suíte de consultas atualizada. | Os três schemas permanecem idênticos ao exemplo 01 na mesma ordem; conflito devolve `Reserva ainda indisponivel` sem violar o invariante sem mutações do `tearDown` de `Consultas`. | I01, regressão F03 |
| TC11 | `test_processo_reserva` | `servidor_http(self, porta_livre())` | No processo real: listar tools, recusar `sala-delorean`, reservar Aquário 09h–10h, consultar disponibilidade e tentar nova reserva sobreposta; depois reiniciar o processo e consultar/reservar novamente o mesmo horário. | Antes do reinício: erro exato para `sala-delorean`, confirmação `res-0003`, consulta imediata acusando conflito e segunda reserva recusada. Após reinício: agenda restaurada, horário livre e novo ID novamente `res-0003`. | AC01, AC02, AC03, I01 |

## Integração futura

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC12 | F05 → reservas | Handler MRTR conectado ao gancho `ao_conflitar` | Disparar conflito na Garagem (14h–15h) com `elicitation.form`, receber `input_required` e enviar retry aceitando `sala-fusca`. | Conflito devolve `input_required` com `requestState` protegido por `REQUEST_STATE_SECRET`; retry revalida disponibilidade, grava a alternativa via `criar_reserva` e torna `sala-fusca` ocupada em `consultar_disponibilidade`. | I02 |
