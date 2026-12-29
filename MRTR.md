# Gerenciamento de Estado no MCP: MRTR e `requestState`

> **Resumo:** Este documento descreve como o padrão **MRTR (*Multi Round-Trip Request*)** do **Model Context Protocol (MCP)** viabiliza interações em múltiplas rodadas (*human-in-the-loop*, elicitação de dados, confirmações) mantendo os servidores **100% *stateless*** por meio do token opaco `requestState`.

---

## 1. Contexto e Problema

Operações de ferramentas (*tools*) em servidores MCP frequentemente precisam pausar a execução para coletar informações adicionais do usuário ou do cliente (por exemplo, o motivo do fechamento de um ticket ou uma aprovação explícita).

No modelo tradicional ***stateful***:
- O estado da interação fica retido na memória da instância do servidor ou exige persistência de sessão dedicada.
- O *Load Balancer* precisa manter ***sticky sessions*** (afinidade de sessão).
- O consumo de memória cresce durante o tempo de espera do usuário (*think time*).
- *Deploys*, *autoscaling* ou quedas de instância interrompem fluxos em andamento.

---

## 2. Solução: MRTR e `requestState` (*Wire State*)

O MCP resolve esse dilema com o padrão **MRTR (*Multi Round-Trip Request*)**:

1. Quando o servidor precisa de mais dados, ele serializa o ponto de retomada em um token criptografado/assinado chamado **`requestState`**.
2. O servidor devolve `resultType: "input_required"`, as solicitações de entrada (`inputRequests`) e o `requestState`, **encerrando a requisição HTTP imediatamente**.
3. O cliente coleta a resposta do usuário/LLM e faz um ***retry*** da chamada (com um novo `id` JSON-RPC), enviando `inputResponses` junto com o `requestState` intacto.
4. **Qualquer réplica** do servidor valida o `requestState`, restaura o contexto e conclui a operação.

### Comparação Arquitetural: Stateful vs. Stateless (MRTR)

```mermaid
flowchart LR
    subgraph Tradicional["Modelo Tradicional (Stateful)"]
        direction LR
        C1["Cliente"] --> LB1["Load Balancer<br/>(Sticky Session)"]
        LB1 -->|"Sessão presa"| S1A["Servidor A<br/>(Memória de sessão ativa)"]
        LB1 -.->|"Não pode rotear"| S1B["Servidor B"]
    end

    subgraph MRTR["Abordagem MCP MRTR (Stateless)"]
        direction LR
        C2["Cliente"] --> LB2["Load Balancer<br/>(Sem Sticky Session)"]
        LB2 -->|"Round 1"| S2A["Servidor A<br/>(Retorna requestState)"]
        LB2 -->|"Round 2 (Retry + requestState)"| S2B["Servidor B<br/>(Valida e retoma)"]
    end
```

---

## 3. Fluxo de Execução MRTR

Cada rodada é uma requisição JSON-RPC independente. O cliente é responsável apenas por armazenar temporariamente o `requestState` durante o ciclo de elicitação e devolvê-lo sem alterações no *retry*.

```mermaid
sequenceDiagram
    autonumber
    participant U as Usuário / LLM
    participant C as Cliente MCP / Host
    participant LB as Load Balancer
    participant SA as Servidor MCP (Réplica A)
    participant SB as Servidor MCP (Réplica B)

    C->>LB: tools/call (id: 1, params: {ticketId: "12345"})
    LB->>SA: Roteia Round 1

    Note over SA: Processa parcialmente e detecta<br/>que precisa de informação adicional.<br/>Gera token assinado/criptografado (requestState).

    SA-->>LB: resultType: "input_required"<br/>inputRequests: {motivo_fechamento: ...}<br/>requestState: "blob_criptografado"
    LB-->>C: Encerra requisição HTTP (sem sessão aberta)

    C->>U: Solicita entrada (Elicitação):<br/>"Qual o motivo do fechamento do ticket?"
    U-->>C: Responde: "Problema resolvido"

    Note over C: Reenvia a chamada original com novo JSON-RPC id,<br/>incluindo inputResponses e o requestState intacto.

    C->>LB: tools/call (id: 2, params: {ticketId: "12345"},<br/>inputResponses: {motivo_fechamento: ...},<br/>requestState: "blob_criptografado")
    LB->>SB: Roteia Round 2 (qualquer réplica)

    Note over SB: 1. Verifica assinatura/AEAD e TTL<br/>2. Valida vínculo (usuário, método, params)<br/>3. Retoma a execução do ponto salvo

    SB-->>LB: resultType: "complete"<br/>result: {status: "Ticket fechado"}
    LB-->>C: Resposta final concluída
```

---

## 4. Segurança e Validação do `requestState`

Como o `requestState` trafega pelo cliente (ambiente não confiável), o servidor deve tratá-lo como **entrada não confiável (*untrusted input*)** e adotar uma política ***fail-closed***: qualquer falha de validação rejeita a requisição imediatamente.

```mermaid
flowchart TD
    A["Retry recebido no Servidor<br/>(params + inputResponses + requestState)"] --> B{"1. Assinatura / AEAD<br/>válida?"}
    B -- Não --> X["Rejeitar requisição<br/>(Fail-Closed)"]
    B -- Sim --> C{"2. Token dentro<br/>do TTL (não expirado)?"}
    C -- Não --> X
    C -- Sim --> D{"3. Vínculo válido?<br/>(Usuário + Método/Tool +<br/>Hash dos params originais)"}
    D -- Não --> X
    D -- Sim --> E{"4. Limite de rodadas /<br/>Proteção contra replay OK?"}
    E -- Não --> X
    E -- Sim --> F["Desserializar dados inertes<br/>e retomar execução"]
    F --> G{"Precisa de mais<br/>informações?"}
    G -- Sim --> H["Emitir novo requestState<br/>(resultType: input_required)"]
    G -- Não --> I["Concluir operação<br/>(resultType: complete)"]
```

### Pilares e Requisitos Obrigatórios

| Pilar | Requisito Técnico |
| :--- | :--- |
| **Opacidade (*Wire State*)** | O token é opaco para o cliente; ele não deve inspecionar, interpretar nem modificar o valor, apenas reenviá-lo integralmente no *retry*. |
| **Integridade e Confidencialidade** | Proteger com **AEAD** (ex.: AES-GCM, ChaCha20-Poly1305) ou **HMAC** + criptografia. Nunca usar Base64/JSON puro sem autenticação criptográfica. |
| **Vínculo de Contexto (*Binding*)** | Vincular o payload ao `sub`/usuário autenticado, ao nome da *tool*/método MCP e ao *hash* canônico dos parâmetros originais para evitar reuso cruzado. |
| **Expiração (TTL) e *Replay*** | Embutir `iat` e `exp` curtos. Em ações destrutivas ou de uso único, incluir um `nonce`/identificador único e validar consumo único no servidor. |
| **Versionamento e Rotação** | Prefixar/versionar o formato do token (ex.: `v1.<kid>.<payload>`) para suportar *rolling upgrades* e rotação de chaves sem derrubar fluxos ativos. |

---

## 5. Exemplos de Payloads JSON-RPC

### Round 1 — Resposta intermediária (`input_required`)

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "resultType": "input_required",
    "inputRequests": {
      "motivo_fechamento": {
        "method": "elicitation/create",
        "params": {
          "message": "Qual o motivo do fechamento do ticket 12345?"
        }
      }
    },
    "requestState": "v1.k2026.aead_eyJzdGVwIjoiY29uZmlybV9jbG9zZSIsInRpY2tldElkIjoiMTIzNDUifQ..."
  }
}
```

### Round 2 — *Retry* do cliente (novo `id`)

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "fechar_ticket",
    "arguments": {
      "ticketId": "12345"
    },
    "inputResponses": {
      "motivo_fechamento": {
        "action": "accept",
        "content": {
          "motivo": "Problema resolvido"
        }
      }
    },
    "requestState": "v1.k2026.aead_eyJzdGVwIjoiY29uZmlybV9jbG9zZSIsInRpY2tldElkIjoiMTIzNDUifQ..."
  }
}
```

### Round 2 — Resposta final (`complete`)

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "resultType": "complete",
    "content": [
      {
        "type": "text",
        "text": "Ticket 12345 fechado com sucesso. Motivo: Problema resolvido."
      }
    ]
  }
}
```

---

## 6. Checklist de Implementação

- [ ] **Servidor:** Tratar `requestState` como dado *stateless* criptografado com AEAD e chave gerenciada via *secret manager* com suporte a `kid` (rotação de chaves).
- [ ] **Servidor:** Validar `exp`, identidade do usuário, nome da ferramenta e *digest* dos argumentos originais antes de retomar a lógica de negócio.
- [ ] **Servidor:** Limitar o número máximo de rodadas (ex.: `maxRounds`) e o tamanho máximo do `requestState` aceito.
- [ ] **Cliente:** Tratar `requestState` como string opaca e devolvê-la sem alterações no *retry* correspondente, gerando um novo `id` JSON-RPC.
- [ ] **Infraestrutura:** Desabilitar *sticky sessions* para endpoints MCP MRTR, garantindo balanceamento livre entre réplicas.
