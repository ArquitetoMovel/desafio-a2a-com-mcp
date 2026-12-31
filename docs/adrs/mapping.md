# Codebase Architecture Mapping

## Project Overview

**A Ponte: Central de Salas** reserva as cinco salas de reunião da Hill Valley Tech por meio de um agente A2A 1.0 que usa, por dentro, um servidor MCP. São dois processos HTTP em Python 3.10+, sem LLM, sem banco de dados e sem autenticação. O objetivo é ligar o ciclo MRTR do MCP à pausa de uma Task A2A.

```mermaid
flowchart LR
    C["Cliente A2A"] -->|"POST /a2a"| A["agente (7300)<br/>a2a.py, tarefas.py"]
    A --> H["host_mcp.py"]
    H -->|"POST /mcp"| T["servidor-mcp (7301)<br/>transporte.py"]
    T --> R["consultas.py, reservas.py"]
    R --> M["mrtr.py"]
    R --> D["dominio.py"]
    D -->|"leitura na inicialização"| F["dados/"]
```

## Technology Stack

| Área | Tecnologia |
|---|---|
| Linguagem e pacotes | Python 3.10+ e `uv`, com um manifesto e um lock por processo |
| MCP | SDK oficial `mcp==2.0.0`, revisão `2026-07-28`, Streamable HTTP sem sessão |
| A2A | Perfil textual da versão 1.0 em JSON-RPC 2.0, implementado no projeto |
| HTTP no servidor MCP e no agente | Starlette e Uvicorn, em `127.0.0.1` |
| Cliente HTTP do agente | `httpx2` com `anyio` |
| Validação e schemas | `pydantic==2.14.4` |
| Proteção de estado | AES-256-GCM com HKDF-SHA256, fornecidos pelo SDK MCP |
| Persistência | Memória de cada processo. Não há banco, cache, fila ou serviço em nuvem |
| Testes | `unittest` e `validador/validar.py` com 36 verificações |

As versões de Starlette, Uvicorn, `anyio` e `httpx2` mudam conforme o Python seja anterior a 3.11 ou não.

## Context Notes

**Arquivos de Origem**: `docs/PRD.md`, as specs `docs/F01-*` a `docs/F09-*`, `MRTR.md`, `README.md`, `AGENTS.md` e o enunciado original, disponível em `git show 263f17e:README.md`.

**Principais Insights**:

- **Padrões mencionados**: servidor sem sessão, MRTR, rejeição em caso de dúvida, estado privado por Task e agente opaco.
- **Domínios de negócio**: catálogo de salas, agenda, política de uso e reserva.
- **Limites documentados**: o agente traduz protocolo e o servidor decide regras de sala. O código segue essa divisão.
- **Tecnologias documentadas e encontradas**: coincidem com os manifestos.
- **Discrepâncias**:
  - `AGENTS.md` ainda afirma que `servidor-mcp/` e `agente/` contêm apenas `.gitkeep` e que não há comandos nem testes. As duas aplicações estão implementadas.
  - `MRTR.md` recomenda uso único do token em ações desse tipo e rotação de chaves. O código não implementa nenhum dos dois, e as specs não registram o motivo. Ver ADR-005.
  - As specs não registram a avaliação de um SDK A2A. Ver ADR-007.

## System Modules

### Module Index

1. INFRA - Inicialização e empacotamento: configuração, processos e dependências
2. TRANSPORTE - Entrada MCP: Streamable HTTP, validação e registro de operações
3. DOMINIO - Salas e agenda: dados, política, consultas e gravação
4. MRTR - Conflito e retomada: alternativas, elicitação e estado protegido
5. HOST - Cliente MCP do agente: descoberta, rodadas e falhas
6. A2A - Interface pública e Tasks: card, métodos e máquina de estados
7. QUALIDADE - Testes e conformidade: suítes por funcionalidade e ponta a ponta

### INFRA: Inicialização e empacotamento

**Propósito**: ler o ambiente, falhar cedo em configuração inválida e iniciar cada servidor.
**Localização**: `servidor-mcp/servidor.py`, `agente/agente_salas.py`, `*/pyproject.toml`, `*/uv.lock`
**Componentes Principais**: `ConfigMCP`, `ConfigAgente`, `configurar`, `registrar`, `main`
**Tecnologias**: `uv`, Uvicorn
**Dependências**: compõe os demais módulos do respectivo processo
**Padrões**: configuração por ambiente e montagem das dependências em `main`
**Escopo**: Pequeno - 6 arquivos
**ADRs**: 001

### TRANSPORTE: Entrada MCP

**Propósito**: validar cada requisição HTTP, registrá-la e encaminhá-la ao SDK.
**Localização**: `servidor-mcp/transporte.py`
**Componentes Principais**: `Registro`, `_validar`, `criar_app`, `criar_seguranca`
**Tecnologias**: `mcp.server.Server`, Starlette
**Dependências**: SDK MCP. Recebe a configuração de INFRA
**Padrões**: camada ASGI na borda, middleware e registro de operações
**Escopo**: Pequeno - 1 arquivo
**ADRs**: 002

### DOMINIO: Salas e agenda

**Propósito**: carregar os dados, aplicar a política, detectar conflitos e gravar reservas.
**Localização**: `servidor-mcp/dominio.py`, `servidor-mcp/consultas.py`, `servidor-mcp/reservas.py`
**Componentes Principais**: `Dados`, `validar_intervalo`, `buscar_conflitos`, `criar_reserva`
**Tecnologias**: Pydantic
**Dependências**: `dados/`, em modo somente leitura, e o `Registro` de TRANSPORTE
**Padrões**: estado em memória por instância e callbacks injetados para conflito e retomada
**Escopo**: Pequeno - 3 arquivos
**ADRs**: 003

### MRTR: Conflito e retomada

**Propósito**: oferecer alternativas e concluir a reserva em uma segunda requisição.
**Localização**: `servidor-mcp/mrtr.py`, com a proteção do token em `servidor-mcp/transporte.py`
**Componentes Principais**: `calcular_alternativas`, `suporta_elicitation_form`, `ao_conflitar`, `ao_retomar`
**Tecnologias**: `RequestStateSecurity` e `RequestStateBoundary` do SDK
**Dependências**: DOMINIO e TRANSPORTE
**Padrões**: estado transportado pelo cliente e rejeição em caso de dúvida
**Escopo**: Pequeno - 1 arquivo próprio
**ADRs**: 004 e 005

### HOST: Cliente MCP do agente

**Propósito**: descobrir a ferramenta, ler a política e executar uma rodada por vez.
**Localização**: `agente/host_mcp.py`
**Componentes Principais**: `HostMCP`, `Pausa`, `Completo`, `FalhaMCP`
**Tecnologias**: `httpx2`, `anyio`, `mcp.types`
**Dependências**: servidor MCP por HTTP
**Padrões**: resultado como valor imutável, prazo único e nenhuma repetição automática
**Escopo**: Pequeno - 1 arquivo
**ADRs**: 006

### A2A: Interface pública e Tasks

**Propósito**: publicar o card, atender `SendMessage` e `GetTask` e manter as Tasks.
**Localização**: `agente/a2a.py`, `agente/tarefas.py`
**Componentes Principais**: `criar_app`, `_despachar`, `Tarefas`, `ErroA2A`
**Tecnologias**: Starlette
**Dependências**: HOST
**Padrões**: adaptador de protocolo, máquina de estados e estado privado separado do público
**Escopo**: Pequeno - 2 arquivos
**ADRs**: 007, 008 e 009

### QUALIDADE: Testes e conformidade

**Propósito**: verificar cada funcionalidade, a ponte completa e as restrições de entrega.
**Localização**: `servidor-mcp/tests/`, `agente/tests/`, `validador/`, `exemplos/wire/`
**Componentes Principais**: suítes por funcionalidade, `test_conformidade_e2e.py`, `validar.py`
**Tecnologias**: `unittest`, `jsonschema`
**Dependências**: todos os módulos. `validador/` e `exemplos/` não podem ser alterados
**Escopo**: Médio - 14 arquivos de teste, além do validador e de 11 exemplos
**ADRs**: nenhum. As escolhas são locais ou impostas pelo desafio

## Cross-Cutting Concerns

- **Infraestrutura**: dois processos locais, sem containers ou deploy.
- **Autenticação**: fora de escopo. O servidor MCP restringe `Host` e `Origin` a endereços locais.
- **Camada de dados**: listas e dicionários em memória, perdidos no encerramento.
- **Camada de API**: JSON-RPC 2.0 nos dois processos, com contratos em `exemplos/wire/`.
- **Observabilidade**: eventos JSON em `stderr` e `traceparent` propagado do cliente A2A até o MCP.
- **Integrações**: nenhuma externa. A única chamada de rede é do agente para o servidor MCP.
