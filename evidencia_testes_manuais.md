# Evindências de Testes Manuais

## Rodando o agent a2a no terminal

```bash
❯ uv run --locked python agente_salas.py
{"evento": "pronto", "porta": 7300, "endpoint": "/a2a"}
```

## Rodando o servidor-mcp

```bash
uv run --locked python servidor.py
{"evento": "pronto", "porta": 7301, "endpoint": "/mcp"}
{"evento": "chamada", "method": "tools/list", "id": "d543110879c3"}
{"evento": "chamada", "method": "tools/call", "id": "ebd573fa790d"}
{"evento": "chamada", "method": "tools/call", "id": "3b9fae31b5c7"}
{"evento": "chamada", "method": "tools/call", "id": "b067e5ad4981"}
{"evento": "chamada", "method": "tools/call", "id": "55eff265ce0d"}
{"evento": "chamada", "method": "resources/read", "id": "f37ad119ace5"}
{"evento": "chamada", "method": "resources/read", "id": "749e644df4fd"}
{"evento": "chamada", "method": "tools/call", "id": "536852041f60"}
{"evento": "chamada", "method": "tools/call", "id": "9bc441a6e1d0"}
{"evento": "chamada", "method": "tools/call", "id": "7564085bb970"}
{"evento": "chamada", "method": "tools/call", "id": "774a162866ad"}
{"evento": "chamada", "method": "tools/call", "id": "b7e28e76ff0a", "traceparent": "00-c5fc2e3bfd6365514ecd6e8fefc29b5b-ef208c95d9659733-01"}
{"evento": "chamada", "method": "tools/call", "id": "6b2de46a5804"}
{"evento": "chamada", "method": "tools/call", "id": "582f08f271ec"}
{"evento": "chamada", "method": "tools/call", "id": "91d61f5a3022"}
{"evento": "chamada", "method": "tools/call", "id": "9c1ccdec9f95"}
{"evento": "chamada", "method": "tools/call", "id": "4220d34cd55d"}
{"evento": "chamada", "method": "tools/call", "id": "7db721e36dab"}
{"evento": "chamada", "method": "tools/call", "id": "622efbc8e9bf"}
{"evento": "chamada", "method": "tools/call", "id": "9c294fe140bf"}
```

## Rodando o validador 

```bash

 python3.14 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301
trace-id desta execucao: 4e80be3122df6082dfd41b59b4e1c9da
procure esse valor no stderr do servidor MCP para conferir a propagacao do traceparent.

PASS 01 tools/list traz as tres tools
PASS 02 toda tool tem inputSchema de objeto
PASS 03 listar_salas devolve structuredContent e o mesmo JSON em texto
PASS 04 _meta sem protocolVersion devolve -32602 e HTTP 400
PASS 05 _meta sem clientCapabilities devolve -32602 e HTTP 400
PASS 06 tool inexistente e recusada, por -32602 ou por isError
PASS 07 resources/read de politica://uso devolve a politica
PASS 08 resources/read de URI inexistente devolve -32602
PASS 09 sala inexistente devolve isError com a mensagem exata
PASS 10 fora da janela devolve isError com a mensagem exata
PASS 11 duracao acima de 2h devolve isError com a mensagem exata
PASS 12 intervalo invertido devolve isError com a mensagem exata
FAIL 13 conflito devolve input_required com inputRequests e requestState: resultType=complete chaves=[]
FAIL 14 a elicitation e form mode e oferece as alternativas na ordem certa: nenhum inputRequest para inspecionar
FAIL 15 conflito sem a capability elicitation devolve -32021 e HTTP 400: code=None http=200 data={}
FAIL 16 retry com inputResponses e requestState conclui a reserva: conflito de 16h nao pediu input
FAIL 17 requestState adulterado e rejeitado com -32602: sem requestState do passo 13
FAIL 18 requestState apresentado em outra tool e rejeitado: sem requestState do passo 13
FAIL 19 recusa conclui sem reservar e sem isError: sem requestState do passo 13
PASS 20 conflito sem alternativa possivel devolve isError com a mensagem exata

PASS 21 agent card responde 200 no well-known com JSON
PASS 22 o card declara a interface JSON-RPC com url e versao 1.0
PASS 23 o card declara a skill reservar-sala
FAIL 24 SendMessage com sala livre conclui a Task: estado=TASK_STATE_INPUT_REQUIRED msg=alternativas: sala-fusca, sala-mirante
FAIL 25 o artifact chama reserva e traz a versao da politica: {}
FAIL 26 GetTask devolve id, contextId e estado corrente: {"id": "task-2bce8e57d0134fc9af1f9ea743fbb6b7", "contextId": "ctx-53350c476510440a9eee0f2df02b4218", "history": [{"messageId": "msg-141acd98e5b9", "role": "ROLE_USER", "parts": [{"text": "reservar sal
FAIL 27 SendMessage com sala ocupada pausa a Task: estado=TASK_STATE_FAILED msg=Sem alternativas disponiveis no intervalo
FAIL 28 a Task pausada lista as alternativas na ordem certa: Sem alternativas disponiveis no intervalo
FAIL 29 escolha fora do enum mantem a Task pausada: estado=
FAIL 30 a continuacao conclui a Task na sala escolhida: estado= artifact={}
PASS 31 SendMessage em Task terminal e recusado
FAIL 32 a recusa termina a Task em CANCELED: estado= msg=
FAIL 33 duas Tasks pausadas ao mesmo tempo concluem cada uma com a sua reserva: a={} b={}
PASS 34 nenhuma resposta A2A carrega o requestState
PASS 35 sala inexistente termina a Task em FAILED com a mensagem da tool
PASS 36 o agente e deterministico: o mesmo pedido produz a mesma pausa

resumo: 20 passaram, 16 falharam, de 36 verificacoes
```

## MCP configurado no Codex

› Quais reservas já foram realizadas ?


• Vou conferir a agenda inicial e verificar se há um servidor MCP ativo com reservas adicionais em memória.

• Ran cat dados/reservas.json; ps -Ao pid,comm,args | awk '/[p]ython[^ ]* -m servidor( |$)|[p]ython[^ ]* -m
  │ agente_salas( |$)|[u]v .*run --locked python -m (servidor|agente_salas)( |$)/ {print $1, $2}' ; lsof -nP
  │ -iTCP:7301 -sTCP:LISTEN
  └ [
      { "id": "res-0001", "sala": "sala-garagem", "inicio": "2026-11-03T14:00:00-03:00", "fim":
    "2026-11-03T15:00:00-03:00", "responsavel": "Marty" },
    +5 lines (⌃t to view transcript)

• Ran ps -p 9176 -o comm=; lsof -a -p 9176 -d cwd -Fn; rg -o '[0-9]{4}-[0-9]{2}-[0-9]{2}T' validador/validar.py
  │ exemplos/wire | cut -d: -f2 | sort -u; rg -n '2026|DATA|data_base' validador/validar.py | head -24
  └ /opt/homebrew/Cellar/python@3.14/3.14.11/Frameworks/Python.framework/Versions/3.14/Resources/Python.app/
    Contents/MacOS/Python
    p9176
    +6 lines (⌃t to view transcript)

• Ran agente/.venv/bin/python - <<'PY'
  │ import json,urllib.request,uuid
  │ from pathlib import Path
  │ … +19 lines
  └ {'sala': 'sala-porao', 'id': 'res-0006', 'inicio': '2026-11-03T09:00:00-03:00', 'fim':
    '2026-11-03T10:00:00-03:00', 'responsavel': 'Doc'}
    {'sala': 'sala-garagem', 'id': 'res-0004', 'inicio': '2026-11-03T09:00:00-03:00', 'fim':
    +8 lines (⌃t to view transcript)

• Consultei o servidor MCP em execução e encontrei 9 reservas para 03/11/2026, no horário de São Paulo.

   Reserva     Sala       Horário    Responsável
  ━━━━━━━━━━  ━━━━━━━━━  ━━━━━━━━━  ━━━━━━━━━━━━━
   res-0006    Porão      09h–10h    Doc
  ──────────  ─────────  ─────────  ─────────────
   res-0004    Garagem    09h–10h    Ocupante
  ──────────  ─────────  ─────────  ─────────────
   res-0005    Mirante    11h–12h    Validador
  ──────────  ─────────  ─────────  ─────────────
   res-0001    Garagem    14h–15h    Marty
  ──────────  ─────────  ─────────  ─────────────
   res-0007    Fusca      14h–15h    Marty
  ──────────  ─────────  ─────────  ─────────────
   res-0009    Mirante    14h–15h    George
  ──────────  ─────────  ─────────  ─────────────
   res-0003    Garagem    16h–17h    Validador
  ──────────  ─────────  ─────────  ─────────────
   res-0002    Fusca      16h–17h    Jennifer
  ──────────  ─────────  ─────────  ─────────────
   res-0008    Mirante    16h–17h    Lorraine

  Resumo por sala

  • Garagem — 3 reservas
  • Mirante — 3 reservas
  • Fusca — 2 reservas
  • Porão — 1 reserva
  • Aquário — nenhuma reserva

  As reservas res-0001 e res-0002 pertencem à agenda inicial. As outras sete estão em memória e serão descartadas
  quando o servidor MCP for reiniciado.

  --- 

  ## Segunda rodada de testes com mcp reiniciado

  ```bash
  python3.14 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301
trace-id desta execucao: b40321926ce123dcc66472ecf28c79f1
procure esse valor no stderr do servidor MCP para conferir a propagacao do traceparent.

PASS 01 tools/list traz as tres tools
PASS 02 toda tool tem inputSchema de objeto
PASS 03 listar_salas devolve structuredContent e o mesmo JSON em texto
PASS 04 _meta sem protocolVersion devolve -32602 e HTTP 400
PASS 05 _meta sem clientCapabilities devolve -32602 e HTTP 400
PASS 06 tool inexistente e recusada, por -32602 ou por isError
PASS 07 resources/read de politica://uso devolve a politica
PASS 08 resources/read de URI inexistente devolve -32602
PASS 09 sala inexistente devolve isError com a mensagem exata
PASS 10 fora da janela devolve isError com a mensagem exata
PASS 11 duracao acima de 2h devolve isError com a mensagem exata
PASS 12 intervalo invertido devolve isError com a mensagem exata
PASS 13 conflito devolve input_required com inputRequests e requestState
PASS 14 a elicitation e form mode e oferece as alternativas na ordem certa
PASS 15 conflito sem a capability elicitation devolve -32021 e HTTP 400
PASS 16 retry com inputResponses e requestState conclui a reserva
PASS 17 requestState adulterado e rejeitado com -32602
PASS 18 argumentos adulterados no retry nao tomam efeito
PASS 19 recusa conclui sem reservar e sem isError
PASS 20 conflito sem alternativa possivel devolve isError com a mensagem exata

PASS 21 agent card responde 200 no well-known com JSON
PASS 22 o card declara a interface JS`ON-RPC com url e versao 1.0
PASS 23 o card declara a skill reservar-sala
PASS 24 SendMessage com sala livre conclui a Task
PASS 25 o artifact chama reserva e traz a versao da politica
PASS 26 GetTask devolve id, contextId e estado corrente
PASS 27 SendMessage com sala ocupada pausa a Task
PASS 28 a Task pausada lista as alternativas na ordem certa
PASS 29 escolha fora do enum mantem a Task pausada
PASS 30 a continuacao conclui a Task na sala escolhida
PASS 31 SendMessage em Task terminal e recusado
PASS 32 a recusa termina a Task em CANCELED
PASS 33 duas Tasks pausadas ao mesmo tempo concluem cada uma com a sua reserva
PASS 34 nenhuma resposta A2A carrega o requestState
PASS 35 sala inexistente termina a Task em FAILED com a mensagem da tool
PASS 36 o agente e deterministico: o mesmo pedido produz a mesma pausa

resumo: 36 passaram, 0 falharam, de 36 verificacoes
``
