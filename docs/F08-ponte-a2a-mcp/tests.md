# Casos de teste da ponte

## Cobertura

| Tipo | Casos | Objetivo |
|---|---|---|
| Integração ASGI, novos | 4 | Isolamento, sigilo, concorrência, nova pergunta e texto inválido com MCP simulado |
| Integração em processos, novos | 6 | Fluxo da ponte e agenda com os dois servidores reais |
| Existentes de F06 e F07 | 10 | Transições, pausa, falhas e retomada já provadas |
| Conformidade | 1 | Verificações do validador |

No código de `880a5a8`, só TC04 deve falhar antes da mudança em `agente/a2a.py`.

## Rastreabilidade

Numeração na ordem do [PRD §9, F08](../PRD.md). V indica a verificação do [validador](../../validador/validar.py).

| Ref. | Critério | Casos |
|---|---|---|
| AC01 | V27, Garagem 14h–15h por Marty pausa a Task | TC05, TC18, TC21 |
| AC02 | V28, `alternativas: sala-fusca, sala-mirante` | TC05, TC18, TC21 |
| AC03 | V29, `escolha=sala-aquario` mantém a pausa | TC05, TC21 |
| AC04 | Texto integral igual após escolha inválida, sem chamada MCP e com token utilizável | TC05, TC12 |
| AC05 | V30, `escolha=sala-fusca` conclui com Fusca no primeiro artefato | TC05, TC21 |
| AC06 | V32, `escolha=recusar` termina em `CANCELED` | TC06, TC18, TC21 |
| AC07 | Envio de `action: "decline"` e nenhuma nova reserva | TC01, TC06, TC19 |
| AC08 | V33, duas Tasks passam por pausa e conclusão com IDs e inícios distintos | TC07, TC21 |
| AC09 | Dados de A e B conferidos por Task na continuação e em `GetTask`. Artefatos trocados reprovam. | TC07 |
| AC10 | V34, prefixo do token ausente das respostas A2A | TC01, TC21 |
| AC11 | Tokens sintéticos distintos ausentes de todo o JSON público | TC01 |
| AC12 | V36, pausas idênticas byte a byte | TC08, TC21 |
| AC13 | Fusca ocupada durante a pausa. Falha real e nova elicitação simulada. | TC03, TC09 |
| AC14 | Token expirado com `-32602`, `FAILED`, sem pausa, reserva ou vazamento | TC10, TC17 |
| I01 | F06 + F07 → F08, identidade, opacidade, ID novo e os quatro desfechos | TC01, TC03, TC05, TC06, TC09, TC10, TC14–TC20 |
| I02 | TC14 de [F06](../F06-host-mcp/tests.md), trace e IDs por `POST /a2a` com recusa, nova pergunta e falha | TC03, TC15, TC17, TC18 |
| E01 | Escolha fora da lista | TC03, TC05, TC12 |
| E02 | Resposta fora do formato, sem corromper a pausa | TC04, TC05, TC12 |
| E03 | Token expirado ou rejeitado | TC10, TC17 |
| E04 | `isError: true` na retomada, sem `WORKING` nem troca de sala | TC09, TC15, TC16 |
| C01 | Isolamento de retomadas simultâneas | TC02, TC07, TC20 |

## Integração ASGI

Em `agente/tests/test_ponte.py`, usar aplicação, `Tarefas` e `HostMCP` reais com `httpx2.MockTransport`. O MCP simulado escolhe a resposta pelos argumentos e pelo token recebidos, sem fila global, para que uma troca entre Tasks apareça. Enviar cada POST por `ContratoA2A.rpc`, que confere envelope, ID, mensagem e sigilo.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC01 | `test_isolamento_e_sigilo` | Tasks A e B com argumentos, chaves, tokens e alternativas distintos. Um erro MCP com token em `message` e `data`. | Pausar as duas, enviar escolha inválida, consultar, concluir B e recusar A. Em outra Task, receber o erro na retomada. Buscar também card, Task inexistente e continuação de Task encerrada. | Cada retomada leva os argumentos, a chave e o token da própria Task, intactos, o que prova que o MCP os recebeu. A recusa leva `{"action":"decline"}` e termina em `CANCELED`. Nenhuma chave `requestState` nem token no texto bruto das respostas, no JSON percorrido em profundidade, no JSON dentro do artefato ou na saída do agente. | AC07, AC10, AC11, I01 |
| TC02 | `test_continuacoes_concorrentes` | A e B pausadas. O MCP segura as retomadas até liberação. | Escolher nas duas ao mesmo tempo. Com ambas em espera, consultar A e enviar outra escolha para A. Liberar B antes de A. | A consulta mostra `WORKING`. A segunda escolha recebe `-32602` sem novo POST nem mudança no histórico. Uma retomada por Task. Cada uma conclui com os próprios dados e nenhuma pausa resta. | C01 |
| TC03 | `test_nova_pergunta` | Primeira pergunta com Fusca e Mirante. A retomada devolve outra pergunta só com Mirante, chave e token novos. | Enviar com trace, escolher Fusca sem header, consultar, tentar Fusca de novo e escolher Mirante. | Mesmos `id` e `contextId`. Pausa com `alternativas: sala-mirante`. A opção antiga repete essa linha sem POST. A última chamada usa argumentos originais, chave e token novos e ID inédito. Trace original em todos os POSTs. Conclusão com Mirante. | AC13, I01, I02, E01 |
| TC04 | `test_texto_nao_representavel` | Task pausada e, separadamente, repositório vazio | Enviar surrogate isolado, em escape `\ud800` e em bytes `ED A0 80`, no texto da continuação, no pedido inicial, em `messageId` e no `id` JSON-RPC de `SendMessage` e `GetTask`. Depois consultar e concluir com escolha válida. Repetir com um emoji em `responsavel`. | HTTP 400, `-32700` e `id` nulo em cada variante. Nenhuma Task criada, nenhum POST ao MCP e snapshot da Task pausada idêntico. A escolha posterior conclui em `COMPLETED`, consultável. O emoji é aceito e preservado no artefato. | E02 |

## Integração em processos

Em `agente/tests/test_ponte_integracao.py`, iniciar os dois processos por cenário com `servidor` de `test_fundacao.py`, em portas livres e agenda inicial. Horários em 03/11/2026, offset `-03:00`. Para examinar a agenda, chamar `consultar_disponibilidade` diretamente no MCP por HTTP, com o `_meta` e os headers do [exemplo 02](../../exemplos/wire/02-tools-call-livre.json) ajustados para essa ferramenta. Descontar essas consultas ao contar chamadas do agente no log.

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC05 | `test_escolha_invalida_e_valida` | Garagem 14h–15h por Marty | Enviar `escolha=sala-aquario`, `escolha=sala-garagem`, `escolha=` e texto livre. Depois `escolha=sala-fusca` e `GetTask`. | Pausa e repetições com `parts` exatamente `[{"text": "alternativas: sala-fusca, sala-mirante"}]`. Cada interação acrescenta duas mensagens ao histórico. Conclusão com Fusca no primeiro artefato. O log contém só lista, leitura e duas chamadas da ferramenta, com IDs distintos. | AC01–AC05, I01, E01, E02 |
| TC06 | `test_recusa_sem_reserva` | Mesma pausa | Enviar `escolha=recusar` e consultar a agenda de Fusca e Mirante 14h–15h. Depois reservar Porão livre. | `CANCELED` sem artefato. Nenhum conflito nas duas salas. A reserva seguinte recebe `res-0003`, o primeiro ID livre. TC01 confere o `decline` no tráfego. | AC06, AC07, I01 |
| TC07 | `test_duas_tasks` | A pede Fusca 16h–17h por Lorraine e B pede Garagem 14h–15h por George, ambas pausadas antes de qualquer escolha | Escolher Mirante em B e depois em A. Consultar as duas. | Pausas `sala-garagem, sala-mirante` em A e `sala-fusca, sala-mirante` em B. IDs de Task e reserva distintos. A traz Mirante, Lorraine, 16h–17h. B traz Mirante, George, 14h–15h. `GetTask` igual à continuação. A mesma conferência aplicada com os artefatos trocados deve falhar, exigido no próprio teste. | AC08, AC09, C01 |
| TC08 | `test_pausa_deterministica` | Mesmo processo e agenda | Enviar duas vezes o pedido da Garagem 14h–15h | Tasks distintas. Bytes UTF-8 de `parts[0].text` iguais entre si e ao texto esperado. | AC12 |
| TC09 | `test_alternativa_ocupada` | Task da Garagem 14h–15h pausada | Reservar Fusca 14h–15h por outra pessoa, escolher Fusca na Task original e consultar. Tentar nova escolha. | `FAILED` com `Sala escolhida indisponivel: sala-fusca deixou de estar disponivel no intervalo` em status e histórico, sem artefato. A nova escolha recebe `-32602`, sem outra chamada MCP. Fusca só com a reserva da outra pessoa e Mirante livre. | AC13, I01, E04 |
| TC10 | `test_token_expirado` | MCP com relógio ajustável, conforme o [§7](spec.md). Tasks da Fusca 16h–17h e da Garagem 14h–15h pausadas. | Avançar 890 s e escolher Mirante na primeira. Avançar 901 s e escolher Mirante na segunda. Consultar as Tasks e a agenda. | A primeira conclui, o que descarta defeito no relógio de teste. A segunda termina em `FAILED` com `MCP -32602: Parâmetros inválidos ou retomada rejeitada.`, sem artefato e sem aceitar outra escolha. Uma única retomada dela no log. Mirante livre 14h–15h. Sem token nas respostas e nos logs. | AC14, I01, E03 |

## Casos existentes

Não duplicar. Manter verdes e corrigir apenas por regressão real.

| ID | Arquivo e função | O que já prova | Cobre |
|---|---|---|---|
| TC11 | `test_tarefas.py` · `test_transicoes` | `WORKING` antes da resposta e recusa de continuação durante a primeira rodada | C01 |
| TC12 | `test_tarefas.py` · `test_pausa` | Linha exata, escolha inválida sem host, substituição e limpeza da pausa | AC04, E01, E02 |
| TC13 | `test_tarefas.py` · `test_terminais` | Limpeza da pausa e imutabilidade nos três terminais | AC06 |
| TC14 | `test_a2a.py` · `test_politica` | Chave, token e argumentos intactos na retomada e versão da política no artefato | I01 |
| TC15 | `test_a2a.py` · `test_negocio` | `isError` na retomada com texto exato, sem pausa | E04, I01, I02 |
| TC16 | `test_a2a.py` · `test_falhas_mcp` | Conexão, 5xx e prazo na retomada, sem repetição nem `WORKING` | E04, I01 |
| TC17 | `test_a2a.py` · `test_protocolo_mcp` | `-32602` na retomada, `FAILED` consultável, sem pausa ou token | AC14, E03, I01, I02 |
| TC18 | `test_a2a_integracao.py` · `test_retomada_http` | Pausa real, Mirante ou recusa, trace em todas as chamadas e quatro IDs distintos | AC01, AC02, AC06, I01, I02 |
| TC19 | `test_host_mcp.py` · `test_retomadas` | Corpo de `accept` e `decline`, nova pergunta e ID novo | AC07, I01 |
| TC20 | `test_host_mcp.py` · `test_isolamento` | Duas pausas do host sem mistura de argumentos, política, chave, token e trace | C01, I01 |

## Conformidade

| ID | Alvo | Pré-condição | Ação | Resultado esperado | Cobre |
|---|---|---|---|---|---|
| TC21 | `validador/validar.py` | Ambos os processos recém-iniciados | Rodar a suíte uma vez | V27–V30, V32–V34 e V36 com `PASS`, dentro de 36/36 e saída 0 | AC01–AC03, AC05, AC06, AC08, AC10, AC12 |

## Execução

Em `agente/` e em `servidor-mcp/`, separadamente:

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
```

Na raiz, com Python 3.10+ e ambos os processos recém-iniciados:

```sh
python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301
```

## Fora do escopo automatizado

- Reinício do MCP entre pausa e retomada pelo A2A, os 13 passos e o clone limpo ficam com F09.
- Corrida de duas escritas no mesmo instante está fora do §7 do PRD. TC02 trata apenas do estado do agente.
