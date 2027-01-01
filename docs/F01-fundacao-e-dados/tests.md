# Casos de teste da fundação e carga de dados

## Cobertura

| Tipo | Casos | Objetivo |
|---|---|---|
| Unidade | 4 | Chave, sequência, endereços e log |
| Integração em F01 | 7 | Instalação, processos, dados e erros de inicialização |
| Integração com F02–F07 | 6 | Um caso por consumidor do §9, executado na onda correspondente |

Executar TC01–TC11 em F01. Os testes automatizados usam os dois arquivos e comandos definidos na [estratégia de testes](spec.md#7-estratégia-de-testes). TC05 inclui inspeção dos projetos e do Git. TC12–TC17 descrevem o aceite futuro das integrações e não exigem criar testes pendentes em F01.

## Rastreabilidade

| Critério do [PRD](../PRD.md) | Casos |
|---|---|
| §9 F01.1 — Python 3.10+, processos separados, dependências fixas, sem LLM | TC05, TC06, TC07 |
| §9 F01.2 — 5 salas, 2 reservas, política, arquivos protegidos intactos | TC02, TC05, TC08, TC10 |
| §9 F01.3 — Segredo somente do ambiente, limite e falhas sem vazamento | TC01, TC05, TC06, TC09 |
| §9 F01.4 — Portas, caminhos e configuração | TC03, TC06, TC07, TC11 |
| §6 — Log estruturado, falhas da chave, leitura e configuração | TC04, TC09, TC10, TC11 |
| F01 → F02 — Transporte e log | TC12 |
| F01 + F02 → F03 — Catálogo, disponibilidade e política | TC13 |
| F01 + F02 + F03 → F04 — Mutação da agenda | TC14 |
| F01 + F02 + F04 → F05 — Alternativas e chave | TC15 |
| F01 + F03 + F05 → F06 — Destino do cliente e descoberta | TC16 |
| F01 + F06 → F07 — URLs públicas e resultado da Task | TC17 |

## Unidade

### TC01 — Limite mínimo e preservação da chave
- **Alvo** — `servidor.configurar` em `test_chave`.
- **Tipo** — Unidade.
- **Pré-condições** — Ambiente isolado com chave gerada por `secrets.token_hex(32)`.
- **Passos** — Carregar a configuração. Repetir com mais de 32 bytes e hexadecimal em maiúsculas.
- **Resultado esperado** — `chave` contém todos os bytes de origem. A representação textual da configuração omite a chave em ambas as formas.
- **Cobertura** — F01.3.

### TC02 — Sequência independente da ordem
- **Alvo** — `Dados.proximo_id` em `test_sequencia`.
- **Tipo** — Unidade.
- **Pré-condições** — Dados originais e cópia temporária com IDs fora de ordem e lacunas, maior ID `res-0018` fora da última posição.
- **Passos** — Pedir dois IDs em cada instância sem inserir reservas.
- **Resultado esperado** — A primeira gera `res-0003` e `res-0004`. A segunda gera `res-0019` e `res-0020`. As listas ficam intactas.
- **Cobertura** — F01.2 e gerador do §6.

### TC03 — Destino MCP e URLs do agente
- **Alvo** — `agente_salas.configurar` em `test_enderecos`.
- **Tipo** — Unidade.
- **Pré-condições** — Ambiente inicial sem variáveis de configuração.
- **Passos** — Obter os endereços e repetir com `AGENTE_PORT=8400` e `MCP_URL=http://127.0.0.1:8401/mcp`.
- **Resultado esperado** — Base inicial `http://127.0.0.1:7300` e destino `http://127.0.0.1:7301/mcp`. A nova base e as URLs de `/a2a` e `/.well-known/agent-card.json` usam 8400. O destino passa a ser exatamente o informado.
- **Cobertura** — F01.4.

### TC04 — Log por linha
- **Alvo** — `registrar` de cada projeto em `test_log`.
- **Tipo** — Unidade.
- **Pré-condições** — Capturar `stdout` e `stderr` separadamente.
- **Passos** — Registrar um evento com método, ID numérico e `traceparent` de teste.
- **Resultado esperado** — Somente `stderr` recebe uma linha JSON. Os campos `evento`, `method`, `id` e `traceparent` preservam valores e tipos.
- **Cobertura** — Log do §6 e preparação de F02.

## Integração em F01

### TC05 — Reprodutibilidade e integridade
- **Alvo** — Projetos, locks e árvore de trabalho.
- **Tipo** — Integração e inspeção.
- **Pré-condições** — Python 3.10+ e `uv` disponíveis. Neste ambiente selecionar `python3.14`, pois o `python3` do sistema é 3.9.
- **Passos** — Sincronizar cada projeto com `uv sync --locked`, conferir a versão do interpretador e do pacote instalado, manifestos, locks e fontes. Após TC06–TC11, executar as duas verificações Git de F09 para os diretórios protegidos.
- **Resultado esperado** — Dois ambientes independentes, SDK `mcp==2.0.0`, dependências diretas exatas e locks estáveis. Sem SDK de LLM, segredo versionado, importação do servidor pelo agente ou cópia do domínio no agente. O diff contra o starter sai com zero e o status dos diretórios protegidos fica vazio.
- **Cobertura** — F01.1, F01.2 e F01.3.

### TC06 — Inicialização do servidor
- **Alvo** — Processo `python -m servidor` em `test_boot_mcp`.
- **Tipo** — Integração.
- **Pré-condições** — Chave temporária válida só no ambiente do subprocesso.
- **Passos** — Executar com a porta padrão e novamente com `MCP_PORT=8401`.
- **Resultado esperado** — Código zero em F01, `stdout` vazio, evento JSON `pronto` em `stderr` com `endpoint` igual a `/mcp` e `porta` 7301 ou 8401. Nenhuma saída contém a chave.
- **Cobertura** — F01.1, F01.3 e F01.4.

### TC07 — Agente independente
- **Alvo** — Processo `python -m agente_salas` em `test_boot_agente`.
- **Tipo** — Integração.
- **Pré-condições** — Executar o agente isolado, sem chave, dados locais ou servidor disponível.
- **Passos** — Iniciar com os padrões e com porta 8400.
- **Resultado esperado** — Código zero em F01, `stdout` vazio e evento JSON `pronto` em `stderr` com `endpoint` igual a `/a2a` e `porta` 7300 ou 8400.
- **Cobertura** — F01.1 e F01.4.

### TC08 — Carga completa e reinicialização
- **Alvo** — `servidor.inicializar` em `test_dados`.
- **Tipo** — Integração.
- **Pré-condições** — Chave temporária válida, arquivos originais e diretório de trabalho fora da raiz.
- **Passos** — Comparar a carga padrão com os três arquivos. Alterar a lista de reservas em memória, avançar o contador e inicializar de novo. Repetir a carga com versão diferente em cópia temporária.
- **Resultado esperado** — As 5 salas e as 2 reservas preservam campos, valores e ordem. Markdown integral e versão `2026-11-01` na carga padrão. A nova instância recupera a agenda inicial e gera `res-0003`. A versão acompanha a primeira linha da cópia.
- **Cobertura** — F01.2.

### TC09 — Segredo recusado antes da carga
- **Alvo** — Entrada do MCP em `test_chave_invalida`.
- **Tipo** — Integração.
- **Pré-condições** — Um subprocesso por variante, sem herdar segredo válido.
- **Passos** — Omitir a variável, enviá-la vazia e testar separadamente 31 bytes, dígito não hexadecimal, espaço entre pares e 65 dígitos hexadecimais. Repetir sem chave em cópia sem os dados.
- **Resultado esperado** — Saída diferente de zero, `stdout` vazio e evento `erro` em `stderr` indicando obrigatoriedade ou formato e mínimo de 32 bytes. Nenhum valor enviado, prontidão ou erro de arquivo aparece.
- **Cobertura** — F01.3 e erros de chave do §6.

### TC10 — Falha de leitura ou interpretação
- **Alvo** — Entrada do servidor em `test_erro_de_carga`.
- **Tipo** — Integração.
- **Pré-condições** — Cópias em diretório temporário com a estrutura relativa do servidor e dos dados. Chave válida no ambiente.
- **Passos** — Remover um arquivo por vez nas cópias. Testar também falha de leitura, JSON malformado em cada lista e Markdown com UTF-8 inválido ou sem versão na primeira linha.
- **Resultado esperado** — Processo termina com código diferente de zero. Apenas `stderr` recebe evento `erro` indicando o caminho exato da cópia afetada e a causa. Sem prontidão ou segredo.
- **Cobertura** — F01.2 e erros de dados do §6.

### TC11 — Limites das portas
- **Alvo** — Cada entrada em `test_porta_invalida`.
- **Tipo** — Integração.
- **Pré-condições** — Demais configurações válidas.
- **Passos** — Testar a porta de cada processo com 0, 65536 e texto. Conferir 1 e 65535 diretamente em `configurar`.
- **Resultado esperado** — Portas inválidas geram saída diferente de zero e evento `erro` exclusivamente em `stderr` com variável e faixa, sem prontidão ou segredo. Os dois extremos válidos são aceitos.
- **Cobertura** — F01.4 e premissa de configuração.

## Integrações nas ondas consumidoras

### TC12 — Transporte utiliza porta e log
- **Alvo** — F02 e configuração MCP.
- **Tipo** — Integração.
- **Pré-condições** — Transporte F02 ativo com a configuração de F01.
- **Passos** — Enviar `POST /mcp` válido em 7301 com ID e `traceparent` próprios.
- **Resultado esperado** — A resposta corresponde ao ID e o log em `stderr` registra método, ID e rastreamento exatos.
- **Cobertura** — F01 → F02.

### TC13 — Leitura pelo protocolo
- **Alvo** — F03 sobre F02.
- **Tipo** — Integração.
- **Pré-condições** — Agenda inicial.
- **Passos** — Listar salas, consultar os intervalos ocupados de Garagem e Fusca e ler `politica://uso`.
- **Resultado esperado** — Catálogo original, conflitos com `res-0001` e `res-0002` nos intervalos correspondentes e texto integral da política.
- **Cobertura** — F01 + F02 → F03.

### TC14 — Escrita visível na agenda
- **Alvo** — F04 e consulta F03.
- **Tipo** — Integração.
- **Pré-condições** — MCP recém-iniciado, Porao livre das 09h às 10h de 03/11/2026.
- **Passos** — Reservar a sala no intervalo e consultar o mesmo período antes e depois do reinício do MCP.
- **Resultado esperado** — A consulta passa a exibir o conflito com a reserva criada e volta a indicar disponibilidade após o reinício.
- **Cobertura** — F01 + F02 + F03 → F04.

### TC15 — Chave estável na retomada
- **Alvo** — F05 com catálogo, agenda e chave de F01.
- **Tipo** — Integração.
- **Pré-condições** — Agenda inicial, cliente com suporte a formulário e chave gerada para a execução.
- **Passos** — Solicitar Garagem das 14h às 15h de 03/11/2026. Reiniciar só o MCP com a mesma chave e identidade. Aceitar Fusca com a chave de elicitação e o token da rodada antes de 900 segundos.
- **Resultado esperado** — A oferta inicial traz Fusca e Mirante nessa ordem. A retomada confirma Fusca e a consulta mostra a gravação.
- **Cobertura** — F01 + F02 + F04 → F05.

### TC16 — Descoberta no destino configurado
- **Alvo** — Cliente F06 e `MCP_URL`.
- **Tipo** — Integração.
- **Pré-condições** — Servidor em porta alternativa, agente configurado para essa URL e agenda inicial.
- **Passos** — Pelo cliente, solicitar reserva livre, provocar conflito e aceitar uma alternativa da execução.
- **Resultado esperado** — No destino indicado, `tools/list` e `resources/read` antecedem o primeiro `tools/call`. O cliente recebe `complete`, expõe `input_required` e permite nova chamada com ID distinto.
- **Cobertura** — F01 + F03 + F05 → F06.

### TC17 — Endereços e resultados do agente
- **Alvo** — Servidor F07 e cliente F06.
- **Tipo** — Integração.
- **Pré-condições** — Agente na porta 7300 e MCP disponível.
- **Passos** — Obter o card. Enviar ao endereço anunciado um pedido livre e outro para sala inexistente com rastreamento exclusivo.
- **Resultado esperado** — O card aponta para `http://127.0.0.1:7300/a2a`. O MCP registra o rastreamento. A reserva contém a versão lida da política e o erro da ferramenta resulta em `TASK_STATE_FAILED` com a mensagem original.
- **Cobertura** — F01 + F06 → F07.
