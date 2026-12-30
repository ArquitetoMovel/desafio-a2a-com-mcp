# Agente como servidor A2A v1.0 e máquina de estados de Tasks

## 1. Escopo técnico

A onda 7 do [PRD §§6–9](../PRD.md) publica o card e os métodos `SendMessage` e `GetTask`. Consome configuração e log de [F01](../F01-fundacao-e-dados/spec.md) e o [host F06](../F06-host-mcp/spec.md). Entrega a F08 a identidade, as transições e o histórico de cada Task, sua consulta, a guarda de estados terminais e o artefato de confirmação.

AC06, AC12, AC13 e AC16 exigem exercitar pausa, retomada, cancelamento e falhas nesta onda. Usar a `Pausa` e as operações reais de F06 desde já. F08 mantém seu aceite independente de [MRTR](../../MRTR.md), isolamento entre Tasks e mudanças de disponibilidade. F09 cobre reinício, conformidade integral e entrega.

Respeitar o §7. O agente não lê o catálogo, importa o servidor, interpreta o token nem avalia a política. Sem LLM, autenticação, streaming, banco, containers ou alterações em `dados/`, `exemplos/` e `validador/`.

## 2. Arquitetura

```mermaid
flowchart LR
    B["agente/agente_salas.py"] --> A["agente/a2a.py"]
    A --> C["Agent Card"]
    A --> T["agente/tarefas.py"]
    T --> S["Snapshots públicos"]
    T --> P["Pausas privadas"]
    T --> H["agente/host_mcp.py"] --> M["POST /mcp"]
```

Uma instância de `Tarefas` por aplicação serve todas as requisições. Card e consulta independem da disponibilidade do MCP. Cada envio aguarda somente a rodada atual. O agente fica disponível durante a espera e devolve a pausa assim que chega a pergunta.

## 3. Decisões e premissas

**Tecnologia primária** — Python 3.10+, projetos `uv` independentes, SDK oficial `mcp==2.0.0` (revisão `2026-07-28`). Manter módulos locais tipados, nomes em português, operações assíncronas, eventos JSON em `stderr` e `unittest`.

| Decisão | Consequência |
|---|---|
| Reutilizar ASGI e o padrão de inicialização de `servidor-mcp/servidor.py` | Declarar dependências diretas já resolvidas no lock do agente. Python 3.10 usa `starlette==1.7.0` e `uvicorn==0.54.0`. Para 3.11+, `starlette==1.11.2` e `uvicorn==0.58.0`. |
| Um processo em `127.0.0.1` | A memória dura até o encerramento. `python -m agente_salas` passa a servir continuamente. Registrar `pronto` com porta e endpoint só depois de abrir a escuta. Porta inválida ou ocupada gera `erro` seguro e saída não zero. Sem log de acesso, corpos ou exceções brutas. |
| Perfil textual dos exemplos | Aceitar uma parte textual por mensagem. Validar a forma do pedido antes de criar a Task. Escolher `-32602` para formato inicial inválido e continuação em estado incompatível. Os códigos locais e a convenção HTTP abaixo são premissas onde o PRD deixa margem. |
| Reutilizar o prazo total de 20 s de F06 | No máximo uma operação do host por envio. Não acrescentar tentativas ou aguardar nova mensagem no mesmo POST. |

## 4. Componentes

| Caminho | Mudança e responsabilidade |
|---|---|
| `agente/tarefas.py` | Criar o parser, repositório, máquina de estados, histórico e projeção pública. |
| `agente/a2a.py` | Criar o card, a aplicação ASGI e a adaptação JSON-RPC. |
| `agente/agente_salas.py` | Evoluir `main` de F01. Compor configuração, host, Tasks e servidor HTTP. |
| `agente/pyproject.toml`, `agente/uv.lock` | Atualizar declarações, marcadores e lock. |
| `agente/host_mcp.py` | Reutilizar `HostMCP`, `Pausa`, `Completo` e `FalhaMCP` sem duplicar protocolo. |
| `agente/tests/test_fundacao.py` | Adaptar o teste de boot ao processo persistente, preservando os casos de configuração, log e porta inválida. |
| `agente/tests/test_tarefas.py`, `agente/tests/test_a2a.py`, `agente/tests/test_a2a_integracao.py` | Criar casos de unidade, integração ASGI e HTTP real, respectivamente. |

## 5. Contratos e erros

### Interface entre módulos

| Contrato | Efeito |
|---|---|
| `a2a.criar_app(config, tarefas)` | Recebe `ConfigAgente` e `Tarefas`. Retorna aplicação ASGI. Em produção, injetar `Tarefas(HostMCP(config.mcp_url))`. |
| `Tarefas.enviar(mensagem: dict, traceparent: str \| None = None) -> dict` | Assíncrona. Recebe `params.message` e o header opcional. Valida mensagem e comando, avança uma rodada e devolve cópia da Task pública. |
| `Tarefas.obter(task_id: str) -> dict` | Síncrona. Devolve cópia do estado corrente sem efeitos. |
| `tarefas.ErroA2A(codigo, mensagem)` | Exceção com atributos `codigo: int` e `mensagem: str`. A camada HTTP a converte em `error`. |

### HTTP público

`GET /.well-known/agent-card.json` retorna HTTP 200 e o objeto JSON completo do [exemplo 07](../../exemplos/wire/07-a2a-agent-card.json), com URL derivada de `config.url_a2a`. Manter `Central de Salas`, versão `1.0.0`, descrição, provedor, os três indicadores de capacidade falsos, modos `text/plain` e skill `reservar-sala` com todos os campos. Uma mesma entrada de `supportedInterfaces` contém os três valores, mesmo que o [validador](../../validador/validar.py) aceite verificá-los separados.

```json
{"url":"http://127.0.0.1:7300/a2a","protocolBinding":"JSONRPC","protocolVersion":"1.0"}
```

`POST /a2a` recebe JSON-RPC 2.0 com `id` textual ou inteiro, método textual e `params` objeto. Aceitar `A2A-Version: 1.0`. Separadamente, tolerar a ausência do header para compatibilidade com o starter. Ler `traceparent` opcional no envio. Responder em JSON, repetindo `jsonrpc` e o ID com seu tipo, com apenas um de `result` ou `error`. Sem autenticação em ambas as rotas.

| Método | Parâmetros obrigatórios | Resultado HTTP 200 |
|---|---|---|
| `SendMessage` | `message` com `messageId` textual não vazio, `role: "ROLE_USER"`, `parts` com um objeto de `text` textual. `taskId` textual não vazio somente em continuação. | Task em `result.task`, inclusive pausada, cancelada ou com falha. |
| `GetTask` | `id` textual não vazio da Task | Task diretamente em `result`. Mesmos IDs, histórico, estado e artefatos. |

```json
{"jsonrpc":"2.0","id":1,"method":"SendMessage","params":{"message":{"messageId":"msg-1","role":"ROLE_USER","parts":[{"text":"reservar sala=sala-porao inicio=2026-11-03T09:00:00-03:00 fim=2026-11-03T10:00:00-03:00 responsavel=Doc"}]}}}
```

```json
{"jsonrpc":"2.0","id":"consulta","method":"GetTask","params":{"id":"task-abc"}}
```

Usar `request.body` dos [exemplos 08–10](../../exemplos/wire/) e IDs da execução. O validador usa IDs textuais e aceita dois envelopes de consulta. Aproveitar de 09 apenas o conteúdo da Task. A alternativa única de 08–09 reflete a agenda da captura. Em agenda inicial, Garagem às 14h oferece Fusca e Mirante.

### Tratamento de erros

| Condição | Resposta |
|---|---|
| JSON ilegível ou envelope inválido | HTTP 400, `-32700` ou `-32600`, respectivamente. ID nulo quando não recuperável. |
| Versão explícita incompatível ou método desconhecido | HTTP 200 com `error.code` igual a `-32009` (VersionNotSupportedError) ou `-32601` (Method not found). |
| Parâmetros, mensagem ou comando inicial inválidos | HTTP 200, `-32602`. Informar o formato esperado para comando inválido. Sem criar Task. |
| Task desconhecida nos dois métodos ou continuação fora de pausa | HTTP 200, `-32001` (TaskNotFoundError) ou `-32602`, respectivamente. Verificar antes de anexar histórico ou acionar o host. |
| `Completo.erro` em qualquer rodada | Task `FAILED` com o texto exato da ferramenta em status e histórico, inclusive acentos e espaços. |
| `FalhaMCP` em descoberta, leitura, escrita ou retomada | Task `FAILED` com `mensagem` segura de F06, inclusive código de protocolo ou aviso de gravação incerta quando aplicável. Sem confirmar ou descartar uma reserva incerta. |

Erros JSON-RPC trazem `error.message` seguro. As falhas após criação continuam consultáveis por `GetTask`, sem artefato, pausa residual ou reenvio.

## 6. Modelo em memória e transições

A Task contém `id` e `contextId` únicos (`task-<hex>`, `ctx-<hex>`), `status.state` com prefixo `TASK_STATE_`, `history` e `artifacts` inicialmente vazio. Registrar cada interação aceita em ordem, copiando só campos públicos do usuário. A resposta do agente tem `messageId` novo, `role: "ROLE_AGENT"`, `taskId`, `contextId` e `parts[0].text`. A mesma mensagem aparece em `status.message` e ao fim do histórico.

Centralizar mudanças em `Tarefas._transicionar(task_id, estado)`, inclusive a entrada em `SUBMITTED`. Conservar em `Tarefas._pausas[task_id]` apenas a `Pausa` vigente, com argumentos originais, opções, chave, token opaco, política e trace. Nenhum campo privado entra na serialização ou nos logs.

| Evento | Ação e estado |
|---|---|
| Novo pedido | Exigir a linha completa `reservar sala=<id> inicio=<iso8601> fim=<iso8601> responsavel=<nome>`, na ordem indicada, valores não vazios, permitindo nome composto. Preservar os quatro textos e deixar validade de sala e horários com o MCP. Criar em `SUBMITTED`, passar a `WORKING` e chamar `host.reservar(argumentos, traceparent)`. |
| `Pausa` inicial ou nova | Guardar ou substituir a pausa na mesma Task. Entrar em `INPUT_REQUIRED` com a linha exata `alternativas: sala-fusca, sala-mirante` para essas opções, sempre na ordem recebida e separadas por vírgula e espaço. |
| Continuação | Exigir `escolha=<id oferecido>` ou `escolha=recusar`. Outro texto mantém a pausa e repete a linha no histórico sem chamar MCP. Escolha válida passa a `WORKING` antes de aguardar `host.retomar(pausa, escolha, traceparent)`. Passar `None` para recusa. F06 preserva trace, chave e token e envia novo ID. |
| `Completo.dados` com `reservado: true` | `COMPLETED`. Confirmar ID e sala da resposta. Único artefato com `artifactId` novo, `name: "reserva"` e `parts[0].text` contendo JSON serializado com `reserva`, `sala`, `inicio`, `fim`, `responsavel` dos dados e `politica` de `Completo.politica`, mesmo se a ferramenta indicar versão diferente. |
| Recusa confirmada pelo host | `reservado: false` e `motivo: "recusado"` encerram em `CANCELED` sem artefato. |

Nos três terminais, inclusive `FAILED` do §5, descartar a pausa da Task e bloquear alterações posteriores.

## 7. Estratégia de testes

Sincronizar ambos os projetos com `uv sync --locked`. Em `agente/`, executar `uv run --locked python -m unittest discover -s tests -v`. A [matriz](tests.md) cobre os 16 critérios, os erros e os contratos de integração.

| Arquivo em `agente/tests/` | Funções e foco |
|---|---|
| `test_tarefas.py` | `test_transicoes`, `test_pausa`, `test_terminais` para ordem, histórico e proteção da Task. |
| `test_a2a.py` | `test_card`, `test_envelopes`, `test_erros_rpc`, `test_formato`, `test_politica`, `test_negocio`, `test_falhas_mcp`, `test_protocolo_mcp` para ASGI e F06 controlada. |
| `test_fundacao.py`, `test_a2a_integracao.py` | `test_boot_agente`, `test_porta_invalida`, `test_reserva_e_erro`, `test_retomada_http` para processos e HTTP real. |
