# Casos de teste do servidor A2A

## Cobertura

| Tipo | Casos | Objetivo |
|---|---|---|
| Unidade | 3 | Transições, pausa e estados terminais |
| Integração ASGI | 8 | Contrato público, política e falhas com MCP controlado |
| Integração em processos | 3 | Inicialização e comunicação HTTP real |

## Rastreabilidade

Numeração na ordem do [PRD §9, F07](../PRD.md). As referências V indicam verificações do [validador](../../validador/validar.py). Executá-lo com ambos os processos recém-iniciados, separadamente das provas isoladas. A suíte completa e o roteiro de entrega pertencem a F09.

| Ref. | Critério | Casos |
|---|---|---|
| AC01 | V21, card JSON em HTTP 200 | TC04, TC12 |
| AC02 | V22, interface JSON-RPC, URL e versão | TC04 |
| AC03 | Uma entrada com os três valores exatos | TC04 |
| AC04 | V23, skill `reservar-sala` | TC04 |
| AC05 | V24, Porão livre conclui | TC05, TC13 |
| AC06 | Passagem interna por SUBMITTED e WORKING | TC01, TC02 |
| AC07 | V25, artefato do Porão e versão `2026-11-01` | TC13 |
| AC08 | Política proveniente do recurso | TC08, TC13 |
| AC09 | V26, consulta preserva ID, contexto e conclusão | TC05, TC13 |
| AC10 | Envelopes e artefato idêntico com e sem header | TC05 |
| AC11 | Versão incompatível e Task desconhecida em ambos os métodos | TC06 |
| AC12 | V31, rejeitar continuação após conclusão | TC03, TC14 |
| AC13 | Proteger também cancelamento e falha, sem mutação | TC03, TC09, TC14 |
| AC14 | V35, sala inexistente e mensagem exata | TC09, TC13 |
| AC15 | Consulta preserva erro no histórico | TC09, TC13 |
| AC16 | Indisponibilidade, 5xx e timeout nas duas rodadas | TC10 |
| I01 | F01 + F06 → F07, porta, trace, política e falhas | TC08–TC13 |
| I02 | F06 + F07 → F08, identidade, token opaco, ID novo e desfechos | TC02, TC09–TC11, TC14 |
| E01 | Envelope, método, versão, Task ou parâmetros inválidos | TC03, TC06, TC07 |
| E02 | Erros de negócio, técnicos e de protocolo | TC09–TC11, TC13 |
| E03 | Inicialização inválida | TC12 |

## Unidade

Em `agente/tests/test_tarefas.py`, injetar host assíncrono controlado. As abreviações de estados nas tabelas representam valores com prefixo `TASK_STATE_`.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC01 | `test_transicoes` | Host com confirmação ou pergunta | Observar `_transicionar` nas duas criações e consultar enquanto o host aguarda | IDs distintos nos formatos do §6, SUBMITTED → WORKING antes da chamada e depois COMPLETED ou INPUT_REQUIRED. A consulta em WORKING não muda com a conclusão. | AC06 |
| TC02 | `test_pausa` | Duas pausas sucessivas com chaves e tokens sintéticos distintos | Enviar texto livre, opção inválida, escolha válida e outra escolha após nova pergunta | Primeiro par repete a linha exata e acrescenta usuário e agente ao histórico sem chamar o host. Retomadas passam por WORKING com a pausa vigente. Segunda pergunta substitui a primeira na mesma Task. Confirmação usa sala escolhida e limpa a pausa. | AC06, I02 |
| TC03 | `test_terminais` | Confirmação, recusa confirmada após `retomar` com `None` e falha | Guardar cada resultado, tentar nova continuação e consultar | Erro `-32602`, nenhuma nova chamada ou transição. Cada cópia pública permanece idêntica, sem pausa privada ou artefato fora de COMPLETED. | AC12, AC13, E01 |

## Integração ASGI

Em `agente/tests/test_a2a.py`, usar a aplicação real, `Tarefas` e `HostMCP` com `httpx2.MockTransport` no trecho MCP. Correlacionar respostas aos IDs recebidos. Usar `request.body` de [08–10](../../exemplos/wire/) com novos IDs e o `taskId` obtido. Em cada POST conferir o ID e exatamente um de `result` ou `error`. Nos casos de falha após criação, exigir HTTP 200, FAILED consultável, texto idêntico em status e último item do histórico, sem artefato nem entrada em `_pausas`. Procurar `requestState`, token sintético e marcadores privados em toda saída pública e logs.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC04 | `test_card` | Porta padrão e personalizada, MCP indisponível | Consultar o well-known | HTTP 200, JSON igual ao corpo de 07 com URL ajustada. Conferir interface única, versão exata, skill completa, modos e capacidades. Zero chamadas MCP. | AC01–AC04 |
| TC05 | `test_envelopes` | Confirmação válida em cenários independentes | Enviar e consultar com `A2A-Version: 1.0` e depois sem header, alternando IDs inteiros e textuais | HTTP 200. `result.task` do envio igual ao `result` da consulta, sem invólucro em GetTask. Conferir contexto, COMPLETED, histórico usuário/agente, mensagem vinculada e todos os IDs, inclusive artefato e reserva. Consulta não roda MCP. | AC05, AC09, AC10 |
| TC06 | `test_erros_rpc` | Repositório vazio | Variar JSON ilegível, envelope inválido, método desconhecido, parâmetros inválidos e, em ambos os métodos, versão explícita incompatível e Task inexistente | HTTP 400 para `-32700`, `-32600`. HTTP 200 para `-32601`, `-32602`, `-32009` e `-32001` conforme §5. Nenhuma criação ou chamada MCP. | AC11, E01 |
| TC07 | `test_formato` | Mensagem inicial | Variar papel, ID, partes, ordem dos campos, valores vazios e texto livre. Depois enviar nome composto e datas passadas com offset | Casos inválidos dão `-32602` sem Task ou chamada. Comando inválido informa formato. Pedido válido preserva quatro argumentos, nome e horários. | E01 |
| TC08 | `test_politica` | Duas versões sintéticas na primeira linha do recurso e outra em `structuredContent` | Confirmar pedidos distintos, inclusive após pausa, e desserializar o texto do artefato | Um artefato `reserva` com ID, os seis campos do §6 e versão específica da leitura de cada pedido. | AC08, I01 |
| TC09 | `test_negocio` | `isError: true` com textos `ERRO_*` do validador e erro na retomada | Enviar, consultar, tentar continuar e consultar de novo | Falha com texto integral em ambos os lugares, inclusive `Sala inexistente: sala-delorean`. Rejeição da continuação mantém a Task intacta. | AC13–AC15, E02, I01, I02 |
| TC10 | `test_falhas_mcp` | Cruzar conexão recusada, HTTP 503 e atraso além do prazo com envio inicial e retomada. Usar prazo curto injetado e conferir padrão de 20 s | Medir cada POST com relógio monotônico, contar chamadas e consultar a Task. Incluir falha na descoberta | FAILED em menos de 30 s, diagnóstico seguro. Zero escritas se descoberta falhar. Uma tentativa por rodada de escrita e incerteza explícita se faltar confirmação. Sem repetir a escrita, confirmar ou descartar a reserva. | AC16, E02, I01, I02 |
| TC11 | `test_protocolo_mcp` | Erros MCP com dados privados, ferramenta ausente, política inválida ou resposta ilegível | Simular descoberta inválida, erros `-32020`, `-32021`, `-32022`, rejeição `-32602` na retomada e resposta inválida após escrita | FAILED com mensagem segura de F06 e código quando houver. Nenhuma escrita após descoberta inválida. Incerteza após resposta ilegível. Sem vazamento ou nova tentativa. | E02, I01, I02 |

## Integração em processos

Executar os módulos em seus próprios ambientes sincronizados. Usar portas locais livres, aguardar `pronto` com limite e garantir encerramento mesmo em falha. No MCP, usar segredo efêmero apenas no subprocesso. Começar cada cenário com agenda limpa. Horários em 03/11/2026, offset `-03:00`.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC12 | `test_fundacao.py` · `test_boot_agente`, `test_porta_invalida` | Projeto completo, sem MCP | Iniciar `python -m agente_salas`, consultar o card após prontidão e repetir com porta inválida ou ocupada | Processo válido atende continuamente na porta anunciada, sem stdout. Conferir padrão 7300 na configuração. Falhas encerram com saída não zero e evento JSON seguro sem prontidão falsa. | AC01, E03, I01 |
| TC13 | `test_a2a_integracao.py` · `test_reserva_e_erro` | Agente apontando para MCP real | Enviar Porão 09h–10h por Doc com trace exclusivo e depois `sala-delorean`. Consultar ambas | Log MCP mostra descoberta, leitura e chamada com trace do primeiro envio. COMPLETED com `sala-porao`, ID real e política `2026-11-01`. Segunda Task FAILED com texto exato em status e histórico. | AC05, AC07–AC09, AC14, AC15, E02, I01 |
| TC14 | `test_a2a_integracao.py` · `test_retomada_http` | Primeiro pedido isolado da Garagem 14h–15h, trace exclusivo | Consultar a pausa, escolher Mirante sem header de trace e consultar. Repetir isoladamente com recusa. Tentar continuar cada terminal | Mesma Task e contexto em cada cenário. Linha `alternativas: sala-fusca, sala-mirante`. COMPLETED com Mirante ou CANCELED sem artefato. Erro posterior sem mutação. Log MCP com lista, leitura e duas chamadas, mesmo trace e quatro IDs distintos. | AC12, AC13, I02 |

TC13 e TC14 exercitam os contratos previstos nos [testes de F06](../F06-host-mcp/tests.md). Manter em F08 a prova completa de isolamento, sigilo, expiração e ocupação durante a pausa.
