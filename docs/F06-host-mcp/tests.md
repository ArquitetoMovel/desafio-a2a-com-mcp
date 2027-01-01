# Casos de teste do host MCP

## Cobertura

| Tipo | Casos | Objetivo |
|---|---|---|
| Unidade com transporte controlado | 10 | Contrato do host, isolamento e falhas |
| Integração em F06 | 2 | Processo MCP real, descoberta, trace e resultados |
| Integração futura | 2 | Repetir a verificação com A2A de produção em F07/F08 |

## Rastreabilidade

| Ref. | Critério do [PRD §9](../PRD.md) | Casos |
|---|---|---|
| AC01 | Comunicação exclusiva por HTTP com o MCP, sem importações do servidor | TC11, TC12 |
| AC02 | Primeiro pedido isolado para sala ocupada, descoberta e leitura antes da chamada no log | TC01, TC11, TC14 |
| AC03 | Versão da primeira linha de `politica://uso`, atualmente `2026-11-01` | TC02, TC11, TC12 |
| AC04 | Metadados completos e cabeçalhos espelhados em cada POST | TC01, TC04, TC11 |
| AC05 | Mesmo trace na continuação sem header e IDs distintos no log | TC04, TC05, TC11, TC14 |
| AC06 | Pausa crua sem callback e novo ID em cada retomada | TC04, TC05, TC06, TC11 |
| I01 | F01 + F03 + F05 → F06, configuração, descoberta, política, conclusão e MRTR | TC11, TC12 |
| I02 | F01 + F06 → F07, A2A, trace, artefato, erro de negócio e falha técnica | TC13 |
| I03 | F06 + F07 → F08, identidade, privacidade e desfecho das rodadas | TC14 |
| E01 | Ausência de ferramenta ou política inválida | TC01, TC02 |
| E02 | Pergunta, resposta ou protocolo inválido | TC06, TC07, TC08 |
| E03 | Indisponibilidade, HTTP 5xx, prazo total e incerteza sem repetição | TC09, TC10 |
| E04 | Mensagem de negócio exata | TC03, TC12 |

## Unidade

Em `agente/tests/test_host_mcp.py`, usar `unittest` assíncrono e `httpx2.MockTransport` com respostas correlacionadas ao ID recebido. Conferir o tráfego gerado pelo host. Os modelos de [exemplos/wire](../../exemplos/wire/) usam `request.body`, sem reaproveitar identificadores ou tokens. Usar valores sintéticos reconhecíveis para detectar vazamentos nos diagnósticos.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC01 | `test_descoberta` | URL personalizada, catálogo em outra ordem ou sem a ferramenta | Reservar com trace válido e inspecionar todos os POSTs | Apenas `tools/list`, `resources/read` e `tools/call` nessa ordem. Em cada um, ID único, metadados e headers da [especificação §5](spec.md), inclusive ausência de `Mcp-Name` na lista. Sem ferramenta, falha de descoberta após o primeiro POST. | AC02, AC04, E01 |
| TC02 | `test_politica` | Versões distintas por pedido e versão divergente na ferramenta | Reservar com versão válida, vazia, ausente, só na segunda linha ou em URI errada | `Completo.politica` vem da primeira linha do recurso correto. A versão muda entre pedidos. Casos inválidos falham antes da escrita. | AC03, E01 |
| TC03 | `test_negocio` | `complete` com `isError: true` e texto de negócio | Receber o erro no pedido inicial e na continuação | `Completo.erro` idêntico ao texto, sem dados de reserva nem nova tentativa. | E04 |
| TC04 | `test_retomadas` | Duas perguntas sucessivas com chaves e tokens diferentes, primeiro `enum` em ordem não alfabética e depois `const` | Reservar, aceitar, receber nova pausa e recusar | Cada pergunta interrompe o envio. Ordem intacta, uma opção para `const`. Cada retry faz só um POST com espelhos e trace, ID novo, argumentos originais, chave e token mais recentes. `accept` leva a sala escolhida, `decline` omite conteúdo. Conclusão com `reservado: false`. | AC04–AC06 |
| TC05 | `test_isolamento` | Mesmo host, duas pausas com argumentos, políticas, chaves, tokens e traces distintos | Alterar o dicionário original, retomar em ordem inversa sem header e variar trace ausente, inválido ou conflitante | Nenhum dado cruza pedidos. A cópia original permanece íntegra. Trace válido da pausa prevalece. Sem contexto válido, omitir `traceparent`. Token ausente do repr e dos logs. | AC05, AC06 |
| TC06 | `test_pergunta_invalida` | Token ausente ou vazio, chave vazia, zero ou várias perguntas, método ou modo incorreto, opções vazias ou malformadas | Receber cada variante de `input_required` | Falha segura sem pausa parcial, exposição do token ou resposta automática. | AC06, E02 |
| TC07 | `test_protocolo` | Erros correlacionados com texto e dados sensíveis | Simular `-32602` no retry, `-32020`, `-32021` e `-32022`, inclusive em HTTP 400 | `FalhaMCP` preserva código, descreve o problema com texto local e não repassa detalhes brutos. Sem nova tentativa. | E02 |
| TC08 | `test_resposta_invalida` | JSON ilegível, ID divergente, envelope ambíguo, tipo ausente ou desconhecido, resultado incompleto | Devolver respostas inválidas após a chamada de escrita | Falha segura com incerteza explícita, sem confirmação nem retransmissão. | E02, E03 |
| TC09 | `test_transporte` | Conexão recusada na descoberta, redirecionamento, 5xx ou perda de resposta no envio da reserva | Executar pedido e retomada sob falhas | Falha técnica sem corpo bruto. Nenhuma escrita em falha de descoberta, nenhuma repetição ou redirecionamento. Incerteza quando a escrita pode ter ocorrido. | E03 |
| TC10 | `test_prazo_total` | Prazo padrão menor que 30 s. Configurar prazo curto e atrasos assíncronos individuais menores que ele, soma maior | Medir tempo monotônico até o cancelamento na descoberta/leitura e em escrita lenta. Repetir com nova rodada | Prazo único interrompe a sequência mesmo sem timeout individual. Sem POST subsequente. Cada retomada recebe prazo próprio. Marcar incerteza na escrita sem resposta. | E03 |

## Integração em F06

Em `agente/tests/test_host_mcp_integracao.py`, iniciar por caso `servidor-mcp/servidor.py` com o Python do próprio ambiente sincronizado do servidor, porta local livre e segredo efêmero só no subprocesso. Aguardar o evento `pronto` com limite, sem sondar o MCP. Configurar `MCP_URL` de F01 e usar o host real. Conferir a ausência de importações internas do servidor no agente. Recolher o `stderr` e encerrar o processo mesmo em falha. Não executar o validador em paralelo.

Para TC11, um adaptador local exclusivo do teste recebe os headers e os corpos de `SendMessage` dos exemplos 08 e 10. Renovar os IDs e associar a continuação à pausa da execução. Usar os valores conhecidos dessas duas mensagens e uma escolha oferecida. Limitar o adaptador à passagem de argumentos, pausa, escolha e header recebido ao host. Toda a propagação entre rodadas cabe ao host. Não simular parser genérico, estados, respostas públicas, política ou protocolo MCP.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC11 | `test_trace_sem_header_na_retomada` | MCP limpo, host novo, trace exclusivo | Primeiro envio para Garagem em 03/11/2026, 14h–15h, offset `-03:00`. Conferir a pausa e retomar na mesma execução sem header | Pausa com Fusca e Mirante nessa ordem. Reserva da escolha com política `2026-11-01`. Eventos `chamada` exatamente `tools/list`, `resources/read`, `tools/call`, `tools/call`, todos com o trace original e quatro IDs distintos. | AC01–AC06, I01 |
| TC12 | `test_reserva_e_recusa` | MCP limpo, sem trace | Pedir Porão livre 09h–10h, recusar a alternativa da Garagem 14h–15h e pedir `sala-delorean` no mesmo dia | Confirmação com versão lida, recusa com motivo e erro exato `Sala inexistente: sala-delorean`. Nenhum trace herdado. | AC01, AC03, E04, I01 |

## Integração futura em A2A de produção

TC11 comprova o trecho do host. O aceite integral de AC02 e AC05 exige repetir a prova com o agente HTTP implementado. Manter esses casos separados da contagem executável de F06.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC13 | `SendMessage` e `GetTask` em F07 | Agente na porta configurada, por padrão 7300 | Reservar sala livre com trace, provocar erro de negócio e falha técnica, consultar Tasks | Trace chega ao MCP. Artefato traz a versão lida. Falhas terminam em `TASK_STATE_FAILED`, com texto de negócio exato ou descrição segura em status e histórico. | I02 |
| TC14 | Retomada de F08 | Ambos recém-iniciados, trace exclusivo | Repetir TC11 por `POST /a2a` e conferir os mesmos eventos. Em cenários independentes exercitar recusa, nova pergunta e falha | Mesma Task, sem token público. O log confirma ordem, trace preservado e IDs novos. Confirmar, cancelar, pausar novamente ou falhar conforme a resposta. | AC02, AC05, I03 |
