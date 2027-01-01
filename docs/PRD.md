# A Ponte: Central de Salas (MCP + A2A)

## 1. Resumo Executivo

**A Ponte: Central de Salas (MCP + A2A)** é uma arquitetura de dois processos HTTP independentes e determinísticos construída para a Hill Valley Tech expor a reserva de suas cinco salas de reunião como uma capacidade interoperável entre agentes. Por dentro, um **Servidor MCP** em Streamable HTTP (revisão `2026-07-28`, SDK oficial `mcp` v2 em Python 3.10+ via `uv`) encapsula o catálogo de salas, a política de uso e a lógica de reserva sem sessão; por fora, um **Agente A2A v1.0** (binding JSON-RPC 2.0 sobre HTTP) atua simultaneamente como host MCP interno e servidor A2A público.

O valor central do produto está na costura explícita de estado entre dois protocolos sem sessão: o padrão **MRTR (*Multi Round-Trip Request*)** do MCP — que devolve `resultType: "input_required"`, solicita uma elicitation em form mode e transporta o contexto selado no token opaco `requestState` — e o ciclo de vida de **Tasks** do A2A — que pausa em `TASK_STATE_INPUT_REQUIRED` e retoma via `SendMessage` referenciando a mesma Task. Sem uso de LLM no caminho de execução, o agente interpreta comandos em formato fixo de forma 100% determinística, demonstrando na prática a opacidade do A2A e a separação entre protocolo e domínio.

A entrega inclui o servidor MCP na porta `7301` (`/mcp`), o agente A2A na porta `7300` (`/.well-known/agent-card.json` e `/a2a`), a propagação de `traceparent` até o `stderr` do MCP e a proteção de `requestState` com `REQUEST_STATE_SECRET`. O aceite combina as 36 verificações do validador, os 13 passos do avaliador com as condições iniciais de F09 e os testes complementares da seção 9.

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

- Com o mesmo pedido e a mesma disponibilidade, a lista de alternativas e sua mensagem são idênticas. IDs, tokens e disponibilidade refletem a execução corrente. Os exemplos de `exemplos/wire/` ilustram os contratos e o estado da agenda no momento da captura.
- Esperam diagnósticos rápidos via códigos JSON-RPC/HTTP padronizados e logs concisos em `stderr`, sem dependência de bancos externos, containers ou serviços de LLM.

## 4. Objetivos

### Objetivos do Produto

1. **Atender ao perfil MCP do desafio** com o SDK v2 e a revisão `2026-07-28`, incluindo descoberta, 3 tools, 1 resource, validação do transporte Streamable HTTP stateless e distinção entre erros de protocolo e de execução.
2. **Implementar o ciclo MRTR stateless e seguro** na reserva em conflito, com negociação de capability por requisição, elicitation em form mode e `requestState` criptograficamente íntegro capaz de sobreviver a reinicializações do servidor MCP.
3. **Construir a ponte determinística A2A v1.0 ↔ MCP** em dois processos separados, expondo Agent Card v1.0, `SendMessage`, `GetTask`, pausa/retomada de Tasks isoladas e propagação de `traceparent` sem vazar `requestState`.
4. **Entregar um fork público reproduzível** na branch `main`, com a estrutura do starter preservada, `dados/`, `validador/` e `exemplos/` inalterados e instruções verificadas em clone limpo.

### Métricas de Sucesso

- **Conformidade MCP automatizada:** 20 de 20 verificações (verificações 01 a 20 de `validador/validar.py`) retornando `PASS`.
- **Conformidade A2A e ponte automatizada:** 16 de 16 verificações (verificações 21 a 36 de `validador/validar.py`) retornando `PASS`, totalizando 36/36 com código de saída `0`.
- **Integridade e sobrevivência de `requestState`** — Adulteração e expiração recebem `-32602` sem nova reserva. O retry válido com a mesma chave e identidade do servidor sobrevive ao reinício do MCP e conclui a reserva se a alternativa continua livre. Nenhuma saída A2A expõe o token.
- **Rastreabilidade** — O agente executa `tools/list` antes do primeiro `tools/call`. Cada retry tem novo `id` JSON-RPC. Todas as chamadas MCP de uma Task rastreada preservam o `trace-id` recebido via A2A.
- **Determinismo e entrega** — Pausas equivalentes têm mensagens idênticas. A entrega não inclui SDK de provedor de LLM nem alterações nos diretórios protegidos.

## 5. Histórias de Usuário

### F01. Fundação do Projeto e Carga de Dados do Domínio
- Como sistema, quero inicializar os ambientes Python 3.10+ gerenciados com `uv` e versões travadas em `pyproject.toml` para `servidor-mcp/` e `agente/` sem nenhuma dependência de LLM para garantir execução determinística e reprodutível.
- Como sistema, quero carregar na inicialização as 5 salas de `dados/salas.json`, as 2 reservas iniciais de `dados/reservas.json` em memória e o texto/versão de `dados/politica-de-uso.md` sem modificar os arquivos originais do starter.
- Como operador, quero configurar `REQUEST_STATE_SECRET`, portas (`7301` e `7300`) e URL do servidor MCP por variáveis de ambiente para evitar segredos hardcoded no repositório público.

### F02. Transporte Streamable HTTP Stateless e Contrato MCP Base
- Como cliente MCP, quero enviar requisições JSON-RPC 2.0 via `POST /mcp` na porta `7301` com `_meta` e headers espelhados para interagir com o servidor de forma 100% stateless.
- Como cliente MCP, quero receber erro JSON-RPC `-32602` com HTTP `400` quando omitir `io.modelcontextprotocol/protocolVersion` ou `io.modelcontextprotocol/clientCapabilities` no `_meta`, e erro `-32020` se um header espelhado obrigatório estiver ausente ou divergir do corpo.
- Como operador, quero visualizar no `stderr` do servidor MCP cada requisição recebida com método, `id` e `traceparent` para depurar descoberta, retries e propagação de rastreamento.

### F03. Ferramentas de Consulta e Resource da Política de Uso
- Como cliente MCP, quero listar as ferramentas por `tools/list` com `inputSchema` e `outputSchema` válidos e invocar `listar_salas` recebendo `structuredContent` e o mesmo JSON em texto.
- Como cliente MCP, quero ler o resource `politica://uso` em `text/markdown` para obter a versão `2026-11-01` e as regras vigentes, recebendo `-32602` para qualquer URI inexistente.
- Como cliente MCP, quero consultar a disponibilidade de uma sala com `consultar_disponibilidade` e receber imediatamente erros de execução (`isError: true`) com mensagens exatas quando sala, janela de horário, duração ou intervalo violarem a política.

### F04. Ferramenta de Reserva de Sala no Caminho Livre
- Como cliente MCP, quero invocar `reservar_sala` para uma sala livre dentro da política e receber a confirmação imediata (`resultType: "complete"`, `isError: false`) com `structuredContent` contendo `reserva`, `reservado`, `sala`, `inicio`, `fim`, `responsavel`, `politica` e `motivo`.
- Como sistema, quero persistir em memória cada reserva criada durante a vida do processo para que consultas e reservas subsequentes enxerguem o novo bloqueio de horário.

### F05. Ciclo MRTR Stateless e Proteção Criptográfica de `requestState`
- Como cliente MCP com capability `elicitation.form`, quero receber `resultType: "input_required"` com uma elicitation em form mode listando até 3 salas alternativas ordenadas e um `requestState` opaco quando a sala pedida estiver ocupada e houver alternativas.
- Como cliente MCP sem capability `elicitation.form`, quero receber erro JSON-RPC `-32021` com HTTP `400` e `data.requiredCapabilities` quando o conflito exigir uma elicitação.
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
- Como avaliador, quero reproduzir os 13 passos com a agenda prevista para cada cenário, confirmar a integridade dos arquivos originais e acessar a entrega pelo link público da `main` do fork.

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
- Parametrização por variáveis de ambiente com defaults exatos: porta do servidor MCP `7301` (`MCP_PORT`, caminho `/mcp`), porta do agente A2A `7300` (`AGENTE_PORT`, caminho `/a2a`), URL do servidor MCP no agente `http://127.0.0.1:7301/mcp` (`MCP_URL`).
- O servidor lê `REQUEST_STATE_SECRET` exclusivamente do ambiente. O projeto adota hexadecimal, conforme o gerador do [enunciado original](https://github.com/devfullcycle/desafio-a2a-com-mcp/blob/263f17e202fd861d14aa7a5e6a539d13a62857c3/README.md#L181-L185). Gerar ao menos 32 bytes aleatórios com `python3 -c "import secrets; print(secrets.token_hex(32))"` e exportar o resultado sem registrá-lo. Cada [par hexadecimal representa um byte](https://docs.python.org/3/library/secrets.html#secrets.token_hex). O gerador fornece a aleatoriedade e a inicialização verifica formato e tamanho.
- Logger estruturado escrevendo exclusivamente em `stderr` (nunca em `stdout`), preservando a integridade do fluxo de saída do processo.
- Imutabilidade garantida dos diretórios `dados/`, `validador/` e `exemplos/`.

**Experience:**
- Ao iniciar `servidor-mcp/`, o processo valida `REQUEST_STATE_SECRET`, carrega os 3 arquivos de `dados/` em memória, inicializa o gerador sequencial de IDs de reserva a partir do maior ID existente (`res-0003` em diante) e anuncia prontidão no `stderr` indicando porta e endpoint.
- Ao iniciar `agente/`, o processo carrega sua porta (`7300`), URL base/card e `MCP_URL`, sem carregar lista hardcoded de salas, reservas ou regras de negócio.

**Error Handling:**
- `REQUEST_STATE_SECRET` ausente ou vazia no servidor MCP: encerra a inicialização imediatamente (fail-fast com código de saída diferente de `0`) registrando no `stderr` que a variável de ambiente é obrigatória.
- Se a chave contiver caracteres fora de `[0-9a-fA-F]`, tiver quantidade ímpar de dígitos ou resultar em menos de 32 bytes após decodificação, abortar a inicialização com código diferente de `0`. Informar o requisito no `stderr` sem imprimir o segredo.
- Arquivo ausente ou JSON inválido em `dados/salas.json`, `dados/reservas.json` ou `dados/politica-de-uso.md`: encerra o processo no boot informando no `stderr` o caminho exato e o erro de leitura/parse.

---

### F02. Transporte Streamable HTTP Stateless e Contrato MCP Base

**Consumes:**
- F01: configuração de ambiente (porta MCP `7301`) e infraestrutura de log estruturado em `stderr`

**Provides:**
- Servidor HTTP stateless `/mcp` com despacho JSON-RPC 2.0, validação de `_meta` e headers espelhados, registro de tools/resources e contexto por requisição (`protocolVersion`, `clientCapabilities`, `traceparent`) (used by F03, F04, F05)

**Capabilities:**
- Endpoint único Streamable HTTP `POST /mcp` na porta `7301`, operando em modo 100% stateless (sem sessão MCP, sem inferência de `protocolVersion` ou `clientCapabilities` a partir de requisições anteriores).
- Responder a [`server/discover`](https://modelcontextprotocol.io/specification/2026-07-28/server/discover) com `supportedVersions` incluindo `2026-07-28`, `capabilities.tools`, `capabilities.resources` e `_meta["io.modelcontextprotocol/serverInfo"]` (`name: "central-de-salas"`, `version: "1.0.0"`). O agente pode iniciar por `tools/list`.
- Validação obrigatória por requisição em `params._meta`:
  - Presença de `io.modelcontextprotocol/protocolVersion` (esperado `2026-07-28`).
  - Presença de `io.modelcontextprotocol/clientCapabilities` (objeto JSON).
  - Ausência de qualquer um dos dois campos retorna HTTP `400` com erro JSON-RPC `-32602`.
- Validar `Origin` e os headers conforme o [transporte Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http). `MCP-Protocol-Version` e `Mcp-Method` são obrigatórios. `Mcp-Name` é obrigatório em `tools/call` (`params.name`) e `resources/read` (`params.uri`) e não se aplica às operações de descoberta e listagem.
- Rejeição de `tools/call` para tool inexistente (ex.: `voar_delorean`) por erro de protocolo `-32602` ou por erro de execução `isError: true`.
- Registro em `stderr` de cada requisição recebida contendo, no mínimo, o método (`method`), o identificador JSON-RPC (`id`) e o valor exato de `traceparent` quando presente em `params._meta`.

**Experience:**
- Cliente envia `POST /mcp` com headers `Content-Type: application/json`, `Accept: application/json, text/event-stream`, `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method` e `Mcp-Name` quando exigido pelo método.
- O transporte valida headers e `_meta`, extrai `protocolVersion`, `clientCapabilities` e `traceparent`, registra linha no `stderr`, despacha para a tool ou resource registrado e devolve resposta JSON-RPC 2.0 com `resultType` (`"complete"` ou `"input_required"`) e HTTP `200`, encerrando a requisição HTTP imediatamente.

**Error Handling:**
- Requisição sem `params._meta["io.modelcontextprotocol/protocolVersion"]`: retorna HTTP `400` e JSON-RPC `error.code = -32602` indicando campo obrigatório ausente.
- Requisição sem `params._meta["io.modelcontextprotocol/clientCapabilities"]`: retorna HTTP `400` e JSON-RPC `error.code = -32602` indicando campo obrigatório ausente.
- `Origin` presente e inválido recebe HTTP `403`. Com corpo válido, header espelhado obrigatório ausente, malformado ou divergente recebe HTTP `400` e JSON-RPC `-32020`.
- Versão igual no header e no corpo, porém [sem suporte](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), recebe `-32022` com `error.data.requested` e `error.data.supported`.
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
  - [`resources/list`](https://modelcontextprotocol.io/specification/2026-07-28/server/resources) anuncia a URI `politica://uso` com `mimeType: "text/markdown"` para que clientes possam descobri-la.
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
- Quando houver alternativas, verificar se o cliente aceita [elicitação em formulário](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation). Aceitar `{"elicitation":{"form":{}}}` e a forma compatível `{"elicitation":{}}`. `clientCapabilities: {}` ou apenas modo URL não habilitam formulário. O agente sempre declara `form` explicitamente.
- Emissão da resposta intermediária `resultType: "input_required"` conforme `exemplos/wire/03-tools-call-conflito-input-required.json`:
  - `inputRequests` com exatamente 1 entrada cujo valor é `{"method": "elicitation/create", "params": {"mode": "form", "message": "...", "requestedSchema": {...}}}`.
  - `requestedSchema` plano (`type: "object"`, `required: ["sala"]`) com propriedade `sala` (`type: "string"`) restrita às alternativas ordenadas (`enum` para 2+ alternativas; `enum` ou `const` aceitos para 1 alternativa).
  - Proteger o `requestState` com o [SDK Python v2](https://github.com/modelcontextprotocol/python-sdk/blob/v2.0.0/docs/handlers/multi-round-trip.md#protecting-requeststate) usando a chave decodificada de F01 e identidade estável do servidor. Configurar explicitamente `RequestStateSecurity` com TTL padrão de 900 segundos (15 minutos, dentro da faixa de 5 a 30 minutos). A chave padrão do processo se perde no reinício e o TTL padrão do SDK v2.0.0 é de 600 segundos.
  - O estado autenticado (HMAC ou AEAD) vincula a operação à tool, aos argumentos originais (`sala`, `inicio`, `fim`, `responsavel`), às alternativas oferecidas e à chave de elicitação. Preservar os dados necessários para reconstruir o pedido e validar a expiração sem depender de memória da rodada anterior.
  - O servidor mantém em memória a agenda do processo, sem armazenar a conversa MRTR. Após reiniciar, valida o token com a mesma chave e identidade e consulta a agenda atual antes de gravar.
- Processamento do retry (`params.inputResponses` + `params.requestState`) com política *fail-closed*:
  - Valida assinatura/AEAD e expiração (`exp`) do `requestState`; falha rejeita imediatamente com erro JSON-RPC `-32602`.
  - Se `params.arguments` divergir do pedido selado, rejeitar com `-32602` ou usar exclusivamente os dados selados. O `id` JSON-RPC muda entre as rodadas. A escolha da alternativa vem de `inputResponses`, mantendo a sala original em `params.arguments`.
  - Em `action: "accept"`, validar `content.sala` contra as opções oferecidas e reconsultar a disponibilidade imediatamente antes da gravação. Se livre, reservar somente a sala escolhida e devolver `resultType: "complete"`, `isError: false` e `structuredContent.reservado: true`, conforme `exemplos/wire/04-tools-call-retry.json`.
  - Se a alternativa ficou ocupada durante a pausa, retornar `complete` com `isError: true` e informar que a sala escolhida deixou de estar disponível. Não gravar nem substituir a escolha. Se o SDK emitir nova elicitação ao recalcular as opções, devolver `input_required` com a lista atual e novo estado protegido para F08. Sem opções, aplicar a mensagem de conflito sem alternativas.
  - Se a resposta traz `action: "decline"` ou `"cancel"`: conclui sem criar reserva, com `resultType: "complete"`, `isError: false`, `structuredContent` com `reservado: false`, `motivo: "recusado"` e demais campos `null`, conforme `exemplos/wire/11-tools-call-retry-recusa.json`.

**Experience:**
- Round 1: cliente envia `tools/call` de `reservar_sala` em horário ocupado; servidor calcula alternativas, verifica capability `elicitation.form`, sela `requestState`, devolve `resultType: "input_required"` e encerra a conexão HTTP imediatamente.
- Na retomada, o cliente reenvia os argumentos originais, a chave de elicitação e o token intacto com novo `id`. O servidor valida o estado antes de aplicar a escolha, inclusive se a sala original passou a estar livre após reinício.

**Error Handling:**
- Conflito sem alternativas com capacidade suficiente: retorna `resultType: "complete"` com `isError: true` e mensagem exata `Sem alternativas disponiveis no intervalo`.
- Se for necessário pedir uma escolha e o cliente não aceitar formulário, devolver HTTP `400` e JSON-RPC `-32021` com `data.requiredCapabilities: {"elicitation": {"form": {}}}`, conforme `exemplos/wire/06-erro-32021-sem-elicitation.json`.
- `requestState` adulterado (ex.: alteração de qualquer caractere) ou expirado (TTL excedido): rejeita *fail-closed* com erro JSON-RPC `-32602`.
- Divergência de argumentos no retry segue a regra de validação acima. Um erro interno `-32603` não comprova rejeição válida.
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
- Propagação de rastreamento distribuído W3C: dado um header HTTP `traceparent` no formato `00-<trace-id>-<span-id>-<flags>` recebido na chamada A2A, o agente propaga o **mesmo `trace-id`** (32 hex chars) em `params._meta.traceparent` de todos os requests MCP daquela Task (gerando opcionalmente novo `span-id` de 16 hex chars). Se a continuação omitir o header, usar o contexto associado à Task pausada.
- Manuseio cru de MRTR: o cliente MCP **não** registra callback automático de elicitation; ao receber `resultType: "input_required"`, retorna diretamente para a camada do agente a chave de `inputRequests`, a lista ordenada de alternativas extraída de `requestedSchema.properties.sala` (`enum` ou `const`) e o `requestState` como string estritamente opaca (sem decodificar, inspecionar ou alterar).

**Experience:**
- Na primeira chamada de reserva (ou inicialização preguiçosa antes do primeiro `tools/call`), o host MCP realiza `tools/list` e `resources/read` (`politica://uso`) levando o `traceparent` da requisição A2A quando disponível.
- `reservar_sala` pode retornar `complete` com reserva, recusa ou erro de execução, ou `input_required` com uma pergunta. O host entrega cada pergunta ao agente, inclusive durante um retry.
- No retry, recebe os parâmetros originais, a chave da elicitation, o `inputResponses` (`accept` ou `decline`) e o `requestState` opaco, e emite um novo `POST /mcp` com novo `id` JSON-RPC.

**Error Handling:**
- Para cada `SendMessage`, limitar o tempo total das chamadas MCP de modo que o agente responda antes dos 30 segundos de espera do [validador](https://github.com/devfullcycle/desafio-a2a-com-mcp/blob/263f17e202fd861d14aa7a5e6a539d13a62857c3/validador/validar.py#L62-L77). Em indisponibilidade, timeout ou HTTP 5xx, devolver falha técnica para F07. Se houver dúvida sobre a gravação, não repetir automaticamente `reservar_sala`.
- Ferramenta `reservar_sala` ausente na resposta de `tools/list`: interrompe a execução antes de tentar `tools/call` retornando erro claro de descoberta.
- Erro de protocolo MCP (`-32602`, `-32020`, `-32021`, `-32022`) segue para o tratamento de falha de F07 com o código e uma descrição segura, sem copiar para o A2A o corpo bruto da resposta.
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
- Processar `A2A-Version: 1.0` segundo o [A2A v1.0, seções 3.6 e 9](https://a2a-protocol.org/v1.0.0/specification/). Versão explícita sem suporte recebe `VersionNotSupportedError` (`-32009`). Como exceção de compatibilidade, aceitar os pedidos `SendMessage` e `GetTask` sem esse header enviados pelo starter. Documentar essa tolerância separadamente da negociação v1.0.
- Parser determinístico (sem LLM, sem regras de negócio de sala) do pedido em formato fixo: `reservar sala=<id> inicio=<iso8601> fim=<iso8601> responsavel=<nome>`.
- Máquina de estados explícita da Task armazenada em memória do agente:
  - `SendMessage` sem `taskId` cria nova Task com `id` único (`task-<hex>`) e `contextId` único (`ctx-<hex>`), transitando por `TASK_STATE_SUBMITTED` → `TASK_STATE_WORKING` antes do estado final ou de pausa.
  - Em `SendMessage`, devolver a Task em `result.task`. Em `GetTask` (`params.id`), devolver a Task diretamente em `result`, com `result.id`, `contextId`, `status`, `history` e `artifacts` quando existirem. Essa distinção segue o [contrato A2A v1.0](https://github.com/a2aproject/A2A/blob/v1.0.0/specification/a2a.proto). O exemplo `09-a2a-get-task-input-required.json` envolve a Task em `result.task` e o validador aceita ambos os formatos. Usar o exemplo 09 como referência para o conteúdo da Task.
  - Conclusão com sucesso: transita para `TASK_STATE_COMPLETED`, registra mensagem do agente no `history` e anexa o artifact de `name: "reserva"` com `artifactId` e `parts: [{"text": "<json>"}]` contendo `reserva`, `sala`, `inicio`, `fim`, `responsavel` e `politica` (versão lida do resource `politica://uso`), conforme `exemplos/wire/10-a2a-send-message-continuacao.json`.
  - Erro de execução da tool MCP (`isError: true`): transita para `TASK_STATE_FAILED` com a mensagem exata retornada pela tool visível em `status.message.parts[].text` e no `history` da Task.
  - Definitividade de estados terminais: `TASK_STATE_COMPLETED`, `TASK_STATE_CANCELED` e `TASK_STATE_FAILED` nunca retornam a `TASK_STATE_WORKING`; qualquer `SendMessage` referenciando `taskId` em estado terminal é recusado com erro JSON-RPC.

**Experience:**
- Cliente A2A consulta `GET /.well-known/agent-card.json` e descobre o endpoint `/a2a` e a skill `reservar-sala`.
- Cliente envia `SendMessage` com `reservar sala=sala-porao inicio=2026-11-03T09:00:00-03:00 fim=2026-11-03T10:00:00-03:00 responsavel=Doc`; o agente cria a Task (`SUBMITTED` → `WORKING`), chama o servidor MCP propagando `traceparent` e devolve a Task em `TASK_STATE_COMPLETED` com o artifact `reserva`.
- Cliente consulta `GetTask` pelo `id` e recebe o snapshot completo (`id`, `contextId`, `status`, `history`, `artifacts`).

**Error Handling:**
- `SendMessage` referenciando `taskId` já em estado terminal (`COMPLETED`, `CANCELED` ou `FAILED`): recusa com erro JSON-RPC (sem alterar o estado nem o histórico da Task).
- `SendMessage` com `message.taskId` inexistente ou `GetTask` com `params.id` inexistente recebe `TaskNotFoundError` (`-32001`).
- Texto do pedido inicial fora do formato fixo `reservar sala=... inicio=... fim=... responsavel=...`: termina a Task em `TASK_STATE_FAILED` (ou recusa com erro JSON-RPC `-32602`) com mensagem clara sobre o formato esperado.
- Tool MCP devolve `isError: true` (ex.: `Sala inexistente: sala-delorean`): transita a Task para `TASK_STATE_FAILED` preservando integralmente a mensagem da tool em `status.message` e `history`.
- Após a criação da Task, uma falha técnica ou de protocolo em F06 encerra a Task em `TASK_STATE_FAILED`. Registrar uma descrição segura em `status.message` e `history`, limpar a pausa privada e manter a falha consultável por `GetTask`. Se o resultado da gravação for incerto, informar essa incerteza sem confirmar nem descartar a reserva.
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
  - Define como mensagem da Task (`status.message.parts[0].text` e entrada `ROLE_AGENT` no `history`) **exatamente** a linha `alternativas: <ids separados por virgula e espaco>`, na mesma ordem recebida no `enum`/`const` da elicitation (ex.: `alternativas: sala-fusca, sala-mirante`), sem prefixo, saudação ou texto adicional, garantindo determinismo byte a byte quando as alternativas são as mesmas.
  - Armazena em estrutura interna do agente indexada por `taskId` (fora da representação pública da Task): o `requestState` opaco intacto, a chave exata de `inputRequests`, os argumentos originais do `reservar_sala`, a lista ordenada de alternativas válidas e o último `traceparent` associado.
  - Garantia estrita de não vazamento: o `requestState` nunca aparece no Agent Card, em `artifacts`, em `status.message`, em `history` nem em qualquer campo JSON retornado pelo agente A2A.
- Continuação via `SendMessage` referenciando `taskId` em estado `TASK_STATE_INPUT_REQUIRED`:
  - Aceita o formato fixo `escolha=<valor>` (`escolha=<id da sala>` ou `escolha=recusar`).
  - Se `<valor>` for diferente de `recusar` e não pertencer à lista de alternativas válidas daquela Task: mantém a Task em `TASK_STATE_INPUT_REQUIRED`, registra a interação no `history` e devolve novamente exatamente `alternativas: <ids separados por virgula e espaco>` sem acionar o servidor MCP nem descartar o `requestState`.
  - Se `<valor>` for uma alternativa válida: transita internamente para `TASK_STATE_WORKING`, aciona o retry MCP com novo `id` JSON-RPC, `inputResponses: {<chave>: {"action": "accept", "content": {"sala": "<valor>"}}}`, o `requestState` ecoado sem modificação e `traceparent` propagado; ao receber `complete` com `reservado: true`, limpa o estado pausado interno daquela Task e conclui em `TASK_STATE_COMPLETED` com o artifact `reserva` (incluindo `politica`).
  - Se `<valor>` for `recusar`: aciona o retry MCP com novo `id` JSON-RPC, `inputResponses: {<chave>: {"action": "decline"}}` e o `requestState` ecoado; ao receber `complete` com `reservado: false`, limpa o estado pausado interno e conclui a Task em `TASK_STATE_CANCELED`.
  - Se o retry retornar outro `input_required`, voltar a `TASK_STATE_INPUT_REQUIRED` na mesma Task. Substituir a chave, as alternativas e o token anteriores pelos da nova rodada, conservar os argumentos originais e o rastreamento e exibir a nova lista. Aguardar nova escolha antes de prosseguir, conforme o [ciclo MRTR](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr).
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
- Se a tool devolver `isError: true` durante a retomada, aplicar F07 e descartar a pausa. A Task termina em `TASK_STATE_FAILED` com a mensagem da tool em `status.message` e `history`. Nenhum caminho de falha deixa a Task em `WORKING` ou autoriza a escolha automática de outra sala.

---

### F09. Conformidade End-to-End e Documentação de Entrega

**Consumes:**
- F05: especificação ativa de proteção, TTL e resiliência pós-restart do `requestState`
- F08: fluxo integrado fim a fim A2A ↔ MCP com pausa, isolamento por Task, retomada, recusa e pontos de implementação da ponte no código

**Capabilities:**
- Execução verificada de `python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301` com os dois processos recém-iniciados (via Python 3.10+ / `uv`), alcançando `36 passaram, 0 falharam, de 36 verificacoes` e código de saída `0`.
- Entregar o link de um único fork público do [starter](https://github.com/devfullcycle/desafio-a2a-com-mcp/tree/263f17e202fd861d14aa7a5e6a539d13a62857c3) com o conteúdo avaliado na branch `main`. Preservar a estrutura original e verificar o clone dessa branch.
- Conferir os diretórios protegidos contra o commit original, incluindo alterações já commitadas. O primeiro comando deve terminar com código `0` e o segundo não deve produzir saída.

  ```sh
  git diff --exit-code 263f17e202fd861d14aa7a5e6a539d13a62857c3 HEAD -- dados/ validador/ exemplos/
  git status --porcelain --untracked-files=all -- dados/ validador/ exemplos/
  ```
- Verificar separadamente a ausência de segredos no código e de dependências de provedores de LLM nos projetos.
- Substituir o `README.md` raiz pela documentação final da entrega com as quatro seções obrigatórias.
  1. **Como rodar** — Incluir comandos verificados em clone limpo para gerar e exportar `REQUEST_STATE_SECRET` sem registrar seu valor, subir os dois processos, executar o validador, repetir os cenários abaixo e rodar os testes complementares.
  2. **Onde a ponte acontece:** parágrafo objetivo indicando os arquivos e funções exatos onde `input_required` do MCP vira `TASK_STATE_INPUT_REQUIRED` e onde o `requestState` é reenviado no retry com novo `id`.
  3. **Decisões técnicas** — Explicar a proteção do token, o TTL de 900 segundos, o armazenamento das Tasks e as diferenças de compatibilidade descritas em F07. Se uma limitação real do SDK afetar um requisito, documentar a evidência conforme o [enunciado](https://github.com/devfullcycle/desafio-a2a-com-mcp/blob/263f17e202fd861d14aa7a5e6a539d13a62857c3/README.md#L233-L240).
  4. **Saída do validador:** saída completa da última execução com 36/36 `PASS`, colada em bloco de código.

**Experience:**

**Condições para reproduzir os [13 passos do avaliador](https://github.com/devfullcycle/desafio-a2a-com-mcp/blob/263f17e202fd861d14aa7a5e6a539d13a62857c3/README.md#L388-L402)**

As verificações 30 e 33 reservam Fusca e Mirante em 03/11/2026 das 14h às 15h. Na mesma agenda, o pedido da Garagem do passo 7 ficaria sem alternativas. Os reinícios abaixo isolam os cenários de avaliação. Durante o uso normal, cada reserva permanece visível até o encerramento do processo MCP.

| Passos | Preparação e resultado esperado |
|---|---|
| 1 a 4 | Clonar a `main`, seguir o README, iniciar os dois processos do zero, conferir o card e executar o validador uma vez. |
| 5 e 6 | Antes de reiniciar, conferir no `stderr` a descoberta do agente, o `trace-id` impresso pelo validador e os IDs distintos do par de chamadas. Complementar com a verificação isolada de F06, pois o validador também envia requisições diretas ao MCP. |
| 7 e 8 | Reiniciar o MCP para restaurar a agenda inicial. Enviar o pedido do exemplo 08, conferir `alternativas: sala-fusca, sala-mirante`, escolher Mirante e conferir por `GetTask` o estado `COMPLETED` e o artifact `reserva` com `sala-mirante` e `politica`. |
| 9 e 10 | Reiniciar o MCP antes de repetir o passo 7, pois o passo 8 ocupou Mirante. Verificar a mesma lista, recusar e conferir `CANCELED`. Pedir `sala-inexistente` em nova Task e conferir `FAILED` e `Sala inexistente: sala-inexistente` no histórico. |
| 11 | Obter um token com o pedido do exemplo 03, alterar um caractere e conferir `-32602` sem gravação. |
| 12 | Obter novo token intacto. Reiniciar apenas o MCP **entre a pausa e o retry**, preservando a chave e a identidade do servidor. Retomar antes da expiração com ID novo e confirmar a reserva na alternativa escolhida. |
| 13 | Repetir o conflito da Garagem com `clientCapabilities: {}` enquanto houver alternativa. Confirmar `-32021`, HTTP `400` e `data.requiredCapabilities`. |

Usar o `request.body` dos exemplos como modelo e obter `taskId`, chaves de `inputRequests` e tokens da execução corrente. A lista com apenas Mirante nos exemplos 08 e 09 é compatível com Fusca já ocupada pelo exemplo 04. O agente sempre reproduz as opções da elicitação recebida.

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

Os rótulos **[Validador NN]** identificam o que o [cliente de conformidade](https://github.com/devfullcycle/desafio-a2a-com-mcp/blob/263f17e202fd861d14aa7a5e6a539d13a62857c3/validador/validar.py) observa. Os demais itens exigem testes próprios, inspeção do código ou execução manual. O aceite requer as duas formas de evidência. Manter o validador original intacto.

### F01. Fundação do Projeto e Carga de Dados do Domínio
- [ ] `servidor-mcp/` e `agente/` executam como dois processos Python 3.10+ separados gerenciados com `uv` e versões travadas em `pyproject.toml`, sem nenhuma dependência de SDK de provedor de LLM
- [ ] `servidor-mcp/` carrega na inicialização as 5 salas de `dados/salas.json`, as 2 reservas iniciais de `dados/reservas.json` em memória e a política de `dados/politica-de-uso.md` (versão `2026-11-01`) sem alterar nenhum arquivo em `dados/`, `validador/` ou `exemplos/`
- [ ] `REQUEST_STATE_SECRET` vem somente do ambiente. Uma chave gerada com `secrets.token_hex(32)` é aceita. Ausência, valor vazio, hexadecimal inválido ou menos de 32 bytes decodificados abortam o processo sem revelar o valor no log. Não há segredo no código.
- [ ] As portas padrão são `7301` (`/mcp`) para o servidor MCP e `7300` (`/.well-known/agent-card.json` e `/a2a`) para o agente, parametrizáveis por variáveis de ambiente

### F02. Transporte Streamable HTTP Stateless e Contrato MCP Base
- [ ] O servidor MCP sobe na porta `7301` em Streamable HTTP (`/mcp`), declara capabilities de `tools` e `resources` e responde sem manter sessão entre requisições
- [ ] `server/discover` anuncia a revisão `2026-07-28` e as capabilities `tools` e `resources`. Uma versão sem suporte, igual no corpo e no header, recebe `-32022` com as versões solicitada e suportadas.
- [ ] **[Validador 04]** Requisição sem `io.modelcontextprotocol/protocolVersion` no `_meta` recebe erro JSON-RPC `-32602` e HTTP `400`
- [ ] **[Validador 05]** Requisição sem `io.modelcontextprotocol/clientCapabilities` no `_meta` recebe erro JSON-RPC `-32602` e HTTP `400`
- [ ] **[Validador 06]** `tools/call` para tool inexistente (`voar_delorean`) é recusado por erro JSON-RPC `-32602` ou por `isError: true`
- [ ] Com `_meta` válido, um header espelhado obrigatório ausente ou divergente resulta em `-32020` e HTTP `400`. Testar `Mcp-Name` em `tools/call` e `resources/read` e confirmar que `tools/list` funciona sem ele. `Origin` inválido recebe HTTP `403`.
- [ ] Cada requisição recebida pelo servidor MCP é registrada no `stderr` contendo, no mínimo, método, `id` JSON-RPC e o valor de `traceparent` quando presente em `_meta`

### F03. Ferramentas de Consulta e Resource da Política de Uso
- [ ] **[Validador 01]** `tools/list` retorna as três tools obrigatórias: `listar_salas`, `consultar_disponibilidade` e `reservar_sala`
- [ ] **[Validador 02]** Cada tool declara `inputSchema.type` igual a `object`.
- [ ] **[Validador 03]** `listar_salas` devolve `structuredContent` e o mesmo JSON em texto (`json.loads(text) == structuredContent`).
- [ ] Os schemas de entrada são válidos e a lista das cinco salas corresponde ao catálogo e ao `outputSchema` declarado.
- [ ] **[Validador 07]** O texto de `resources/read` de `politica://uso` contém `2026-11-01`.
- [ ] `resources/list` anuncia `politica://uso`. A leitura dessa URI devolve `text/markdown` e texto integral idêntico a `dados/politica-de-uso.md`.
- [ ] **[Validador 08]** `resources/read` de URI inexistente (`politica://inexistente`) retorna erro JSON-RPC `-32602` (nunca `contents` vazio)
- [ ] **[Validador 10]** `consultar_disponibilidade` fora da janela `08:00`–`20:00` `-03:00` (ex.: `07:00`–`08:00`) devolve `isError: true` contendo exatamente `Fora da janela de uso: a politica permite reservas entre 08:00 e 20:00`
- [ ] **[Validador 11]** `consultar_disponibilidade` com duração acima de 2 horas (ex.: `09:00`–`12:00`) devolve `isError: true` contendo exatamente `Duracao acima do limite: a politica permite no maximo 2 horas`
- [ ] **[Validador 12]** `consultar_disponibilidade` com intervalo invertido (ex.: `10:00`–`09:00`) devolve `isError: true` contendo exatamente `Intervalo invalido: fim deve ser posterior a inicio`
- [ ] `consultar_disponibilidade` para sala inexistente devolve `isError: true` contendo exatamente `Sala inexistente: <id informado>`, e permite consultas de datas no passado dentro da política
- [ ] Um intervalo vazio (`fim == inicio`) recebe o mesmo erro de intervalo invertido.

### F04. Ferramenta de Reserva de Sala no Caminho Livre
- [ ] **[Validador 09]** `reservar_sala` para sala inexistente (`sala-delorean`) devolve `isError: true` contendo exatamente `Sala inexistente: sala-delorean`
- [ ] `reservar_sala` em intervalo livre e dentro da política devolve `resultType: "complete"`, `isError: false`, `structuredContent` com `reserva`, `reservado: true`, `sala`, `inicio`, `fim`, `responsavel`, `politica` (`2026-11-01`) e `motivo: null`, além de bloco de texto JSON idêntico
- [ ] Reserva criada por `reservar_sala` fica imediatamente visível em memória para chamadas subsequentes de `consultar_disponibilidade` e `reservar_sala` no mesmo processo
- [ ] `reservar_sala` aplica as mesmas mensagens exatas de erro para janela violada, duração acima de 2 horas e intervalo invertido/vazio

### F05. Ciclo MRTR Stateless e Proteção Criptográfica de `requestState`
- [ ] **[Validador 13]** Conflito em `reservar_sala` (`sala-garagem`, `14:00`–`15:00`) devolve `resultType: "input_required"` com exatamente uma entrada em `inputRequests` e `requestState` presente
- [ ] **[Validador 14]** O formulário declara `mode: "form"` e oferece `["sala-fusca", "sala-mirante"]` nessa ordem.
- [ ] A entrada é `elicitation/create` com schema plano e `sala` obrigatória. Exercitar também a ordenação por capacidade e ID, limite de três e uma alternativa única (`enum` ou `const`).
- [ ] **[Validador 15]** O mesmo conflito vindo de cliente com `clientCapabilities: {}` (sem `elicitation.form`) devolve erro JSON-RPC `-32021` com `data.requiredCapabilities` e HTTP `400`
- [ ] Com alternativas, `{"elicitation":{}}` permite o formulário. Apenas modo URL recebe `-32021` com `data.requiredCapabilities` igual a `{"elicitation":{"form":{}}}`.
- [ ] **[Validador 16]** Em um novo conflito na `sala-fusca` das 16h às 17h, aceitar `sala-garagem` com a chave e o token dessa rodada retorna `complete` sem erro e `structuredContent.sala == "sala-garagem"`.
- [ ] **[Validador 17]** Retry com `requestState` adulterado (caracteres alterados) é rejeitado com erro JSON-RPC `-32602`
- [ ] Com a mesma chave, testar separadamente um token adulterado e outro expirado após o TTL configurado de 900 segundos. Ambos devem receber `-32602` sem gravar reserva. Confirmar a ausência de efeitos por `consultar_disponibilidade`.
- [ ] **[Validador 18]** Diante de argumentos adulterados, o validador aceita um erro JSON-RPC ou o início original às 09h e o responsável `Doc`.
- [ ] Confirmar a rejeição com `-32602` sem gravação ou o uso dos valores selados. Se a reserva for criada, conferir `sala-fusca`, 09h–10h e `Doc` na resposta e na agenda. Não aceitar `-32603` nem uma reserva indevida em `sala-mirante` das 13h às 14h.
- [ ] **[Validador 19]** `action: "decline"` retorna `complete` sem erro e `reservado: false`.
- [ ] Tanto `decline` quanto `cancel` retornam `motivo` preenchido sem criar reserva.
- [ ] **[Validador 20]** Conflito sem nenhuma alternativa disponível (ex.: `sala-mirante` já ocupada no intervalo) devolve `isError: true` contendo exatamente `Sem alternativas disponiveis no intervalo`
- [ ] Com a mesma chave e identidade, o MCP reiniciado aceita o token ainda válido e confirma a alternativa escolhida se continuar livre. Consultar a agenda para confirmar a gravação.
- [ ] Se outra reserva ocupar a alternativa antes da retomada, o MCP preserva a reserva existente e não grava outra. Conferir o desfecho da Task em F08.

### F06. Agente como Host MCP e Propagação de `traceparent`
- [ ] O agente comunica-se com `servidor-mcp` exclusivamente via HTTP (`/mcp`), sem importar módulos internos do servidor
- [ ] Em execução isolada, iniciar o agente e enviar o primeiro pedido A2A para sala ocupada com `trace-id` exclusivo. Conferir no `stderr` do MCP as chamadas `tools/list` e `resources/read` antes do primeiro `tools/call` do agente.
- [ ] O agente lê o resource `politica://uso` e extrai a versão `2026-11-01` da primeira linha
- [ ] Todos os requests MCP do agente enviam `_meta` completo (incluindo `io.modelcontextprotocol/protocolVersion: "2026-07-28"` e `io.modelcontextprotocol/clientCapabilities: {"elicitation": {"form": {}}}`) e headers espelhados válidos (`MCP-Protocol-Version`, `Mcp-Method` e, quando aplicável, `Mcp-Name`)
- [ ] Na mesma execução, retomar sem reenviar `traceparent`. O `trace-id` original aparece no `stderr` em todas as chamadas MCP da Task, incluindo o retry. Comparar os IDs JSON-RPC das duas rodadas.
- [ ] O cliente MCP expõe `input_required` cru sem responder automaticamente via callback e gera um `id` JSON-RPC estritamente diferente do request inicial em cada retry

### F07. Agente como Servidor A2A v1.0 e Máquina de Estados de Tasks
- [ ] **[Validador 21]** `GET /.well-known/agent-card.json` responde HTTP `200` com JSON válido
- [ ] **[Validador 22]** O card declara interface JSON-RPC, URL preenchida e versão iniciada por `1.0`.
- [ ] A mesma entrada de `supportedInterfaces` declara `protocolBinding: "JSONRPC"`, a URL do endpoint `/a2a` e `protocolVersion: "1.0"`.
- [ ] **[Validador 23]** O Agent Card declara a skill com `id: "reservar-sala"`
- [ ] **[Validador 24]** `SendMessage` para `sala-porao`, 09h–10h, `Doc`, resulta em `TASK_STATE_COMPLETED`.
- [ ] Verificar as transições internas `SUBMITTED` → `WORKING` antes da pausa ou conclusão.
- [ ] **[Validador 25]** O artifact `reserva` informa `sala-porao` e `politica: "2026-11-01"`.
- [ ] Verificar que a versão usada no artifact vem da leitura de `politica://uso` por F06.
- [ ] **[Validador 26]** `GetTask` retorna o mesmo `id`, um `contextId` preenchido e estado `TASK_STATE_COMPLETED`.
- [ ] Com `A2A-Version: 1.0`, conferir a Task em `result.task` na resposta de `SendMessage` e em `result` na de `GetTask`. A consulta mantém `id`, `contextId` e, na conclusão, o mesmo artifact com o ID da reserva. Repetir sem o header para validar a compatibilidade com o starter.
- [ ] Versão explícita sem suporte recebe `-32009`. Task desconhecida recebe `-32001` em ambos os métodos.
- [ ] **[Validador 31]** `SendMessage` contra a Task concluída recebe erro JSON-RPC.
- [ ] Repetir para `CANCELED` e `FAILED` e conferir que estado e histórico das Tasks terminais permanecem inalterados.
- [ ] **[Validador 35]** `sala-delorean` resulta em `TASK_STATE_FAILED` com `Sala inexistente: sala-delorean` em `status.message`.
- [ ] `GetTask` confirma a mensagem exata da tool no histórico da Task com falha.
- [ ] Simular indisponibilidade, HTTP 5xx e timeout do MCP na chamada inicial e na retomada. Antes dos 30 segundos do cliente, a Task deve estar em `FAILED`, consultável por `GetTask`, sem segredo exposto, pausa pendente ou repetição automática da escrita.

### F08. A Ponte: Costura MRTR com `TASK_STATE_INPUT_REQUIRED`
- [ ] **[Validador 27]** `SendMessage` pedindo sala ocupada (`sala-garagem`, `14:00`–`15:00`, `Marty`) pausa a Task em `TASK_STATE_INPUT_REQUIRED`
- [ ] **[Validador 28]** A mensagem contém `alternativas: sala-fusca, sala-mirante`.
- [ ] **[Validador 29]** `escolha=sala-aquario` mantém a Task em `TASK_STATE_INPUT_REQUIRED`.
- [ ] Comparar o texto integral antes e depois da escolha inválida com `alternativas: sala-fusca, sala-mirante`, sem prefixo ou sufixo. Verificar que não houve nova chamada MCP e que o token permanece disponível para a escolha válida.
- [ ] **[Validador 30]** Continuação com `escolha=sala-fusca` conclui a Task em `TASK_STATE_COMPLETED` com `sala-fusca` no primeiro artifact.
- [ ] **[Validador 32]** `escolha=recusar` termina a Task em `TASK_STATE_CANCELED`.
- [ ] Conferir o envio de `action: "decline"` ao MCP e a ausência de uma nova reserva.
- [ ] **[Validador 33]** As duas Tasks passam por `INPUT_REQUIRED` e `COMPLETED` com IDs de reserva e horários de início distintos.
- [ ] Conferir por Task, na continuação e em `GetTask`, que A (Fusca, Lorraine) reservou Mirante das 16h às 17h e B (Garagem, George) reservou Mirante das 14h às 15h em 03/11/2026. Conferir IDs de Task e reserva, sala, responsável, início e fim. Trocar os artifacts entre A e B deve falhar no teste.
- [ ] **[Validador 34]** O prefixo de 40 caracteres do token da verificação 13 não aparece nas respostas dos POSTs A2A coletadas antes da verificação 34.
- [ ] Com um cliente MCP simulado, usar tokens sintéticos distintos por Task. Procurar a chave `requestState` e os valores dos tokens em todo o JSON público do card, `SendMessage`, `GetTask` e erros, incluindo `status`, `history` e `artifacts`. Qualquer ocorrência reprova o teste.
- [ ] **[Validador 36]** O agente é determinístico: enviar o mesmo pedido em conflito duas vezes produz mensagens de pausa idênticas byte a byte começando com `alternativas:`
- [ ] Com a agenda inicial, pausar um pedido da Garagem das 14h às 15h de 03/11/2026, ocupar Fusca no mesmo intervalo por outro pedido e então escolher Fusca na Task original. Em erro da tool, conferir `FAILED`, mensagem e descarte da pausa. Se houver nova elicitação, conferir a mesma Task pausada apenas com Mirante, substituição do estado privado e uso da nova chave e token na próxima escolha. Nenhuma troca automática de sala é permitida.
- [ ] Na retomada com token expirado, confirmar `-32602` no MCP, `FAILED` no A2A, descarte da pausa e ausência de nova reserva ou vazamento.

### F09. Conformidade End-to-End e Documentação de Entrega
- [ ] `python3 validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301` (executado com Python 3.10+ e os dois processos recém-iniciados) passa nas 36 verificações (`36 passaram, 0 falharam`) com código de saída `0`
- [ ] Executar os 13 passos em clone limpo conforme F09, restaurando a agenda antes dos passos 7 e 9 e reiniciando apenas o MCP entre as rodadas do passo 12. Conferir logs e resultados dos testes complementares da seção 9.
- [ ] O link público do fork permite clonar a `main` com a entrega completa. A estrutura original está preservada e a comparação com o commit do starter e a inspeção da árvore de trabalho de F09 não apontam alterações em `dados/`, `validador/` ou `exemplos/`.
- [ ] `README.md` contém as quatro seções obrigatórias (Como rodar, Onde a ponte acontece, Decisões técnicas e Saída do validador com o bloco de saída 36/36) e nenhum valor real de `REQUEST_STATE_SECRET`

### Cross-Feature Integration
- [ ] **F01 → F02:** A porta MCP (`7301`) e o logger em `stderr` configurados em F01 são utilizados pelo transporte Streamable HTTP em F02 para atender `POST /mcp` e registrar método, `id` e `traceparent`
- [ ] **F01 + F02 → F03:** O catálogo de 5 salas, as 2 reservas iniciais e `dados/politica-de-uso.md` carregados em F01 são expostos pelo transporte stateless de F02 através de `listar_salas`, `consultar_disponibilidade` e `politica://uso` em F03
- [ ] **F01 + F02 + F03 → F04:** A tool `reservar_sala` (F04), registrada no transporte de F02, reutiliza o validador de política/conflitos de F03 e muta o estado em memória de reservas de F01 tornando novas reservas imediatamente visíveis em `consultar_disponibilidade`
- [ ] **F01 + F02 + F04 → F05:** Quando `reservar_sala` (F04) detecta conflito, F05 consulta `clientCapabilities` fornecidas por F02, calcula alternativas sobre o catálogo/reservas de F01 e protege `requestState` com `REQUEST_STATE_SECRET` de F01, persistindo a reserva escolhida via F04 no retry
- [ ] **F01 + F03 + F05 → F06:** O agente host MCP (F06) conecta na `MCP_URL` de F01 via HTTP, executa `tools/list` e `resources/read` (`politica://uso`) servidos por F03 antes do primeiro `tools/call`, e consome tanto `complete` quanto `input_required`/retry de F05
- [ ] **F01 + F06 → F07:** O servidor A2A na porta `7300` (F07, configurada em F01) aciona o cliente MCP (F06) propagando `traceparent` em `SendMessage`, gera o artifact `reserva` com a versão `politica` lida de `politica://uso` por F06 e converte `isError: true` de F06 em `TASK_STATE_FAILED`
- [ ] **F06 + F07 → F08** — A ponte preserva a identidade da Task e a opacidade do token em cada rodada. O retry usa ID novo e trata confirmação, recusa, nova pausa ou falha segundo F08.
- [ ] **F05 + F08 → F09** — Em teste complementar pelo A2A, pausar uma Task, reiniciar apenas o MCP com a mesma chave, retomar antes da expiração e confirmar por `GetTask` o artifact da alternativa escolhida.
