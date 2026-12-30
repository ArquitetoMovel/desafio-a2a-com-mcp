# Ferramentas de consulta e política de uso

## 1. Escopo técnico

A terceira onda do [PRD](../PRD.md) (§§6–9) expõe o catálogo, a agenda e a política de [F01](../F01-fundacao-e-dados/spec.md) pelo registro HTTP de [F02](../F02-transporte-mcp/spec.md). Entrega a F04 a validação e a busca de conflitos e a F06 a descoberta das três ferramentas e a leitura da política.

O contrato de `reservar_sala` já aparece em `tools/list`. A gravação começa em F04 e o [MRTR](../../MRTR.md) em F05. F03 não emite tokens, não consome IDs nem modifica a agenda. Permanecem fora o agente, autenticação, sessões, streaming e persistência.

## 2. Arquitetura

```mermaid
flowchart LR
    S["servidor.py"] --> D["Dados de F01"]
    S --> C["registrar_consultas"]
    C --> R["Registro de F02"]
    H["POST /mcp"] --> R
    R --> A["Callbacks de consultas.py"]
    A --> D
```

Em `main()`, passar a mesma instância de `Dados` recebida de `inicializar()` a `registrar_consultas(registro, dados)` antes de `criar_app`. Manter `Registro()` vazio por padrão para permitir testes isolados. Usar `registrar_tool` e `registrar_resource` com definições do SDK e callbacks assíncronos que recebem contexto e parâmetros da chamada.

## 3. Decisões e premissas

**Tecnologia primária** — Python 3.10+, `uv`, SDK oficial `mcp==2.0.0` (revisão `2026-07-28`), módulos locais tipados e `unittest`. Manter o log JSON em `stderr` e a validação HTTP por requisição de F02.

| Decisão | Escolha | Alternativa considerada | Consequência |
|---|---|---|---|
| Schemas | Modelos Pydantic com tipos estritos e títulos do exemplo 01 | Dicionários escritos à mão | A mesma definição descreve e valida os campos. Comparar os schemas gerados com o exemplo nos testes. |
| Relógio | Offset fixo `-03:00` da política | Fuso histórico do sistema | Datas passadas seguem a mesma janela. Normalizar `Z` para `+00:00` antes da leitura ISO no Python 3.10. |
| Transição para F04 | Recusar explicitamente a reserva válida enquanto a escrita estiver indisponível | Omitir a ferramenta | A descoberta fica completa sem confirmar uma operação inexistente. F04 substitui a recusa. |

Premissas para entradas não detalhadas pelo PRD — tratar campos obrigatórios ausentes, tipos impróprios e timestamps inválidos ou sem offset como parâmetros inválidos. Manter os campos extras permitidos pelos schemas sem efeito na operação. Aceitar `listar_salas` com argumentos omitidos ou `{}`.

## 4. Componentes

| Caminho | Mudança | Responsabilidade |
|---|---|---|
| `servidor-mcp/consultas.py` | Criar | Modelos, registro, callbacks, validação comum, conflitos e conversão dos resultados para o SDK. |
| `servidor-mcp/servidor.py` | Alterar | Integrar o registro à inicialização. |
| `servidor-mcp/dominio.py`, `servidor-mcp/transporte.py` | Reutilizar | Fornecer `Dados`, `Registro` e despacho HTTP. |
| `servidor-mcp/pyproject.toml`, `servidor-mcp/uv.lock` | Atualizar | Declarar `pydantic==2.14.4` diretamente e `jsonschema==4.26.0` no grupo de desenvolvimento, versões já resolvidas. Sincronizar o lock. |
| `servidor-mcp/tests/test_consultas.py` | Criar | Cobrir domínio, registro e processo com os auxiliares de `servidor-mcp/tests/test_transporte.py`. |

## 5. Contratos e erros

Usar `POST /mcp` sem autenticação, com `_meta`, espelhos e IDs de F02. `tools/list` devolve as três definições com `inputSchema` e `outputSchema` de tipo `object`, conforme o [exemplo 01](../../exemplos/wire/01-tools-list.json), inclusive títulos, referências, obrigatoriedade e valores padrão. Usar os exemplos e o [validador](../../validador/validar.py) somente como referência e dados de teste.

| `tools/call` por `params.name` | Campos obrigatórios em `params.arguments` (strings) | Saída declarada |
|---|---|---|
| `listar_salas` | Nenhum, `properties: {}` | `ListaDeSalas.salas` contém as cinco `SalaOut` na ordem do catálogo com `id`, `nome`, `capacidade` inteira e `recursos` como lista de strings. |
| `consultar_disponibilidade` | `sala`, `inicio`, `fim` | `Disponibilidade` contém `sala`, `livre` booleano e `conflitos` como lista de `ConflitoOut` com apenas `id`, `inicio`, `fim`, `responsavel` originais. |
| `reservar_sala` | Os três anteriores e `responsavel` | `ReservaOut` declara `reservado` booleano com padrão `true` e `reserva`, `sala`, `inicio`, `fim`, `responsavel`, `politica`, `motivo` como strings anuláveis com padrão `null`. |

Para cada consulta bem-sucedida, devolver HTTP 200 e `CallToolResult` com um único `TextContent` cujo JSON decodificado seja igual a `structuredContent`. Exemplo de argumentos e campos de `result` para Garagem após o horário ocupado

```json
{"sala":"sala-garagem","inicio":"2026-11-03T15:00:00-03:00","fim":"2026-11-03T16:00:00-03:00"}
```

```json
{"resultType":"complete","isError":false,"structuredContent":{"sala":"sala-garagem","livre":true,"conflitos":[]},"content":[{"type":"text","text":"{\"sala\":\"sala-garagem\",\"livre\":true,\"conflitos\":[]}"}]}
```

`resources/list` anuncia `politica://uso` com nome descritivo e `mimeType: "text/markdown"`. Em `resources/read` com essa `params.uri`, devolver `ReadResourceResult` com um `TextResourceContents` em `contents`, mesma URI, mesmo MIME e `text` integral de `Dados.politica`, incluindo `versao: 2026-11-01` e a quebra final do [exemplo 05](../../exemplos/wire/05-resources-read-politica.json).

URI desconhecida ou parâmetros inválidos recebem HTTP 400 com erro JSON-RPC `-32602` via `MCPError`, sem `result`. Para erros de negócio, devolver HTTP 200, `resultType: "complete"`, `isError: true` e um único texto literal, sem conteúdo estruturado de sucesso.

| Condição | Texto exato |
|---|---|
| Sala desconhecida | `Sala inexistente: <id informado>` |
| Fim anterior ou igual ao início | `Intervalo invalido: fim deve ser posterior a inicio` |
| Data operacional diferente ou fora da janela | `Fora da janela de uso: a politica permite reservas entre 08:00 e 20:00` |
| Mais de duas horas | `Duracao acima do limite: a politica permite no maximo 2 horas` |
| Reserva válida em F03, livre ou ocupada | `Reserva ainda indisponivel` (temporário) |

## 6. Dados e regras compartilhadas

Após validar os campos de entrada, consulta e reserva usam os mesmos contratos de domínio. `validar_intervalo` sinaliza as violações de política com `ErroPolitica` e o texto exato da seção 5. Reservar `ValueError` de conversão para parâmetros de data inválidos. Os callbacks traduzem cada falha para sua resposta MCP.

- `validar_intervalo(dados, sala, inicio, fim)` recebe strings e devolve o par de instantes com fuso em `-03:00`. Verificar primeiro o ID exato no catálogo. Interpretar datas e horas ISO 8601 com offset explícito. Recusar datas impossíveis, sem fuso ou que estourem na conversão. Exigir fim posterior ao início, mesma data local, limites inclusivos de 08h e 20h e duração de até 7200 segundos, nessa ordem. Preservar precisão de segundos e microssegundos. Admitir datas passadas.
- `buscar_conflitos(dados, sala, inicio, fim)` recebe os instantes validados. Ler `Dados.reservas` a cada consulta e comparar instantes da mesma sala. Só conflita se `inicio < fim_existente` e `inicio_existente < fim`. Retornar todos os registros correspondentes na ordem da agenda. Projetar os campos públicos apenas na resposta. `livre` equivale a uma lista vazia.

## 7. Estratégia de testes

Em `servidor-mcp/`, executar `uv sync --locked` e `uv run --locked python -m unittest discover -s tests -v`. Os [casos](tests.md) cobrem os critérios de F03 e as verificações 01–03, 07–08 e 10–12 do validador.

- `test_horarios` e `test_sobreposicao` exercitam as funções de domínio e a agenda atual.
- `test_descoberta`, `test_catalogo`, `test_politica`, `test_disponibilidade` e `test_processo` conferem os schemas, as respostas e a integração F01 + F02.
- `test_argumentos`, `test_erros_politica` e `test_reserva_indisponivel` distinguem os tipos de falha e verificam a ausência de mutações. Substituir o último teste em F04. A gravação e o cliente real serão exercitados nas integrações futuras de F04 e F06.
