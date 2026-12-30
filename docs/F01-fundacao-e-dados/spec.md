# Fundação do projeto e carga de dados do domínio

## 1. Escopo técnico

A primeira onda do [PRD](../PRD.md) (§§6–9) entrega a inicialização verificável de dois processos independentes. A F01 não depende de outras funcionalidades. Consome o ambiente de cada processo e, apenas no servidor, os três arquivos originais de `dados/`.

O MCP fornece configuração e log para F02, catálogo, agenda e política para F03–F05 e chave decodificada para F05. O agente fornece destino MCP para F06 e endereços públicos para F07. A F01 termina após a inicialização. Transporte, ferramentas, proteção de tokens, cliente MCP e servidor A2A entram nas ondas seguintes. Aplicam-se as exclusões do §7, inclusive autenticação, banco, containers, streaming e LLM.

## 2. Arquitetura

```mermaid
flowchart LR
    M["Ambiente do MCP"] --> S["servidor-mcp/servidor.py"]
    D["dados/"] --> L["servidor-mcp/dominio.py"]
    L --> S
    A["Ambiente do agente"] --> H["agente/agente_salas.py"]
    S --> E["stderr do MCP"]
    H --> F["stderr do agente"]
```

O servidor valida a chave antes de ler os arquivos. Cada inicialização completa produz uma agenda isolada. O agente inicia mesmo sem servidor, chave ou acesso aos arquivos de domínio. Não importa módulos do servidor nem replica salas, reservas ou regras.

## 3. Decisões e premissas

**Tecnologia primária** — Python 3.10+ com `uv` e SDK oficial `mcp==2.0.0` para a revisão `2026-07-28` nos dois projetos. A base é nova, com apenas `.gitkeep` nas duas aplicações. O validador usa a biblioteca padrão. O roteiro define pt-BR e as decisões D01 e D02.

| Decisão | Escolha | Alternativa considerada | Consequência |
|---|---|---|---|
| Isolamento | Dois projetos executáveis com manifestos e locks próprios | Ambiente único | Cada processo instala suas dependências de forma independente. Ambos mantêm o mesmo pin do SDK. |
| Inicialização | Módulos locais pequenos, registros JSON por linha e `unittest` | Framework adicional | A biblioteca padrão cobre configuração, leitura, log e testes. O início de cada transporte será integrado ao respectivo `main`. |

Premissas adotadas para os detalhes em aberto no PRD

- O comando de cada projeto em F01 executa a inicialização, anuncia a configuração pronta e sai com código zero, sem abrir portas. O mesmo caminho de inicialização poderá ser reutilizado por F02 e F07.
- Usar loopback `127.0.0.1` para compor as URLs locais. Portas explícitas devem ser números decimais de 1 a 65535. `MCP_URL` é o destino completo, independente de `MCP_PORT`.
- Preservar as estruturas JSON originais e o Markdown integral. A versão é o valor não vazio após `versao:` na primeira linha. Não associar a carga à data atual.

## 4. Componentes

Todos os arquivos abaixo são novos. Os caminhos partem da raiz do repositório.

| Caminho | Responsabilidade |
|---|---|
| `servidor-mcp/pyproject.toml`, `servidor-mcp/uv.lock` | Projeto do servidor com versão exata de cada dependência direta e resolução reproduzível pelo `uv`. |
| `agente/pyproject.toml`, `agente/uv.lock` | Mesmo contrato para o agente, sem dependência local do servidor. |
| `servidor-mcp/servidor.py` | Configurar ambiente, inicializar dados, registrar eventos e fornecer a entrada do MCP. |
| `servidor-mcp/dominio.py` | Ler os arquivos em UTF-8 e manter os dados e a sequência de IDs por instância. |
| `agente/agente_salas.py` | Construir configuração pública e destino MCP, registrar eventos e fornecer a entrada do agente. |
| `servidor-mcp/tests/test_fundacao.py`, `agente/tests/test_fundacao.py` | Suítes independentes de aceitação da F01. |

## 5. Contratos de inicialização

Em cada diretório, sincronizar com `uv sync --locked`. Executar `uv run --locked python -m servidor` em `servidor-mcp/` ou `uv run --locked python -m agente_salas` em `agente/`. A importação dos módulos não inicia o processo. Ambas as entradas devolvem ao sistema o código de `main() -> int`.

| Função | Contrato observável |
|---|---|
| `servidor.configurar() -> ConfigMCP` | Lê `MCP_PORT` e `REQUEST_STATE_SECRET` do ambiente. Expõe `porta` (int, 7301), `endpoint` (`/mcp`) e `chave` (bytes, excluída da representação textual). |
| `servidor.inicializar(diretorio=None) -> tuple[ConfigMCP, Dados]` | Devolve configuração e estado completo. O padrão resolve `dados/` pela localização do módulo, independente do diretório de execução. Um `Path` opcional permite testar cópias isoladas. |
| `agente_salas.configurar() -> ConfigAgente` | Lê `AGENTE_PORT` e `MCP_URL`. Expõe `porta` (int, 7300), `endpoint` (`/a2a`), `url_base` (`http://127.0.0.1:7300`), `url_card` (base mais `/.well-known/agent-card.json`), `url_a2a` (base mais endpoint) e `mcp_url` (`http://127.0.0.1:7301/mcp`). Recalcula as URLs públicas ao mudar a porta. |
| `registrar(evento, **campos) -> None` em cada entrada | Emite somente em `stderr` uma linha JSON com `evento` e campos explícitos no mesmo nível. Permite a F02 registrar `method`, `id` e `traceparent`. Nunca enviar o ambiente, a configuração inteira, a chave ou tokens ao logger. |

Ao concluir a carga, cada entrada emite `pronto` com porta e endpoint. Exemplo mínimo do MCP

```json
{"evento":"pronto","porta":7301,"endpoint":"/mcp"}
```

### Tratamento de erros

Toda falha abaixo encerra o processo com código diferente de zero, `stdout` vazio e um registro JSON em `stderr` com `evento` igual a `erro` e `mensagem` descritiva, sem prontidão ou exposição da chave.

| Entrada | Diagnóstico esperado |
|---|---|
| `REQUEST_STATE_SECRET` ausente ou vazia | Nome da variável e indicação de obrigatoriedade. Sem valor padrão, arquivo de segredo ou geração automática. |
| Caractere fora de `[0-9a-fA-F]`, inclusive espaço, quantidade ímpar ou menos de 32 bytes decodificados | Informar a exigência de hexadecimal em pares e mínimo de 32 bytes. Conservar todos os bytes válidos para F05. |
| Porta fora do intervalo ou não numérica | Identificar a variável e a faixa aceita. |
| Arquivo ausente, leitura impossível, UTF-8 inválido, JSON malformado ou primeira linha da política sem versão | Identificar caminho exato e motivo. Usar o diretório efetivamente lido. Não publicar estado parcial. |

## 6. Dados em memória

`dominio.carregar_dados(diretorio: Path) -> Dados` cria uma instância por carga. Os campos abaixo preservam a ordem e os valores de origem.

| Origem | Campos de `Dados` | Conteúdo inicial |
|---|---|---|
| `dados/salas.json` | `salas`, lista de dicionários com `id`, `nome`, `capacidade`, `recursos` | Aquario 4, Porao 6, Garagem 12, Fusca 12 e Mirante 20. |
| `dados/reservas.json` | `reservas`, lista mutável de dicionários com `id`, `sala`, `inicio`, `fim`, `responsavel` | `res-0001`, Garagem, Marty, 14h–15h e `res-0002`, Fusca, Jennifer, 16h–17h. Ambas em 03/11/2026 com offset `-03:00`. |
| `dados/politica-de-uso.md` | `politica` e `versao`, strings | Markdown completo com quebra final e versão extraída `2026-11-01`, conforme o exemplo 05 e o validador. |

`Dados.proximo_id() -> str` avança um contador por instância, iniciado pelo maior sufixo numérico mais um. Usa prefixo `res-` e no mínimo quatro dígitos. A primeira chamada retorna `res-0003` na base original. O método não insere reservas. F04 atualizará a lista compartilhada pelas ferramentas do processo. Reiniciar restaura o estado original sem escrita em disco.

## 7. Estratégia de testes

Em cada projeto executar `uv run --locked python -m unittest discover -s tests -v`. Os [casos](tests.md) separam o aceite imediato dos testes de integração que exigem o consumidor de cada contrato.

| Arquivo | Funções de teste e objetivo |
|---|---|
| `servidor-mcp/tests/test_fundacao.py` | `test_chave`, `test_chave_invalida`, `test_dados`, `test_sequencia`, `test_erro_de_carga`, `test_boot_mcp`, `test_porta_invalida`, `test_log` cobrem chave, leitura, isolamento, falhas e saídas. |
| `agente/tests/test_fundacao.py` | `test_enderecos`, `test_boot_agente`, `test_porta_invalida`, `test_log` cobrem configuração, independência e saídas. |

Conferir instalação, isolamento e integridade dos arquivos à parte. F02–F07 exercitam progressivamente estes contratos via HTTP. A suíte completa do validador pertence a F09.
