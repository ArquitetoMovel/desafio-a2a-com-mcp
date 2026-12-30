# Plano de implementação do transporte MCP

## Pré-requisitos

- F01 concluída, com configuração, dados e logger disponíveis.
- Python 3.10+, `uv`, SDK `mcp==2.0.0` e `REQUEST_STATE_SECRET` válido no ambiente do servidor.

## Fase 1 — Transporte e despacho stateless

**1. Servidor MCP** - Preparar o aplicativo HTTP e sua execução reproduzível no projeto do servidor.

**2. Entrada HTTP** - Aplicar o contrato de requisição da [especificação](spec.md) e garantir respostas de erro consistentes antes da execução de qualquer operação.

**3. Descoberta e registro** - Publicar a identidade e as capacidades do servidor. Disponibilizar listagem e despacho para as ferramentas e os recursos das ondas seguintes.

**4. Contexto e observabilidade** - Isolar metadados por chamada e registrar todas as requisições recebidas sem divulgar dados privados.

**5. Processo** - Integrar o transporte à inicialização de F01, anunciar prontidão quando a porta estiver disponível e manter o servidor em execução.
