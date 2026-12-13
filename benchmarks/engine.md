# Medições do PRUNE Engine

Este documento reúne os resultados públicos do **PRUNE Engine** em três níveis de medição:

1. **Motores locais (saída do terminal)** — comparação direta contra Caveman Engine, RTK OSS e `sqz`.
2. **7 cenários reais de ferramentas de desenvolvimento** — redução de tokens, preservação de evidências, código de saída e compatibilidade com o hook automático.
3. **Sessões completas ao vivo** — execução de ponta a ponta no Codex (`gpt-5.6-luna`, esforço baixo) com e sem o hook automático.

Todas as contagens de tokens de saída do terminal usam `o200k_base`.

---

## 1. Motores locais (saída do terminal)

Comparamos os motores locais em cenários sintéticos com Node.js ([`engine.jsonl`](engine.jsonl)). As evidências verificam diagnósticos, avisos, totais e estados como `SKIP` ou `TODO`.

| Cenário | Sem filtro | PRUNE `engine-beta-1` | PRUNE `engine-beta-2` | Caveman Engine | RTK OSS |
|---|---:|---:|---:|---:|---:|
| TAP com 122 testes, tokens | 6.224 | **1.003** | **1.003** | 6.224 | 41 |
| TAP com 122 testes, evidências | 10/10 | **10/10** | **10/10** | 10/10 | 3/10 |
| 3.000 linhas de progresso, tokens | 20.020 | **44** | **44** | 79 | 46 |
| Progresso + `DEBUG` intercalados (`MIXED`), tokens | 21.538 | 532 | **100** (`auto`) / **115** (prefixo) | 139 (`trim-2`) | **56** |
| Progresso + `DEBUG` intercalados (`MIXED`), evidências | 3/3 | 3/3 | **3/3** | 3/3 | 3/3 |

Destaques:

- No **TAP com 122 testes**, o PRUNE reduziu **83,9%** dos tokens em relação ao Caveman Engine mantendo **10/10 evidências** e os blocos de diagnóstico das duas falhas byte a byte. O RTK produziu menos tokens (41), mas preservou apenas **3/10** evidências.
- No cenário **`MIXED` (`INFO` + `DEBUG` intercalados)** — que era a principal lacuna apontada na `engine-beta-1` (532 tokens) —, a `engine-beta-2` passou a compactar para **100 tokens** em `--format auto` (e **115 tokens** com `--progress-prefix`), superando os **139 tokens** do Caveman `trim-2` com **3/3 evidências** mantidas.

Referências usadas na comparação local: [Caveman Engine bin-v5.1.0](https://github.com/JuliusBrussee/caveman/releases/tag/bin-v5.1.0), [RTK OSS v1.3.0](https://github.com/rtk-ai/rtk/releases/tag/v1.3.0) e [sqz v2.2.0](https://github.com/ojuschugh1/sqz/tree/v2.2.0). Os dados completos dos 5 cenários iniciais (incluindo `sqz`) estão em [`engine.jsonl`](engine.jsonl).

---

## 2. Sete cenários reais de ferramentas (`engine-realworld.jsonl`)

Medimos o PRUNE Engine (`--format auto --keep-failure-log`) em sete saídas representativas de repositórios e suítes reais, verificando: redução de tokens, retenção de todas as evidências de diagnóstico, preservação do código de saída e reescrita pelo hook automático ([`engine-realworld.jsonl`](engine-realworld.jsonl)).

| Cenário | Comando | Bruto (tokens) | PRUNE (tokens) | Redução | Evidências | `--inspect` (tokens) |
|---|---|---:|---:|---:|---:|---:|
| 1.000 arquivos staged | `git status --short` | 10.013 | **105** | **−99,0%** | 4/4 | — |
| Diff com lockfile + código | `git diff` | 5.382 | **211** | **−96,1%** | 6/6 | — |
| 120 testes Node (`spec`) | `node --test suite.test.cjs` | 2.189 | **741** | **−66,1%** | 10/10 | 96 |
| 200 testes Python (`-v`) | `pytest -v` | 4.373 | **585** | **−86,6%** | 9/9 | 72 |
| 100 suítes Vitest | `vitest run` | 2.091 | **649** | **−69,0%** | 6/6 | 77 |
| 150 testes Rust | `cargo test` | 2.187 | **371** | **−83,0%** | 8/8 | 69 |
| 120 testes Go (`-v`) | `go test -v ./...` | 2.571 | **249** | **−90,3%** | 7/7 | 72 |
| **Total (7 cenários)** | — | **28.806** | **2.911** | **−89,9%** | **50/50** | — |

Em todos os 7 cenários, `exit_preserved` e `hook_rewritten` foram `true`. Nos 5 cenários de falha de teste, uma consulta cirúrgica com `--inspect` custou entre **69 e 96 tokens** adicionais.

---

## 3. Sessões completas ao vivo com hook automático

### 3.1 Hook automático em testes extensos ([`engine-auto.jsonl`](engine-auto.jsonl))

Oito sessões independentes no Codex (`gpt-5.6-luna`, esforço baixo, 2 repetições por braço). Todas as 8 produziram correções verificadas (`verified: true`).

| Cenário | Braço | Tokens totais (média) | Sem cache + saída (média) | Saída da suíte (chars) | Variação (totais) |
|---|---|---:|---:|---:|---:|
| **TAP (402 testes)** | Controle (`base`) | 197.516,5 | 42.444,5 | 74.351 | — |
| **TAP (402 testes)** | PRUNE hook (`auto`) | **104.402,5** | **10.450,5** | **2.819** | **−47,1%** |
| **Progresso ruidoso** | Controle (`base`) | 125.046,0 | 22.774,0 | 207.870 | — |
| **Progresso ruidoso** | PRUNE hook (`auto`) | **108.345,0** | **16.505,0** | **564** | **−13,4%** |
| **Média combinada** | Controle vs PRUNE | 161.281,3 → **106.373,8** | 32.609,3 → **13.477,8** | — | **−34,0%** |

O hook interceptou e compactou 100% das chamadas da suíte (2/2 por sessão), eliminando a preparação manual de captura no shell que havia encarecido a etapa anterior.

### 3.2 Sessões comparativas: Controle vs Caveman vs PRUNE completo ([`engine-sessions.jsonl`](engine-sessions.jsonl))

Vinte sessões no Codex (`gpt-5.6-luna`, esforço baixo, 2 repetições por configuração; 100% aprovadas) comparando controle, Caveman, skill `v0.5` isolada (em `grande-clean`) e `prune-full` (skill + PRUNE Engine com hook).

| Cenário | Braço | Tokens totais (média) | Sem cache + saída (média) | Saída do terminal (chars) | Reescritas / compactações |
|---|---|---:|---:|---:|---:|
| **`node-spec`** (`node --test`) | Controle | 129.528,5 | 21.368,5 | 22.573 | 0 / 0 |
| **`node-spec`** (`node --test`) | Caveman | 132.672,5 | 23.168,5 | 22.654 | 0 / 0 |
| **`node-spec`** (`node --test`) | **PRUNE completo** | **120.797,0** (−6,7%) | **14.813,0** (**−30,7%**) | **3.668** (−83,8%) | 2–4 / 2 |
| **`grande-clean`** (1.000 módulos) | Controle | 156.964,0 | 22.564,0 | 112.244 | 0 / 0 |
| **`grande-clean`** (1.000 módulos) | Caveman | 149.351,5 | 23.207,5 | 111.559 | 0 / 0 |
| **`grande-clean`** (1.000 módulos) | Skill v0.5 isolada | 130.955,0 | 24.715,0 | 59.807 | 0 / 0 |
| **`grande-clean`** (1.000 módulos) | **PRUNE completo** | **107.586,5** (**−31,5%**) | **19.138,5** (−15,2%) | **6.244** (−94,4%) | 0–1 / 0 |
| **`grande-staged`** (1.000 staged) | **Controle** | **127.872,5** | **23.616,5** | **31.799** | 0 / 0 |
| **`grande-staged`** (1.000 staged) | PRUNE completo | 178.839,5 | 28.567,5 | 55.639 | 1 / 0 |
| **`grande-staged`** (1.000 staged) | Caveman | 231.236,5 | 36.740,5 | 126.858 | 0 / 0 |

---

## 4. Limitações honestas e próximos passos

1. **Por que `grande-staged` não compactou no hook:** nas duas tentativas de `grande-staged`, o modelo encadeou `git status` com outros comandos usando operadores de shell (`&&` / `;`). Como o hook é estritamente *fail-closed* e só reescreve comandos isolados, `compacted` ficou em `0` e os turnos extras elevaram o total de `prune-full` acima do controle (embora ainda 22,7% abaixo do Caveman). Avaliar regras seguras para cadeias simples sem comprometer o isolamento de shell continua no roadmap.
2. **Amostras pequenas em sessões ao vivo:** duas repetições por braço em projetos sintéticos mostram tendências claras (e expõem casos em que o PRUNE perde), mas têm variância relevante entre turnos do modelo.
3. **Variedade de agentes e modelos:** os testes unitários e o instalador cobrem Codex, Claude Code, Gemini CLI e OpenCode, mas as medições ao vivo publicadas acima foram executadas apenas no Codex com `gpt-5.6-luna`. Medições equivalentes nos demais agentes e em repositórios reais maiores são o próximo passo.
