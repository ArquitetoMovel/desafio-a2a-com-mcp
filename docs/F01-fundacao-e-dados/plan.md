# Plano de implementação da fundação e carga de dados

## Pré-requisitos

- Python 3.10+ e `uv` com acesso ao SDK oficial `mcp==2.0.0`.
- Arquivos originais em `dados/` disponíveis para leitura.
- `REQUEST_STATE_SECRET` no ambiente do MCP para a inicialização válida, conforme a [especificação](spec.md).

## Fase 1 — Inicialização independente do MCP e do agente

**1. Projetos** - Preparar os dois ambientes reproduzíveis e suas entradas executáveis.

**2. Configuração e diagnóstico** - Disponibilizar os endereços de cada processo e a chave privada do servidor. Comunicar falhas de configuração sem revelar dados sensíveis.

**3. Domínio do MCP** - Carregar o catálogo, a agenda inicial e a política. Disponibilizar a sequência de novas reservas e impedir a inicialização com carga incompleta.

**4. Inicialização dos processos** - Integrar as entradas aos respectivos recursos e anunciar a prontidão de cada processo após o sucesso da inicialização.
