# Plano de implementação do servidor A2A

## Pré-requisitos

- F01 a F06 concluídas, com configuração e host disponíveis no agente.
- Python 3.10+, `uv`, `mcp==2.0.0` e versões ASGI da [especificação](spec.md).
- `AGENTE_PORT` e `MCP_URL` de F01. Somente o processo MCP recebe `REQUEST_STATE_SECRET`.

## Fase única — Da mensagem à consulta da Task

Os contratos do §5 permitem desenvolver a máquina de estados e a camada HTTP em paralelo.

### Ciclo de vida da Task

**1. Repositório** - Associar identidade, contexto e histórico a cada Task e separar os dados privados das consultas públicas.

**2. Pedido inicial** - Reconhecer o comando de reserva e iniciar a Task com o contexto de rastreamento recebido.

**3. Reserva** - Encaminhar o pedido ao host e produzir a confirmação com a política vigente e os dados da reserva.

**4. Pausa** - Preservar a pergunta recebida e apresentar as alternativas da rodada.

**5. Continuação** - Processar a decisão na mesma Task e refletir confirmação, nova pergunta ou cancelamento.

**6. Falhas** - Encerrar a Task com o diagnóstico apropriado, incluindo o aviso de gravação incerta quando aplicável.

**7. Estados terminais** - Liberar a pausa e preservar o resultado e o histórico contra continuações indevidas.

### Interface pública

**8. Ambiente do agente** - Declarar as dependências HTTP e atualizar a resolução reproduzível do projeto.

**9. Descoberta** - Publicar o card com a interface configurada e a habilidade de reserva.

**10. Despacho** - Receber mensagens e consultas, aplicar a negociação de versão e devolver os resultados e erros próprios de cada método.

**11. Inicialização** - Conectar as rotas ao repositório e ao host no processo do agente. Anunciar a prontidão e informar falhas de inicialização.
