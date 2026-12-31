# Conformidade End-to-End e documentação de entrega

## 1. Escopo técnico

Esta especificação fecha a nona e última onda do [PRD](../PRD.md) (§§6–9), consolidando a validação fim a ponta dos dois processos independentes (`servidor-mcp/` na porta `7301` e `agente/` na porta `7300`), a comprovação automatizada dos treze passos do avaliador — incluindo a integração crítica entre reinício do servidor MCP e retomada via A2A —, a auditoria de integridade do starter e segurança estática, a reprodutibilidade em clone limpo e a substituição do `README.md` raiz pela documentação final da entrega.

### Contratos consumidos e entregues

- **Consumes:**
  - De [F05](../F05-mrtr-request-state/spec.md): especificação ativa de proteção do `requestState` (`RequestStateBoundary` + `RequestStateSecurity` em `servidor-mcp/transporte.py`, AES-256-GCM + HKDF-SHA256, `audience="central-de-salas"`, TTL explícito de `900.0` segundos) e resiliência após reinício do servidor MCP preservando `REQUEST_STATE_SECRET`.
  - De [F08](../F08-ponte-a2a-mcp/spec.md): fluxo integrado fim a fim A2A ↔ MCP com pausa, isolamento de estado privado por Task, retomada, recusa, tratamento de falhas e mapeamento exato dos pontos da ponte no código (`agente/host_mcp.py`, `agente/tarefas.py`, `agente/a2a.py`).
- **Provides:**
  - `README.md` raiz de entrega com as quatro seções obrigatórias (`Como rodar`, `Onde a ponte acontece`, `Decisões técnicas` e `Saída do validador`), comandos verificados em clone limpo e a saída real completa 36/36 `PASS` do cliente de conformidade.
  - Suíte automatizada de conformidade End-to-End e auditoria cobrindo `validador/validar.py`, os treze passos do avaliador, o critério cross-feature `F05 + F08 → F09`, a auditoria de `stderr`, a integridade dos diretórios protegidos do starter, as regras estáticas de segurança/isolamento/ausência de LLM e o boot em clone limpo.

### Limites de escopo

| Incluído | Fora de escopo |
|---|---|
| Extensão retrocompatível do auxiliar de subprocessos de `agente/tests/test_fundacao.py` para reinício com mesma porta, chave e suporte a diretório de clone limpo | Alterações na lógica de produção de `servidor-mcp/` ou `agente/` (salvo regressão real revelada na execução) |
| Nova suíte de conformidade e auditoria em `agente/tests/test_conformidade_e2e.py` (validador 36/36, 13 passos, `F05 + F08 → F09`, `stderr`, integridade Git, auditoria estática, auditoria do `README.md` e clone limpo local) | Qualquer modificação em `dados/`, `validador/` ou `exemplos/` |
| Execução real limpa nas portas padrão (`7300` e `7301`) para captura da evidência oficial do validador | Execução automatizada de `git merge`, `git push` ou checagem de rede contra o remoto do GitHub (etapa manual de publicação na `main` do fork) |
| Substituição completa do `README.md` raiz com as quatro seções obrigatórias, diferenças de compatibilidade de F07 e zero exposição de `REQUEST_STATE_SECRET` | Autenticação/OAuth, banco de dados, persistência em disco, containers, streaming, OpenTelemetry ou qualquer SDK de LLM (§7 do PRD) |

## 2. Arquitetura

A verificação de conformidade atua como uma camada externa de orquestração e auditoria sobre os dois processos reais já entregues por F01–F08, sem introduzir acoplamento entre `agente/` e `servidor-mcp/` e sem alterar a estrutura obrigatória da raiz do repositório.

### Fluxo da ponte documentado na entrega

```mermaid
flowchart LR
    U["Cliente A2A (HTTP POST /a2a)"] --> A["agente/a2a.py (criar_app.rpc)"]
    A --> T["agente/tarefas.py (Tarefas.enviar / _pausar)"]
    T -->|"Pausa privada por taskId"| P["Tarefas._pausas (host_mcp.Pausa)"]
    T --> H["agente/host_mcp.py (HostMCP.reservar / retomar / _pausar / _post)"]
    H -->|"POST /mcp (novo id JSON-RPC + traceparent)"| TR["servidor-mcp/transporte.py (RequestStateBoundary, TTL 900s)"]
    TR --> R["servidor-mcp/reservas.py (reservar_sala)"]
    R --> M["servidor-mcp/mrtr.py (ao_conflitar / ao_retomar)"]
```

### Fluxo de verificação de conformidade End-to-End

```mermaid
flowchart TD
    S["agente/tests/test_conformidade_e2e.py"] --> P1["Processos reais (agente_salas + servidor)"]
    P1 --> V["validador/validar.py (36/36 PASS)"]
    P1 --> E["Auditoria de stderr do MCP (descoberta, trace-id, IDs)"]
    P1 --> A13["13 passos + reinicio isolado do MCP (F05 + F08 -> F09)"]
    S --> G["Auditoria Git do starter (dados/, validador/, exemplos/)"]
    S --> ST["Auditoria estatica (sem segredo, sem LLM, sem import cruzado)"]
    S --> RD["Auditoria estrutural do README.md (4 secoes + 36/36)"]
    S --> CL["Clone limpo local (git clone + uv sync --locked + 36/36)"]
```

### Componentes afetados

- `README.md` — documentação final da entrega na raiz do repositório.
- `agente/tests/test_fundacao.py` — auxiliar assíncrono `servidor(...)` estendido com retrocompatibilidade para porta fixa, chave explícita e projeto localizado em clone limpo.
- `agente/tests/test_conformidade_e2e.py` — suíte automatizada de conformidade, 13 passos, reinício isolado do MCP via A2A, auditorias e clone limpo.
- `servidor-mcp/` e `agente/` (módulos de produção e `pyproject.toml`/`uv.lock`) — somente leitura/auditoria e execução como processos reais independentes.
- `dados/`, `validador/validar.py` e `exemplos/wire/` — imutáveis, usados como contratos e base de conformidade.

## 3. Decisões e premissas

**Tecnologia primária detectada** — `Python 3.10+` (`requires-python = ">=3.10"`, ambientes virtuais `uv` locais em Python `3.14.11`), dois projetos `uv` independentes com versões travadas em `pyproject.toml` e `uv.lock`, SDK oficial `mcp==2.0.0` (revisão `2026-07-28`), `pydantic==2.14.4`, `starlette`, `uvicorn`, `anyio`, `httpx2` e biblioteca padrão `unittest` (`TestCase` e `IsolatedAsyncioTestCase`). Nenhuma dependência nova é adicionada a nenhum dos projetos.

| Decisão | Escolha | Alternativa considerada | Trade-off |
|---|---|---|---|
| Localização da suíte de conformidade E2E | Criar `agente/tests/test_conformidade_e2e.py` integrando-a ao `unittest discover` de `agente/` | Criar script avulso ou diretório `tests/` na raiz do repositório | Preserva a estrutura limpa da raiz do starter, reutiliza os helpers reais já testados em `agente/tests/` (`ContratoA2A`, `PonteProcessos`, `servidor`) e garante execução automática com `uv run --locked python -m unittest discover -s tests -v`. |
| Controle de reinício do MCP na mesma porta e chave | Estender `servidor(...)` em `agente/tests/test_fundacao.py` com parâmetros opcionais (`porta`, preservação de `REQUEST_STATE_SECRET` quando fornecida em `ambiente`, e detecção de módulo MCP/Agente pelo arquivo `servidor.py` no diretório `projeto`) | Escrever um lançador duplicado exclusivo em `test_conformidade_e2e.py` | Mantém uma única fonte de verdade para boot, conferência do evento `pronto`, `stdout` vazio e coleta de `stderr`, preservando 100% de retrocompatibilidade com F01–F08 e suportando tanto o passo 12 via A2A quanto processos iniciados a partir de um clone limpo. |
| Portabilidade do comando do validador frente ao `python3` do sistema | Documentar no `README.md` o comando oficial `python3 validador/validar.py ...` com checagem `python3 --version` (>= 3.10) e alternativa explícita via `uv` (`agente/.venv/bin/python` ou `uv run --python ">=3.10"`); executar com `sys.executable` na suíte automatizada | Assumir que `/usr/bin/python3` é sempre >= 3.10 | Evita falhas silenciosas ou divergência de ambiente em sistemas como macOS onde `/usr/bin/python3` é `3.9.6`, mantendo fidelidade total ao comando exigido pelo enunciado e pelo PRD. |
| Validação de clone limpo sem dependência de rede externa | Clonar o repositório local (`git clone --no-hardlinks`) para diretório temporário e executar `uv sync --locked`, boot dos processos, Agent Card e `validador/validar.py` 36/36 | Clonar a URL remota do GitHub dentro da suíte automatizada | Torna o teste 100% determinístico e executável antes do push final na `main`, provando que apenas os arquivos rastreados pelo Git (sem `.venv/` nem artefatos locais) bastam para subir os processos e aprovar 36/36. |
| Separação entre verificação local e publicação na `main` remota | Tratar o merge de `feature/dev` para `main`, o `git push origin main` e a conferência de acesso público do fork no GitHub como etapa manual pós-implementação, documentada fora do escopo automatizado | Automatizar merge/push ou fazer chamadas HTTP externas ao GitHub durante os testes | Respeita a proibição de push/alterações de branch automatizadas durante testes e evita falsos negativos enquanto a branch de trabalho ainda não foi integrada em `main`. |

### Premissas explícitas (Auto-Accept Policy)

- **Portas nos testes vs captura para o `README.md`:** a suíte automatizada usa portas livres alocadas dinamicamente para não colidir com serviços em execução; a evidência colada na seção `Saída do validador` do `README.md` é capturada em uma execução limpa real nas portas padrão `7300` (agente) e `7301` (MCP).
- **Commit base do starter:** todas as auditorias de imutabilidade de `dados/`, `validador/` e `exemplos/` comparam `HEAD` contra o commit exato do starter `263f17e202fd861d14aa7a5e6a539d13a62857c3`, conforme definido no PRD §6 e em `AGENTS.md`.
- **Clone limpo sobre `HEAD`:** no teste de clone limpo local, `git clone` replica o `HEAD` atual do repositório (os arquivos de produção e locks de `servidor-mcp/` e `agente/` estão versionados); a auditoria do `README.md` lê diretamente o `README.md` da árvore de trabalho para permitir validação antes e depois do commit da documentação.
- **Lista de provedores de LLM auditados:** a auditoria estática verifica a ausência de pacotes de provedores/frameworks de LLM (`openai`, `anthropic`, `google-genai`, `google-generativeai`, `langchain`, `langchain-core`, `llamaindex`, `llama-index`, `litellm`, `ollama`, `cohere`, `mistralai`, `groq`, `boto3`, `bedrock`, `vertexai`, `transformers`, `vllm`) tanto nas declarações de `pyproject.toml` quanto nos pacotes resolvidos de `uv.lock` em `servidor-mcp/` e `agente/`.
- **Critério estático de ausência de segredo real:** nenhum arquivo Python de produção em `servidor-mcp/` ou `agente/`, nem o `README.md`, pode conter literais hexadecimais de 64 ou mais dígitos associados a `REQUEST_STATE_SECRET` ou atribuídos como chave fixa no código; o `README.md` deve exibir apenas o comando gerador `python3 -c 'import secrets; print(secrets.token_hex(32))'`.
- **Ausência de limitações bloqueantes do SDK `mcp==2.0.0`:** confirmou-se no código real que `RequestStateBoundary` + `RequestStateSecurity` e Streamable HTTP stateless atendem integralmente ao contrato `2026-07-28`; o `README.md` documenta de forma transparente apenas os dois contornos de borda adotados (pré-validação ASGI em `servidor-mcp/transporte.py` e cliente HTTP explícito com `mcp.types` em `agente/host_mcp.py` para manter `input_required` cru).

## 4. Componentes

### Documentação de entrega

| Caminho | Operação | Propósito | Responsabilidades principais |
|---|---|---|---|
| `README.md` | Substituir | Documentação oficial da entrega na raiz do repositório | Entregar as quatro seções obrigatórias (`Como rodar`, `Onde a ponte acontece`, `Decisões técnicas`, `Saída do validador`), comandos testados em clone limpo, mapa real de arquivos/funções da ponte, decisões de segurança/F07 e saída real 36/36 `PASS` sem expor segredos. |

### Infraestrutura e suíte de conformidade End-to-End

| Caminho | Operação | Propósito | Responsabilidades principais |
|---|---|---|---|
| `agente/tests/test_fundacao.py` | Alterar | Auxiliar de ciclo de vida de subprocessos MCP e A2A | Estender `servidor(...)` com `porta` opcional, preservação de `REQUEST_STATE_SECRET` explícita e identificação de módulo MCP/Agente independente do caminho absoluto do repositório, mantendo retrocompatibilidade integral com os testes de F01–F08. |
| `agente/tests/test_conformidade_e2e.py` | Criar | Verificação automatizada de conformidade, 13 passos, auditorias e clone limpo | Executar `validador/validar.py` (36/36 + `stderr`), isolar F06, reproduzir os passos 7–13 do avaliador, comprovar `F05 + F08 → F09` (e erro com chave divergente), auditar Git/starter, segurança estática/LLM/isolamento, estrutura do `README.md` e clone limpo local. |

### Artefatos existentes auditados e preservados

| Caminho | Operação | Propósito | Responsabilidades principais |
|---|---|---|---|
| `servidor-mcp/{servidor.py,transporte.py,dominio.py,consultas.py,reservas.py,mrtr.py,pyproject.toml,uv.lock}` | Reutilizar / Auditar | Servidor MCP stateless na porta `7301` | Fornecer `/mcp`, 3 tools, `politica://uso`, `RequestStateBoundary` (`TTL=900.0`, `audience="central-de-salas"`) e log JSON em `stderr` sob auditoria estática e de execução real. |
| `agente/{agente_salas.py,host_mcp.py,tarefas.py,a2a.py,pyproject.toml,uv.lock}` | Reutilizar / Auditar | Agente host MCP e servidor A2A v1.0 na porta `7300` | Fornecer Agent Card, `SendMessage`, `GetTask`, ponte MRTR ↔ Task e propagação de `traceparent` sob auditoria de isolamento (sem imports do servidor, sem LLM) e execução real. |
| `dados/`, `validador/validar.py`, `exemplos/wire/` | Protegido (somente leitura) | Dados de domínio, cliente de conformidade e contratos de referência | Manter integridade bit a bit contra `263f17e202fd861d14aa7a5e6a539d13a62857c3` e fornecer os modelos de payload (`03`, `06`, `07`, `08`, `09`, `10`) usados na conformidade. |

## 5. Contratos de entrega, documentação e conformidade

F09 não introduz novos endpoints HTTP de produção; define o contrato estrutural do `README.md`, os contratos de CLI/HTTP validados na execução End-to-End e os contratos de erro verificados nos passos do avaliador e na integração `F05 + F08 → F09`.

### 5.1 Contrato estrutural do `README.md`

O arquivo `README.md` raiz substitui o enunciado do starter e contém obrigatoriamente as quatro seções abaixo, nesta ordem:

| Seção obrigatória | Conteúdo obrigatório | Verificações de conformidade |
|---|---|---|
| `## Como rodar` | Pré-requisitos (`Python 3.10+`, `uv`), sincronização reproduzível em clone limpo (`uv sync --directory servidor-mcp --locked` e `uv sync --directory agente --locked`), geração e exportação segura de `REQUEST_STATE_SECRET` sem valor real, comandos exatos para subir MCP (`7301`) e agente (`7300`) em terminais separados, conferência do Agent Card via `curl`, execução do validador (`python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301` + nota para garantir Python 3.10+ via `uv` quando necessário), roteiro dos 13 passos (com reinícios antes de 7, antes de 9 e somente do MCP no passo 12) e comandos das suítes complementares `unittest`. | Comandos executáveis em clone limpo; contém gerador `secrets.token_hex(32)` e nenhum literal hexadecimal >= 64 caracteres. |
| `## Onde a ponte acontece` | Parágrafo conciso apontando os arquivos e símbolos reais onde (1) `input_required` do MCP vira `TASK_STATE_INPUT_REQUIRED` e (2) o `requestState` opaco retorna ao MCP com novo `id` JSON-RPC. | Referencia exatamente `agente/host_mcp.py` (`HostMCP._rodada`, `_pausar`, `HostMCP.retomar`, `_post`) e `agente/tarefas.py` (`Tarefas.enviar`, `Tarefas._pausar`, `Tarefas._pausas`), todos existentes no repositório. |
| `## Decisões técnicas` | Explicação objetiva de: (1) proteção do `requestState` (`RequestStateBoundary` + `RequestStateSecurity`, AES-256-GCM + HKDF-SHA256, `audience="central-de-salas"`, chave exclusiva de `REQUEST_STATE_SECRET` em `servidor-mcp/servidor.py` e `servidor-mcp/transporte.py`, fail-closed); (2) validade explícita de `900` segundos (15 minutos, sobrescrevendo o default de 600 s do SDK) e sobrevivência ao reinício do MCP; (3) armazenamento em memória das Tasks (`Tarefas._tarefas`) e das pausas privadas (`Tarefas._pausas`) em `agente/tarefas.py`; (4) diferenças de compatibilidade de F07 (`A2A-Version: 1.0` com tolerância à ausência do header para o starter em `agente/a2a.py`, e `SendMessage` em `result.task` vs `GetTask` em `result` conforme `a2a.proto` v1.0 usando exemplo 09 apenas para conteúdo); (5) observação transparente sobre o SDK `mcp==2.0.0` (sem limitação impeditiva; pré-validação ASGI e cliente HTTP explícito sem callback automático). | Referencia `900`, `RequestStateSecurity`, `RequestStateBoundary`, `central-de-salas`, `Tarefas._tarefas`, `Tarefas._pausas`, `A2A-Version`, `result.task` e `result`. |
| `## Saída do validador` | Bloco de código cercado (` ```text ` ou ` ``` `) contendo a saída completa da última execução real nas portas `7300` e `7301`. | Contém `trace-id desta execucao:`, todas as 36 linhas `PASS 01` a `PASS 36`, nenhuma linha `FAIL` e a linha final `resumo: 36 passaram, 0 falharam, de 36 verificacoes`. |

Exemplo estrutural da seção `Saída do validador` esperada no `README.md`:

```text
trace-id desta execucao: <32-hex-da-execucao-real>
procure esse valor no stderr do servidor MCP para conferir a propagacao do traceparent.

PASS 01 tools/list traz as tres tools
...
PASS 20 conflito sem alternativa possivel devolve isError com a mensagem exata

PASS 21 agent card responde 200 no well-known com JSON
...
PASS 36 o agente e deterministico: o mesmo pedido produz a mesma pausa

resumo: 36 passaram, 0 falharam, de 36 verificacoes
```

### 5.2 Contratos HTTP, CLI e de erro verificados em F09

**Contrato CLI — Cliente de conformidade (`validador/validar.py`)**
- **Comando:** `<python3.10+> validador/validar.py --agente http://127.0.0.1:<porta_agente> --mcp http://127.0.0.1:<porta_mcp>`
- **Pré-condição:** ambos os processos recém-iniciados com agenda limpa (`dados/reservas.json`).
- **Saída esperada:** código de saída `0`, linha inicial `trace-id desta execucao: <32-hex>`, exatamente 36 linhas `PASS NN ...`, 0 linhas `FAIL`, resumo final `resumo: 36 passaram, 0 falharam, de 36 verificacoes`.

**Contrato HTTP — Agent Card (Passo 3)**
- **Método e caminho:** `GET /.well-known/agent-card.json` (sem autenticação)
- **Resposta esperada (HTTP 200):** JSON contendo `name: "Central de Salas"`, `version: "1.0.0"`, `capabilities` com os três sinalizadores `false`, `supportedInterfaces` com entrada única contendo `protocolBinding: "JSONRPC"`, `protocolVersion: "1.0"` e `url` apontando para `/a2a`, e skill `reservar-sala` compatível com [exemplo 07](../../exemplos/wire/07-a2a-agent-card.json).

**Contrato HTTP — Retomada após reinício isolado do MCP via A2A (`F05 + F08 → F09`, Passo 12)**
- **Sequência:** `POST /a2a` (`SendMessage`, sala ocupada `sala-garagem` 14h–15h) → pausa `TASK_STATE_INPUT_REQUIRED` (`alternativas: sala-fusca, sala-mirante`) → reinício **somente** de `servidor-mcp` na mesma porta e com a mesma `REQUEST_STATE_SECRET` → `POST /a2a` (`SendMessage`, `taskId` da pausa, `escolha=sala-mirante`) → `POST /a2a` (`GetTask`, `params.id` igual ao `taskId`).
- **Resposta esperada em `GetTask` (HTTP 200, envelope direto `result`):**

```json
{
  "jsonrpc": "2.0",
  "id": "get-passo-12",
  "result": {
    "id": "task-<id-da-execucao>",
    "contextId": "ctx-<ctx-da-execucao>",
    "status": {
      "state": "TASK_STATE_COMPLETED",
      "message": {
        "messageId": "msg-<id>",
        "role": "ROLE_AGENT",
        "parts": [{"text": "Reserva res-0003 confirmada na sala-mirante."}],
        "taskId": "task-<id-da-execucao>",
        "contextId": "ctx-<ctx-da-execucao>"
      }
    },
    "history": ["..."],
    "artifacts": [
      {
        "artifactId": "art-<id>",
        "name": "reserva",
        "parts": [
          {
            "text": "{\"reserva\": \"res-0003\", \"sala\": \"sala-mirante\", \"inicio\": \"2026-11-03T14:00:00-03:00\", \"fim\": \"2026-11-03T15:00:00-03:00\", \"responsavel\": \"Marty\", \"politica\": \"2026-11-01\"}"
          }
        ]
      }
    ]
  }
}
```

**Contratos de erro verificados em F09**

| Cenário | Alvo | HTTP | Código / Estado esperado | Evidência obrigatória |
|---|---|---|---|---|
| Passo 10 — Sala inexistente via A2A | `POST /a2a` (`SendMessage`, `sala=sala-inexistente`) | `200` | `TASK_STATE_FAILED` | Texto exato `Sala inexistente: sala-inexistente` em `status.message` e `history`, confirmado por `GetTask`. |
| Passo 11 — `requestState` adulterado direto no MCP | `POST /mcp` (`tools/call` retry com 1 caractere alterado) | `400` | JSON-RPC `-32602` | Sem gravação na agenda (`consultar_disponibilidade` confirma sala livre). |
| Passo 12 (negativo) — Reinício do MCP com `REQUEST_STATE_SECRET` diferente | `POST /a2a` (`SendMessage` de continuação) | `200` | `TASK_STATE_FAILED` | Mensagem `MCP -32602: Parâmetros inválidos ou retomada rejeitada.`, pausa limpa, sem gravação na agenda e sem vazamento de token. |
| Passo 13 — Conflito sem capability `elicitation.form` | `POST /mcp` (`tools/call`, `clientCapabilities: {}`) | `400` | JSON-RPC `-32021` | `error.data.requiredCapabilities` igual a `{"elicitation": {"form": {}}}` conforme [exemplo 06](../../exemplos/wire/06-erro-32021-sem-elicitation.json). |
| Integridade do starter violada | `git diff` / `git status` em `dados/`, `validador/`, `exemplos/` | N/A (CLI) | Código != `0` ou saída não vazia | Reprova imediatamente a auditoria de entrega. |

Exemplo de resposta de erro do Passo 13 (HTTP `400`):

```json
{
  "jsonrpc": "2.0",
  "id": "passo-13",
  "error": {
    "code": -32021,
    "message": "Client does not support elicitation form mode.",
    "data": {
      "requiredCapabilities": {
        "elicitation": {
          "form": {}
        }
      }
    }
  }
}
```

## 6. Modelo de conformidade, matriz dos 13 passos e invariantes

Não há banco de dados, migrações nem persistência em disco nesta arquitetura (§7 do PRD). Esta seção especifica o modelo de estados de agenda durante os 13 passos, o formato dos eventos de `stderr` auditados e as invariantes de entrega verificadas.

### Matriz de execução dos 13 passos do avaliador

| Passos | Pré-condição de agenda / processo | Ação verificada | Invariante de aceite |
|---|---|---|---|
| 1 a 4 | Clone limpo, `uv sync --locked` em `servidor-mcp/` e `agente/`, ambos os processos iniciados do zero com `REQUEST_STATE_SECRET` gerada no ambiente | Consultar `GET /.well-known/agent-card.json` (comparando com exemplo 07) e executar `validador/validar.py` uma vez | HTTP `200`, interface JSONRPC v1.0 e skill `reservar-sala`; validador termina com saída `0` e `36 passaram, 0 falharam`. |
| 5 e 6 | Mesmo `stderr` acumulado antes de reiniciar + execução isolada adicional com `trace-id` exclusivo (F06) | Auditar `stderr` do MCP procurando descoberta do agente, `trace-id` do validador e par pausa/retomada; na execução isolada, retomar sem reenviar `traceparent` | `tools/list` e `resources/read` precedem o primeiro `tools/call` do agente; mesmo `trace-id` em todas as chamadas da Task (incluindo retry); todos os `id` JSON-RPC da Task são distintos. |
| 7 e 8 | **Reiniciar o MCP** para restaurar `dados/reservas.json` (pois verificações 30 e 33 ocupam Fusca e Mirante às 14h–15h) | Enviar `SendMessage` baseado no exemplo 08 (`sala-garagem` 14h–15h, `Marty`); continuar com `escolha=sala-mirante`; consultar `GetTask` | Pausa exata `alternativas: sala-fusca, sala-mirante`; conclusão `TASK_STATE_COMPLETED`; `GetTask` devolve artifact `reserva` com `sala-mirante` e `politica: "2026-11-01"`. |
| 9 e 10 | **Reiniciar o MCP** antes do passo 9 (pois o passo 8 ocupou `sala-mirante`) | Repetir o passo 7 e enviar `escolha=recusar`; em nova Task, enviar `sala=sala-inexistente` | Primeira Task em `TASK_STATE_CANCELED` sem reserva criada; segunda Task em `TASK_STATE_FAILED` com `Sala inexistente: sala-inexistente` em `status.message` e `history`. |
| 11 | Agenda inicial com `sala-garagem` ocupada às 14h–15h | Obter `requestState` com `request.body` do exemplo 03 direto no MCP, alterar 1 caractere e reenviar | HTTP `400` e JSON-RPC `-32602`; `consultar_disponibilidade` confirma nenhuma reserva gravada. |
| 12 (MCP e A2A) | Agenda inicial; chave fixa `REQUEST_STATE_SECRET` e `audience="central-de-salas"` | (a) Direto no MCP: obter token intacto, reiniciar MCP com mesma chave e enviar retry com novo `id`; (b) **Cross-feature `F05 + F08 → F09` via A2A:** pausar Task no agente, reiniciar **somente o MCP** na mesma porta e mesma chave, escolher `sala-mirante` antes de 900 s e consultar `GetTask` | Ambos concluem a reserva em `sala-mirante` visível na agenda do MCP reiniciado; `GetTask` confirma `TASK_STATE_COMPLETED` e artifact `reserva` com `politica: "2026-11-01"`; zero vazamento de `requestState`. |
| 13 | Agenda com `sala-garagem` ocupada às 14h–15h e ao menos uma alternativa livre | Enviar `tools/call` de conflito com `clientCapabilities: {}` | HTTP `400`, JSON-RPC `-32021` e `data.requiredCapabilities == {"elicitation": {"form": {}}}`. |

### Esquema dos eventos de `stderr` e invariantes estáticas

| Dimensão auditada | Regra verificada | Fonte de verdade |
|---|---|---|
| Eventos `stderr` do MCP | Cada linha é JSON válido com `evento` em `{"pronto", "chamada", "erro"}`; eventos `chamada` trazem `method`, `id` e (quando enviado) `traceparent`; nunca contêm `REQUEST_STATE_SECRET`, `requestState` nem `inputResponses`; `stdout` permanece vazio. | `servidor-mcp/servidor.py` e `servidor-mcp/transporte.py` |
| Integridade do starter | `git diff --exit-code 263f17e202fd861d14aa7a5e6a539d13a62857c3 HEAD -- dados/ validador/ exemplos/` sai com `0`; `git status --porcelain --untracked-files=all -- dados/ validador/ exemplos/` retorna saída vazia; diretórios `dados/`, `validador/`, `exemplos/`, `servidor-mcp/` e `agente/` presentes na raiz. | PRD §§6, 9 e `AGENTS.md` |
| Ausência de LLM e isolamento | Zero pacotes de provedores/frameworks de LLM em `pyproject.toml` e `uv.lock` de ambos os projetos; AST dos módulos de produção de `agente/` sem imports de `servidor`, `transporte`, `dominio`, `consultas`, `reservas` ou `mrtr`. | PRD §§4, 6, 7 e 9 |
| Ausência de segredo hardcoded | Nenhuma atribuição ou literal hexadecimal >= 64 caracteres para `REQUEST_STATE_SECRET` nos módulos de produção de `servidor-mcp/` e `agente/` ou no `README.md`. | PRD §§6, 9 e `AGENTS.md` |

## 7. Estratégia de testes

Todos os testes executam sem dependências novas utilizando `uv` e `unittest` em ambos os projetos, complementados pela execução oficial do cliente de conformidade:

- Em `servidor-mcp/`: `uv sync --locked` e `uv run --locked python -m unittest discover -s tests -v`.
- Em `agente/`: `uv sync --locked` e `uv run --locked python -m unittest discover -s tests -v`.
- Na raiz (com ambos os processos recém-iniciados nas portas padrão `7300` e `7301` e Python 3.10+): `python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301` (ou via `.venv` gerenciado por `uv` quando o `python3` do sistema for anterior a 3.10).

A matriz completa de rastreabilidade de 100% dos critérios de aceite de F09, do critério cross-feature `F05 + F08 → F09` e dos cenários negativos está em [tests.md](tests.md).

### Estrutura de arquivos de teste

| Arquivo | Tipo | Alvo | Meta de cobertura |
|---|---|---|---|
| `agente/tests/test_fundacao.py` | Integração | Auxiliar `servidor(...)` (porta fixa, chave explícita e caminho de clone limpo) | 100% dos cenários de inicialização e retrocompatibilidade |
| `agente/tests/test_conformidade_e2e.py` | Unitário (auditoria), Integração e E2E | Conformidade 36/36, 13 passos, `F05 + F08 → F09`, `stderr`, integridade Git, segurança estática, `README.md` e clone limpo | 100% dos ACs de F09, `F05 + F08 → F09` e cenários negativos |

### Funções de teste por arquivo

**`agente/tests/test_fundacao.py`**

| Função de teste | Descrição | Asserções principais |
|---|---|---|
| `test_servidor_porta_e_chave_explicitas` | Inicia e reinicia o processo MCP na mesma porta e com a mesma `REQUEST_STATE_SECRET` via `servidor(...)`, mantendo a chamada padrão sem argumentos extras funcional. | Evento `pronto` na porta informada, segredo ausente de `stdout`/`stderr` e reutilização bem-sucedida da porta após encerramento limpo. |

**`agente/tests/test_conformidade_e2e.py`**

| Função de teste | Descrição | Asserções principais |
|---|---|---|
| `test_auditoria_readme_obrigatorio` | Valida a estrutura real do `README.md` da entrega e exercita a função de auditoria contra rascunhos sintéticos com seção ausente, saída incompleta ou segredo literal. | Presença das 4 seções obrigatórias, existência real no disco dos caminhos e símbolos da ponte citados, menção a `900`, `RequestStateSecurity`, `A2A-Version`, `result.task`/`result`, 36 linhas `PASS` e ausência de segredo real; rascunhos inválidos falham explicitamente. |
| `test_auditoria_seguranca_isolamento_e_sem_llm` | Audita `pyproject.toml`, `uv.lock`, AST de produção de `agente/` e código-fonte contra segredos hardcoded, dependências de LLM e imports cruzados, incluindo subtestes negativos sintéticos. | Zero pacotes de LLM declarados ou travados, zero imports de `servidor-mcp/` em `agente/`, zero segredos hexadecimais >= 64 chars hardcoded; amostras sintéticas violadoras são rejeitadas pelos verificadores. |
| `test_integridade_starter_e_estrutura` | Executa os dois comandos Git exigidos contra `263f17e202fd861d14aa7a5e6a539d13a62857c3` e verifica a árvore obrigatória do starter. | `git diff --exit-code` retorna `0`, `git status --porcelain` retorna vazio para `dados/`, `validador/` e `exemplos/`, e todos os diretórios obrigatórios existem. |
| `test_isolamento_f06_descoberta_trace_e_ids` | Executa fluxo isolado A2A com `trace-id` exclusivo e retomada sem reenviar `traceparent`, auditando o `stderr` do MCP. | Sequência exata `tools/list`, `resources/read`, `tools/call`, `tools/call`, todos com o mesmo `trace-id` original e 4 IDs JSON-RPC distintos. |
| `test_passos_7_a_10_avaliador` | Reproduz os passos 7, 8, 9 e 10 usando o modelo do exemplo 08, reiniciando o MCP antes dos passos 7 e 9 para restaurar a agenda inicial. | Pausa `alternativas: sala-fusca, sala-mirante` nos passos 7 e 9; passo 8 conclui `sala-mirante` com `politica: "2026-11-01"` em `GetTask`; passo 9 termina em `TASK_STATE_CANCELED` sem reserva; passo 10 termina em `TASK_STATE_FAILED` com `Sala inexistente: sala-inexistente` em `status.message` e `history`. |
| `test_passos_11_a_13_mcp_direto` | Reproduz os passos 11, 12 (MCP direto) e 13 contra o servidor MCP real usando os modelos dos exemplos 03 e 06. | Passo 11 devolve HTTP `400` e `-32602` sem gravação; passo 12 conclui reserva após reinício do MCP com a mesma chave e novo `id`; passo 13 com `clientCapabilities: {}` devolve HTTP `400`, `-32021` e `data.requiredCapabilities == {"elicitation": {"form": {}}}`. |
| `test_reinicio_mcp_via_a2a_e_chave_divergente` | Comprova o critério cross-feature `F05 + F08 → F09` (passo 12 pelo A2A) reiniciando apenas o MCP na mesma porta e mesma chave, e valida o caso negativo com chave diferente. | Com mesma chave: retomada antes da expiração conclui em `TASK_STATE_COMPLETED`, `GetTask` devolve artifact `reserva` em `sala-mirante` com `politica: "2026-11-01"`, agenda do MCP reiniciado confirma a reserva e nenhum token vaza; com chave diferente: Task encerra em `TASK_STATE_FAILED`, sem gravação e sem pausa residual. |
| `test_validador_36_pass_e_stderr` | Sobe os dois processos reais recém-iniciados, confere `GET /.well-known/agent-card.json` contra o exemplo 07, executa `validador/validar.py` com `sys.executable` e audita o `stderr` do MCP (passos 3–6). | Validador sai com `0`, imprime 36 `PASS` e `resumo: 36 passaram, 0 falharam, de 36 verificacoes`; `stderr` do MCP contém `tools/list` anterior ao primeiro `tools/call`, o `trace-id` impresso pelo validador e par pausa/retomada com IDs JSON-RPC distintos. |
| `test_clone_limpo_local_end_to_end` | Clona o repositório local via `git clone --no-hardlinks` para diretório temporário, executa `uv sync --locked` em `servidor-mcp/` e `agente/`, sobe ambos os processos do clone limpo, valida o Agent Card e executa `validador/validar.py`. | Sincronização limpa conclui com `0`, ambos os processos anunciam `pronto` sem arquivos não rastreados, Agent Card responde HTTP `200` e validador conclui com 36/36 `PASS` e saída `0`. |

**Reuso controlado:** importar somente funções e classes auxiliares específicas (`ContratoA2A`, `PonteProcessos`, `registros`, `servidor`, `consulta`, `pedido`, `envio`, `exemplo`), nunca classes `TestCase` executáveis de outros módulos, evitando reexecução duplicada pelo `unittest discover`.
