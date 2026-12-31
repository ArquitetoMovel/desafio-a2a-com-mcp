# A Ponte — Central de Salas

Agente A2A v1.0 que reserva salas de reunião por HTTP em um servidor MCP separado. Python 3.10+, `uv` e SDK oficial `mcp==2.0.0` (revisão `2026-07-28`), sem LLM. As funcionalidades F01 a F09 do PRD estão implementadas.

## Onde fica cada coisa

- `servidor-mcp/` — `servidor.py` (inicialização), `transporte.py` (borda HTTP e proteção do token), `dominio.py` (dados e agenda), `consultas.py` (política e consultas), `reservas.py` (gravação), `mrtr.py` (conflito e retomada).
- `agente/` — `agente_salas.py` (inicialização), `a2a.py` (card e JSON-RPC), `tarefas.py` (Tasks e pausas), `host_mcp.py` (cliente MCP).
- **Não altere `dados/`, `validador/` ou `exemplos/`.** São do starter, e a suíte do agente reprova qualquer diferença.

Os dois diretórios são projetos `uv` independentes, cada um com `pyproject.toml`, `uv.lock` e `tests/`.

## Comandos

Execute na raiz do repositório.

**Instalar**

```sh
uv sync --directory servidor-mcp --locked
uv sync --directory agente --locked
```

**Testar**

```sh
uv --directory servidor-mcp run --locked python -m unittest discover -s tests
uv --directory agente run --locked python -m unittest discover -s tests
# por nome
uv --directory agente run --locked python -m unittest discover -s tests -k test_isolamento_e_sigilo
```

**Lint e formatação**

```sh
uvx ruff check servidor-mcp agente
uvx ruff format --check servidor-mcp agente
```

O Ruff não está fixado nos manifestos e usa a configuração padrão. Não há build nem checagem de tipos configurados.

**Iniciar o MCP** (terminal 1). Gere a chave uma vez por sessão e nunca registre o valor.

```sh
export REQUEST_STATE_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
MCP_PORT=7301 uv --directory servidor-mcp run --locked python -m servidor
```

**Iniciar o agente** (terminal 2)

```sh
AGENTE_PORT=7300 MCP_URL=http://127.0.0.1:7301/mcp uv --directory agente run --locked python -m agente_salas
```

**Conferir se estão no ar.** Cada processo escreve `{"evento": "pronto", ...}` no `stderr`. O card responde 200 e o MCP responde 405 a `GET`, pois só aceita `POST`.

```sh
curl http://localhost:7300/.well-known/agent-card.json
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:7301/mcp
```

**Validar a conformidade**, com os dois recém-iniciados

```sh
agente/.venv/bin/python validador/validar.py --agente http://localhost:7300 --mcp http://localhost:7301
```

**Parar e limpar.** Use `Ctrl+C` em cada terminal. Reiniciar o MCP restaura a agenda de `dados/reservas.json`, e reiniciar o agente descarta as Tasks.

## Regras de implementação

- **Fronteira** — O agente não importa módulos do servidor nem aplica regra de sala. Política, conflitos e alternativas ficam no MCP. Sem LLM ou SDK de provedor de IA.
- **Dependências** — Fixe versões exatas no `pyproject.toml` do projeto afetado e atualize o respectivo `uv.lock`. O pin de `mcp` deve ser igual nos dois.
- **Streamable HTTP** — Valide `params._meta` e os cabeçalhos espelhados a cada requisição, sem sessão. Versão ou capacidades ausentes exigem HTTP 400 e `-32602`. Se for preciso perguntar e o cliente não aceitar formulário, use HTTP 400 e `-32021` com `data.requiredCapabilities`.
- **Agenda** — Datas passadas são válidas e intervalos adjacentes não conflitam.
- **Erros de negócio** — Devolva `complete` com `isError: true` e o texto exato das constantes `ERRO_*` do validador. O agente preserva o texto em `status.message` e `history` e encerra a Task em `TASK_STATE_FAILED`.
- **Chamadas do agente** — Em cada pedido inicial, execute `tools/list` e leia `politica://uso` antes de `tools/call`. Use a versão lida no artefato `reserva`. Não registre callback automático de elicitação.
- **A2A** — Aceite pedidos sem `A2A-Version`. Devolva a Task em `result.task` para `SendMessage` e diretamente em `result` para `GetTask`. O exemplo 09 serve apenas para o conteúdo da Task. Recuse continuações em estados terminais.
- **Pausa** — Preserve a ordem recebida e a linha exata, como em `alternativas: sala-fusca, sala-mirante`. Escolha inválida repete a pausa sem chamar o MCP.
- **Estado privado** — Isole por `taskId` os argumentos, as alternativas, a chave de elicitação, o `traceparent` e o `requestState`. Nunca decodifique o token no agente nem o exponha em respostas ou logs.
- **Retomada** — Reenvie argumentos e token intactos, com a mesma chave em `inputResponses`, o `traceparent` original e novo `id` JSON-RPC. Recusa envia `decline` e termina em `TASK_STATE_CANCELED`. Nunca repita automaticamente uma escrita de resultado incerto.
- **Token** — Mantenha TTL de 900 s e `audience="central-de-salas"`. Rejeite token inválido ou expirado com `-32602`, sem gravar, e revalide a disponibilidade da sala escolhida antes de reservar.

Autenticação de usuários, banco de dados, containers e streaming estão fora de escopo (`docs/PRD.md` §7).

## Testes

- Durante a tarefa, rode os testes do módulo alterado. Antes de um PR, rode as duas suítes, o lint e o validador, que deve terminar com 36/36 `PASS` e saída `0`.
- Use `unittest`. Para testar com processos reais, reutilize `servidor(...)` de `agente/tests/test_fundacao.py` ou `servidor_http(...)` de `servidor-mcp/tests/test_transporte.py`, que escolhem portas livres.

## Armadilhas

- A suíte do agente inicia o servidor MCP real. Sincronize os dois projetos antes de executá-la.
- `test_clone_limpo_local_end_to_end` clona o `HEAD`. Mudanças sem commit não são cobertas por ele.
- A suíte do agente audita o `README.md`. Preserve as quatro seções obrigatórias e a saída 36/36 ao editá-lo.
- O `python3` do macOS pode ser anterior a 3.10. Por isso, o validador acima usa o interpretador do agente.
- O validador grava reservas. Reinicie os dois processos antes de repeti-lo.
- Trocar `REQUEST_STATE_SECRET` invalida as pausas ativas. Para testar a retomada após um reinício, reinicie só o MCP e mantenha a chave.
- O `requestState` pode ser reutilizado dentro do TTL. É uma limitação conhecida, registrada no ADR-005.
- O logger `mcp` está limitado a `CRITICAL`. Para investigar uma recusa de token, reduza o nível temporariamente em `servidor-mcp/servidor.py`.

## Git e segurança

- Use commits com prefixo de tipo, como `feat(F05):` ou `docs:`. No PR, informe os critérios verificados e as pendências.
- Nunca versione `.env` ou segredos. Não use `--no-verify` nem faça push forçado em `main` ou `master`. Peça autorização para `git reset --hard`.
- A entrega é avaliada na `main` do fork público. Antes dela, confira o starter. O primeiro comando deve sair com código `0`, e o segundo, sem saída.

```sh
git diff --exit-code 263f17e202fd861d14aa7a5e6a539d13a62857c3 HEAD -- dados/ validador/ exemplos/
git status --porcelain --untracked-files=all -- dados/ validador/ exemplos/
```

## Leia quando precisar

- `docs/PRD.md` — regras de negócio (§6), escopo (§7) e critérios de aceite (§9), antes de mudar comportamento.
- `docs/F0N-*/spec.md` — decisões e contratos da funcionalidade que você vai alterar.
- `docs/adrs/potential-adrs-index.md` — antes de mudar a arquitetura ou contrariar uma decisão registrada.
- `MRTR.md` — antes de mexer em `mrtr.py`, na pausa ou na retomada.
- `exemplos/wire/` e `validador/validar.py` — ao alterar contratos. Use `request.body` como modelo e obtenha IDs, chaves e tokens da execução atual.
- `README.md` — roteiro dos 13 passos do avaliador.
