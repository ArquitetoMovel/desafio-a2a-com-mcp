# A ponte entre MRTR e `TASK_STATE_INPUT_REQUIRED`

## 1. Escopo técnico

A onda 8 do [PRD §§6–9](../PRD.md) fecha o aceite da ponte entre a pausa do [MRTR](../../MRTR.md) e a Task A2A. Consome a `Pausa` e a retomada do [host F06](../F06-host-mcp/spec.md) e as Tasks do [servidor F07](../F07-servidor-a2a/spec.md). Entrega a F09 o fluxo comprovado e os pontos do código da ponte.

F07 já implementou pausa, retomada, escolha inválida, recusa e substituição da pausa. A comparação do código com o PRD, no commit `880a5a8`, encontrou **um defeito de produção**, corrigível em `agente/a2a.py`. O restante da feature é prova. Não refatorar `tarefas.py` ou `host_mcp.py`.

| Incluído | Fora |
|---|---|
| Recusar JSON com texto não representável em UTF-8 | Mudanças no servidor MCP, no TTL ou em opções de produção |
| Testes ASGI com MCP simulado e testes com os dois processos reais | Reinício do MCP entre rodadas (F05 + F08 → F09), README e os 13 passos, todos de F09 |

Valem o §7 do PRD e a proteção de `dados/`, `exemplos/` e `validador/`. O agente não importa o servidor, não abre o token e não repete uma escrita.

### Situação de cada requisito

Os casos TC01–TC10 são novos. TC11–TC20 já existem. Todos estão em [tests.md](tests.md).

| Requisito de F08 | Onde está | Situação |
|---|---|---|
| Pausa com a linha exata, na ordem recebida | `host_mcp._pausar`, `Tarefas._pausar` | Atendido, TC12, TC18. Falta comparar duas Tasks no mesmo processo (TC08). |
| Estado privado por `taskId` | `Tarefas._pausas`, `host_mcp.Pausa` | Atendido no host, TC20. Falta provar pela interface A2A (TC01, TC07). |
| Token ausente de todo JSON público | `tarefas._mensagem_publica`, `Tarefas.obter`, `FalhaMCP` | Atendido por Task isolada, TC12–TC17. Falta varredura com tokens distintos (TC01). |
| Escolha válida com ID novo, chave e token da rodada | `Tarefas.enviar`, `HostMCP.retomar` | Atendido, TC14, TC18, TC19 |
| Recusa com `decline` e `CANCELED` | `Tarefas.enviar`, `Tarefas._concluir` | Atendido, TC13, TC18, TC19. Falta conferir a agenda (TC06). |
| Nova pergunta na mesma Task | `Tarefas.enviar`, `Tarefas._pausar` | Atendido, TC12, TC19. Falta provar no tráfego e recusar opção da rodada anterior (TC03). |
| Isolamento entre Tasks concorrentes | `Tarefas.enviar` | Correto em experimento, sem teste (TC02, TC07). |
| Escolha fora da lista ou formato diferente | `Tarefas.enviar` | Atendido com host simulado, TC12. Falta a prova sem chamada MCP (TC05). **Defeito** com texto não representável em UTF-8 (TC04). |
| Token expirado ou rejeitado | `host_mcp._post`, `Tarefas._responder` | Rejeição atendida, TC17. Falta a expiração real (TC10). |
| `isError: true` na retomada | `Tarefas._concluir` | Atendido, TC15. Falta a ocupação real (TC09). |

### Defeito encontrado

JSON permite a sequência de escape `"\ud800"`, um surrogate isolado, que o Python aceita na leitura e não consegue gravar em UTF-8. Com uma Task em `INPUT_REQUIRED`, a continuação com esse texto percorre `Tarefas.enviar`, entra no `history` e faz falhar a serialização em `a2a.criar_app.rpc`.

| Entrada | Resultado em `880a5a8` |
|---|---|
| Continuação com `parts[0].text` igual a `"\ud800"` | HTTP 500 sem envelope JSON-RPC |
| `GetTask` da mesma Task, em seguida | HTTP 500 em toda consulta posterior |
| `escolha=sala-fusca` em seguida | O MCP grava a reserva e a Task passa a `COMPLETED`, mas o cliente recebe HTTP 500 e nunca vê o artefato |
| Pedido inicial com o caractere em `responsavel` | Task `FAILED` com aviso de gravação incerta, embora a escrita não tenha saído, e HTTP 500 |
| Mesmo caractere em `messageId` ou no `id` JSON-RPC | HTTP 500 |

Isso contraria o Error Handling de F08, que exige manter a pausa íntegra diante de resposta fora do formato.

### Hipóteses descartadas

- **Task presa em `WORKING` ou pausa residual** — 6.000 respostas MCP com campos trocados ou removidos não deixaram nenhuma Task em `WORKING` nem pausa em estado terminal. Fechar a conexão do cliente logo após enviar a retomada também não a interrompe.
- **Duas continuações na mesma Task** — A passagem para `WORKING` ocorre antes do primeiro `await`. A segunda recebe `-32602` e só uma retomada sai.
- **Surrogate vindo do MCP** — A simulação também produziu HTTP 500 com esse caractere na resposta da ferramenta. O servidor do projeto só devolve esses textos por eco de um pedido, que passa a ser recusado na entrada. Não alterar o host.

## 2. Arquitetura

```mermaid
flowchart LR
    C["Cliente A2A"] --> A["agente/a2a.py"]
    A -->|"JSON inválido"| E["-32700, HTTP 400"]
    A --> T["agente/tarefas.py"]
    T -->|"input_required"| P["Pausa privada por taskId"]
    P -->|"escolha válida ou recusa"| H["agente/host_mcp.py"]
    H -->|"tools/call com ID novo"| M["POST /mcp"]
    M --> H --> T
```

Pontos da ponte para o README de F09:

| Passagem | Código |
|---|---|
| `input_required` vira `Pausa` | `agente/host_mcp.py`, `_pausar` |
| `Pausa` vira `TASK_STATE_INPUT_REQUIRED` e a linha `alternativas:` | `agente/tarefas.py`, `Tarefas._pausar` |
| `escolha=...` vira aceite ou recusa | `agente/tarefas.py`, `Tarefas.enviar` |
| Token e chave voltam com novo ID JSON-RPC | `agente/host_mcp.py`, `HostMCP.retomar`, `_rodada` e `_post` |

## 3. Decisões e premissas

**Tecnologia primária** — Python 3.10+, projetos `uv` independentes, SDK oficial `mcp==2.0.0` (revisão `2026-07-28`), Starlette, `httpx2` e `unittest`. Sem dependência nova.

| Decisão | Alternativa | Consequência |
|---|---|---|
| Recusar na leitura do corpo com `-32700` e HTTP 400, no ramo de JSON inválido já existente | Validar só o texto em `tarefas.py`, ou responder com escapes ASCII | Uma verificação cobre texto, `messageId` e `id`, antes de tocar na Task. Escapes na resposta manteriam no histórico um texto que clientes estritos não leem. |
| Tratar esse corpo como JSON inválido, e não como formato incorreto de escolha | Repetir `alternativas:` | Premissa. A mensagem não pode ser guardada nem devolvida em UTF-8. A Task fica inalterada em `INPUT_REQUIRED`, consultável e pronta para nova escolha. |
| Expirar o token pelo relógio do processo MCP de teste | Esperar 900 s, reduzir o TTL ou criar opção de produção | O §7 desta spec descreve o meio, já verificado. O código e o TTL de produção ficam intactos. |
| Manter o trace da primeira rodada quando a continuação trouxer outro | Adotar o mais recente | O PRD cita em F08 o "último `traceparent` associado" e em F06 o mesmo `trace-id` em todas as chamadas da Task. Prevalece a decisão de F06, também exigida em `AGENTS.md`. |
| Aceitar o `isError` do MCP como desfecho real da sala ocupada | Exigir nova elicitação | F05 devolve `Sala escolhida indisponivel: ...`. A nova elicitação, permitida pelo PRD, é provada com MCP simulado (TC03). |

## 4. Componentes

| Caminho | Mudança | Responsabilidade |
|---|---|---|
| `agente/a2a.py` | Alterar `criar_app.rpc` | Recusar corpo cujo conteúdo não possa ser codificado em UTF-8. |
| `agente/tarefas.py`, `agente/host_mcp.py` | Nenhuma | Pausa, estados e retomada. |
| `agente/tests/test_ponte.py` | Criar | Isolamento, sigilo, concorrência, nova pergunta e texto inválido, com MCP simulado. |
| `agente/tests/test_ponte_integracao.py` | Criar | Escolha, recusa, duas Tasks, ocupação e expiração com processos reais. |

## 5. Contratos e erros

Os métodos, envelopes e códigos continuam os do [§5 de F07](../F07-servidor-a2a/spec.md). Endpoint `POST /a2a`, sem autenticação.

### Continuação

`params.message` traz `taskId` da Task pausada e uma parte textual.

```json
{"jsonrpc":"2.0","id":"c1","method":"SendMessage","params":{"message":{"messageId":"msg-2","role":"ROLE_USER","taskId":"task-abc","parts":[{"text":"escolha=sala-fusca"}]}}}
```

| Condição | Resposta |
|---|---|
| `escolha=<id oferecido na rodada atual>` | Uma retomada com `accept`. `COMPLETED` com artefato, nova pausa ou `FAILED`. |
| `escolha=recusar` | Uma retomada com `decline`. `CANCELED` sem artefato. |
| Outro texto, inclusive opção de rodada anterior ou espaço extra | `INPUT_REQUIRED` com a mesma linha, interação no histórico, sem chamada MCP |
| Task em `WORKING` ou terminal | `-32602`, HTTP 200, sem mudança na Task |
| Token rejeitado ou expirado | `FAILED` com `MCP -32602: Parâmetros inválidos ou retomada rejeitada.`, sem pausa |
| `isError: true` | `FAILED` com o texto exato da ferramenta, sem pausa nem troca de sala |
| **Novo:** corpo com texto não representável em UTF-8, em qualquer método e campo | HTTP 400, `-32700`, `id` nulo. Sem criar ou alterar Task e sem chamada MCP |

```json
{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"JSON inválido."}}
```

A regra vale tanto para o escape `\ud800` quanto para os bytes `ED A0 80`, que o decodificador do Python também aceita. Pares válidos, como os de um emoji, continuam aceitos.

## 6. Modelo em memória

Sem mudança. `Tarefas._pausas[task_id]` guarda a `Pausa` vigente com `argumentos`, `chave`, `alternativas`, `request_state`, `traceparent` e `politica`. A nova pergunta substitui a instância inteira e conserva argumentos, política e trace. Os estados terminais removem a entrada. A Task pública nunca recebe esses campos.

## 7. Estratégia de testes

Executar os comandos de [tests.md](tests.md), que rastreia os 14 critérios de F08, o item F06 + F07 → F08 e os quatro itens de Error Handling.

| Arquivo em `agente/tests/` | Funções |
|---|---|
| `test_ponte.py` | `test_isolamento_e_sigilo`, `test_continuacoes_concorrentes`, `test_nova_pergunta`, `test_texto_nao_representavel` |
| `test_ponte_integracao.py` | `test_escolha_invalida_e_valida`, `test_recusa_sem_reserva`, `test_duas_tasks`, `test_pausa_deterministica`, `test_alternativa_ocupada`, `test_token_expirado` |

**Reuso** — Aproveitar `ContratoA2A`, `pedido`, `consulta` e `sucesso` de `test_a2a.py`, `envio` de `test_tarefas.py`, os modelos de `test_host_mcp.py` e `servidor` de `test_fundacao.py`. Importar nomes específicos. Trazer `TestA2A`, `TestHostMCP` ou `IntegracaoA2A` para o módulo novo faria o `unittest` repetir os testes deles.

**Token expirado** — O SDK lê `time.time()` no processo MCP ao emitir e validar o token. O teste cria um diretório temporário com um `sitecustomize.py` que substitui `time.time` pela hora real somada ao número lido de um arquivo do mesmo diretório. O auxiliar `servidor` já repassa variáveis, portanto basta iniciar o MCP com `PYTHONPATH` apontando para esse diretório e a variável com o caminho do arquivo. O processo executa o `servidor.py` real, conserva a agenda e avança no momento escolhido. Um avanço de 890 s, ainda aceito, serve de controle para o de 901 s.
