# Casos de teste das consultas e da política

## Cobertura

| Tipo | Casos | Objetivo |
|---|---|---|
| Unidade | 2 | Instantes e conflitos |
| Integração em F03 | 12 | Registro, SDK, HTTP e dados reais |
| Integração futura | 2 | Escrita em F04 e cliente em F06 |

## Rastreabilidade

| Ref. | Critério do [PRD §9](../PRD.md) | Casos |
|---|---|---|
| AC01 | Validador 01, descoberta das três ferramentas | TC03, TC14 |
| AC02 | Validador 02, entradas de tipo `object` | TC03 |
| AC03 | Validador 03, equivalência do JSON textual e estruturado de `listar_salas` | TC04 |
| AC04 | Schemas válidos e catálogo de cinco salas conforme a saída declarada | TC03, TC04 |
| AC05 | Validador 07, versão da política na leitura | TC05, TC14 |
| AC06 | URI anunciada, MIME e texto integral | TC05 |
| AC07 | Validador 08, URI desconhecida recebe `-32602` | TC06 |
| AC08 | Validador 10, erro exato de janela | TC09 |
| AC09 | Validador 11, erro exato de duração | TC10 |
| AC10 | Validador 12, erro exato de inversão | TC11 |
| AC11 | Sala desconhecida e permissão de datas passadas | TC01, TC07, TC12 |
| AC12 | Intervalo vazio recebe o erro de inversão | TC11 |
| I01 | F01 + F02 → F03, catálogo, duas reservas e política via HTTP | TC14 |
| I02 | F01 + F02 + F03 → F04, validação comum e visibilidade da escrita | TC15 |
| I03 | F01 + F03 + F05 → F06, descoberta antes da reserva e MRTR | TC16 |

## Preparação

Em `servidor-mcp/tests/test_consultas.py`, usar `carregar_dados` com o diretório original, instância nova por teste. Horários abreviados indicam 03/11/2026 em `-03:00`. Manter `dados/`, `validador/` e `exemplos/` intactos.

## Unidade

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC01 | `test_horarios` | Aquário | Validar 08h–10h e 18h–20h em 2001. Converter 11h–13h UTC e 23h–00h em `+11:00` cruzando a meia-noite de origem. | Pares com fuso `-03:00` nas bordas inclusivas, 08h–10h e 09h–10h locais nas conversões. | AC11, §6 |
| TC02 | `test_sobreposicao` | Garagem, 14h–15h ocupada | Consultar 13h–14h, 15h–16h e 13h30–15h30. Na fixture em memória acrescentar uma segunda reserva adjacente às 15h e repetir a última consulta. | Vazio nas adjacências, depois apenas a primeira reserva e por fim ambas na ordem da agenda. | Conflitos, leitura atual |

## Integração em F03

Importar `ClienteMCP`, `pedido`, `servidor_http` e `porta_livre` de `test_transporte`. Para TC03–TC13, preparar `Registro()`, chamar `registrar_consultas(registro, dados)` e `ClienteMCP.abrir(registro)` na fixture. Usar `pedido` com ID novo e espelhos corretos seguindo os [exemplos](../../exemplos/wire/) 01, 02 e 05. TC14 usa apenas o processo real.

- `sucesso` verifica HTTP 200 e `complete`. Nas consultas válidas exigir `isError: false`, um bloco de texto contendo JSON estruturalmente igual a `structuredContent` e conformidade com o schema anunciado.
- Em falha de negócio, exigir via `sucesso` o campo `isError: true` e o único texto integral da [especificação §5](spec.md), sem dados de sucesso. Para falha de protocolo usar `erro` e conferir HTTP 400, `-32602` e ausência de `result`.
- Conferir que os callbacks preservam o catálogo, as reservas e a sequência de IDs. Em TC09–TC12 repetir as violações pela reserva com `responsavel: "Doc"`.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC03 | `test_descoberta` | Registro completo | Chamar `tools/list`. Comparar por nome com o exemplo 01 e verificar cada schema com `Draft202012Validator.check_schema`. | Três definições únicas. Ambos os schemas de cada uma são objetos válidos iguais aos do exemplo. | AC01, AC02, AC04 |
| TC04 | `test_catalogo` | Catálogo original | Executar `listar_salas` com `{}` e sem argumentos. Comparar com `dados/salas.json`. | Cinco salas na mesma ordem, todos os campos intactos, ambos os formatos equivalentes. | AC03, AC04 |
| TC05 | `test_politica` | Política original | Listar recursos e ler `politica://uso`. | URI e `text/markdown` em ambos. Único texto idêntico ao arquivo UTF-8, inclusive primeira linha `versao: 2026-11-01` e quebra final. | AC05, AC06 |
| TC06 | `test_politica` | Registro completo | Ler `politica://inexistente` e `politica://uso/`. | Falhas de protocolo, sem `contents`. | AC07 |
| TC07 | `test_disponibilidade` | Agenda inicial | Consultar Garagem 17h–18h em `Z`, 14h30–15h30 e 15h–16h locais. Consultar Fusca 14h–15h e Aquário em 2001. | Duas primeiras ocupadas com `res-0001` de Marty e horários originais, sem campo `sala` no conflito. Demais livres com lista vazia. | AC11, §6 |
| TC08 | `test_argumentos` | Consulta e reserva válidas | Omitir cada campo obrigatório e trocar por número ou nulo. Enviar data impossível, horário sem offset e data mínima cuja conversão estoure. | Erro de protocolo em cada variação. | Premissas de entrada |
| TC09 | `test_erros_politica` | Aquário | Consultar 07h–08h, 19h–20h00m01s, 07h–12h e 19h até 08h do dia seguinte. | `ERRO_JANELA`, inclusive quando também excede a duração. | AC08 |
| TC10 | `test_erros_politica` | Aquário | Consultar 09h–12h e 09h–11h00m01s. | `ERRO_DURACAO`. | AC09 |
| TC11 | `test_erros_politica` | Aquário | Consultar 10h–09h, 10h–10h e 07h–06h. | `ERRO_INTERVALO`, inclusive antes da verificação da janela. | AC10, AC12 |
| TC12 | `test_erros_politica` | Sala ausente | Pedir `sala-delorean` às 09h–10h. Repetir com outro ID desconhecido e datas malformadas em strings. | `Sala inexistente: sala-delorean` e mensagem com o segundo ID exato, antes do parse. | AC11, validador 09 de F04 |
| TC13 | `test_reserva_indisponivel` | Apenas F03 | Pedir reserva válida livre e ocupada, consultar novamente e verificar o próximo ID na fixture descartável. | Erro de execução `Reserva ainda indisponivel` nas duas, sem elicitação, sem alteração de disponibilidade, próximo ID `res-0003`. | Transição F04 |
| TC14 | `test_processo` | `servidor_http(self, porta_livre())` | Listar ferramentas e salas, consultar Garagem 14h–15h e Fusca 16h–17h e ler a política. | HTTP 200 e IDs preservados. Três ferramentas, cinco salas, conflitos `res-0001` Marty e `res-0002` Jennifer com horários originais, política integral. | AC01, AC05, I01 |

## Integrações futuras

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC15 | F04 → consultas | Escrita disponível | Recusar uma violação de política, reservar um horário livre e consultar esse intervalo. | Mesmo erro de política, depois confirmação e conflito imediato com o ID criado. Substitui TC13. | I02 |
| TC16 | F06 → MCP | Agente novo e MCP com F05 | Fazer pedido em conflito com trace exclusivo e retomar com a escolha da rodada. | Logs mostram `tools/list` e `resources/read` antes de `tools/call`. Cliente extrai a versão, recebe `input_required` e conclui com `complete` após retry de ID distinto. | I03 |
