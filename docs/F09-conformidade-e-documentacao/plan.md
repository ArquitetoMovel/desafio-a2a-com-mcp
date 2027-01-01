# Plano de implementação da conformidade end-to-end e documentação de entrega

## Pré-requisitos

- F01 a F08 concluídas e integradas em `feature/dev`, mantendo todas as verificações anteriores de `servidor-mcp/` e `agente/` aprovadas.
- Python 3.10+, `uv` e `git` disponíveis no ambiente, com os projetos `servidor-mcp/` e `agente/` sincronizados a partir de `pyproject.toml` e `uv.lock` sem novas dependências.
- Portas padrão `7301` (servidor MCP) e `7300` (agente A2A) livres para a captura real da evidência do cliente de conformidade, com `REQUEST_STATE_SECRET` gerada apenas em ambiente local e nunca versionada.

## Fase 1 — Infraestrutura de conformidade e auditoria

**1. Controle de reinício de subprocessos** - Estender o auxiliar de inicialização de processos do agente para aceitar porta explícita, preservar uma chave secreta fornecida pelo chamador e suportar diretórios de projeto independentes do workspace atual. Garantir retrocompatibilidade completa com todos os consumidores existentes conforme a [especificação](spec.md).

**2. Verificação de conformidade do validador e dos treze passos** - Construir o verificador end-to-end automatizado para executar o cliente de conformidade oficial contra ambos os processos recém-iniciados, auditar a sequência de descoberta, rastreamento e identificadores no `stderr` do servidor MCP e reproduzir os treze passos do avaliador com restauração de agenda e reinício isolado do servidor MCP entre pausa e retomada pelo A2A.

**3. Auditoria de integridade, segurança e clone limpo** - Adicionar a verificação automatizada de imutabilidade dos diretórios protegidos do starter contra o commit original, a inspeção estática de ausência de segredos hardcoded, dependências de LLM e acoplamento entre processos, a conferência estrutural da documentação e a validação completa executada a partir de um clone limpo do repositório.

## Fase 2 — Evidência real e documentação de entrega

**4. Captura da evidência oficial nas portas padrão** - Iniciar os dois processos do zero nas portas padrão `7301` e `7300` com segredo efêmero no ambiente, conferir o Agent Card publicado e executar o cliente de conformidade oficial para obter a saída completa de trinta e seis verificações aprovadas e código de saída zero.

**5. Substituição do README de entrega** - Substituir o `README.md` raiz pelas quatro seções obrigatórias definidas na [especificação](spec.md), cobrindo comandos verificados em clone limpo, o mapeamento exato dos pontos da ponte no código, as decisões técnicas de proteção do estado, compatibilidade e armazenamento, e a saída real capturada do validador sem expor qualquer valor de segredo.

## Fase 3 — Revalidação final da entrega

**6. Conferência integral pré-publicação** - Executar toda a suíte de conformidade, as verificações de integridade do starter e a validação em clone limpo contra o `README.md` atualizado para confirmar aderência completa antes da etapa manual de integração e publicação na branch `main` do fork público.
