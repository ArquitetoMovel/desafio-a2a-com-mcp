# A Ponte: Central de Salas (MCP + A2A)

## 1. Resumo Executivo

**A Ponte: Central de Salas (MCP + A2A)** é uma arquitetura de dois processos HTTP independentes e determinísticos construída para a Hill Valley Tech expor a reserva de suas cinco salas de reunião como uma capacidade interoperável entre agentes. Por dentro, um **Servidor MCP** em Streamable HTTP (revisão `2026-07-28`, SDK oficial `mcp` v2 em Python 3.10+ via `uv`) encapsula o catálogo de salas, a política de uso e a lógica de reserva sem sessão; por fora, um **Agente A2A v1.0** (binding JSON-RPC 2.0 sobre HTTP) atua simultaneamente como host MCP interno e servidor A2A público.

O valor central do produto está na costura explícita de estado entre dois protocolos sem sessão: o padrão **MRTR (*Multi Round-Trip Request*)** do MCP — que devolve `resultType: "input_required"`, solicita uma elicitation em form mode e transporta o contexto selado no token opaco `requestState` — e o ciclo de vida de **Tasks** do A2A — que pausa em `TASK_STATE_INPUT_REQUIRED` e retoma via `SendMessage` referenciando a mesma Task. Sem uso de LLM no caminho de execução, o agente interpreta comandos em formato fixo de forma 100% determinística, demonstrando na prática a opacidade do A2A e a separação entre protocolo e domínio.

A entrega abrange o servidor MCP na porta `7301` (`/mcp`), o agente A2A na porta `7300` (`/.well-known/agent-card.json` e `/a2a`), a propagação de ponta a ponta do header `traceparent` com registro em `stderr`, a proteção criptográfica do `requestState` com `REQUEST_STATE_SECRET` resistente a adulteração e reinicialização do servidor MCP, e a conformidade integral com as 36 verificações automatizadas do validador (`validador/validar.py`) e os 13 passos do fluxo de avaliação.

## 2. Problema e Oportunidade

### O Problema

**Gestão informal e descoordenada de salas**
- A Hill Valley Tech possui cinco salas de reunião (`Aquario`, `Porao`, `Garagem`, `Fusca`, `Mirante`) controladas em uma planilha compartilhada sem validação automática de conflitos ou regras de política.
- Outros assistentes e agentes internos não possuem uma interface padronizada para descobrir a capacidade de reserva nem para negociar alternativas quando uma sala está ocupada.
- Reservas feitas fora do horário permitido (`08:00`–`20:00`, `-03:00`), acima de 2 horas ou sobrepostas geram retrabalho operacional.

**Ausência de sessão em transportes modernos de protocolo**
- Em Streamable HTTP stateless do MCP não existe canal de volta para o servidor chamar o cliente no meio da execução de uma tool.
- Soluções ingênuas tentam manter estado em memória no servidor ou usar callbacks síncronos no cliente MCP, quebrando a escalabilidade, derrubando fluxos em reinicializações de processo e impedindo a pausa da Task A2A.
- Tokens de estado serializados em Base64/JSON sem autenticação criptográfica expõem o servidor a adulteração de parâmetros e ataques de forjamento pelo cliente.

**Acoplamento indevido entre protocolo, domínio e não-determinismo**
- Colapsar agente e servidor em um único processo ou duplicar regras de sala no agente viola a fronteira arquitetural entre host MCP e servidor MCP.
- Depender de LLMs para interpretar pedidos estruturados introduz variabilidade, latência e falhas não determinísticas em testes de conformidade de protocolo.
- Falta de propagação de contexto de rastreamento (`traceparent`) entre a camada A2A e a camada MCP impede correlacionar falhas de protocolo e retries no log operacional (`stderr`).

### A Oportunidade

- **Padronização de domínio via Servidor MCP Stateless:** centralizar as 3 tools (`listar_salas`, `consultar_disponibilidade`, `reservar_sala`), o resource `politica://uso` e todas as regras de uso em um servidor MCP v2 na porta `7301`, eliminando conflitos de planilha e mantendo total independência de sessão.
- **Resolução de conflitos sem sessão com MRTR + `requestState`:** substituir callbacks bloqueantes pelo ciclo MRTR com `elicitation/create` em form mode e `requestState` assinado/autenticado via `REQUEST_STATE_SECRET` (TTL entre 5 e 30 minutos), garantindo integridade *fail-closed* e continuidade mesmo após reinicialização do processo do servidor MCP.
- **Alcance interoperável e determinístico via Agente A2A v1.0:** expor a capacidade de reserva por meio de Agent Card v1.0 e endpoints `SendMessage`/`GetTask` na porta `7300`, traduzindo `input_required` em `TASK_STATE_INPUT_REQUIRED`, isolando múltiplos estados pausados por `taskId`, propagando `traceparent` e passando nas 36 verificações do cliente de conformidade.

## 3. Público-Alvo

### Usuários Primários

**Agente ou Assistente Consumidor Corporativo (Cliente A2A)**
- Descobre a capacidade de reserva via `GET /.well-known/agent-card.json` (skill `reservar-sala`) sem conhecer a implementação interna do serviço.
- Envia pedidos de reserva em formato fixo via `POST /a2a` (`SendMessage`), acompanha o progresso por `GetTask` e envia o header `traceparent` para correlação.
- Decide entre aceitar uma sala alternativa (`escolha=<id>`) ou recusar (`escolha=recusar`) quando uma Task entra em pausa `TASK_STATE_INPUT_REQUIRED`.

**Engenheiro de Plataforma / Operador MCP**
- Sobe e opera os dois processos Python (`servidor-mcp/` na porta `7301` e `agente/` na porta `7300`) a partir de variáveis de ambiente (`REQUEST_STATE_SECRET`) sem segredos em código.
- Inspeciona o servidor MCP diretamente via Streamable HTTP ou MCP Inspector e acompanha requisições, retries e `traceparent` no `stderr`.
- Valida a aderência rigorosa aos contratos de `_meta`, headers espelhados, erros de protocolo (`-32602`, `-32020`, `-32021`) e erros de execução (`isError: true`).

**Avaliador Técnico e Cliente de Conformidade (`validador/validar.py`)**
- Clona o repositório em um diretório limpo e executa exatamente os comandos documentados no `README.md`.
- Executa as 36 verificações automatizadas (20 diretamente contra o servidor MCP e 16 contra o agente A2A) exigindo código de saída `0`.
- Executa verificações manuais complementares: reinício do servidor MCP no meio do ciclo MRTR, adulteração de `requestState`, auditoria de `tools/list`, `traceparent` e novo `id` de retry no `stderr`.

### Perfil Comportamental

- Todos os perfis valorizam comportamento estritamente determinístico (mesma entrada produz sempre a mesma saída), aderência literal aos contratos wire em `exemplos/wire/` e mensagens de erro exatas sem formatação criativa.
- Esperam diagnósticos rápidos via códigos JSON-RPC/HTTP padronizados e logs concisos em `stderr`, sem dependência de bancos externos, containers ou serviços de LLM.

## 4. Objetivos

### Objetivos do Produto

1. **Garantir conformidade integral de protocolo MCP v2 (`2026-07-28`)** no servidor Streamable HTTP stateless com 3 tools, 1 resource, validação obrigatória de `_meta`/headers e semântica correta dos dois tipos de erro.
2. **Implementar o ciclo MRTR stateless e seguro** na reserva em conflito, com negociação de capability por requisição, elicitation em form mode e `requestState` criptograficamente íntegro capaz de sobreviver a reinicializações do servidor MCP.
3. **Construir a ponte determinística A2A v1.0 ↔ MCP** em dois processos separados, expondo Agent Card v1.0, `SendMessage`, `GetTask`, pausa/retomada de Tasks isoladas e propagação de `traceparent` sem vazar `requestState`.
4. **Assegurar reprodutibilidade total de entrega** a partir de um clone limpo, mantendo `dados/`, `validador/` e `exemplos/` inalterados e documentando subida, arquitetura da ponte, decisões técnicas e evidência completa do validador no `README.md`.

### Métricas de Sucesso

- **Conformidade MCP automatizada:** 20 de 20 verificações (verificações 01 a 20 de `validador/validar.py`) retornando `PASS`.
- **Conformidade A2A e ponte automatizada:** 16 de 16 verificações (verificações 21 a 36 de `validador/validar.py`) retornando `PASS`, totalizando 36/36 com código de saída `0`.
- **Integridade e sobrevivência de `requestState`:** 100% de rejeição com `-32602` em adulteração de 1+ caracteres, 0 vazamentos de `requestState` em respostas A2A, TTL configurado entre 5 e 30 minutos (padrão 15 minutos / 900 segundos) e 100% de conclusão de retry após reinicialização do processo `servidor-mcp`.
- **Rastreabilidade e determinismo:** 100% das requisições MCP do agente precedidas por `tools/list`, 100% dos retries usando `id` JSON-RPC distinto do request inicial, 100% de preservação do `trace-id` no `stderr` do servidor MCP, 0 dependências de provedores de LLM no `pyproject.toml` e 0 alterações em `dados/`, `validador/` e `exemplos/`.

## 5. Histórias de Usuário

### F01. Fundação do Projeto e Carga de Dados do Domínio
- Como sistema, quero inicializar os ambientes Python 3.10+ gerenciados com `uv` e versões travadas em `pyproject.toml` para `servidor-mcp/` e `agente/` sem nenhuma dependência de LLM para garantir execução determinística e reprodutível.
- Como sistema, quero carregar na inicialização as 5 salas de `dados/salas.json`, as 2 reservas iniciais de `dados/reservas.json` em memória e o texto/versão de `dados/politica-de-uso.md` sem modificar os arquivos originais do starter.
- Como operador, quero configurar `REQUEST_STATE_SECRET`, portas (`7301` e `7300`) e URL do servidor MCP por variáveis de ambiente para evitar segredos hardcoded no repositório público.

### F02. Transporte Streamable HTTP Stateless e Contrato MCP Base
- Como cliente MCP, quero enviar requisições JSON-RPC 2.0 via `POST /mcp` na porta `7301` com `_meta` e headers espelhados para interagir com o servidor de forma 100% stateless.
- Como cliente MCP, quero receber erro JSON-RPC `-32602` com HTTP `400` quando omitir `io.modelcontextprotocol/protocolVersion` ou `io.modelcontextprotocol/clientCapabilities` no `_meta`, e erro `-32020` quando os headers `MCP-Protocol-Version`, `Mcp-Method` ou `Mcp-Name` divergirem do corpo.
- Como operador, quero visualizar no `stderr` do servidor MCP cada requisição recebida com método, `id` e `traceparent` para depurar descoberta, retries e propagação de rastreamento.

### F03. Ferramentas de Consulta e Resource da Política de Uso
- Como cliente MCP, quero listar as ferramentas por `tools/list` com `inputSchema` e `outputSchema` válidos e invocar `listar_salas` recebendo `structuredContent` e o mesmo JSON em texto.
- Como cliente MCP, quero ler o resource `politica://uso` em `text/markdown` para obter a versão `2026-11-01` e as regras vigentes, recebendo `-32602` para qualquer URI inexistente.
- Como cliente MCP, quero consultar a disponibilidade de uma sala com `consultar_disponibilidade` e receber imediatamente erros de execução (`isError: true`) com mensagens exatas quando sala, janela de horário, duração ou intervalo violarem a política.

### F04. Ferramenta de Reserva de Sala no Caminho Livre
- Como cliente MCP, quero invocar `reservar_sala` para uma sala livre dentro da política e receber a confirmação imediata (`resultType: "complete"`, `isError: false`) com `structuredContent` contendo `reserva`, `reservado`, `sala`, `inicio`, `fim`, `responsavel`, `politica` e `motivo`.
- Como sistema, quero persistir em memória cada reserva criada durante a vida do processo para que consultas e reservas subsequentes enxerguem o novo bloqueio de horário.

### F05. Ciclo MRTR Stateless e Proteção Criptográfica de `requestState`
- Como cliente MCP com capability `elicitation.form`, quero receber `resultType: "input_required"` com uma elicitation em form mode listando até 3 salas alternativas ordenadas e um `requestState` opaco quando a sala pedida estiver ocupada.
- Como cliente MCP sem capability `elicitation.form`, quero receber erro JSON-RPC `-32021` com HTTP `400` e `data.requiredCapabilities` ao tentar reservar sala em conflito.
- Como cliente MCP, quero reenviar `tools/call` com novo `id`, `inputResponses` e o `requestState` intacto para concluir a reserva na sala escolhida (mesmo que o servidor MCP tenha sido reiniciado) ou recusar com `action: "decline"`/`"cancel"` sem erro.
- Como sistema, quero rejeitar com `-32602` qualquer `requestState` adulterado ou expirado e impedir que argumentos adulterados no retry produzam efeitos na reserva.

### F06. Agente como Host MCP e Propagação de `traceparent`
- Como sistema, quero que o agente descubra as ferramentas via `tools/list` antes do primeiro `tools/call` e leia `politica://uso` para extrair a versão da política dinamicamente via HTTP contra o processo `servidor-mcp/`.
- Como sistema, quero enviar todos os requests MCP com `_meta` obrigatório, capability `{"elicitation": {"form": {}}}`, headers espelhados e o `trace-id` preservado do `traceparent` recebido via A2A.
- Como sistema, quero receber o retorno `input_required` cru sem callback automático de elicitation para poder pausar a Task A2A e depois enviar o retry com um novo `id` JSON-RPC.

### F07. Agente como Servidor A2A v1.0 e Máquina de Estados de Tasks
- Como cliente A2A, quero buscar `GET /.well-known/agent-card.json` para descobrir a interface JSON-RPC v1.0, a URL `/a2a`, as capabilities e a skill `reservar-sala`.
- Como cliente A2A, quero enviar `SendMessage` no formato fixo para reservar uma sala livre e receber uma Task em `TASK_STATE_COMPLETED` com o artifact `reserva` contendo a reserva criada e a versão da política.
- Como cliente A2A, quero consultar o estado atual de qualquer Task por `GetTask`, receber `TASK_STATE_FAILED` com a mensagem exata da tool quando ocorrer erro de execução, e ter qualquer `SendMessage` contra uma Task em estado terminal recusado com erro.

### F08. A Ponte: Costura MRTR com `TASK_STATE_INPUT_REQUIRED`
- Como cliente A2A, quero que um `SendMessage` para sala ocupada pause a Task em `TASK_STATE_INPUT_REQUIRED` retornando exatamente a linha `alternativas: <ids separados por virgula e espaco>` na ordem do `enum`, sem nunca expor o `requestState`.
- Como cliente A2A, quero responder com `SendMessage` referenciando `taskId` e `escolha=<id>` para concluir a reserva em `TASK_STATE_COMPLETED`, `escolha=recusar` para cancelar em `TASK_STATE_CANCELED`, ou manter a pausa caso envie uma escolha fora do `enum`.
- Como cliente A2A, quero manter múltiplas Tasks pausadas simultaneamente e concluir cada uma com sua própria reserva sem troca de `requestState` entre Tasks.

### F09. Conformidade End-to-End e Documentação de Entrega
- Como avaliador, quero executar os comandos do `README.md` em um clone limpo, rodar `validador/validar.py` obtendo 36/36 `PASS` e conferir no documento onde a ponte acontece, como o `requestState` é protegido e qual foi a saída completa do validador.
- Como avaliador, quero verificar que `dados/`, `validador/` e `exemplos/` permanecem intocados e que o fluxo manual de 13 passos (incluindo restart do servidor MCP e inspeção do `stderr`) passa integralmente.

## 6. Funcionalidades

### F01. Fundação do Projeto e Carga de Dados do Domínio

**Provides:**
- Configuração de ambiente (porta MCP `7301`, porta A2A `7300`, URL do endpoint MCP, segredo `REQUEST_STATE_SECRET` com no mínimo 32 bytes) e infraestrutura de log estruturado em `stderr` (used by F02, F05, F06, F07)
- Catálogo de salas (`id`, `nome`, `capacidade`, `recursos`), estado em memória das reservas (`id`, `sala`, `inicio`, `fim`, `responsavel`) e política de uso (`versao`, texto Markdown completo) (used by F03, F04, F05)

**Capabilities:**
- Estrutura de projetos Python `3.10+` gerenciados via `uv` com dependências travadas em `pyproject.toml` (e `uv.lock`) usando o SDK oficial `mcp` v2 (alinhado à revisão `2026-07-28`) em processos separados (`servidor-mcp/` e `agente/`), sem nenhuma biblioteca de provedor de LLM.
- Carregamento somente leitura na inicialização do servidor MCP de:
  - `dados/salas.json`: lista fixa de 5 salas (`sala-aquario` cap. 4, `sala-porao` cap. 6, `sala-garagem` cap. 12, `sala-fusca` cap. 12, `sala-mirante` cap. 20) com `id`, `nome`, `capacidade` e `recursos`.
  - `dados/reservas.json`: 2 reservas iniciais (`res-0001` em `sala-garagem` 14:00–15:00 por `Marty`; `res-0002` em `sala-fusca` 16:00–17:00 por `Jennifer`, em `2026-11-03`, fuso `-03:00`), carregadas em armazenamento em memória mutável por processo (não persiste em disco entre restarts).
  - `dados/politica-de-uso.md`: conteúdo integral em UTF-8 e extração da versão da primeira linha (`versao: 2026-11-01` → `2026-11-01`).
- Parametrização por variáveis de ambiente com defaults exatos: porta do servidor MCP `7301` (`MCP_PORT`, caminho `/mcp`), porta do agente A2A `7300` (`AGENTE_PORT`, caminho `/a2a`), URL do servidor MCP no agente `http://127.0.0.1:7301/mcp` (`MCP_URL`), e `REQUEST_STATE_SECRET` obrigatória no servidor MCP com no mínimo 32 bytes de aleatoriedade (ex.: 64 caracteres hex gerados com `python3 -c "import secrets; print(secrets.token_hex(32))"`).
- Logger estruturado escrevendo exclusivamente em `stderr` (nunca em `stdout`), preservando a integridade do fluxo de saída do processo.
- Imutabilidade garantida dos diretórios `dados/`, `validador/` e `exemplos/`.

**Experience:**
- Ao iniciar `servidor-mcp/`, o processo valida `REQUEST_STATE_SECRET`, carrega os 3 arquivos de `dados/` em memória, inicializa o gerador sequencial de IDs de reserva a partir do maior ID existente (`res-0003` em diante) e anuncia prontidão no `stderr` indicando porta e endpoint.
- Ao iniciar `agente/`, o processo carrega sua porta (`7300`), URL base/card e `MCP_URL`, sem carregar lista hardcoded de salas, reservas ou regras de negócio.

**Error Handling:**
- `REQUEST_STATE_SECRET` ausente ou vazia no servidor MCP: encerra a inicialização imediatamente (fail-fast com código de saída diferente de `0`) registrando no `stderr` que a variável de ambiente é obrigatória.
- `REQUEST_STATE_SECRET` com menos de 32 bytes de entropia: encerra a inicialização imediatamente registrando no `stderr` o requisito mínimo de 32 bytes e o comando seguro de geração.
- Arquivo ausente ou JSON inválido em `dados/salas.json`, `dados/reservas.json` ou `dados/politica-de-uso.md`: encerra o processo no boot informando no `stderr` o caminho exato e o erro de leitura/parse.

---

### F02. Transporte Streamable HTTP Stateless e Contrato MCP Base

**Consumes:**
- F01: configuração de ambiente (porta MCP `7301`) e infraestrutura de log estruturado em `stderr`

**Provides:**
- Servidor HTTP stateless `/mcp` com despacho JSON-RPC 2.0, validação de `_meta` e headers espelhados, registro de tools/resources e contexto por requisição (`protocolVersion`, `clientCapabilities`, `traceparent`) (used by F03, F04, F05)

**Capabilities:**
- Endpoint único Streamable HTTP `POST /mcp` na porta `7301`, operando em modo 100% stateless (sem sessão MCP, sem inferência de `protocolVersion` ou `clientCapabilities` a partir de requisições anteriores).
- Declaração de capabilities do servidor `tools` e `resources`, e retorno de `_meta["io.modelcontextprotocol/serverInfo"]` (`name: "central-de-salas"`, `version: "1.0.0"`).
- Validação obrigatória por requisição em `params._meta`:
  - Presença de `io.modelcontextprotocol/protocolVersion` (esperado `2026-07-28`).
  - Presença de `io.modelcontextprotocol/clientCapabilities` (objeto JSON).
  - Ausência de qualquer um dos dois campos retorna HTTP `400` com erro JSON-RPC `-32602`.
- Validação de headers HTTP espelhados do corpo JSON-RPC: `MCP-Protocol-Version`, `Mcp-Method` e, quando aplicável em `tools/call` e `resources/read`, `Mcp-Name`. Divergência entre header e corpo retorna erro JSON-RPC `-32020` com HTTP `400`.
- Rejeição de `tools/call` para tool inexistente (ex.: `voar_delorean`) por erro de protocolo `-32602` ou por erro de execução `isError: true`.
- Registro em `stderr` de cada requisição recebida contendo, no mínimo, o método (`method`), o identificador JSON-RPC (`id`) e o valor exato de `traceparent` quando presente em `params._meta`.

**Experience:**
- Cliente envia `POST /mcp` com headers `Content-Type: application/json`, `Accept: application/json, text/event-stream`, `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method` e opcionalmente `Mcp-Name`.
- O transporte valida headers e `_meta`, extrai `protocolVersion`, `clientCapabilities` e `traceparent`, registra linha no `stderr`, despacha para a tool ou resource registrado e devolve resposta JSON-RPC 2.0 com `resultType` (`"complete"` ou `"input_required"`) e HTTP `200`, encerrando a requisição HTTP imediatamente.

**Error Handling:**
- Requisição sem `params._meta["io.modelcontextprotocol/protocolVersion"]`: retorna HTTP `400` e JSON-RPC `error.code = -32602` indicando campo obrigatório ausente.
- Requisição sem `params._meta["io.modelcontextprotocol/clientCapabilities"]`: retorna HTTP `400` e JSON-RPC `error.code = -32602` indicando campo obrigatório ausente.
- Header `MCP-Protocol-Version`, `Mcp-Method` ou `Mcp-Name` divergente do corpo JSON-RPC: retorna HTTP `400` e JSON-RPC `error.code = -32020`.
- Chamada `tools/call` para ferramenta não registrada: recusa a execução com erro JSON-RPC `-32602` ou resultado `complete` com `isError: true`.
- Corpo JSON malformado ou estrutura JSON-RPC inválida: retorna HTTP `400` com erro JSON-RPC padrão (`-32700` ou `-32600`).

---

### F03. Ferramentas de Consulta e Resource da Política de Uso

**Consumes:**
- F01: catálogo de salas (`id`, `nome`, `capacidade`, `recursos`), estado em memória das reservas (`id`, `sala`, `inicio`, `fim`, `responsavel`) e política de uso (`versao`, texto Markdown completo)
- F02: servidor HTTP stateless `/mcp` com despacho JSON-RPC 2.0 e registro de tools/resources

**Provides:**
- Validador de política de uso e detecção de conflito de horários (existência da sala, janela `08:00`–`20:00` `-03:00`, duração máxima de 2 horas, intervalo `fim > inicio` e sobreposição de reservas) (used by F04)
- Descoberta dinâmica de ferramentas (`tools/list` com `inputSchema` e `outputSchema`) e leitura do resource `politica://uso` (`versao`, texto Markdown) (used by F06)

**Capabilities:**
- Registro em `tools/list` das ferramentas com `inputSchema` JSON Schema de tipo `"object"` e `outputSchema` estruturado conforme `exemplos/wire/01-tools-list.json`.
- Tool `listar_salas`:
  - Sem parâmetros obrigatórios (`inputSchema` com `type: "object"`, `properties: {}`).
  - Retorna `resultType: "complete"`, `isError: false`, `structuredContent` no formato `{"salas": [{"id", "nome", "capacidade", "recursos"}, ...]}` conforme `outputSchema` `ListaDeSalas`, e um bloco `content` de tipo `"text"` contendo o JSON serializado idêntico ao `structuredContent`.
- Tool `consultar_disponibilidade`:
  - Parâmetros obrigatórios `sala`, `inicio` (ISO-8601 com offset), `fim` (ISO-8601 com offset).
  - Aplica as validações determinísticas da política na ordem:
    1. Existência da sala em `dados/salas.json`.
    2. Parse de `inicio` e `fim` e verificação de `fim > inicio` (intervalo invertido ou vazio).
    3. Conversão/verificação no horário de São Paulo (`-03:00`) garantindo que `inicio` e `fim` estejam na mesma data operacional e dentro da janela `08:00` a `20:00` (inclusive nos extremos `08:00` e `20:00`, nunca antes das `08:00` nem depois das `20:00`).
    4. Duração `fim - inicio <= 2 horas` (`7200` segundos).
    5. Nenhuma restrição quanto a datas no passado (reservas no passado são permitidas).
  - Calcula sobreposição com reservas existentes na mesma sala pela regra estrita `inicio_pedido < fim_existente` e `inicio_existente < fim_pedido` (reservas adjacentes como `14:00–15:00` e `15:00–16:00` não conflitam).
  - Retorna `resultType: "complete"`, `isError: false`, `structuredContent` (`{"sala": "<id>", "livre": <bool>, "conflitos": [{"id", "inicio", "fim", "responsavel"}]}`) conforme `outputSchema` `Disponibilidade`, e o mesmo JSON em bloco `content` de texto.
- Resource `politica://uso`:
  - Respondido via `resources/read` com `uri: "politica://uso"`, `mimeType: "text/markdown"` e `text` igual ao conteúdo de `dados/politica-de-uso.md` (incluindo `versao: 2026-11-01` na primeira linha), conforme `exemplos/wire/05-resources-read-politica.json`.
  - Qualquer outra URI solicitada em `resources/read` (ex.: `politica://inexistente`) é recusada com erro JSON-RPC `-32602` (proibido devolver `contents` vazio).

**Experience:**
- O cliente executa `tools/list` e obtém a definição completa das tools com `inputSchema` e `outputSchema`.
- Ao chamar `listar_salas`, recebe as 5 salas tanto em `structuredContent` quanto em `content[0].text` com equivalência estrutural exata (`json.loads(text) == structuredContent`).
- Ao chamar `consultar_disponibilidade` com dados válidos, recebe `livre: true` e `conflitos: []` ou `livre: false` com a lista de reservas conflitantes.
- Ao chamar `resources/read` com `politica://uso`, recebe o documento Markdown completo.

**Error Handling:**
- Sala inexistente em `dados/salas.json`: retorna `resultType: "complete"` com `isError: true` e texto contendo exatamente `Sala inexistente: <id informado>`.
- Intervalo invertido ou vazio (`fim <= inicio`): retorna `resultType: "complete"` com `isError: true` e texto contendo exatamente `Intervalo invalido: fim deve ser posterior a inicio`.
- Início ou fim fora da janela `08:00`–`20:00` (`-03:00`): retorna `resultType: "complete"` com `isError: true` e texto contendo exatamente `Fora da janela de uso: a politica permite reservas entre 08:00 e 20:00`.
- Duração superior a 2 horas: retorna `resultType: "complete"` com `isError: true` e texto contendo exatamente `Duracao acima do limite: a politica permite no maximo 2 horas`.
- `resources/read` para URI inexistente: retorna erro de protocolo JSON-RPC `-32602`.

---

### F04. Ferramenta de Reserva de Sala no Caminho Livre

**Consumes:**
- F01: catálogo de salas (`id`, `nome`, `capacidade`, `recursos`), estado em memória das reservas (`id`, `sala`, `inicio`, `fim`, `responsavel`) e política de uso (`versao`)
- F02: servidor HTTP stateless `/mcp` com despacho JSON-RPC 2.0 e registro de tools/resources
- F03: validador de política de uso e detecção de conflito de horários

**Provides:**
- Fluxo de criação e persistência em memória de reserva (`reserva`, `reservado`, `sala`, `inicio`, `fim`, `responsavel`, `politica`, `motivo`) e ponto de detecção de conflito de horário em `reservar_sala` (used by F05)

**Capabilities:**
- Tool `reservar_sala` registrada com `inputSchema` de objeto exigindo `sala`, `inicio`, `fim` e `responsavel`, e `outputSchema` `ReservaOut` conforme `exemplos/wire/01-tools-list.json`.
- Executa as mesmas validações de sala e política de uso fornecidas pelo validador antes de qualquer verificação de disponibilidade.
- Quando a sala pedida está livre no intervalo `[inicio, fim]`:
  - Gera identificador sequencial único no formato `res-NNNN` (ex.: `res-0003`, `res-0004`, zero-padded com 4 dígitos).
  - Registra a nova reserva no estado em memória do processo de modo imediatamente visível às chamadas subsequentes de `consultar_disponibilidade` e `reservar_sala`.
  - Retorna `resultType: "complete"`, `isError: false`, `structuredContent` com `reserva`, `reservado: true`, `sala`, `inicio`, `fim`, `responsavel`, `politica` (versão lida de `dados/politica-de-uso.md`, ex. `"2026-11-01"`) e `motivo: null`, além de bloco `content` tipo `"text"` com o mesmo JSON serializado, conforme `exemplos/wire/02-tools-call-livre.json`.
- Quando há conflito de horário na sala solicitada, encaminha para o ponto de resolução de conflito via ciclo MRTR.

**Experience:**
- Cliente chama `tools/call` de `reservar_sala` com `sala`, `inicio`, `fim` e `responsavel`.
- Em intervalo livre e válido, recebe HTTP `200` com `resultType: "complete"`, `isError: false` e dados estruturados da reserva criada.
- Chamadas posteriores no mesmo intervalo detectam imediatamente a nova reserva.

**Error Handling:**
- Sala inexistente: retorna `resultType: "complete"` com `isError: true` e mensagem exata `Sala inexistente: <id informado>`.
- Violação de intervalo, janela `08:00`–`20:00` (`-03:00`) ou duração > 2 horas: retorna `resultType: "complete"` com `isError: true` com a respectiva mensagem exata da política.
- Argumentos obrigatórios ausentes ou com tipo inválido: recusa a chamada segundo a validação do `inputSchema` (erro `-32602` ou `isError: true`).

---

### F05. Ciclo MRTR Stateless e Proteção Criptográfica de `requestState`

**Consumes:**
- F01: configuração de ambiente (segredo `REQUEST_STATE_SECRET`), catálogo de salas (`id`, `capacidade`) e estado em memória das reservas
- F02: servidor HTTP stateless `/mcp` com contexto por requisição (`clientCapabilities`) e despacho JSON-RPC 2.0
- F04: fluxo de criação e persistência em memória de reserva e ponto de detecção de conflito de horário em `reservar_sala`

**Provides:**
- Contrato completo de `reservar_sala` com ciclo MRTR (`resultType: "complete"` para reserva/recusa, `resultType: "input_required"` com `inputRequests` de `elicitation/create` em form mode e `requestState` opaco protegido) (used by F06)
- Especificação ativa de proteção, TTL e resiliência pós-restart do `requestState` (used by F09)

**Capabilities:**
- Cálculo determinístico de salas alternativas quando `reservar_sala` detecta conflito:
  - Filtra salas livres no intervalo `[inicio, fim]` com `capacidade >= capacidade_da_sala_pedida` (excluindo a sala pedida).
  - Ordena por `capacidade` crescente e, em caso de empate, por `id` em ordem alfabética crescente.
  - Seleciona no máximo 3 alternativas.
  - Exemplo com dados iniciais: conflito em `sala-garagem` (cap. 12) às `14:00–15:00` retorna `["sala-fusca", "sala-mirante"]`.
- Se nenhuma alternativa atender à regra (ex.: `sala-mirante` cap. 20 ocupada), não emite elicitation: retorna `resultType: "complete"` com `isError: true` e mensagem exata `Sem alternativas disponiveis no intervalo`.
- Verificação de capability por requisição antes de emitir `input_required`: exige `elicitation.form` declarado em `params._meta["io.modelcontextprotocol/clientCapabilities"]` (ex.: `{"elicitation": {"form": {}}}`). Quando ausente, rejeita com HTTP `400` e erro JSON-RPC `-32021` contendo `data.requiredCapabilities: {"elicitation": {"form": {}}}`, conforme `exemplos/wire/06-erro-32021-sem-elicitation.json`.
- Emissão da resposta intermediária `resultType: "input_required"` conforme `exemplos/wire/03-tools-call-conflito-input-required.json`:
  - `inputRequests` com exatamente 1 entrada cujo valor é `{"method": "elicitation/create", "params": {"mode": "form", "message": "...", "requestedSchema": {...}}}`.
  - `requestedSchema` plano (`type: "object"`, `required: ["sala"]`) com propriedade `sala` (`type: "string"`) restrita às alternativas ordenadas (`enum` para 2+ alternativas; `enum` ou `const` aceitos para 1 alternativa).
  - `requestState` opaco protegido criptograficamente usando utilitário oficial do SDK `mcp` v2 (HMAC ou AEAD com chave derivada de `REQUEST_STATE_SECRET`), versionado (ex.: prefixo `v1.`), com expiração configurada entre 5 e 30 minutos (padrão `15` minutos / `900` segundos) e contendo todos os dados necessários para reconstruir a operação (`sala` original, `inicio`, `fim`, `responsavel`, alternativas válidas, chave da elicitation e timestamps `iat`/`exp`).
  - Zero estado armazenado em memória no servidor entre o `input_required` e o retry: um retry apresentado após reinicialização completa do processo `servidor-mcp` com o mesmo `REQUEST_STATE_SECRET` conclui normalmente.
- Processamento do retry (`params.inputResponses` + `params.requestState`) com política *fail-closed*:
  - Valida assinatura/AEAD e expiração (`exp`) do `requestState`; falha rejeita imediatamente com erro JSON-RPC `-32602`.
  - Proteção contra adulteração de `params.arguments` no retry: se os argumentos reenviados divergirem dos dados selados no `requestState`, ou o servidor rejeita o pedido com erro, ou ignora os argumentos não confiáveis e utiliza exclusivamente os valores selados (nunca permitindo que valores adulterados gerem reserva).
  - Se a resposta da elicitation traz `action: "accept"` com `content.sala` dentro das alternativas válidas: conclui a reserva na sala escolhida (revalidando disponibilidade no momento da criação) e devolve `resultType: "complete"`, `isError: false`, `structuredContent` com `reservado: true`, conforme `exemplos/wire/04-tools-call-retry.json`.
  - Se a resposta traz `action: "decline"` ou `"cancel"`: conclui sem criar reserva, com `resultType: "complete"`, `isError: false`, `structuredContent` com `reservado: false`, `motivo: "recusado"` e demais campos `null`, conforme `exemplos/wire/11-tools-call-retry-recusa.json`.

**Experience:**
- Round 1: cliente envia `tools/call` de `reservar_sala` em horário ocupado; servidor calcula alternativas, verifica capability `elicitation.form`, sela `requestState`, devolve `resultType: "input_required"` e encerra a conexão HTTP imediatamente.
- Round 2: cliente envia novo `tools/call` com novo `id` JSON-RPC, `inputResponses` na mesma chave emitida pelo servidor e `requestState` inalterado; servidor valida integridade/TTL, reconstrói o pedido selado e devolve `resultType: "complete"` (reservado ou recusado).

**Error Handling:**
- Conflito sem alternativas com capacidade suficiente: retorna `resultType: "complete"` com `isError: true` e mensagem exata `Sem alternativas disponiveis no intervalo`.
- Cliente sem capability `elicitation.form`: retorna HTTP `400` com JSON-RPC `-32021` e `data.requiredCapabilities: {"elicitation": {"form": {}}}`.
- `requestState` adulterado (ex.: alteração de qualquer caractere) ou expirado (TTL excedido): rejeita *fail-closed* com erro JSON-RPC `-32602`.
- Argumentos do retry divergentes dos valores selados no `requestState`: rejeita a operação ou aplica exclusivamente os valores selados, impedindo que `sala`, `inicio`, `fim` ou `responsavel` adulterados sejam gravados.
- Chave de `inputResponses` ausente/incompatível ou sala escolhida fora das alternativas permitidas: rejeita com erro JSON-RPC `-32602` ou `isError: true` sem efetivar reserva.

---

### F06. Agente como Host MCP e Propagação de `traceparent`

**Consumes:**
- F01: configuração de ambiente (URL do endpoint MCP, porta MCP `7301`)
- F03: descoberta dinâmica de ferramentas (`tools/list`) e leitura do resource `politica://uso` (`versao`)
- F05: contrato completo de `reservar_sala` com ciclo MRTR (`resultType: "complete"`, `resultType: "input_required"`, `inputRequests`, `requestState` opaco)

**Provides:**
- Cliente MCP determinístico com versão da política extraída de `politica://uso`, execução de `reservar_sala` com propagação de `traceparent` e retorno de resultado estruturado ou erro de execução (`isError: true`) (used by F07)
- Retorno cru de `input_required` (chave de `inputRequests`, lista ordenada de alternativas, `requestState` opaco) e execução de retry `tools/call` com novo JSON-RPC `id`, `inputResponses` e `requestState` ecoado sem alteração (used by F08)

**Capabilities:**
- Comunicação exclusivamente por HTTP (`POST <MCP_URL>`) entre os processos separados `agente/` e `servidor-mcp/` (proibido importar funções do servidor MCP diretamente no código do agente).
- Descoberta em runtime: executa `tools/list` antes do primeiro `tools/call` para confirmar a existência de `reservar_sala` (sem lista hardcoded de schemas de tools).
- Leitura do resource `politica://uso` via `resources/read` e extração da versão na primeira linha (`versao: <valor>` → `"2026-11-01"`).
- Montagem obrigatória de todas as requisições MCP emitidas pelo agente:
  - `_meta` contendo `io.modelcontextprotocol/protocolVersion: "2026-07-28"`, `io.modelcontextprotocol/clientInfo: {"name": "agente-central-de-salas", "version": "1.0.0"}`, `io.modelcontextprotocol/clientCapabilities: {"elicitation": {"form": {}}}` e `traceparent` quando fornecido pela camada A2A.
  - Headers HTTP espelhados exatamente com o corpo: `Content-Type: application/json`, `Accept: application/json, text/event-stream`, `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method: <method>` e `Mcp-Name: <name_ou_uri>` em `tools/call` e `resources/read`.
  - Gerador de `id` JSON-RPC estritamente crescente ou único a cada requisição, garantindo que o `id` do retry seja sempre diferente do `id` da requisição inicial.
- Propagação de rastreamento distribuído W3C: dado um header HTTP `traceparent` no formato `00-<trace-id>-<span-id>-<flags>` recebido na chamada A2A, o agente propaga o **mesmo `trace-id`** (32 hex chars) em `params._meta.traceparent` de todos os requests MCP daquela Task (gerando opcionalmente novo `span-id` de 16 hex chars).
- Manuseio cru de MRTR: o cliente MCP **não** registra callback automático de elicitation; ao receber `resultType: "input_required"`, retorna diretamente para a camada do agente a chave de `inputRequests`, a lista ordenada de alternativas extraída de `requestedSchema.properties.sala` (`enum` ou `const`) e o `requestState` como string estritamente opaca (sem decodificar, inspecionar ou alterar).

**Experience:**
- Na primeira chamada de reserva (ou inicialização preguiçosa antes do primeiro `tools/call`), o host MCP realiza `tools/list` e `resources/read` (`politica://uso`) levando o `traceparent` da requisição A2A quando disponível.
- Em cada `reservar_sala`, retorna um de três desfechos estruturados para o agente: reserva concluída (`complete` sem erro), erro de execução da tool (`isError: true` com mensagem exata preservada) ou pausa MRTR (`input_required` cru).
- No retry, recebe os parâmetros originais, a chave da elicitation, o `inputResponses` (`accept` ou `decline`) e o `requestState` opaco, e emite um novo `POST /mcp` com novo `id` JSON-RPC.

**Error Handling:**
- Servidor MCP inacessível, timeout HTTP (> 30s) ou resposta HTTP 5xx: retorna falha técnica estruturada ao agente sem corromper estado interno.
- Ferramenta `reservar_sala` ausente na resposta de `tools/list`: interrompe a execução antes de tentar `tools/call` retornando erro claro de descoberta.
- Erro de protocolo JSON-RPC (`-32602`, `-32020`, `-32021`) retornado pelo servidor MCP: propaga código e mensagem de erro para tratamento determinístico na camada A2A.
- Resource `politica://uso` sem linha `versao:` válida: falha explicitamente antes de emitir artifact incompleto.

---

### F07. Agente como Servidor A2A v1.0 e Máquina de Estados de Tasks

**Consumes:**
- F01: configuração de ambiente (porta A2A `7300`)
- F06: cliente MCP determinístico (versão da política extraída de `politica://uso`, execução de `reservar_sala` com propagação de `traceparent` e retorno de resultado estruturado ou erro de execução)

**Provides:**
- Máquina de estados e repositório em memória de Tasks A2A (`id`, `contextId`, `status`, `history`, `artifacts`), endpoints `SendMessage`/`GetTask`, validação de estado terminal e emissão do artifact `reserva` (used by F08)

**Capabilities:**
- `GET /.well-known/agent-card.json` na porta `7300` retornando HTTP `200` com Agent Card A2A v1.0 conforme `exemplos/wire/07-a2a-agent-card.json`:
  - `name: "Central de Salas"`, `description`, `provider`, `version: "1.0.0"`.
  - `supportedInterfaces`: lista contendo `{"url": "http://127.0.0.1:7300/a2a", "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}` (parametrizável por host/porta configurada).
  - `capabilities`: `{"streaming": false, "pushNotifications": false, "extendedAgentCard": false}`.
  - `defaultInputModes: ["text/plain"]`, `defaultOutputModes: ["text/plain"]`.
  - `skills`: contendo skill com `id: "reservar-sala"`, `name`, `description`, `tags`, `inputModes`, `outputModes` e `examples`.
- Endpoint `POST /a2a` em JSON-RPC 2.0 aceitando os métodos `SendMessage` e `GetTask`, lendo o header HTTP `traceparent` quando enviado pelo cliente.
- Parser determinístico (sem LLM, sem regras de negócio de sala) do pedido em formato fixo: `reservar sala=<id> inicio=<iso8601> fim=<iso8601> responsavel=<nome>`.
- Máquina de estados explícita da Task armazenada em memória do agente:
  - `SendMessage` sem `taskId` cria nova Task com `id` único (`task-<hex>`) e `contextId` único (`ctx-<hex>`), transitando por `TASK_STATE_SUBMITTED` → `TASK_STATE_WORKING` antes do estado final ou de pausa.
  - `GetTask` (`params.id`) devolve `{"task": {"id", "contextId", "status", "history", "artifacts"}}` refletindo o estado corrente a qualquer momento, conforme `exemplos/wire/09-a2a-get-task-input-required.json`.
  - Conclusão com sucesso: transita para `TASK_STATE_COMPLETED`, registra mensagem do agente no `history` e anexa o artifact de `name: "reserva"` com `artifactId` e `parts: [{"text": "<json>"}]` contendo `reserva`, `sala`, `inicio`, `fim`, `responsavel` e `politica` (versão lida do resource `politica://uso`), conforme `exemplos/wire/10-a2a-send-message-continuacao.json`.
  - Erro de execução da tool MCP (`isError: true`): transita para `TASK_STATE_FAILED` com a mensagem exata retornada pela tool visível em `status.message.parts[].text` e no `history` da Task.
  - Definitividade de estados terminais: `TASK_STATE_COMPLETED`, `TASK_STATE_CANCELED` e `TASK_STATE_FAILED` nunca retornam a `TASK_STATE_WORKING`; qualquer `SendMessage` referenciando `taskId` em estado terminal é recusado com erro JSON-RPC.

**Experience:**
- Cliente A2A consulta `GET /.well-known/agent-card.json` e descobre o endpoint `/a2a` e a skill `reservar-sala`.
- Cliente envia `SendMessage` com `reservar sala=sala-porao inicio=2026-11-03T09:00:00-03:00 fim=2026-11-03T10:00:00-03:00 responsavel=Doc`; o agente cria a Task (`SUBMITTED` → `WORKING`), chama o servidor MCP propagando `traceparent` e devolve a Task em `TASK_STATE_COMPLETED` com o artifact `reserva`.
- Cliente consulta `GetTask` pelo `id` e recebe o snapshot completo (`id`, `contextId`, `status`, `history`, `artifacts`).

**Error Handling:**
- `SendMessage` referenciando `taskId` já em estado terminal (`COMPLETED`, `CANCELED` ou `FAILED`): recusa com erro JSON-RPC (sem alterar o estado nem o histórico da Task).
- `SendMessage` ou `GetTask` referenciando `taskId` inexistente: retorna erro JSON-RPC informando Task não encontrada.
- Texto do pedido inicial fora do formato fixo `reservar sala=... inicio=... fim=... responsavel=...`: termina a Task em `TASK_STATE_FAILED` (ou recusa com erro JSON-RPC `-32602`) com mensagem clara sobre o formato esperado.
- Tool MCP devolve `isError: true` (ex.: `Sala inexistente: sala-delorean`): transita a Task para `TASK_STATE_FAILED` preservando integralmente a mensagem da tool em `status.message` e `history`.
- Método JSON-RPC desconhecido em `/a2a`: retorna erro JSON-RPC `-32601` (`Method not found`).

---

### F08. A Ponte: Costura MRTR com `TASK_STATE_INPUT_REQUIRED`

**Consumes:**
- F06: retorno cru de `input_required` (chave de `inputRequests`, lista ordenada de alternativas, `requestState` opaco) e execução de retry `tools/call` com novo JSON-RPC `id`, `inputResponses` e `requestState` ecoado sem alteração
- F07: máquina de estados e repositório em memória de Tasks A2A (`id`, `contextId`, `status`, `history`, `artifacts`), endpoints `SendMessage`/`GetTask`, validação de estado terminal e emissão do artifact `reserva`

**Provides:**
- Fluxo integrado fim a fim A2A ↔ MCP com pausa, isolamento por Task, retomada, recusa e pontos de implementação da ponte no código (used by F09)

**Capabilities:**
- Tradução de `input_required` (MCP) para pausa A2A:
  - Transita a Task para `TASK_STATE_INPUT_REQUIRED`.
  - Define como mensagem da Task (`status.message.parts[0].text` e entrada `ROLE_AGENT` no `history`) **exatamente** a linha `alternativas: <ids separados por virgula e espaco>`, na mesma ordem recebida no `enum`/`const` da elicitation (ex.: `alternativas: sala-fusca, sala-mirante`), sem prefixo, saudação ou texto adicional, garantindo determinismo byte a byte em pedidos repetidos.
  - Armazena em estrutura interna do agente indexada por `taskId` (fora da representação pública da Task): o `requestState` opaco intacto, a chave exata de `inputRequests`, os argumentos originais do `reservar_sala`, a lista ordenada de alternativas válidas e o último `traceparent` associado.
  - Garantia estrita de não vazamento: o `requestState` nunca aparece no Agent Card, em `artifacts`, em `status.message`, em `history` nem em qualquer campo JSON retornado pelo agente A2A.
- Continuação via `SendMessage` referenciando `taskId` em estado `TASK_STATE_INPUT_REQUIRED`:
  - Aceita o formato fixo `escolha=<valor>` (`escolha=<id da sala>` ou `escolha=recusar`).
  - Se `<valor>` for diferente de `recusar` e não pertencer à lista de alternativas válidas daquela Task: mantém a Task em `TASK_STATE_INPUT_REQUIRED`, registra a interação no `history` e devolve novamente exatamente `alternativas: <ids separados por virgula e espaco>` sem acionar o servidor MCP nem descartar o `requestState`.
  - Se `<valor>` for uma alternativa válida: transita internamente para `TASK_STATE_WORKING`, aciona o retry MCP com novo `id` JSON-RPC, `inputResponses: {<chave>: {"action": "accept", "content": {"sala": "<valor>"}}}`, o `requestState` ecoado sem modificação e `traceparent` propagado; ao receber `complete` com `reservado: true`, limpa o estado pausado interno daquela Task e conclui em `TASK_STATE_COMPLETED` com o artifact `reserva` (incluindo `politica`).
  - Se `<valor>` for `recusar`: aciona o retry MCP com novo `id` JSON-RPC, `inputResponses: {<chave>: {"action": "decline"}}` e o `requestState` ecoado; ao receber `complete` com `reservado: false`, limpa o estado pausado interno e conclui a Task em `TASK_STATE_CANCELED`.
- Isolamento concorrente de estado por Task: múltiplas Tasks pausadas ao mesmo tempo (ex.: Task A pausada em `16:00–17:00` e Task B pausada em `14:00–15:00`) mantêm cada uma seu próprio `requestState`, chave de elicitation, alternativas e argumentos originais, concluindo de forma independente sem cruzar estados.

**Experience:**
- Cliente envia `SendMessage` para sala ocupada; Task pausa imediatamente em `TASK_STATE_INPUT_REQUIRED` com `alternativas: sala-fusca, sala-mirante`.
- Se o cliente responde `escolha=sala-aquario` (fora do enum), a Task permanece em `TASK_STATE_INPUT_REQUIRED` repetindo as alternativas válidas.
- Quando o cliente responde `escolha=sala-fusca`, o agente repete o `tools/call` com novo `id` JSON-RPC e conclui a Task em `TASK_STATE_COMPLETED` com o artifact da reserva em `sala-fusca`.
- Quando o cliente responde `escolha=recusar`, o agente envia `action: "decline"` ao servidor MCP e encerra a Task em `TASK_STATE_CANCELED`.

**Error Handling:**
- Escolha fora da lista de alternativas válidas (`enum`): mantém `TASK_STATE_INPUT_REQUIRED`, preserva o `requestState` intacto e repete a linha exata `alternativas: ...`.
- Formato de resposta à pausa diferente de `escolha=<valor>`: mantém `TASK_STATE_INPUT_REQUIRED` repetindo a linha `alternativas: ...` sem corromper a pausa.
- Falha no retry MCP por `requestState` expirado ou rejeitado (`-32602`): transita a Task para `TASK_STATE_FAILED`, limpa o estado pausado interno e expõe o motivo do erro no histórico sem expor o valor do `requestState`.
- Tool MCP retorna `isError: true` durante o retry (ex.: alternativa foi ocupada entre a pausa e a retomada): transita a Task para `TASK_STATE_FAILED` com a mensagem exata retornada pela tool no histórico.

---

### F09. Conformidade End-to-End e Documentação de Entrega

**Consumes:**
- F05: especificação ativa de proteção, TTL e resiliência pós-restart do `requestState`
- F08: fluxo integrado fim a fim A2A ↔ MCP com pausa, isolamento por Task, retomada, recusa e pontos de implementação da ponte no código

**Capabilities:**
- Execução verificada de `python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301` com os dois processos recém-iniciados (via Python 3.10+ / `uv`), alcançando `36 passaram, 0 falharam, de 36 verificacoes` e código de saída `0`.
- Verificação dos cenários manuais do Fluxo do Avaliador:
  - Auditoria do `stderr` do servidor MCP confirmando `tools/list` antes do primeiro `tools/call` do agente, presença do `trace-id` impresso pelo validador no `traceparent`, e `id` JSON-RPC distinto entre o primeiro `tools/call` e o retry.
  - Teste de reinicialização do processo `servidor-mcp` entre o `input_required` e o retry confirmando que o `requestState` continua válido com o mesmo `REQUEST_STATE_SECRET` e conclui a reserva.
  - Verificação de `git diff` garantindo zero modificações em `dados/`, `validador/` e `exemplos/`, zero segredo hardcoded e zero dependência de LLM em `pyproject.toml`.
- Substituição do `README.md` raiz pela documentação final da entrega contendo exatamente as 4 seções obrigatórias:
  1. **Como rodar:** comandos exatos (incluindo geração e exportação de `REQUEST_STATE_SECRET` sem jamais registrar o valor usado, subida dos dois processos e execução do validador) validados a partir de um clone limpo.
  2. **Onde a ponte acontece:** parágrafo objetivo indicando os arquivos e funções exatos onde `input_required` do MCP vira `TASK_STATE_INPUT_REQUIRED` e onde o `requestState` é reenviado no retry com novo `id`.
  3. **Decisões técnicas:** explicação de como o `requestState` é protegido criptograficamente, seu tempo de validade (TTL entre 5 e 30 minutos) e onde/como o estado das Tasks é armazenado.
  4. **Saída do validador:** saída completa da última execução com 36/36 `PASS`, colada em bloco de código.

**Experience:**
- Um avaliador clona o repositório em diretório limpo, executa os comandos de preparação (`uv sync`), exporta `REQUEST_STATE_SECRET`, sobe `servidor-mcp` e `agente` em dois terminais e executa o validador obtendo 36/36 `PASS` de primeira.
- Ao ler o `README.md`, localiza imediatamente os pontos da ponte no código e reproduz todas as verificações manuais sem ambiguidade.

## 7. Fora de Escopo

### Segurança e Identidade
- Autenticação e autorização em qualquer uma das camadas (OAuth, JWT, API keys ou preenchimento real de `securitySchemes` no Agent Card).
- Card estendido autenticado (`extendedAgentCard: true`) e assinatura JWS do Agent Card.

### Protocolos e Transporte Avançado
- Streaming A2A ou MCP (`SendStreamingMessage`, SSE ativo para progresso ou `pushNotifications`).
- Refinamento de Task, `referenceTaskIds` e continuidade entre Tasks diferentes.
- Primitivos MCP fora do contrato: `prompts`, `subscriptions`, notificações de `progress` e logging MCP depreciado (usa-se `stderr`).

### Inteligência Artificial e Interpretação Livre
- Uso de qualquer LLM, SDK de provedor de IA ou processamento de linguagem natural no caminho de execução do agente.

### Persistência, Concorrência e Infraestrutura
- Banco de dados, ORM, camada pesada de serviços ou persistência em disco das reservas entre reinicializações.
- Controle de concorrência de escrita, transações distribuídas ou resolução de corrida entre duas reservas no mesmo milissegundo.
- Containers Docker, `docker-compose`, deploy em nuvem, API gateway ou interface gráfica de qualquer tipo.
- Exportação de spans/métricas OpenTelemetry além da propagação do header `traceparent` e seu registro em `stderr`.

### Alteração de Artefatos do Starter
- Qualquer modificação em `dados/`, `validador/` ou `exemplos/`.

## 8. Grafo de Dependências

| # | Funcionalidade | Prioridade | Dependências |
|---|----------------|------------|--------------|
| F01 | Fundação do Projeto e Carga de Dados do Domínio | 1 | None |
| F02 | Transporte Streamable HTTP Stateless e Contrato MCP Base | 1 | F01 |
| F03 | Ferramentas de Consulta e Resource da Política de Uso | 1 | F01, F02 |
| F04 | Ferramenta de Reserva de Sala no Caminho Livre | 1 | F01, F02, F03 |
| F05 | Ciclo MRTR Stateless e Proteção Criptográfica de `requestState` | 1 | F01, F02, F04 |
| F06 | Agente como Host MCP e Propagação de `traceparent` | 1 | F01, F03, F05 |
| F07 | Agente como Servidor A2A v1.0 e Máquina de Estados de Tasks | 1 | F01, F06 |
| F08 | A Ponte: Costura MRTR com `TASK_STATE_INPUT_REQUIRED` | 1 | F06, F07 |
| F09 | Conformidade End-to-End e Documentação de Entrega | 1 | F05, F08 |

### Foundation Features
Estas funcionalidades configuram a infraestrutura compartilhada do projeto. Em um projeto greenfield elas devem ser implementadas sequencialmente antes ou ao lado de qualquer funcionalidade que dependa delas:
- **F01 Fundação do Projeto e Carga de Dados do Domínio** — inicializa os projetos Python 3.10+ (`uv`, `pyproject.toml` travado, sem LLM), variáveis de ambiente (`REQUEST_STATE_SECRET`, portas `7301`/`7300`), carga dos arquivos em `dados/` e logger `stderr`
- **F02 Transporte Streamable HTTP Stateless e Contrato MCP Base** — estabelece o endpoint HTTP stateless `/mcp`, a validação transversal de `_meta`/headers espelhados e o registro base de tools e resources no servidor MCP

### Execution Waves
Funcionalidades na mesma onda podem ser construídas em paralelo. Uma onda só começa depois que todas as funcionalidades das ondas anteriores estiverem concluídas.

**Nota:** Foundation features (ver "Foundation Features" acima) não podem rodar em paralelo em um projeto greenfield mesmo quando aparecem na mesma onda — elas compartilham arquivos de fundação e devem ser implementadas sequencialmente até a base estar pronta.

- **Wave 1**: F01
- **Wave 2**: F02
- **Wave 3**: F03
- **Wave 4**: F04
- **Wave 5**: F05
- **Wave 6**: F06
- **Wave 7**: F07
- **Wave 8**: F08
- **Wave 9**: F09

### Priority levels
- **1** = Essencial — o produto não funciona sem ela
- **2** = Importante — agregação significativa de valor
- **3** = Desejável — melhoria incremental

```mermaid
graph TD
  F01[Fundacao] --> F02[Transporte MCP]
  F01 --> F03[Consulta Politica]
  F02 --> F03
  F01 --> F04[Reserva Livre]
  F02 --> F04
  F03 --> F04
  F01 --> F05[MRTR State]
  F02 --> F05
  F04 --> F05
  F01 --> F06[Host MCP]
  F03 --> F06
  F05 --> F06
  F01 --> F07[Servidor A2A]
  F06 --> F07
  F06 --> F08[A Ponte]
  F07 --> F08
  F05 --> F09[Conformidade Docs]
  F08 --> F09
```

## 9. Critérios de Aceite

### F01. Fundação do Projeto e Carga de Dados do Domínio
- [ ] `servidor-mcp/` e `agente/` executam como dois processos Python 3.10+ separados gerenciados com `uv` e versões travadas em `pyproject.toml`, sem nenhuma dependência de SDK de provedor de LLM
- [ ] `servidor-mcp/` carrega na inicialização as 5 salas de `dados/salas.json`, as 2 reservas iniciais de `dados/reservas.json` em memória e a política de `dados/politica-de-uso.md` (versão `2026-11-01`) sem alterar nenhum arquivo em `dados/`, `validador/` ou `exemplos/`
- [ ] `REQUEST_STATE_SECRET` é lida exclusivamente de variável de ambiente com validação de mínimo de 32 bytes de aleatoriedade; ausência ou tamanho insuficiente aborta a inicialização do servidor MCP e não existe segredo hardcoded no código
- [ ] As portas padrão são `7301` (`/mcp`) para o servidor MCP e `7300` (`/.well-known/agent-card.json` e `/a2a`) para o agente, parametrizáveis por variáveis de ambiente

### F02. Transporte Streamable HTTP Stateless e Contrato MCP Base
- [ ] O servidor MCP sobe na porta `7301` em Streamable HTTP (`/mcp`), declara capabilities de `tools` e `resources` e responde sem manter sessão entre requisições
- [ ] **[Validador 04]** Requisição sem `io.modelcontextprotocol/protocolVersion` no `_meta` recebe erro JSON-RPC `-32602` e HTTP `400`
- [ ] **[Validador 05]** Requisição sem `io.modelcontextprotocol/clientCapabilities` no `_meta` recebe erro JSON-RPC `-32602` e HTTP `400`
- [ ] **[Validador 06]** `tools/call` para tool inexistente (`voar_delorean`) é recusado por erro JSON-RPC `-32602` ou por `isError: true`
- [ ] Requisição com header `MCP-Protocol-Version`, `Mcp-Method` ou `Mcp-Name` divergente do corpo JSON-RPC recebe erro JSON-RPC `-32020` e HTTP `400`
- [ ] Cada requisição recebida pelo servidor MCP é registrada no `stderr` contendo, no mínimo, método, `id` JSON-RPC e o valor de `traceparent` quando presente em `_meta`

### F03. Ferramentas de Consulta e Resource da Política de Uso
- [ ] **[Validador 01]** `tools/list` retorna as três tools obrigatórias: `listar_salas`, `consultar_disponibilidade` e `reservar_sala`
- [ ] **[Validador 02]** Toda tool retornada em `tools/list` possui `inputSchema` com `"type": "object"` válido
- [ ] **[Validador 03]** `listar_salas` retorna `structuredContent` conforme o `outputSchema` declarado e o mesmo JSON serializado em bloco de texto (`json.loads(text) == structuredContent`)
- [ ] **[Validador 07]** `resources/read` de `politica://uso` retorna o conteúdo de `dados/politica-de-uso.md` (contendo `2026-11-01`) com `mimeType: "text/markdown"`
- [ ] **[Validador 08]** `resources/read` de URI inexistente (`politica://inexistente`) retorna erro JSON-RPC `-32602` (nunca `contents` vazio)
- [ ] **[Validador 10]** `consultar_disponibilidade` fora da janela `08:00`–`20:00` `-03:00` (ex.: `07:00`–`08:00`) devolve `isError: true` contendo exatamente `Fora da janela de uso: a politica permite reservas entre 08:00 e 20:00`
- [ ] **[Validador 11]** `consultar_disponibilidade` com duração acima de 2 horas (ex.: `09:00`–`12:00`) devolve `isError: true` contendo exatamente `Duracao acima do limite: a politica permite no maximo 2 horas`
- [ ] **[Validador 12]** `consultar_disponibilidade` com intervalo invertido ou vazio (ex.: `10:00`–`09:00`) devolve `isError: true` contendo exatamente `Intervalo invalido: fim deve ser posterior a inicio`
- [ ] `consultar_disponibilidade` para sala inexistente devolve `isError: true` contendo exatamente `Sala inexistente: <id informado>`, e permite consultas de datas no passado dentro da política

### F04. Ferramenta de Reserva de Sala no Caminho Livre
- [ ] **[Validador 09]** `reservar_sala` para sala inexistente (`sala-delorean`) devolve `isError: true` contendo exatamente `Sala inexistente: sala-delorean`
- [ ] `reservar_sala` em intervalo livre e dentro da política devolve `resultType: "complete"`, `isError: false`, `structuredContent` com `reserva`, `reservado: true`, `sala`, `inicio`, `fim`, `responsavel`, `politica` (`2026-11-01`) e `motivo: null`, além de bloco de texto JSON idêntico
- [ ] Reserva criada por `reservar_sala` fica imediatamente visível em memória para chamadas subsequentes de `consultar_disponibilidade` e `reservar_sala` no mesmo processo
- [ ] `reservar_sala` aplica as mesmas mensagens exatas de erro para janela violada, duração acima de 2 horas e intervalo invertido/vazio

### F05. Ciclo MRTR Stateless e Proteção Criptográfica de `requestState`
- [ ] **[Validador 13]** Conflito em `reservar_sala` (`sala-garagem`, `14:00`–`15:00`) devolve `resultType: "input_required"` com exatamente uma entrada em `inputRequests` e `requestState` presente
- [ ] **[Validador 14]** A entrada de `inputRequests` é `elicitation/create` com `mode: "form"`, `requestedSchema` plano na propriedade `sala` restringindo às alternativas ordenadas (`["sala-fusca", "sala-mirante"]`, no máximo 3, por capacidade crescente e `id` alfabético)
- [ ] **[Validador 15]** O mesmo conflito vindo de cliente com `clientCapabilities: {}` (sem `elicitation.form`) devolve erro JSON-RPC `-32021` com `data.requiredCapabilities` e HTTP `400`
- [ ] **[Validador 16]** Retry com `inputResponses` (`action: "accept"`, `content: {"sala": "sala-garagem"}` na mesma chave de `inputRequests`) e `requestState` válido conclui a reserva devolvendo `resultType: "complete"`, sem `isError`, com `structuredContent.sala == "sala-garagem"`
- [ ] **[Validador 17]** Retry com `requestState` adulterado (caracteres alterados) é rejeitado com erro JSON-RPC `-32602`
- [ ] **[Validador 18]** Retry com argumentos adulterados (`sala`, `inicio`, `fim` ou `responsavel` divergentes do pedido original) não produz reserva com os valores adulterados (ou é rejeitado com erro, ou prevalecem os valores selados no `requestState`)
- [ ] **[Validador 19]** Retry com `action: "decline"` (ou `"cancel"`) conclui sem reservar, retornando `resultType: "complete"`, sem `isError`, com `structuredContent.reservado == false` e `motivo` preenchido
- [ ] **[Validador 20]** Conflito sem nenhuma alternativa disponível (ex.: `sala-mirante` já ocupada no intervalo) devolve `isError: true` contendo exatamente `Sem alternativas disponiveis no intervalo`
- [ ] Um retry com `requestState` válido (TTL entre 5 e 30 minutos) conclui a reserva mesmo após o processo `servidor-mcp` ser encerrado e reiniciado entre o `input_required` e o retry

### F06. Agente como Host MCP e Propagação de `traceparent`
- [ ] O agente comunica-se com `servidor-mcp` exclusivamente via HTTP (`/mcp`), sem importar módulos internos do servidor
- [ ] O `stderr` do servidor MCP registra um `tools/list` emitido pelo agente antes do primeiro `tools/call`
- [ ] O agente lê o resource `politica://uso` e extrai a versão `2026-11-01` da primeira linha
- [ ] Todos os requests MCP do agente enviam `_meta` completo (incluindo `io.modelcontextprotocol/protocolVersion: "2026-07-28"` e `io.modelcontextprotocol/clientCapabilities: {"elicitation": {"form": {}}}`) e headers espelhados válidos (`MCP-Protocol-Version`, `Mcp-Method`, `Mcp-Name`)
- [ ] O `stderr` do servidor MCP registra o mesmo `trace-id` do header `traceparent` enviado pelo cliente A2A em todos os requests MCP daquela Task
- [ ] O cliente MCP expõe `input_required` cru sem responder automaticamente via callback e gera um `id` JSON-RPC estritamente diferente do request inicial em cada retry

### F07. Agente como Servidor A2A v1.0 e Máquina de Estados de Tasks
- [ ] **[Validador 21]** `GET /.well-known/agent-card.json` responde HTTP `200` com JSON válido
- [ ] **[Validador 22]** O Agent Card declara `supportedInterfaces` contendo interface `protocolBinding: "JSONRPC"`, `url` preenchida e `protocolVersion: "1.0"`
- [ ] **[Validador 23]** O Agent Card declara a skill com `id: "reservar-sala"`
- [ ] **[Validador 24]** `SendMessage` pedindo sala livre (`sala-porao`, `09:00`–`10:00`, `Doc`) conclui a Task em `TASK_STATE_COMPLETED`, transitando por `TASK_STATE_SUBMITTED` e `TASK_STATE_WORKING`
- [ ] **[Validador 25]** O artifact retornado tem `name: "reserva"` e conteúdo JSON com a reserva criada (`sala: "sala-porao"`) e `politica: "2026-11-01"` lida do resource
- [ ] **[Validador 26]** `GetTask` devolve `id`, `contextId`, estado corrente (`TASK_STATE_COMPLETED`) e os artifacts da Task
- [ ] **[Validador 31]** `SendMessage` referenciando uma Task em estado terminal (`COMPLETED`, `CANCELED` ou `FAILED`) é recusado com erro JSON-RPC
- [ ] **[Validador 35]** `SendMessage` pedindo sala inexistente (`sala-delorean`) termina a Task em `TASK_STATE_FAILED` com `Sala inexistente: sala-delorean` visível em `status.message` e no histórico

### F08. A Ponte: Costura MRTR com `TASK_STATE_INPUT_REQUIRED`
- [ ] **[Validador 27]** `SendMessage` pedindo sala ocupada (`sala-garagem`, `14:00`–`15:00`, `Marty`) pausa a Task em `TASK_STATE_INPUT_REQUIRED`
- [ ] **[Validador 28]** A mensagem da Task pausada contém exatamente `alternativas: sala-fusca, sala-mirante` na ordem do `enum` da elicitation, sem prefixo ou saudação
- [ ] **[Validador 29]** Continuação com escolha fora do `enum` (`escolha=sala-aquario`) mantém a Task em `TASK_STATE_INPUT_REQUIRED` repetindo as alternativas válidas
- [ ] **[Validador 30]** Continuação com `escolha=sala-fusca` conclui a Task em `TASK_STATE_COMPLETED` com o artifact `reserva` apontando para `sala-fusca`
- [ ] **[Validador 32]** Continuação com `escolha=recusar` envia `action: "decline"` no retry MCP e termina a Task em `TASK_STATE_CANCELED`
- [ ] **[Validador 33]** Duas Tasks pausadas simultaneamente (`sala-fusca` `16:00`–`17:00` e `sala-garagem` `14:00`–`15:00`) concluem ambas em `TASK_STATE_COMPLETED` com IDs de reserva e horários distintos, sem trocar `requestState`
- [ ] **[Validador 34]** Nenhuma resposta A2A (Agent Card, `SendMessage`, `GetTask`, `status`, `history` ou `artifacts`) contém ou expõe o `requestState`
- [ ] **[Validador 36]** O agente é determinístico: enviar o mesmo pedido em conflito duas vezes produz mensagens de pausa idênticas byte a byte começando com `alternativas:`

### F09. Conformidade End-to-End e Documentação de Entrega
- [ ] `python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301` (executado com Python 3.10+ e os dois processos recém-iniciados) passa nas 36 verificações (`36 passaram, 0 falharam`) com código de saída `0`
- [ ] Os 13 passos do Fluxo do Avaliador passam em um clone limpo seguindo apenas o `README.md`, incluindo conferência do `tools/list`, `traceparent` e novo `id` de retry no `stderr` e conclusão de retry após reinicialização do `servidor-mcp`
- [ ] `dados/`, `validador/` e `exemplos/` permanecem sem qualquer alteração (`git diff` limpo nesses diretórios)
- [ ] `README.md` contém as quatro seções obrigatórias (Como rodar, Onde a ponte acontece, Decisões técnicas e Saída do validador com o bloco de saída 36/36) e nenhum valor real de `REQUEST_STATE_SECRET`

### Cross-Feature Integration
- [ ] **F01 → F02:** A porta MCP (`7301`) e o logger em `stderr` configurados em F01 são utilizados pelo transporte Streamable HTTP em F02 para atender `POST /mcp` e registrar método, `id` e `traceparent`
- [ ] **F01 + F02 → F03:** O catálogo de 5 salas, as 2 reservas iniciais e `dados/politica-de-uso.md` carregados em F01 são expostos pelo transporte stateless de F02 através de `listar_salas`, `consultar_disponibilidade` e `politica://uso` em F03
- [ ] **F01 + F02 + F03 → F04:** A tool `reservar_sala` (F04), registrada no transporte de F02, reutiliza o validador de política/conflitos de F03 e muta o estado em memória de reservas de F01 tornando novas reservas imediatamente visíveis em `consultar_disponibilidade`
- [ ] **F01 + F02 + F04 → F05:** Quando `reservar_sala` (F04) detecta conflito, F05 consulta `clientCapabilities` fornecidas por F02, calcula alternativas sobre o catálogo/reservas de F01 e protege `requestState` com `REQUEST_STATE_SECRET` de F01, persistindo a reserva escolhida via F04 no retry
- [ ] **F01 + F03 + F05 → F06:** O agente host MCP (F06) conecta na `MCP_URL` de F01 via HTTP, executa `tools/list` e `resources/read` (`politica://uso`) servidos por F03 antes do primeiro `tools/call`, e consome tanto `complete` quanto `input_required`/retry de F05
- [ ] **F01 + F06 → F07:** O servidor A2A na porta `7300` (F07, configurada em F01) aciona o cliente MCP (F06) propagando `traceparent` em `SendMessage`, gera o artifact `reserva` com a versão `politica` lida de `politica://uso` por F06 e converte `isError: true` de F06 em `TASK_STATE_FAILED`
- [ ] **F06 + F07 → F08:** A ponte (F08) intercepta o `input_required` cru de F06, pausa a Task na máquina de estados de F07 com `alternativas: ...` sem vazar `requestState`, e na continuação via `SendMessage` (F07) dispara o retry com novo `id` JSON-RPC em F06 concluindo a Task em `TASK_STATE_COMPLETED` ou `TASK_STATE_CANCELED`
- [ ] **F05 + F08 → F09:** A documentação final e a suíte de conformidade (F09) comprovam o funcionamento conjunto da proteção/resiliência pós-restart do `requestState` (F05) com a ponte completa A2A ↔ MCP (F08) nas 36 verificações automatizadas e nos testes manuais
