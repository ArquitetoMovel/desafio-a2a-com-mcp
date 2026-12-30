# Agente como host MCP e propagação de `traceparent`

## 1. Escopo técnico

A onda 6 do [PRD](../PRD.md) (§§6–9) entrega uma única fatia do agente, do pedido já interpretado até a resposta de uma rodada MCP. Consome `ConfigAgente.mcp_url` de [F01](../F01-fundacao-e-dados/spec.md), a descoberta e o recurso de [F03](../F03-consultas-e-politica/spec.md) e o contrato de reserva de [F05](../F05-mrtr-request-state/spec.md) sobre o transporte de [F02](../F02-transporte-mcp/spec.md).

F07 recebe a versão da política, os dados da reserva ou a falha. F08 recebe a pausa privada e a operação de retomada explícita. Cada chamada termina ao receber uma resposta, inclusive outra pergunta, conforme [MRTR](../../MRTR.md). O host não mantém conexão aberta à espera do usuário.

F07/F08 cuidarão de HTTP A2A, parser, identidade, histórico, estados, validação da escolha e artefatos. Catálogo, agenda, regras, geração de alternativas e proteção do token continuam no MCP. Preservar o §7 e os diretórios protegidos, sem importar módulos do servidor, ler dados locais, adicionar autenticação, persistência, streaming, LLM ou telemetria.

## 2. Arquitetura

```mermaid
flowchart LR
    A["Pedido interpretado"] --> H["agente/host_mcp.py"]
    H --> L["tools/list"] --> P["resources/read"] --> C["tools/call"]
    C --> R["Completo ou FalhaMCP"]
    C --> I["Pausa privada"]
    I --> E["Escolha explícita em outro envio"] --> C
```

As três operações usam a mesma fronteira de transporte e validação. Cada pedido inicial faz a própria descoberta, mesmo com um host compartilhado. A continuação usa somente o contexto recebido da camada chamadora. Nenhuma chamada de descoberta no início do processo, sessão, negociação automática de versão ou callback de elicitação.

## 3. Decisões e premissas

**Tecnologia primária** — Python 3.10+, projetos `uv` independentes e SDK oficial `mcp==2.0.0` (revisão `2026-07-28`). Seguir os módulos locais tipados, nomes em português, dataclasses, configuração por ambiente, diagnóstico seguro em `stderr` e `unittest` de F01–F05.

| Decisão | Premissa e consequência |
|---|---|
| Usar `mcp.types` para construir e validar mensagens JSON-RPC e interpretar resultados, com `httpx2.AsyncClient` para o POST JSON | Controle explícito dos espelhos, dos IDs e da parada em cada rodada. Usar aliases do protocolo. Conferir o discriminador recebido antes de aplicar valores padrão do SDK. |
| Declarar diretamente dependências já resolvidas | Para Python 3.10, `anyio==4.16.0` e `httpx2==2.14.0`. Para 3.11+, `anyio==4.17.0` e `httpx2==2.18.4`. Manter os marcadores como no projeto do servidor. |
| Uma leitura por pedido inicial | F03 entrega a lista completa em uma página. Evitar cache compartilhado de política, contexto e falhas. A retomada mantém a versão lida. |
| Prazo de 20 s por envio | Um único escopo cancelável de `anyio.fail_after` cobre o conjunto de operações de `reservar` ou de `retomar`, inclusive leitura e fechamento. Restam 10 s de margem para A2A. O timeout por operação HTTP isolada seria insuficiente. Sem redirecionamentos, proxies do ambiente ou repetição automática. |
| Propagar o header válido inteiro | Formato `00` com 32, 16 e 2 dígitos hexadecimais minúsculos, identificadores de trace e span não nulos. Desconsiderar valor inválido. Preservar o trace original da pausa, inclusive se chegar outro trace. Aceitar um válido se a pausa não tinha contexto. |

## 4. Componentes

| Caminho | Mudança | Responsabilidade |
|---|---|---|
| `agente/agente_salas.py` | Reutilizar | Obter `configurar().mcp_url`, por padrão `http://127.0.0.1:7301/mcp`. Preservar o boot de F01. |
| `agente/pyproject.toml`, `agente/uv.lock` | Atualizar | Fixar as dependências diretas e sincronizar o lock. |
| `agente/host_mcp.py` | Criar | Expor o contrato abaixo, executar as rodadas, correlacionar respostas e classificar falhas. |
| `agente/tests/test_host_mcp.py` | Criar | Exercitar a interface pública com transporte controlado. |
| `agente/tests/test_host_mcp_integracao.py` | Criar | Usar o MCP em processo separado e conferir seus eventos JSON. |

## 5. Contratos e tratamento de erros

### Interface interna

`HostMCP(mcp_url: str, *, transporte=None, limite_s=20.0)` aceita transporte assíncrono opcional para testes e prazo positivo inferior a 30 s. As duas operações assíncronas devolvem `Completo` ou `Pausa` e sinalizam falha técnica ou de protocolo por `FalhaMCP`.

| Operação | Entrada e efeito |
|---|---|
| `reservar(argumentos: dict[str, str], traceparent: str \| None = None)` | Copiar os quatro argumentos de F07. Descobrir, ler a política e solicitar a reserva uma única vez. |
| `retomar(pausa: Pausa, escolha: str \| None, traceparent: str \| None = None)` | Receber de F08 um ID já validado para aceitar ou `None` para recusar. Emitir apenas uma nova chamada. |

### Contrato HTTP

Usar `POST <MCP_URL>` sem autenticação. Em cada pedido, enviar `Content-Type: application/json`, `Accept: application/json, text/event-stream`, `MCP-Protocol-Version: 2026-07-28` e `Mcp-Method` igual a `method`. Gerar ID JSON-RPC único por POST, independente do ID A2A. O exemplo de descoberta usa valores ilustrativos.

```json
{
  "jsonrpc": "2.0", "id": "r1", "method": "tools/list",
  "params": {"_meta": {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientInfo": {"name": "agente-central-de-salas", "version": "1.0.0"},
    "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}},
    "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
  }}
}
```

Repetir esse `_meta` a cada operação, omitindo apenas `traceparent` sem contexto válido. Exigir resposta JSON-RPC 2.0 correlacionada, com o mesmo ID e exatamente um de `result` ou `error`. Para sucesso, exigir HTTP 200.

| Método | Campos além de `_meta` e espelho `Mcp-Name` | Resultado esperado |
|---|---|---|
| `tools/list` | Nenhum, omitir `Mcp-Name` | `complete` com `tools` contendo o nome `reservar_sala`. Não fixar schemas nem ordem. |
| `resources/read` | `uri` e espelho iguais a `politica://uso` | `complete` com texto dessa URI em `contents`. Somente a primeira linha, rótulo literal `versao:` seguido de valor não vazio após retirar espaços externos. |
| `tools/call` | `name` e espelho iguais a `reservar_sala`, `arguments` com `sala`, `inicio`, `fim`, `responsavel` originais | `complete` ou `input_required`, inclusive ao retomar. |

Somente no retry acrescentar estes campos a `params`. Usar a chave e o token atuais. Na recusa, substituir o objeto da resposta por `{"action":"decline"}`.

```json
{"inputResponses":{"<chave>":{"action":"accept","content":{"sala":"sala-fusca"}}},"requestState":"<token>"}
```

O exemplo de recusa mostra os campos relevantes da resposta.

```json
{"jsonrpc":"2.0","id":"r4","result":{"resultType":"complete","isError":false,"structuredContent":{"reservado":false,"motivo":"recusado"},"content":[{"type":"text","text":"{\"reservado\":false,\"motivo\":\"recusado\"}"}]}}
```

Usar `request.body` dos [exemplos 01–05 e 11](../../exemplos/wire/) e comparar com [validar.py](../../validador/validar.py). O host sempre inclui `clientInfo` e capacidade de formulário, mesmo quando o cliente direto do validador os omite para testar o servidor. IDs, trace, chave e token das capturas não são constantes.

### Erros

| Condição | Efeito para o chamador |
|---|---|
| Ferramenta ausente ou política inválida | Falha específica de descoberta ou política antes de qualquer escrita. |
| Erro JSON-RPC correlacionado, inclusive HTTP 400 | Preservar o código e usar descrição local. `-32602` indica parâmetros inválidos ou retomada rejeitada, `-32020` espelhos divergentes, `-32021` capacidade ausente, `-32022` versão incompatível. Outros códigos recebem descrição genérica. |
| Indisponibilidade, timeout, HTTP 5xx ou resposta inesperada | Falha técnica segura. Marcar incerteza se uma escrita puder ter sido enviada e faltar confirmação confiável, inclusive resposta inválida após envio. Não confirmar, descartar ou repetir a reserva. |
| JSON, envelope ou resultado incompatível, pergunta incompleta | Falhar sem devolver sucesso ou pausa parcial. Não repassar corpo, `error.message`, `error.data`, exceções brutas ou tokens em diagnóstico. |
| `complete` com `isError: true` | Preservar exatamente a mensagem textual de negócio para F07/F08, inclusive em retry. Não interpretá-la como erro JSON-RPC. |

## 6. Modelo em memória

| Tipo | Campos e invariantes |
|---|---|
| `Completo` | `politica: str` sempre vem da leitura. `dados: dict \| None` contém `structuredContent` com `reservado` booleano, campos de confirmação de F04 ou motivo de recusa. Em erro de negócio, `dados=None` e `erro: str \| None` traz o texto exato. Nos demais casos `erro=None`. F07 usará `politica` como fonte do artefato mesmo se os dados trouxerem outra versão. |
| `Pausa` | `argumentos: dict[str, str]` em cópia privada, `chave: str`, `alternativas: tuple[str, ...]`, `request_state: str` opaco não vazio excluído do repr, `traceparent: str \| None` e `politica: str`. F08 guarda essa instância por `taskId` fora da Task pública. |
| `FalhaMCP` | Exceção com `mensagem: str` segura, `codigo: int \| None` do protocolo e `incerta: bool`. A mensagem explicita quando o resultado da gravação for incerto. |

Em `input_required`, exigir uma entrada de chave não vazia em `inputRequests`, método `elicitation/create`, modo `form` e `requestedSchema.properties.sala` com `enum` não vazio de strings ou `const` textual único. Preservar os IDs não vazios na ordem recebida. Nunca abrir, normalizar ou registrar o token. Nova pergunta produz outra pausa com chave, alternativas e token da última rodada, mantendo os argumentos, a política e o contexto de trace.

## 7. Estratégia de testes

Sincronizar cada projeto com `uv sync --locked` e executar `uv run --locked python -m unittest discover -s tests -v` em `agente/`. A [matriz de testes](tests.md) detalha os seis critérios e as integrações.

| Arquivo em `agente/tests/` | Funções | Verificação |
|---|---|---|
| `test_host_mcp.py` | `test_descoberta`, `test_politica`, `test_negocio`, `test_retomadas`, `test_isolamento` | Contrato HTTP, versão, erros de execução e contextos independentes. |
| `test_host_mcp.py` | `test_pergunta_invalida`, `test_protocolo`, `test_resposta_invalida`, `test_transporte`, `test_prazo_total` | Falhas seguras, limite acumulado e ausência de reenvio. |
| `test_host_mcp_integracao.py` | `test_trace_sem_header_na_retomada`, `test_reserva_e_recusa` | F01 + F03 + F05 → F06 em HTTP real. |

A prova isolada exercita o host com adaptador de teste. Repetir AC02 e AC05 no endpoint A2A de produção quando F07/F08 estiverem integradas. A suíte de F09 também envia chamadas MCP próprias e não isola esse trace.
