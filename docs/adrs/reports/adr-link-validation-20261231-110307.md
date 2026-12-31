# Relatório de validação de ADRs

| Verificação | Resultado |
|---|---|
| Nome segue `^ADR-\d{3}-[a-z0-9]+(-[a-z0-9]+)*\.md$` | 9 de 9 |
| Número do arquivo coincide com o título H1 | 9 de 9 |
| Sete seções MADR, na ordem, sem blocos de código | 9 de 9 |
| No máximo 3 opções e de 3 a 5 referências | 9 de 9 |
| Entre 100 e 250 linhas | 8 de 9. Apenas ADR-008 tem 98 linhas, mantido sem alteração no corpo para preservar a regra do `adr-link` |
| Arquivos e faixas de linhas citados existem | 9 de 9 (45 referências) |
| Vínculos têm o inverso correspondente e respeitam o limite de 3 | 9 de 9 (8 dependências e 8 relações) |
| Links relativos de `docs/adrs/` apontam para arquivos existentes | Todos (0 links quebrados) |
| Perguntas `[NEEDS INPUT]` pendentes ou arquivos em `needs-input/` | 0 (ADR-005 e ADR-007 resolvidos e promovidos) |

A validação confirma formato, caminhos, reciprocidade e encerramento de todas as pendências `[NEEDS INPUT]`.
