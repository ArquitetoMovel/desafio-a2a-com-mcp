# Ferramenta de reserva de sala no caminho livre

## 1. Escopo técnico

A quarta onda do [PRD](../PRD.md) (§§6–9) ativa a gravação em memória da ferramenta `reservar_sala` quando a sala pedida está livre e dentro da política. Consome o estado em memória, a sequência de IDs e a versão da política de [F01](../F01-fundacao-e-dados/spec.md), o despacho stateless `/mcp` e o registro de [F02](../F02-transporte-mcp/spec.md), e os modelos, a validação de política e a busca de conflitos de [F03](../F03-consultas-e-politica/spec.md).

Fornece a F05 a criação e persistência em memória da reserva e o ponto explícito de tratamento de conflito em `reservar_sala`. O ciclo [MRTR](../../MRTR.md) — cálculo de alternativas, verificação de `elicitation.form`, elicitação e proteção de `requestState` — entra em F05. Até lá, conflitos continuam recusados sem mutação. Permanecem fora o agente, persistência em disco, controle de concorrência, autenticação, sessões e streaming. Manter intactos `dados/`, `validador/` e `exemplos/`.

## 2. Arquitetura

```mermaid
flowchart LR
    S["servidor.py"] --> D["Dados de F01"]
    S --> C["registrar_consultas"]
    S --> V["registrar_reservas"]
    C --> R["Registro de F02"]
    V --> R
    H["POST /mcp"] --> R
    R --> O["reservar_sala em reservas.py"]
    O --> P["validar_intervalo e buscar_conflitos de F03"]
    O -->|Livre| G["criar_reserva em Dados"]
    O -->|Conflito| M["ao_conflitar (gancho F05)"]
```

Em `main()`, manter a instância única de `Dados` e registrá-la primeiro em `registrar_consultas(registro, dados)` e em seguida em `registrar_reservas(registro, dados)`, antes de `criar_app`. A separação em `servidor-mcp/reservas.py` isola o caminho de escrita e preserva a ordem de anúncio em `tools/list` (`listar_salas`, `consultar_disponibilidade`, `reservar_sala`).

## 3. Decisões e premissas

**Tecnologia primária** — Python 3.10+, `uv`, SDK oficial `mcp==2.0.0` (revisão `2026-07-28`), `pydantic==2.14.4`, módulos locais tipados e `unittest`. Reutilizar o transporte HTTP stateless e o log JSON em `stderr` de F02 sem adicionar dependências ao `pyproject.toml`.

| Decisão | Escolha | Alternativa considerada | Consequência |
|---|---|---|---|
| Separação de módulo | Criar `servidor-mcp/reservas.py` consumindo modelos e validações de `consultas.py` | Expandir `consultas.py` com escrita e depois MRTR | Mantém consultas somente leitura e isola a evolução de F04 e F05 sem duplicar schemas nem quebrar o registro. |
| Formatação de horários | Preservar `inicio` e `fim` textuais originais após validar no fuso `-03:00` | Reformatar sempre para ISO local `-03:00` | Mantém fidelidade ao [exemplo 02](../../exemplos/wire/02-tools-call-livre.json) e consistência com `ConflitoOut` em F03; a comparação de sobreposição continua convertendo instantes via F03. |
| Extensão para F05 | Injetar callback `ao_conflitar` em `registrar_reservas` com fallback temporário de F04 | Lançar exceção ou acoplar condicional fixa no callback | Deixa explícita a fronteira de conflito para F05 sem alterar `tools/list` nem gerar código morto no caminho livre. |

Premissas adotadas em Auto-Accept para detalhes abertos no PRD

- Preservar `ReservarSala` e `ReservaOut` sem alterar seus JSON Schemas gerados, garantindo igualdade exata com o [exemplo 01](../../exemplos/wire/01-tools-list.json).
- Rejeitar `responsavel` vazio ou composto apenas por espaços com erro JSON-RPC `-32602` na validação de argumentos, preservando o valor textual recebido quando não vazio.
- Enquanto F05 não entra, manter em conflito a resposta `complete` com `isError: true` e texto `Reserva ainda indisponivel`, sem emitir elicitação, sem alterar `Dados.reservas` e sem avançar `Dados.proximo_id()`.
- Em `servidor-mcp/tests/test_consultas.py`, atualizar o antigo TC13 (`test_reserva_indisponivel`) para cobrir apenas a recusa temporária em conflito sem mutação, delegando o caminho livre e a integração de escrita (TC15 de F03) à nova suíte de reservas.

## 4. Componentes

| Caminho | Mudança | Responsabilidade |
|---|---|---|
| `servidor-mcp/reservas.py` | Criar | Criação em memória (`criar_reserva`), definição do gancho de conflito, handler padrão temporário de F04 e registro do callback de `reservar_sala`. |
| `servidor-mcp/consultas.py` | Alterar | Expor os auxiliares compartilhados de resposta MCP (`resposta_sucesso`, `resposta_falha`) e remover o desvio temporário de `reservar_sala` de `registrar_consultas`. |
| `servidor-mcp/servidor.py` | Alterar | Chamar `registrar_reservas(registro, dados)` após `registrar_consultas(registro, dados)` em `main()`. |
| `servidor-mcp/dominio.py`, `servidor-mcp/transporte.py` | Reutilizar | Fornecer `Dados` (`salas`, `reservas`, `versao`, `proximo_id`), `Registro` e despacho HTTP stateless. |
| `servidor-mcp/tests/test_reservas.py` | Criar | Cobrir domínio de criação, gancho para F05, caminho livre, erros de política, argumentos inválidos, visibilidade imediata e processo real. |
| `servidor-mcp/tests/test_consultas.py` | Alterar | Registrar `registrar_reservas` na fixture de `Consultas` e substituir o antigo TC13 para validar conflito sem mutação. |

## 5. Contratos e erros

Usar `POST /mcp` sem autenticação, com `_meta` (`protocolVersion` e `clientCapabilities`), cabeçalhos espelhados (`MCP-Protocol-Version`, `Mcp-Method: tools/call`, `Mcp-Name: reservar_sala`) e IDs JSON-RPC validados por F02.

**Operação `tools/call` — `reservar_sala`**

| Campo de `params.arguments` | Tipo | Obrigatório | Validação | Descrição |
|---|---|---|---|---|
| `sala` | `string` | Sim | ID exato em `dados/salas.json` | Identificador da sala desejada. |
| `inicio` | `string` | Sim | ISO-8601 com offset válido, janela `08:00`–`20:00` (`-03:00`) | Início do intervalo. |
| `fim` | `string` | Sim | ISO-8601 com offset válido, `fim > inicio`, mesma data local, duração `<= 2h` | Fim do intervalo. |
| `responsavel` | `string` | Sim | String não vazia após remoção de espaços | Nome do responsável pela reserva. |

Exemplo de `params.arguments` (conforme [exemplo 02](../../exemplos/wire/02-tools-call-livre.json))

```json
{"sala":"sala-aquario","inicio":"2026-11-03T09:00:00-03:00","fim":"2026-11-03T10:00:00-03:00","responsavel":"Doc"}
```

**Resposta de sucesso (HTTP 200, sala livre)**

Devolver `CallToolResult` com `resultType: "complete"`, `isError: false`, `structuredContent` aderente a `ReservaOut` e um único bloco `content` de tipo `"text"` contendo o mesmo JSON serializado (`json.loads(text) == structuredContent`).

| Campo de `structuredContent` | Tipo | Descrição |
|---|---|---|
| `reserva` | `string` | ID sequencial gerado por `Dados.proximo_id()` (`res-NNNN`, zero-padded com no mínimo 4 dígitos). |
| `reservado` | `boolean` | Sempre `true` na confirmação. |
| `sala` | `string` | ID da sala reservada. |
| `inicio` | `string` | Valor textual `inicio` recebido na chamada. |
| `fim` | `string` | Valor textual `fim` recebido na chamada. |
| `responsavel` | `string` | Nome do responsável recebido na chamada. |
| `politica` | `string` | Versão dinâmica lida de `Dados.versao` (`"2026-11-01"` na base original). |
| `motivo` | `null` | Sempre `null` quando a reserva é confirmada. |

Exemplo de `result` confirmado

```json
{"resultType":"complete","isError":false,"structuredContent":{"reserva":"res-0003","reservado":true,"sala":"sala-aquario","inicio":"2026-11-03T09:00:00-03:00","fim":"2026-11-03T10:00:00-03:00","responsavel":"Doc","politica":"2026-11-01","motivo":null},"content":[{"type":"text","text":"{\"reserva\":\"res-0003\",\"reservado\":true,\"sala\":\"sala-aquario\",\"inicio\":\"2026-11-03T09:00:00-03:00\",\"fim\":\"2026-11-03T10:00:00-03:00\",\"responsavel\":\"Doc\",\"politica\":\"2026-11-01\",\"motivo\":null}"}]}
```

**Tratamento de erros**

Executar a validação de campos/tipos e `responsavel` não vazio antes da política; em seguida aplicar `validar_intervalo` de F03 na mesma ordem (existência da sala, conversão ISO, inversão/vazio, janela, duração) e só então `buscar_conflitos`. Nenhum caminho de erro consome ID ou altera `Dados.reservas`.

| Condição | HTTP | Resposta MCP |
|---|---|---|
| Argumento obrigatório ausente, tipo inválido, `responsavel` vazio/em branco ou timestamp malformado/sem offset/fora de faixa | 400 | Erro JSON-RPC `-32602` via `MCPError`, sem `result`. |
| Sala ausente em `dados/salas.json` (inclui Validador 09) | 200 | `complete`, `isError: true`, texto `Sala inexistente: <id informado>`, sem `structuredContent`. |
| `fim <= inicio` (invertido ou vazio) | 200 | `complete`, `isError: true`, texto `Intervalo invalido: fim deve ser posterior a inicio`. |
| Fora da janela `08:00`–`20:00` (`-03:00`) ou cruzando data operacional | 200 | `complete`, `isError: true`, texto `Fora da janela de uso: a politica permite reservas entre 08:00 e 20:00`. |
| Duração superior a 2 horas | 200 | `complete`, `isError: true`, texto `Duracao acima do limite: a politica permite no maximo 2 horas`. |
| Conflito de horário na sala pedida (comportamento temporário de F04) | 200 | `complete`, `isError: true`, texto `Reserva ainda indisponivel`, sem `inputRequests` nem `requestState`. |

## 6. Dados em memória e contrato para F05

**Mutação da agenda em memória**

- `criar_reserva(dados, sala, inicio, fim, responsavel) -> ReservaOut` obtém o identificador único via `dados.proximo_id()` (iniciando em `res-0003` na base original), acrescenta um dicionário com as chaves `id`, `sala`, `inicio`, `fim` e `responsavel` ao final de `dados.reservas` e devolve o modelo `ReservaOut` preenchido com `politica=dados.versao` e `motivo=None`.
- Como `consultar_disponibilidade` e `reservar_sala` compartilham a mesma instância de `Dados` no processo, toda reserva gravada fica imediatamente visível às chamadas subsequentes de ambas as ferramentas. Reiniciar o processo recarrega `dados/reservas.json` sem escrita em disco.
- Intervalos adjacentes (`inicio_pedido == fim_existente` ou `fim_pedido == inicio_existente`) e datas passadas dentro da janela de política permanecem válidos e reserváveis.

**Contrato `Provides` para F05**

- **Reuso da gravação no retry:** F05 invoca `criar_reserva(dados, sala_escolhida, inicio, fim, responsavel)` após validar o `requestState` e reconfirmar disponibilidade na agenda atual.
- **Gancho de conflito (`ao_conflitar`):** `registrar_reservas(registro, dados, ao_conflitar=None)` aceita um callback assíncrono com contrato `(ctx, params, pedido, inicio, fim, conflitos) -> CallToolResult | InputRequiredResult`, recebendo o `ServerRequestContext` de F02 (com `clientCapabilities` e `traceparent`), os `CallToolRequestParams` originais, o `ReservarSala` validado, os instantes convertidos em `-03:00` e os registros conflitantes encontrados por F03. Quando omitido, usa o handler padrão temporário de F04 (`Reserva ainda indisponivel`).

## 7. Estratégia de testes

Em `servidor-mcp/`, executar `uv sync --locked` e `uv run --locked python -m unittest discover -s tests -v`. Os [casos de teste](tests.md) cobrem os 4 critérios de aceite de F04 (incluindo a verificação 09 de [validar.py](../../validador/validar.py)), a integração F01 + F02 + F03 → F04 e o ponto de contrato para F05.

| Arquivo | Funções de teste | Objetivo |
|---|---|---|
| `servidor-mcp/tests/test_reservas.py` | `test_criar_reserva`, `test_gancho_conflito` | Validar em unidade a gravação em `Dados`, leitura dinâmica de `versao`, sequência de IDs e passagem completa de contexto ao gancho de F05. |
| `servidor-mcp/tests/test_reservas.py` | `test_reserva_livre`, `test_sequencia_e_visibilidade`, `test_bordas_e_adjacencias`, `test_sala_inexistente`, `test_erros_politica_reserva`, `test_argumentos_reserva`, `test_conflito_padrao_f04`, `test_processo_reserva` | Exercitar via `ClienteMCP` e subprocesso real o caminho livre (exemplo 02), visibilidade imediata em `consultar_disponibilidade` e `reservar_sala`, Validador 09, erros de política e argumentos, recusa temporária em conflito e restauração da agenda após reinício. |
| `servidor-mcp/tests/test_consultas.py` | `test_descoberta`, `test_erros_politica`, `test_conflito_indisponivel` | Confirmar manutenção dos schemas do exemplo 01 após a separação de `reservas.py` e substituir o antigo TC13 para refletir a escrita ativa em F04. |
