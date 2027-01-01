# ADR-005: Proteção AEAD do requestState pelo SDK

**Status:** Accepted  
**Date:** 2026-12-30

**Depends on:**

- [ADR-002: SDK MCP de baixo nível com validação ASGI na borda](../TRANSPORTE/ADR-002-sdk-mcp-de-baixo-nivel-com-validacao-asgi-na-borda.md)
- [ADR-004: Conflito de sala resolvido por MRTR sem sessão](./ADR-004-conflito-resolvido-por-mrtr-sem-sessao.md)

**Related to:**

- [ADR-009: Pausa MRTR traduzida em Task com estado privado](../A2A/ADR-009-pausa-mrtr-como-task-com-estado-privado.md)

## Context and Problem Statement

O `requestState` do ciclo MRTR sai do servidor, passa pelo cliente e volta.
Deve ser tratado como entrada controlada por um atacante. Um JSON em base64
sem autenticação funcionaria no caminho feliz e permitiria trocar sala,
horário ou alternativas.

O enunciado exige HMAC ou AEAD, expiração entre 5 e 30 minutos e chave de pelo
menos 32 bytes vinda de `REQUEST_STATE_SECRET`. O token também precisa
continuar válido depois do reinício do servidor, o que descarta uma chave
gerada por processo.

O SDK `mcp==2.0.0` oferece `RequestStateSecurity` e `RequestStateBoundary`. Os
padrões não bastavam ao projeto, porque a política efêmera perde a chave no
reinício e o TTL de fábrica é de 600 segundos.

## Decision Drivers

- Qualquer adulteração ou expiração deve ser rejeitada com `-32602`, sem
  gravação.
- O token deve sobreviver ao reinício do servidor com a mesma chave.
- O segredo não pode ter valor padrão, aparecer em log ou ser versionado.
- O token deve ficar vinculado à ferramenta e aos argumentos originais.
- A solução deve encaixar no `Server` de baixo nível já adotado.

## Considered Options

1. Middleware `RequestStateBoundary` do SDK com chave, TTL e audiência explícitos
2. Criptografia ou HMAC manual em `mrtr.py`
3. Migração do servidor para `MCPServer`

## Decision Outcome

Chosen option: "Middleware `RequestStateBoundary` do SDK com chave, TTL e
audiência explícitos", porque usa o mecanismo oficial sem alterar a
arquitetura de transporte. A configuração define TTL de 900 segundos e a
audiência fixa `central-de-salas`. A inicialização falha se o segredo estiver
ausente, não for hexadecimal ou tiver menos de 32 bytes.

## Pros and Cons of the Options

### Middleware `RequestStateBoundary` do SDK com chave, TTL e audiência explícitos

- Bom, porque usa AES-256-GCM com chave derivada por HKDF-SHA256, mantidos
  pelo SDK oficial.
- Bom, porque o SDK já vincula método, ferramenta, resumo dos argumentos e
  audiência, e recusa em caso de dúvida.
- Bom, porque os handlers trabalham com texto claro e não manipulam
  criptografia.
- Ruim, porque o formato do token fica atrelado ao SDK.
- Ruim, porque não oferece controle de uso único do token.

### Criptografia ou HMAC manual em `mrtr.py`

- Bom, porque dá controle total do formato e a possibilidade de incluir uso
  único.
- Ruim, porque transfere ao projeto a responsabilidade por primitivas e
  vínculos já resolvidos no SDK.
- Ruim, porque foi descartada na spec de F05.

### Migração do servidor para `MCPServer`

- Bom, porque o middleware viria instalado pelo próprio SDK.
- Ruim, porque exigiria refazer o `Registro` e o transporte entregues em F02 a
  F04.

## Consequences

O token sobrevive ao reinício enquanto a chave e a audiência forem iguais.
Trocar a chave invalida as pausas ativas, porque o servidor configura uma
única chave, embora o SDK aceite uma lista. O impacto é limitado ao TTL de 15
minutos. A rotação sem interrupção fica fora do escopo atual; caso passe a ser
exigida, o caminho de evolução consiste em aceitar múltiplas chaves em
`REQUEST_STATE_SECRET` e fornecê-las em ordem de precedência a
`RequestStateSecurity(keys=...)`.

O token não é de uso único. Em teste feito para este ADR, o mesmo
`requestState` aceitou `sala-fusca` e depois `sala-mirante`, criando duas
reservas. A revalidação da agenda só impede repetir a mesma sala. O agente
descarta a pausa ao concluir a Task, portanto o caso exige um cliente que
chame o MCP diretamente. O `MRTR.md` recomenda uso único para esse tipo de
ação, mas, no escopo atual sem autenticação de usuários e sem armazenamento
compartilhado, a reutilização dentro do TTL por chamadas diretas ao MCP é um
risco aceito e documentado. Adotar uso único no futuro exigirá registrar o
consumo do token em armazenamento compartilhado até a expiração.

Sem autenticação de usuários, o token não fica vinculado a uma identidade, e
quem o possuir dentro do prazo pode usá-lo com os argumentos originais. Além
disso, o motivo real de uma recusa vai para o logger do SDK, silenciado na
inicialização, e a investigação começa só com a mensagem genérica.

## References

- `servidor-mcp/transporte.py:33-42`
- `servidor-mcp/transporte.py:186-191`
- `servidor-mcp/servidor.py:22-34`
- `servidor-mcp/mrtr.py:87-112`
- `docs/F05-mrtr-request-state/spec.md:31-49`
