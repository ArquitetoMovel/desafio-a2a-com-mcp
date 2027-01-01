# Plano de implementação da reserva no caminho livre

## Pré-requisitos

- F01, F02 e F03 concluídas, com carga de dados, transporte stateless `/mcp`, schemas das três ferramentas e validação de política disponíveis.
- Python 3.10+, `uv`, `mcp==2.0.0`, `pydantic==2.14.4` e `REQUEST_STATE_SECRET` válido no processo MCP.

## Fase 1 — Escrita de reservas e contrato de conflito

**1. Compartilhamento nas consultas** - Expor os auxiliares comuns de resposta das ferramentas nas consultas e retirar o desvio provisório da reserva, mantendo as definições e regras compartilhadas conforme a [especificação](spec.md).

**2. Criação em memória** - Implementar a gravação de uma nova reserva na agenda do processo com geração sequencial de identificador, preservação dos dados do pedido e leitura dinâmica da versão da política.

**3. Operação de reserva e gancho de conflito** - Implementar o atendimento completo de `reservar_sala` reutilizando a validação de política e a detecção de conflitos existentes, confirmando reservas livres e delegando conflitos ao gancho preparado para a etapa de MRTR com recusa temporária sem efeito colateral.

## Fase 2 — Integração no servidor MCP

**4. Publicação na inicialização** - Conectar o registro das reservas à inicialização do servidor MCP logo após as consultas, compartilhando a mesma instância de dados e preservando a ordem anunciada das ferramentas.

**5. Compatibilidade da transição anterior** - Alinhar os pontos que assumiam indisponibilidade total da escrita na onda anterior para refletir a reserva ativa no caminho livre e a recusa restrita a conflitos.
