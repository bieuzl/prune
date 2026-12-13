# Medições do PRUNE Engine

## Saída do terminal

Comparamos os motores locais em cinco cenários sintéticos com Node.js. Esta tabela mostra três deles. A contagem usa `o200k_base`. As evidências incluem diagnósticos, avisos, totais e estados como SKIP ou TODO conforme o cenário.

| Cenário | PRUNE | Caveman Engine | RTK OSS |
|---|---:|---:|---:|
| TAP com 122 testes, tokens | **1.003** | 6.224 | 41 |
| TAP com 122 testes, evidências presentes | **10/10** | **10/10** | 3/10 |
| 3.000 linhas de progresso, tokens | **44** | 79 | 46 |
| Progresso misturado com DEBUG, tokens | 532 | 139 | **56** |

No TAP, o PRUNE reduziu em **83,9%** a quantidade de tokens exibidos em relação ao Caveman Engine. Ambos preservaram as 10 evidências verificadas. O PRUNE também manteve os blocos de diagnóstico das duas falhas byte a byte. No cenário com DEBUG intercalado, os três preservaram as três evidências verificadas e o RTK gerou a menor saída.

Usamos Caveman Engine bin-v5.1.0 e sqz v2.2.0 sobre a captura via stdin. PRUNE e RTK OSS v1.3.0 envolveram o comando de teste, preservando seu código de saída. O PRUNE usou os modos explícitos de redução do TAP e de prefixos de progresso nesses ensaios. Os registros também incluem os resultados do sqz. [Dados por cenário](engine.jsonl) · [Caveman Engine](https://github.com/JuliusBrussee/caveman/releases/tag/bin-v5.1.0) · [RTK OSS](https://github.com/rtk-ai/rtk/releases/tag/v1.3.0) · [sqz](https://github.com/ojuschugh1/sqz/tree/v2.2.0)

## O que ainda precisa melhorar

1. **Economia na tarefa inteira.** Seis sessões de integração com GPT‑5.6 Luna e esforço baixo produziram correções aprovadas. Nas rodadas com redução automática, a preparação da captura no shell provocou chamadas extras e o consumo total aumentou. A beta pública passou a gerenciar a captura dentro do processo. O consumo total da nova execução ainda precisa ser medido.
2. **Formatos e logs misturados.** As regras mais conservadoras preservam o que não é reconhecido. Queremos melhorar a redução quando progresso, depuração e erros aparecem juntos e adicionar outros formatos com testes de preservação.
3. **Comparação em projetos diferentes.** Repetir a avaliação de ponta a ponta com mais projetos e os plugins completos. Medir tokens por correção verificada, aprovação, tempo e diagnósticos preservados. A comparação atual mediu motores locais e uma configuração por ferramenta.
