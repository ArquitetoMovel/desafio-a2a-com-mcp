# Transporte Streamable HTTP stateless e contrato MCP base

## 1. Escopo técnico

Na segunda onda do [PRD](../PRD.md) (§§6–9), o servidor passa a atender `POST /mcp` durante a vida do processo. Consome de [F01](../F01-fundacao-e-dados/spec.md) a configuração, a carga inicial e o logger. Fornece a F03–F05 descoberta, registro, despacho JSON-RPC 2.0 e contexto isolado por chamada.

F02 começa com registros vazios. Consultas e política entram em F03, reserva em F04 e proteção e retomada do [MRTR](../../MRTR.md) em F05. Ficam fora o agente, sessões, streaming, autenticação e persistência. Manter intactos `dados/`, `validador/` e `exemplos/`.

## 2. Arquitetura

```mermaid
flowchart LR
    B["servidor-mcp/servidor.py"] --> A["servidor-mcp/transporte.py"]
    P["POST /mcp"] --> A
    A --> L["registrar em stderr"]
    A --> S["Server.streamable_http_app"]
    S --> D["server/discover"]
    S --> R["Registro de tools e resources"]
```

Após `inicializar()`, escutar em `127.0.0.1` na porta configurada. Emitir `pronto` com porta e endpoint só depois de abrir a porta. O comando de F01, `uv run --locked python -m servidor` em `servidor-mcp/`, agora permanece ativo. Falhas de configuração, carga ou abertura da porta encerram com código não zero e diagnóstico seguro.

## 3. Decisões e premissas

**Tecnologia primária** — Python 3.10+ com `uv`, SDK oficial `mcp==2.0.0`, módulos locais tipados e `unittest`. F01 já oferece uma instância de `Dados` por carga, configuração imutável, eventos JSON em pt-BR e testes em subprocesso. O ambiente local do projeto usa Python 3.14.

| Decisão | Escolha | Alternativa considerada | Consequência |
|---|---|---|---|
| Transporte | `mcp.server.Server` com `streamable_http_app`, `stateless_http=True`, `json_response=True` e ciclo de vida ASGI ativo | Despacho JSON-RPC próprio | O SDK processa as chamadas, deriva capacidades dos callbacks, serializa os resultados e inclui a identidade do servidor. |
| Entrada | Camada ASGI externa para log, origem e validações antes do despacho | Entregar toda requisição diretamente ao SDK | No SDK instalado, `streamable_http_manager.py` seleciona o caminho legado se faltar o header de versão ou ele indicar revisão de handshake. Impedir essa seleção e manter apenas `2026-07-28`. |

Premissas para a execução local

- Usar Uvicorn com um processo, sem recarga, logs de acesso ou mensagens paralelas com dados da requisição. Fixar as dependências importadas diretamente conforme o lock, preservando Python 3.10. Para Uvicorn, o lock atual resolve `0.54.0` no 3.10 e `0.58.0` a partir do 3.11.
- Aceitar `Origin` ausente ou uma única origem HTTP local com host exato `localhost`, `127.0.0.1` ou `[::1]` e porta válida opcional. Recusar valor vazio, `null`, credenciais, caminho, consulta, fragmento, sufixos de domínio ou múltiplas origens. Conservar a proteção de Host do SDK.
- Para ferramenta ou URI desconhecida, adotar o erro de protocolo `-32602`. O validador 06 também admite erro de execução para ferramenta desconhecida.

## 4. Componentes

| Caminho | Mudança | Responsabilidade |
|---|---|---|
| `servidor-mcp/servidor.py` | Alterar | Integrar o processo HTTP à inicialização, passar configuração, dados e `registrar`. |
| `servidor-mcp/transporte.py` | Criar | Montar o aplicativo SDK, conferir o envelope, registrar chamadas e conectar os callbacks ao registro. |
| `servidor-mcp/pyproject.toml`, `servidor-mcp/uv.lock` | Atualizar | Declarar versões diretas exatas com marcadores de Python quando necessário e sincronizar a resolução. |
| `servidor-mcp/tests/test_fundacao.py` | Alterar | Adaptar o boot válido ao servidor persistente e manter os testes de falha imediata. |
| `servidor-mcp/tests/test_transporte.py` | Criar | Cobrir HTTP, SDK, despacho, isolamento e logs. |

## 5. Contrato HTTP e tratamento de erros

`POST /mcp`, porta `MCP_PORT` padrão `7301`, sem autenticação. Cliente envia `Content-Type: application/json` e `Accept: application/json, text/event-stream`. Uma mensagem por POST, sem `initialize`, cookie, `Mcp-Session-Id` ou descoberta prévia. Responder uma única vez em JSON e concluir a troca imediatamente.

| Campo | Tipo e validação |
|---|---|
| `jsonrpc`, `id`, `method` | Literal `"2.0"`, identificador inteiro ou string e método string. Preservar tipo e valor do ID. |
| `params._meta` | Objeto com `io.modelcontextprotocol/protocolVersion` string e `io.modelcontextprotocol/clientCapabilities` objeto, inclusive `{}`. `io.modelcontextprotocol/clientInfo` e `traceparent` string de rastreamento são opcionais. |
| `MCP-Protocol-Version`, `Mcp-Method` | Obrigatórios em todas as chamadas. Espelham a versão de `_meta` e `method`. |
| `Mcp-Name` | Obrigatório em `tools/call` para `params.name` e `resources/read` para `params.uri`. Não exigido na descoberta ou listagem. |

Usar nomes de headers sem distinção de caixa e comparar os valores exatos conforme a decodificação MCP. Preservar headers repetidos para detectar duplicação. O SDK oferece `classify_inbound_request` e `find_duplicated_routing_header` em `mcp.shared.inbound`. Conferir também os tipos de versão e capacidades. A leitura para log e validação deve entregar o corpo intacto ao SDK.

Exemplo de descoberta com `Mcp-Method: server/discover` e `MCP-Protocol-Version: 2026-07-28`

```json
{"jsonrpc":"2.0","id":7,"method":"server/discover","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}}}
```

Resposta HTTP 200 do SDK com `result` objeto

```json
{"jsonrpc":"2.0","id":7,"result":{"cacheScope":"private","capabilities":{"resources":{"listChanged":false,"subscribe":false},"tools":{"listChanged":false}},"resultType":"complete","supportedVersions":["2026-07-28"],"ttlMs":0,"_meta":{"io.modelcontextprotocol/serverInfo":{"name":"central-de-salas","version":"1.0.0"}}}}
```

Nas listagens, `result.tools` e `result.resources` são arrays das definições registradas. Chamadas e leituras devolvem os resultados do callback com HTTP 200, inclusive `complete` com `isError: true` e, em F05, `input_required`.

Aplicar as recusas na ordem abaixo, sem chamar a operação de domínio. Em erro JSON-RPC, enviar `error` com código inteiro e mensagem segura, sem `result`. Usar ID nulo quando o envelope não puder ser identificado.

| Condição | HTTP | Código e detalhes |
|---|---|---|
| Origem presente inválida | 403 | Rejeição HTTP antes do despacho. |
| JSON malformado ou envelope JSON-RPC inválido | 400 | `-32700` ou `-32600`, respectivamente. |
| `_meta`, versão ou capacidades ausentes ou com tipo inválido | 400 | `-32602`, identificar o campo obrigatório. Um header não supre o corpo. |
| Corpo válido e espelho obrigatório ausente, duplicado, malformado ou divergente | 400 | `-32020`, inclusive se o header indicar versão legada divergente. |
| Revisão igual nos dois meios, porém sem suporte | 400 | `-32022`, `error.data.requested` igual à string recebida e `error.data.supported` igual a `["2026-07-28"]`. |
| Tool ou URI sem registro | 400 | `-32602` via `MCPError`. |

## 6. Registro e contexto em memória

`criar_app(config, registro, registrar)` recebe um `Registro` do processo. A composição em `servidor.py` mantém os `Dados` de F01 e passa a mesma instância às futuras funções de registro. Não importar o módulo de entrada em `transporte.py`.

| Interface | Contrato |
|---|---|
| `Registro.registrar_tool(definicao, executar)` | Indexar `mcp.types.Tool` por nome. O callback assíncrono recebe `ServerRequestContext` e `CallToolRequestParams` completos e devolve `CallToolResult` ou `InputRequiredResult`. |
| `Registro.registrar_resource(definicao, ler)` | Indexar `mcp.types.Resource` pela URI textual exata. O callback assíncrono recebe o mesmo tipo de contexto e `ReadResourceRequestParams` e devolve `ReadResourceResult`. |
| `on_list_tools`, `on_list_resources`, `on_call_tool`, `on_read_resource` | Conectar ao `Server` desde F02. Listar em ordem de registro e despachar pelo nome ou URI. F03 acrescenta consultas e política. F04 registra a reserva e F05 estende seu callback. |

Cada callback recebe `ctx.protocol_version`, `ctx.request_id` e `ctx.params["_meta"]` com capacidades e rastreamento da própria chamada. Preservar argumentos, `inputResponses` e `requestState` para F05. Nenhum contexto sobrevive à resposta.

Para cada POST, inclusive recusado, emitir em `stderr` uma linha JSON de `registrar("chamada", ...)` com `method`, `id` e `traceparent` exato de `_meta` quando presente. Usar nulo para método e ID ilegíveis. Omitir rastreamento ausente. Evitar registro extra de callbacks internos do SDK. Nunca registrar corpo, argumentos, headers completos, chave ou tokens. Manter `stdout` vazio.

## 7. Estratégia de testes

Em `servidor-mcp/`, executar `uv sync --locked` e `uv run --locked python -m unittest discover -s tests -v`. Os [casos de teste](tests.md) detalham as verificações.

- Em `servidor-mcp/tests/test_fundacao.py`, `test_boot_mcp` comprova prontidão e resposta em socket real nas duas configurações de porta.
- Em `servidor-mcp/tests/test_transporte.py`, `test_descoberta`, `test_listagens`, `test_registro` e `test_isolamento` verificam o caminho real pelo SDK e o contexto. `test_meta`, `test_espelhos`, `test_versao`, `test_origem`, `test_envelope`, `test_desconhecidos` e `test_log_http` cobrem recusas e observabilidade.
- Reproduzir isoladamente os cenários 04–06 de [validar.py](../../validador/validar.py). As integrações de domínio são verificadas em F03–F05 e a suíte completa em F09.
