# Plano de implementação do host MCP

## Pré-requisitos

- F01–F05 concluídas, com configuração do agente, descoberta, leitura da política e reserva MRTR disponíveis.
- Python 3.10+, `uv` e `mcp==2.0.0` nos dois projetos. Usar as versões de `anyio` e `httpx2` da [especificação](spec.md).
- `MCP_URL` do agente apontando para o endpoint do servidor. Apenas o MCP recebe `REQUEST_STATE_SECRET`.

## Fase única — Host MCP integrado

Os dez passos entregam a mesma interface do host, do primeiro contato com o MCP ao término de cada rodada.

### Comunicação do agente com o MCP

**1. Ambiente do agente** - Declarar as dependências do cliente e atualizar a resolução reproduzível do projeto.

**2. Interface do host** - Expor as operações de pedido inicial e retomada e seus resultados para as próximas ondas.

**3. Transporte** - Centralizar os envios ao endereço configurado e manter a correlação individual das respostas.

**4. Limite de execução** - Delimitar o tempo total de cada envio e distinguir falhas técnicas de rejeições do protocolo e de gravações incertas.

### Primeiro pedido de reserva

**5. Descoberta** - Confirmar a presença da ferramenta antes de prosseguir com a reserva.

**6. Política** - Obter a versão vigente e associá-la ao pedido durante todas as rodadas.

**7. Reserva** - Encaminhar os argumentos recebidos e devolver confirmações, recusas e erros de negócio conforme o contrato do host.

### Pausa e retomada

**8. Elicitação** - Entregar a pergunta e as alternativas na ordem recebida e encerrar a rodada aguardando uma decisão externa.

**9. Continuação** - Encaminhar a decisão explícita preservando o contexto privado e o rastreamento do pedido.

**10. Resultado da retomada** - Tratar a conclusão, a falha ou uma nova pergunta sem misturar contextos de pedidos distintos.
