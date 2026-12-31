# A Ponte — Central de Salas

Arquitetura de dois processos HTTP independentes e determinísticos em Python 3.10+ (`uv`, SDK oficial `mcp==2.0.0` na revisão `2026-07-28` e A2A v1.0, sem LLM):

- **`servidor-mcp/`** (`POST /mcp`, porta padrão `7301`): servidor MCP *stateless* em Streamable HTTP que carrega `dados/` somente para leitura, mantém a agenda em memória, centraliza a política de uso (`politica://uso`), expõe três *tools* (`listar_salas`, `consultar_disponibilidade` e `reservar_sala`) e conduz o ciclo MRTR com `requestState` criptografado e autenticado.
- **`agente/`** (`GET /.well-known/agent-card.json` e `POST /a2a`, porta padrão `7300`): agente A2A v1.0 que atua como host MCP por dentro, descobrindo *tools* e lendo a política antes do primeiro `tools/call`, traduzindo `input_required` em pausas de Task (`TASK_STATE_INPUT_REQUIRED`) com isolamento privado por `taskId` e propagando `traceparent` até o servidor MCP.

## Como rodar

### Pré-requisitos

- `Python 3.10+`
- `uv`
- `curl` e `git`

Confirme a versão do `python3` na raiz do repositório:

```sh
python3 --version
```

### 1. Sincronizar dependências em clone limpo

A partir da raiz do repositório, sincronize os dois projetos independentes respeitando os lockfiles versionados:

```sh
uv sync --directory servidor-mcp --locked
uv sync --directory agente --locked
```

### 2. Subir o servidor MCP (Terminal 1 — porta `7301`)

Gere uma chave aleatória de 32 bytes na sessão atual (nunca registre nem versione o valor gerado). O servidor valida `REQUEST_STATE_SECRET` na inicialização e recusa valores ausentes, hexadecimais inválidos ou com menos de 32 bytes decodificados:

```sh
export REQUEST_STATE_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
MCP_PORT=7301 uv --directory servidor-mcp run --locked python -m servidor
```

O servidor escuta em `http://127.0.0.1:7301/mcp` (`MCP_PORT=7301` por padrão) e emite eventos estruturados em JSON exclusivamente em `stderr` (incluindo `{"evento": "pronto", ...}`).

### 3. Subir o agente A2A (Terminal 2 — porta `7300`)

Em um segundo terminal, inicie o agente apontando para o servidor MCP:

```sh
AGENTE_PORT=7300 MCP_URL=http://127.0.0.1:7301/mcp uv --directory agente run --locked python -m agente_salas
```

O agente escuta em `http://127.0.0.1:7300` (`AGENTE_PORT=7300` e `MCP_URL=http://127.0.0.1:7301/mcp` por padrão), publicando `GET /.well-known/agent-card.json` e `POST /a2a`.

### 4. Conferir o Agent Card e executar o validador (Terminal 3)

Com ambos os processos recém-iniciados (agenda limpa), consulte o Agent Card e rode a suíte oficial de conformidade:

```sh
curl http://localhost:7300/.well-known/agent-card.json
python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301
```

> **Nota sobre a versão do `python3`:** o validador usa apenas a biblioteca padrão, mas exige Python 3.10+. Em ambientes onde o `python3` do sistema for anterior a 3.10, execute-o com o interpretador sincronizado pelo `uv`:
>
> ```sh
> agente/.venv/bin/python validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301
> ```
>
> ou:
>
> ```sh
> uv run --directory agente --locked python ../validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301
> ```

Para repetir a suíte do validador, reinicie ambos os processos antes da nova execução, pois as verificações gravam reservas na agenda em memória.

### 5. Roteiro dos 13 passos de verificação do avaliador

1. **Passos 1 a 4 (clone limpo, subida, Agent Card e validador):** após clonar o repositório, sincronizar com `uv sync --locked` e iniciar MCP (`7301`) e agente (`7300`) do zero, conferir `GET /.well-known/agent-card.json` contra `exemplos/wire/07-a2a-agent-card.json` e executar `validador/validar.py` obtendo `36 passaram, 0 falharam, de 36 verificacoes` (saída `0`).
2. **Passos 5 e 6 (`stderr` do MCP, descoberta e `traceparent`):** inspecionar os eventos JSON em `stderr` do MCP confirmando `tools/list` e `resources/read` (`politica://uso`) antes do primeiro `tools/call` do agente, o mesmo `trace-id` em todas as chamadas da Task (inclusive na retomada sem reenvio de `traceparent`) e valores distintos de `id` JSON-RPC em cada chamada.
3. **Passos 7 e 8 (conflito via A2A e confirmação):** **reiniciar o servidor MCP** antes do passo 7 para restaurar a agenda inicial de `dados/reservas.json`; enviar `SendMessage` baseado em `exemplos/wire/08-a2a-send-message.json` (`sala-garagem`, 14h–15h, `Marty`) verificando pausa em `TASK_STATE_INPUT_REQUIRED` com `alternativas: sala-fusca, sala-mirante`; continuar com `escolha=sala-mirante` e confirmar por `GetTask` o estado `TASK_STATE_COMPLETED` e o artifact `reserva` com `sala-mirante` e `politica: "2026-11-01"`.
4. **Passos 9 e 10 (recusa e erro de negócio):** **reiniciar o servidor MCP** antes do passo 9 para restaurar a agenda inicial; repetir a pausa do passo 7 e enviar `escolha=recusar`, confirmando `TASK_STATE_CANCELED` sem gravação de reserva; em seguida, enviar uma nova Task com `sala=sala-inexistente`, confirmando `TASK_STATE_FAILED` com a mensagem exata `Sala inexistente: sala-inexistente` em `status.message` e `history`.
5. **Passo 11 (`requestState` adulterado):** direto em `POST /mcp` (com base em `exemplos/wire/03-tools-call-conflito-input-required.json`), obter o `requestState` do conflito, alterar 1 caractere do token e reenviar o retry, confirmando HTTP `400`, erro JSON-RPC `-32602` e ausência de gravação na agenda.
6. **Passo 12 (sobrevivência ao reinício isolado do MCP):** iniciar o conflito (direto no MCP ou pausando uma Task pelo agente A2A), reiniciar **somente o servidor MCP** entre a pausa e a retomada preservando `REQUEST_STATE_SECRET` e a identidade do servidor (`audience="central-de-salas"`), e retomar escolhendo `sala-mirante` antes do TTL de 900 segundos, confirmando a reserva criada na nova instância do MCP (e `TASK_STATE_COMPLETED` no `GetTask`).
7. **Passo 13 (cliente sem capability de formulário):** direto em `POST /mcp` (com base em `exemplos/wire/06-erro-32021-sem-elicitation.json`), enviar o conflito com `io.modelcontextprotocol/clientCapabilities: {}`, confirmando HTTP `400`, erro JSON-RPC `-32021` e `error.data.requiredCapabilities` igual a `{"elicitation": {"form": {}}}`.

### 6. Suítes complementares e conferência de integridade do starter

Executar as suítes automatizadas `unittest` dos dois projetos:

```sh
uv --directory servidor-mcp run --locked python -m unittest discover -s tests -v
uv --directory agente run --locked python -m unittest discover -s tests -v
```

Conferir que `dados/`, `validador/` e `exemplos/` permanecem idênticos ao commit starter `263f17e202fd861d14aa7a5e6a539d13a62857c3` (o primeiro comando deve sair com código `0` e o segundo sem saída):

```sh
git diff --exit-code 263f17e202fd861d14aa7a5e6a539d13a62857c3 HEAD -- dados/ validador/ exemplos/
git status --porcelain --untracked-files=all -- dados/ validador/ exemplos/
```

## Onde a ponte acontece

A tradução de `input_required` do MCP para `TASK_STATE_INPUT_REQUIRED` do A2A acontece entre `agente/host_mcp.py` e `agente/tarefas.py`: ao executar `reservar_sala` em `HostMCP._rodada` (sem callback automático de elicitação), quando a resposta MCP traz `resultType: "input_required"`, a função `_pausar` em `agente/host_mcp.py` valida a solicitação de formulário em `inputRequests`, preserva a ordem das alternativas e devolve um objeto `Pausa` contendo os argumentos originais, a chave de elicitação, as alternativas, o `requestState` opaco, o `traceparent` e a versão da política; `Tarefas.enviar` em `agente/tarefas.py` recebe essa `Pausa` e delega a `Tarefas._pausar`, que armazena o estado privado em `Tarefas._pausas` indexado por `taskId` (fora da representação pública da Task), muda o estado para `TASK_STATE_INPUT_REQUIRED` e responde ao cliente A2A exatamente `alternativas: <ids>`. Na continuação via `SendMessage` com o mesmo `taskId`, `Tarefas.enviar` recupera o registro privado em `Tarefas._pausas`, valida `escolha=<valor>` ou `escolha=recusar` (repetindo `Tarefas._pausar` sem acionar o MCP em caso de escolha inválida) e chama `HostMCP.retomar` em `agente/host_mcp.py`, que monta `inputResponses` (`accept` ou `decline`), ecoa o `requestState` intacto junto aos argumentos originais e ao `traceparent` preservado e envia um novo `POST /mcp` por `_post` com um novo `id` JSON-RPC gerado por `uuid4().hex`, tratando no retorno de `Tarefas.enviar` a confirmação (`Tarefas._concluir` → `TASK_STATE_COMPLETED`), a recusa (`TASK_STATE_CANCELED`), uma eventual nova pausa (`Tarefas._pausar`) ou falhas (`TASK_STATE_FAILED`).

## Decisões técnicas

- **Proteção criptográfica do `requestState`:** o servidor MCP instala o middleware `RequestStateBoundary` do SDK `mcp==2.0.0` configurado com `RequestStateSecurity` em `servidor-mcp/transporte.py` (`criar_seguranca` e `criar_app`), protegendo o token com AES-256-GCM e derivação de chave HKDF-SHA256 vinculados à identidade estável `audience="central-de-salas"` (`AUDIENCE`). A chave simétrica é carregada exclusivamente da variável de ambiente `REQUEST_STATE_SECRET` em `servidor-mcp/servidor.py` (`configurar`), com validação *fail-fast* exigindo hexadecimal em pares com pelo menos 32 bytes decodificados e sem valor padrão nem log do segredo. Qualquer token adulterado, malformado ou expirado é rejeitado *fail-closed* com `-32602` antes de alcançar a lógica de reserva; na retomada, `ao_retomar` em `servidor-mcp/mrtr.py` ainda verifica a integridade dos argumentos selados e revalida a disponibilidade (`validar_intervalo` e `buscar_conflitos`) antes de efetivar a reserva.
- **Validade explícita de `900` segundos e reinício do MCP:** `TTL_REQUEST_STATE = 900.0` (15 minutos, dentro da faixa de 5 a 30 minutos e sobrescrevendo o padrão de 600 s do SDK) é configurado explicitamente em `criar_seguranca`. Como a autenticação e a decifragem dependem apenas de `REQUEST_STATE_SECRET` e da identidade fixa `central-de-salas`, o `requestState` sobrevive ao reinício isolado do processo MCP entre a pausa e a retomada (passo 12), falhando com `-32602` se o servidor subir com outra chave ou após o prazo expirar.
- **Armazenamento em memória das Tasks e isolamento privado:** `agente/tarefas.py` mantém as representações públicas em `Tarefas._tarefas` e o contexto privado de retomada (`Pausa`, com `request_state` marcado com `repr=False`) em `Tarefas._pausas`, ambos indexados por `taskId`. Isso isola múltiplas Tasks pausadas concorrentemente, descarta a pausa assim que a Task entra em estado terminal (`Tarefas._transicionar`) e impede qualquer vazamento de `requestState` no JSON retornado pelo A2A ou nos logs.
- **Compatibilidade A2A v1.0 (F07):** em `agente/a2a.py`, `criar_app` valida o cabeçalho `A2A-Version` exigindo `"1.0"` quando enviado (recusando versões não suportadas com JSON-RPC `-32009`), mas tolera a ausência do cabeçalho para compatibilidade com os pedidos do starter e de `validador/validar.py`. Seguindo o contrato `a2a.proto` v1.0 em `_despachar`, `SendMessage` retorna a Task em `result.task` enquanto `GetTask` retorna a Task diretamente em `result` (usando `exemplos/wire/09-a2a-get-task-input-required.json` apenas como referência para o conteúdo da Task).
- **Uso do SDK `mcp==2.0.0` (revisão `2026-07-28`):** o SDK atendeu a todos os requisitos do desafio sem limitações impeditivas. Dois contornos arquiteturais deliberados foram aplicados na borda HTTP: (1) pré-validação ASGI em `servidor-mcp/transporte.py` (`_validar` envolvendo `streamable_http_app`) para validar `Origin`/`Host`, `params._meta`, cabeçalhos espelhados duplicados e `classify_inbound_request` antes da seleção de transporte do SDK, garantindo HTTP `400` + `-32602`/`-32020` e logs JSON padronizados em `stderr`; e (2) cliente HTTP explícito em `agente/host_mcp.py` (`_post`, `_descobrir`, `HostMCP._rodada`) usando `mcp.types` sobre `httpx2` em vez de um cliente de alto nível com callback automático de elicitação, mantendo o `input_required` sob controle direto da Task A2A.

## Saída do validador

```text
trace-id desta execucao: 32cadf6e4a2ecd5ae804a316c541feab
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
PASS 22 o card declara a interface JSON-RPC com url e versao 1.0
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
```
