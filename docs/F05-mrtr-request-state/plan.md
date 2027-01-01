# Plano de implementação do ciclo MRTR stateless e proteção de `requestState`

## Pré-requisitos

- F01, F02, F03 e F04 concluídas, com chave validada em `REQUEST_STATE_SECRET`, catálogo/agenda em memória, transporte stateless `/mcp`, validação de política e criação de reservas via `reservar_sala`.
- Python 3.10+, `uv`, `mcp==2.0.0` (com `RequestStateSecurity` e `RequestStateBoundary`) e `pydantic==2.14.4` sincronizados em `servidor-mcp/`.

## Fase 1 — Proteção criptográfica de `requestState` no transporte

**1. Configuração da chave no transporte** - Estender o contrato de configuração consumido pelo transporte HTTP para receber a chave secreta decodificada do ambiente. Manter compatibilidade com a inicialização existente conforme a [especificação](spec.md).

**2. Fronteira de estado no servidor MCP** - Integrar a fronteira oficial de proteção de `requestState` à cadeia de middleware do servidor MCP usando a chave configurada, a identidade fixa do servidor e o TTL explícito de 900 segundos. Garantir rejeição *fail-closed* para tokens adulterados, expirados ou com vínculo divergente antes de alcançar os handlers.

## Fase 2 — Regras MRTR de conflito, elicitação e retomada

**3. Cálculo determinístico de alternativas** - Implementar no novo módulo MRTR a seleção de salas alternativas livres com capacidade compatível, ordenação determinística e limite máximo de opções conforme a [especificação](spec.md).

**4. Verificação de capability de formulário** - Implementar a checagem de suporte a elicitação em modo formulário sobre as capacidades informadas por requisição, aceitando a forma completa e a forma compatível e recusando clientes sem suporte com o erro de protocolo exigido.

**5. Emissão de `input_required` na Rodada 1** - Implementar o tratamento de conflito para devolver erro de negócio quando não houver alternativas ou emitir a solicitação única de elicitação em formulário acompanhada do estado interno serializado pronto para selagem na fronteira.

**6. Validação e conclusão na Rodada 2** - Implementar o fluxo de retomada *fail-closed* para conferir integridade do estado desselado e das respostas de entrada, encerrar recusas e cancelamentos sem gravação, validar a alternativa escolhida e reconsultar sua disponibilidade antes de efetivar a reserva.

**7. Tratamento de indisponibilidade concorrente** - Tratar na retomada o caso em que a sala escolhida tenha sido ocupada durante a pausa, preservando a reserva existente e devolvendo erro de negócio sem gravar nem substituir automaticamente a escolha.

## Fase 3 — Integração na ferramenta de reserva e no servidor

**8. Desvio de retomada na ferramenta de reserva** - Estender o registro da ferramenta `reservar_sala` para aceitar o manipulador de retomada e encaminhar qualquer chamada que traga estado ou respostas de elicitação antes da verificação de conflito da sala original. Garantir compatibilidade com o gancho de conflito já existente.

**9. Conexão MRTR na inicialização do servidor** - Conectar os manipuladores de conflito e retomada do módulo MRTR ao registro de reservas na inicialização do processo principal do servidor MCP, mantendo a mesma instância de dados compartilhada.

**10. Alinhamento da transição de conflito** - Remover a dependência do comportamento provisório de conflito nos pontos integrados ao servidor completo para refletir o ciclo MRTR ativo mantendo a estabilidade do restante do contrato.
