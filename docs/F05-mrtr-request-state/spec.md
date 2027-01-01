# Ciclo MRTR stateless e proteção criptográfica de `requestState`

## 1. Escopo técnico

A quinta onda do [PRD](../PRD.md) (§§6–9) completa a ferramenta `reservar_sala` quando a sala pedida está ocupada, implementando o padrão [MRTR](../../MRTR.md) sem sessão sobre Streamable HTTP. Consome de [F01](../F01-fundacao-e-dados/spec.md) a chave decodificada de `REQUEST_STATE_SECRET`, o catálogo de salas e a agenda em memória; de [F02](../F02-transporte-mcp/spec.md) o transporte `/mcp`, o `Server` do SDK e o contexto por requisição (`clientCapabilities` e `traceparent`); e de [F04](../F04-reserva-caminho-livre/spec.md) a criação de reserva em memória (`criar_reserva`) e o gancho de conflito (`ao_conflitar`) em `reservar_sala`.

Fornece a F06 o contrato completo de `reservar_sala` com `resultType: "input_required"`, elicitação em modo formulário, token `requestState` opaco protegido e retomada por `inputResponses`, e fornece a F09 a política ativa de proteção, TTL e resiliência ao reinício do servidor MCP. Permanecem fora de escopo o agente A2A, a persistência em disco da agenda, controle de concorrência, autenticação/OAuth, sessões, streaming e LLM. Manter intactos `dados/`, `validador/` e `exemplos/`.

## 2. Arquitetura

```mermaid
flowchart LR
    H["POST /mcp"] --> T["transporte.py (ASGI + Server)"]
    T --> B["RequestStateBoundary (AES-GCM, TTL 900s)"]
    B --> R["reservar_sala em reservas.py"]
    R -->|"Round 2 (token/inputResponses)"| M2["ao_retomar em mrtr.py"]
    R -->|"Round 1 livre"| G["criar_reserva em reservas.py"]
    R -->|"Round 1 conflito"| M1["ao_conflitar em mrtr.py"]
    M1 -->|"Sem alternativas"| E1["complete isError: true"]
    M1 -->|"Sem elicitation.form"| E2["MCPError -32021 (HTTP 400)"]
    M1 -->|"Com alternativas"| I["InputRequiredResult -> B sela"]
    M2 -->|"decline / cancel"| C["complete reservado: false"]
    M2 -->|"accept livre"| G
    M2 -->|"accept ocupado"| E3["complete isError: true"]
```

O `RequestStateBoundary` do SDK `mcp==2.0.0` é anexado a `Server.middleware` na criação do aplicativo em `servidor-mcp/transporte.py`, operando de forma transparente na borda entre o transporte HTTP e o registro de ferramentas. Na saída da Rodada 1, intercepta `InputRequiredResult` e sela o estado textual em `requestState` com AES-256-GCM, TTL de 900 s, `audience` fixa (`"central-de-salas"`) e vínculo criptográfico ao método, nome da ferramenta e digest canônico dos argumentos. Na entrada da Rodada 2, verifica e dessela o token *fail-closed* antes de acionar `on_call_tool`, rejeitando tokens adulterados, expirados ou com argumentos/ferramenta divergentes com erro JSON-RPC `-32602` e HTTP `400`.

Em `servidor-mcp/reservas.py`, o desvio de retomada ocorre **antes** de verificar conflito da sala originalmente pedida, garantindo que uma retomada após reinício do servidor MCP sempre honre o estado selado (mesmo que a sala original tenha voltado a ficar livre na agenda recarregada) e recuse `inputResponses` desacompanhados de `requestState`. A composição em `servidor-mcp/servidor.py` conecta os callbacks de `servidor-mcp/mrtr.py` a `registrar_reservas`.

## 3. Decisões e premissas

**Tecnologia primária** — Python 3.10+, `uv`, SDK oficial `mcp==2.0.0` (revisão `2026-07-28`, incluindo `mcp.server.request_state.RequestStateSecurity` e `RequestStateBoundary`), `pydantic==2.14.4`, módulos locais tipados e `unittest`. Nenhuma dependência nova é necessária em `servidor-mcp/pyproject.toml`.

| Decisão | Escolha | Alternativa considerada | Consequência |
|---|---|---|---|
| Proteção de `requestState` | Anexar `RequestStateBoundary` a `Server.middleware` em `transporte.py` com `RequestStateSecurity(keys=[config.chave], ttl=900.0, audience="central-de-salas")` | Implementar criptografia/HMAC manual em `mrtr.py` ou migrar todo o servidor de `Server` para `MCPServer` | Reutiliza a proteção AEAD (AES-256-GCM + HKDF-SHA256) e o binding canônico oficiais do SDK v2 sem quebrar a arquitetura de `Registro` de F02–F04; sobrescreve explicitamente o TTL padrão do SDK (`600.0` s) para `900.0` s e mantém compatibilidade com reinício do processo. |
| Separação de módulo | Criar `servidor-mcp/mrtr.py` para cálculo de alternativas, verificação de capability, construção da elicitação e retomada, conectado a `reservas.py` | Expandir `reservas.py` com toda a lógica MRTR | Mantém `reservas.py` focado no contrato de gravação e despacho de `reservar_sala` e preserva os testes isolados de F04 sobre `ao_conflitar` sem acoplamento circular. |
| Schema para 1 alternativa | Usar `enum` uniformemente em `requestedSchema.properties.sala` para 1, 2 ou 3 alternativas | Emitir `const` para 1 alternativa e `enum` para 2+ | É JSON Schema válido, aceito pelo [validador](../../validador/validar.py) e pelo PRD §6, simplifica o consumo determinístico em F06 e evita bifurcação desnecessária no schema. |
| Alternativa ocupada na retomada | Retornar `complete` com `isError: true` informando que a sala escolhida deixou de estar disponível, sem gravar nem substituir a escolha | Emitir automaticamente nova rodada `input_required` com as alternativas restantes | Atende à regra primária do PRD §6/§9 de forma simples, determinística e sem risco de loops de rodadas, preservando a reserva concorrente existente; F08 continuará preparado para ambos os desfechos. |

Premissas adotadas em Auto-Accept para detalhes abertos no PRD

- Usar a chave constante `"escolha_de_sala"` em `inputRequests` e a mensagem determinística `"A sala pedida esta ocupada nesse intervalo. Escolha uma alternativa."` (alinhada ao [exemplo 03](../../exemplos/wire/03-tools-call-conflito-input-required.json)), evitando dependência de `__main__` e garantindo estabilidade entre importações e reinícios.
- Manter o parâmetro `bind_principal` padrão (`authenticated_principal`) em `RequestStateSecurity`, verificado no SDK instalado como retorno `None` em transporte HTTP sem autenticação; assim o token não depende de sessão nem de credenciais e sobrevive ao reinício com a mesma chave e `audience`.
- Em conflito sem alternativas disponíveis, devolver imediatamente `complete` com `isError: true` e `Sem alternativas disponiveis no intervalo`, sem exigir capability `elicitation.form` do cliente (pois nenhuma elicitação será emitida).
- Rejeitar com `-32602` (HTTP `400`) qualquer tentativa de retomada com `inputResponses` sem `requestState`, `requestState` sem `inputResponses`, chave ausente/extra em `inputResponses`, ação sem `content.sala` em `accept` ou sala escolhida fora das alternativas seladas.
- Confirmado no SDK `mcp==2.0.0` instalado que `ERROR_CODE_HTTP_STATUS` em `mcp.shared.inbound` já traduz `MCPError` com `-32021` (`MISSING_REQUIRED_CLIENT_CAPABILITY`) e `-32602` (`INVALID_PARAMS`) para HTTP `400` preservando `error.data`; não é necessário interceptar respostas de erro no wrapper ASGI de `transporte.py`.
- Atualizar `Processo.test_processo_reserva` em `servidor-mcp/tests/test_reservas.py` para refletir que o processo real de `servidor.py` agora executa F05 em conflitos (e não mais o fallback temporário `Reserva ainda indisponivel`), mantendo intactos os testes unitários do fallback e do gancho de F04.

## 4. Componentes

| Caminho | Mudança | Responsabilidade |
|---|---|---|
| `servidor-mcp/mrtr.py` | Criar | Calcular alternativas ordenadas (máximo 3), validar capability `elicitation.form`, construir `InputRequiredResult` e payload interno selável, e processar a retomada (`accept`, `decline`, `cancel`, revalidação de agenda e erros *fail-closed*). |
| `servidor-mcp/transporte.py` | Alterar | Exigir `chave` em `Configuracao`, aceitar `seguranca` opcional em `criar_app` e anexar `RequestStateBoundary` com `RequestStateSecurity(keys=[config.chave], ttl=900.0, audience="central-de-salas")` a `Server.middleware`. |
| `servidor-mcp/reservas.py` | Alterar | Aceitar callback opcional `ao_retomar` em `registrar_reservas` e desviar chamadas com `request_state` ou `input_responses` para a retomada antes da verificação de conflito da sala original. |
| `servidor-mcp/servidor.py` | Alterar | Conectar os callbacks de `mrtr.py` (`ao_conflitar` e `ao_retomar`) ao registro de reservas em `main()`. |
| `servidor-mcp/dominio.py`, `servidor-mcp/consultas.py` | Reutilizar | Fornecer `Dados`, `ReservaOut`, `ReservarSala`, `validar_intervalo`, `buscar_conflitos`, `resposta_sucesso` e `resposta_falha`. |
| `servidor-mcp/tests/test_mrtr.py` | Criar | Cobrir unidade (alternativas, capabilities, payload selado), integração HTTP/SDK (Validador 13–20, TTL 900 s, adulterações, `cancel`, alternativa única, ocupação concorrente) e processo real com reinício preservando a chave. |
| `servidor-mcp/tests/test_transporte.py` | Alterar | Permitir passagem opcional de `chave` em `servidor_http` para testes de reinício do processo MCP com a mesma `REQUEST_STATE_SECRET`, preservando retrocompatibilidade. |
| `servidor-mcp/tests/test_reservas.py` | Alterar | Ajustar `Processo.test_processo_reserva` para o comportamento ativo de F05 em conflito no processo real, mantendo inalterados os testes isolados de F04. |

## 5. Contratos e erros

Usar `POST /mcp` sem autenticação, com `_meta` (`protocolVersion` e `clientCapabilities`), cabeçalhos espelhados (`MCP-Protocol-Version`, `Mcp-Method: tools/call`, `Mcp-Name: reservar_sala`) e novo `id` JSON-RPC a cada rodada.

**Rodada 1 — Conflito com alternativas e `elicitation.form` (HTTP 200)**

Quando `reservar_sala` detecta conflito na sala solicitada, existem alternativas livres compatíveis e o cliente declarou `{"elicitation": {"form": {}}}` ou `{"elicitation": {}}` em `_meta["io.modelcontextprotocol/clientCapabilities"]`, devolver `InputRequiredResult`:

| Campo de `result` | Tipo | Descrição |
|---|---|---|
| `resultType` | `string` | Literal `"input_required"`. |
| `inputRequests` | `object` | Contém exatamente 1 chave (`"escolha_de_sala"`), com `method: "elicitation/create"` e `params` em modo `"form"`. |
| `inputRequests.*.params.mode` | `string` | Literal `"form"`. |
| `inputRequests.*.params.message` | `string` | `"A sala pedida esta ocupada nesse intervalo. Escolha uma alternativa."` |
| `inputRequests.*.params.requestedSchema` | `object` | Schema plano (`type: "object"`, `required: ["sala"]`) com `properties.sala` (`type: "string"`, `enum` com 1 a 3 IDs ordenados). |
| `requestState` | `string` | Token opaco prefixado por `v1.` selado pelo `RequestStateBoundary` (AES-256-GCM, TTL 900 s). |

Exemplo de `result` na Rodada 1 (conforme [exemplo 03](../../exemplos/wire/03-tools-call-conflito-input-required.json), conflito em `sala-garagem` 14h–15h):

```json
{"resultType":"input_required","inputRequests":{"escolha_de_sala":{"method":"elicitation/create","params":{"mode":"form","message":"A sala pedida esta ocupada nesse intervalo. Escolha uma alternativa.","requestedSchema":{"type":"object","required":["sala"],"properties":{"sala":{"type":"string","title":"Sala","description":"Sala alternativa escolhida","enum":["sala-fusca","sala-mirante"]}}}}}},"requestState":"v1.<token-aead-opaco>"}
```

**Rodada 2 — Retry com `inputResponses` e `requestState`**

| Campo de `params` | Tipo | Obrigatório | Validação | Descrição |
|---|---|---|---|---|
| `name` | `string` | Sim | `"reservar_sala"` | Igual ao da Rodada 1 (vinculado no token). |
| `arguments` | `object` | Sim | Idêntico aos argumentos selados da Rodada 1 | `sala` original, `inicio`, `fim` e `responsavel`. |
| `inputResponses` | `object` | Sim | Mapa com exatamente a chave emitida na Rodada 1 e `ElicitResult` (`action` em `"accept"`, `"decline"`, `"cancel"`) | Resposta do cliente à elicitação. |
| `requestState` | `string` | Sim | Token íntegro, não expirado (TTL 900 s), mesmo `audience` e mesmo vínculo de pedido | Token opaco ecoado sem alteração. |

Exemplo de `params` de retomada aceitando alternativa (conforme [exemplo 04](../../exemplos/wire/04-tools-call-retry.json)):

```json
{"name":"reservar_sala","arguments":{"sala":"sala-garagem","inicio":"2026-11-03T14:00:00-03:00","fim":"2026-11-03T15:00:00-03:00","responsavel":"Marty"},"inputResponses":{"escolha_de_sala":{"action":"accept","content":{"sala":"sala-fusca"}}},"requestState":"v1.<token-aead-opaco>"}
```

- **Resposta em `action: "accept"` com alternativa livre (HTTP 200):** `CallToolResult` com `resultType: "complete"`, `isError: false`, `structuredContent` conforme `ReservaOut` (`reservado: true`, `sala: "<alternativa>"`, `politica: dados.versao`, `motivo: null`) e texto JSON idêntico em `content[0].text`.
- **Resposta em `action: "decline"` ou `"cancel"` (HTTP 200):** `CallToolResult` com `resultType: "complete"`, `isError: false`, sem criar reserva, conforme [exemplo 11](../../exemplos/wire/11-tools-call-retry-recusa.json):

```json
{"resultType":"complete","isError":false,"structuredContent":{"reserva":null,"reservado":false,"sala":null,"inicio":null,"fim":null,"responsavel":null,"politica":null,"motivo":"recusado"},"content":[{"type":"text","text":"{\"reserva\":null,\"reservado\":false,\"sala\":null,\"inicio\":null,\"fim\":null,\"responsavel\":null,\"politica\":null,\"motivo\":\"recusado\"}"}]}
```

**Tratamento de erros**

| Condição | HTTP | Resposta MCP |
|---|---|---|
| Conflito sem alternativas com capacidade suficiente (Validador 20) | 200 | `complete`, `isError: true`, texto exato `Sem alternativas disponiveis no intervalo`, sem `structuredContent`, `inputRequests` nem `requestState`. |
| Conflito com alternativas e cliente sem `elicitation.form` — `{}` ou apenas `{"elicitation": {"url": {}}}` (Validador 15, [exemplo 06](../../exemplos/wire/06-erro-32021-sem-elicitation.json)) | 400 | Erro JSON-RPC `-32021` com `data: {"requiredCapabilities": {"elicitation": {"form": {}}}}`. |
| `requestState` adulterado, malformado, não string ou expirado após 900 s (Validador 17) | 400 | Erro JSON-RPC `-32602` (`Invalid or expired requestState`), sem mutação da agenda. |
| `requestState` apresentado com `arguments` adulterados, outra tool ou `audience` divergente (Validador 18) | 400 | Erro JSON-RPC `-32602` (`Invalid or expired requestState`), sem mutação da agenda; nunca `-32603`. |
| `inputResponses` sem `requestState`, `requestState` sem `inputResponses`, chave ausente/divergente/extra em `inputResponses` ou `content.sala` ausente/fora das alternativas seladas | 400 | Erro JSON-RPC `-32602`, sem mutação da agenda. |
| Alternativa escolhida ficou ocupada antes da retomada | 200 | `complete`, `isError: true`, texto `Sala escolhida indisponivel: <sala> deixou de estar disponivel no intervalo`, preservando a reserva existente e sem gravar outra. |

## 6. Estado selado e regras de domínio

**Cálculo determinístico de alternativas**

- Em `calcular_alternativas(dados, sala_pedida, inicio, fim)`: localizar a capacidade da `sala_pedida` em `dados.salas`, selecionar salas com `id != sala_pedida`, `capacidade >= capacidade_da_sala_pedida` e `buscar_conflitos(dados, id, inicio, fim) == []`, ordenar pela chave `(capacidade, id)` crescente e limitar às 3 primeiras entradas.
- Com a agenda inicial de `dados/`: conflito em `sala-garagem` (cap. 12) às `14:00–15:00` produz `["sala-fusca", "sala-mirante"]`; conflito em `sala-fusca` (cap. 12) às `16:00–17:00` produz `["sala-garagem", "sala-mirante"]`; conflito em `sala-aquario` (cap. 4) em horário livre das demais produz `["sala-porao", "sala-fusca", "sala-garagem"]` (limite de 3, desempate alfabético entre `sala-fusca` e `sala-garagem`, ambos cap. 12); conflito em `sala-mirante` (cap. 20) produz `[]`.

**Estrutura e ciclo de vida do `requestState`**

| Camada | Campos vinculados | Proteção e garantia |
|---|---|---|
| Envelope externo (`RequestStateBoundary`) | `v` (`1`), `iat`, `exp` (`iat + 900.0`), `m` (`"tools/call"`), `t` (`"reservar_sala"`), `a` (digest SHA-256 dos `arguments` canônicos), `aud` (`"central-de-salas"`), `s` (payload interno) | Cifrado e autenticado com AES-256-GCM + HKDF-SHA256 derivado de `config.chave`; prefixo `v1.`; validação *fail-closed* antes do handler. |
| Payload interno (`s`, JSON compacto) | `tool` (`"reservar_sala"`), `chave` (`"escolha_de_sala"`), `argumentos` (`sala`, `inicio`, `fim`, `responsavel`), `alternativas` (lista ordenada de IDs) | Reconstrução completa da rodada sem nenhum estado MRTR em memória do servidor. |

**Resiliência ao reinício e revalidação de agenda**

- O servidor MCP não armazena estado de conversas MRTR em memória; mantém em memória apenas a agenda (`Dados.reservas`).
- Ao reiniciar o processo com a mesma `REQUEST_STATE_SECRET` e a mesma identidade `"central-de-salas"`, o `RequestStateBoundary` deriva o mesmo material de chave/identificador e valida tokens ainda dentro do TTL de 900 s.
- No retry com `action: "accept"`, o servidor sempre reconsulta `buscar_conflitos` na agenda corrente imediatamente antes de invocar `criar_reserva` (F04), usando `sala_escolhida` junto com `inicio`, `fim` e `responsavel` selados, sem jamais gravar sobre uma reserva já existente.
- Nenhum log em `stderr` emite `requestState`, `inputResponses`, `arguments` ou `chave`.

## 7. Estratégia de testes

Em `servidor-mcp/`, executar `uv sync --locked` e `uv run --locked python -m unittest discover -s tests -v`. Os [casos de teste](tests.md) cobrem 100% dos critérios de aceite de F05 (incluindo as verificações 13–20 de [validar.py](../../validador/validar.py)), a integração F01 + F02 + F04 → F05 e o preparo para F06 e F09.

| Arquivo | Funções de teste | Objetivo |
|---|---|---|
| `servidor-mcp/tests/test_mrtr.py` | `test_calcular_alternativas`, `test_suporta_elicitation_form`, `test_seguranca_ttl_e_identidade` | Validar em unidade ordenação por `(capacidade, id)`, limite de 3, alternativa única, lista vazia, matriz completa de `clientCapabilities` e configuração explícita de `RequestStateSecurity` (`ttl=900.0`, `audience="central-de-salas"`). |
| `servidor-mcp/tests/test_mrtr.py` | `test_conflito_input_required`, `test_alternativa_unica_e_limite_tres`, `test_capacidade_elicitation`, `test_retry_accept_conclui_reserva`, `test_token_adulterado_e_expirado`, `test_argumentos_e_tool_adulterados`, `test_retry_recusa_e_cancelamento`, `test_conflito_sem_alternativas`, `test_retry_entradas_invalidas`, `test_alternativa_ocupada_na_retomada`, `test_retomada_sala_original_livre`, `test_processo_mrtr_e_reinicio` | Exercitar via `ClienteMCP` e subprocesso real os cenários 13–20 do validador, expiração após 900 s, rejeição `-32602` sem gravação, `decline` e `cancel`, conflito concorrente antes da retomada, reinício do processo MCP com mesma chave e não exposição de segredo/token no `stderr`. |
| `servidor-mcp/tests/test_reservas.py` | `test_processo_reserva` | Confirmar no processo real o novo comportamento de conflito ativo por F05, preservando intactos os testes isolados de F04. |
