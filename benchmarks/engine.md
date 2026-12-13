# Medições do PRUNE (`v0.6.0-beta` · Engine `1.0.0-beta.3`)

Este documento reúne todos os resultados públicos e reproduzíveis do **PRUNE** em quatro camadas de medição:

1. **32 sessões ao vivo pareadas (`turn-master-sessions.jsonl`)** — avaliação unificada da release `v0.6.0-beta` (`SKILL.md` 566 tokens + hook `1.0.0-beta.3`) contra controle, Caveman e `v0.5` em 4 cenários.
2. **7 cenários reais de ferramentas de desenvolvimento (`engine-realworld.jsonl`)** — redução de tokens, preservação de evidências, código de saída e reescrita pelo hook automático.
3. **Motores locais na saída do terminal (`engine.jsonl`)** — comparação direta contra Caveman Engine (`trim-2`), RTK OSS e `sqz`.
4. **Séries históricas (`engine-auto.jsonl`, `engine-sessions.jsonl`, `trials.jsonl`)** — medições anteriores mantidas para rastreabilidade da evolução do projeto.

Todas as contagens de saída de terminal usam `o200k_base`. Para recalcular e auditar integridade localmente sem chaves de API, execute `python3 -B benchmarks/verify.py`.

---

## 1. Release `v0.6.0-beta`: 32 sessões ao vivo pareadas (`turn-master-sessions.jsonl`)

Trinta e duas sessões completas ao vivo (`gpt-5.6-luna`, esforço baixo, 2 repetições por célula, **32/32 correções verificadas**) comparando quatro braços em quatro cenários (`grande-clean`, `grande-staged`, `logs`, `node-spec`):

- **`controle`**: sem skill e sem hook.
- **`caveman`**: `SKILL.md` oficial do Caveman (1.158 tokens), sem hook externo.
- **`v05`**: skill `v0.5.0-beta` (304 tokens), sem hook.
- **`turn-master` (PRUNE `v0.6.0-beta`)**: `SKILL.md` (566 tokens) + PRUNE Engine `1.0.0-beta.3` com hook automático.

### Média geral nos 4 cenários (8 sessões por braço)

| Braço | Tokens totais | vs Controle | vs Caveman | vs `v0.5` | Sem cache + saída | Comandos/sessão | Tempo médio | Saída terminal (chars) | Aprovação |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Controle | 152.339,0 | — | +0,4% | +18,2% | 27.827,0 | 4,75 | 41,11s | 71.409,8 | 8/8 |
| Caveman (`SKILL.md`)* | 151.786,9 | −0,4% | — | +17,7% | 24.170,9 | 4,75 | 53,75s | 72.744,8 | 8/8 |
| PRUNE `v0.5` (304 tok) | 128.915,9 | −15,4% | −15,1% | — | 21.411,9 | 4,88 | 51,11s | 32.676,2 | 8/8 |
| **PRUNE `v0.6.0-beta` (566 tok + hook)** | **111.742,4** | **−26,6%** | **−26,4%** | **−13,3%** | **21.374,4** | **3,88** | **32,19s** | **28.855,4** | **8/8** |

### Detalhamento por cenário (2 sessões por braço)

| Cenário | Braço | Tokens totais (média) | vs Controle | Sem cache + saída | Comandos | Tempo médio | Saída (chars) | Reescritas / compactações |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`grande-clean`** | Controle | 163.006,5 | — | 27.262,5 | 4,5 | 43,37s | 121.196,0 | 0 / 0 |
| **`grande-clean`** | Caveman* | 193.854,0 | +18,9% | 27.454,0 | 5,5 | 56,64s | 115.470,0 | 0 / 0 |
| **`grande-clean`** | PRUNE `v0.5` | 147.415,0 | −9,6% | 27.991,0 | 5,0 | 52,59s | 27.359,0 | 0 / 0 |
| **`grande-clean`** | **PRUNE `v0.6.0-beta`** | **105.801,0** | **−35,1%** | **16.137,0** | **4,0** | **41,02s** | **11.671,0** | 0 / 0 |
| **`grande-staged`** | Controle | 216.950,0 | — | 46.262,0 | 5,5 | 32,27s | 140.166,5 | 0 / 0 |
| **`grande-staged`** | Caveman* | 140.044,5 | −35,4% | 24.396,5 | 4,0 | 43,47s | 70.027,0 | 0 / 0 |
| **`grande-staged`** | PRUNE `v0.5` | **128.755,0** | −40,7% | **17.779,0** | 4,5 | 42,86s | **38.281,5** | 0 / 0 |
| **`grande-staged`** | **PRUNE `v0.6.0-beta`** | **135.016,0** | **−37,8%** | 29.672,0 | **3,0** | **24,57s** | 56.183,5 | 0 / 0 |
| **`logs`** | Controle | 107.178,0 | — | **13.546,0** | 4,5 | 29,68s | **1.731,0** | 0 / 0 |
| **`logs`** | Caveman* | 130.963,0 | +22,2% | 25.363,0 | 4,5 | 53,80s | 82.847,0 | 0 / 0 |
| **`logs`** | PRUNE `v0.5` | 114.992,5 | +7,3% | 17.840,5 | 5,5 | 67,64s | 42.501,0 | 0 / 0 |
| **`logs`** | **PRUNE `v0.6.0-beta`** | **89.556,5** | **−16,4%** | 15.316,5 | **3,5** | **29,46s** | 42.289,0 | 0–1 / 0–1 |
| **`node-spec`** | Controle | 122.221,5 | — | 24.237,5 | **4,5** | 59,12s | 22.545,5 | 0 / 0 |
| **`node-spec`** | Caveman* | 142.286,0 | +16,4% | **19.470,0** | 5,0 | 61,09s | 22.635,0 | 0 / 0 |
| **`node-spec`** | PRUNE `v0.5` | 124.501,0 | +1,9% | 22.037,0 | **4,5** | 41,37s | 22.563,5 | 0 / 0 |
| **`node-spec`** | **PRUNE `v0.6.0-beta`** | **116.596,0** | **−4,6%** | 24.372,0 | 5,0 | **33,72s** | **5.278,0** | **3 / 2** |

\* O braço `caveman` nas sessões ao vivo avalia somente a `SKILL.md` oficial do Caveman, sem hook de compactação.

---

## 2. Sete cenários reais de ferramentas (`engine-realworld.jsonl`)

Medimos o PRUNE Engine (`--format auto --keep-failure-log`) em sete saídas representativas de repositórios e suítes reais, verificando redução de tokens, retenção de todas as evidências de diagnóstico, preservação do código de saída e reescrita pelo hook automático ([`engine-realworld.jsonl`](engine-realworld.jsonl)):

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

## 3. Motores locais na saída do terminal (`engine.jsonl`)

Comparamos os motores locais diretamente em cenários sintéticos com Node.js ([`engine.jsonl`](engine.jsonl)). As evidências verificam diagnósticos, avisos, totais e estados como `SKIP` ou `TODO`:

| Cenário | Sem filtro | PRUNE `beta-1` | PRUNE atual (`1.0.0-beta.3`) | Caveman Engine | RTK OSS |
|---|---:|---:|---:|---:|---:|
| TAP com 122 testes, tokens | 6.224 | **1.003** | **1.003** | 6.224 | 41 |
| TAP com 122 testes, evidências | 10/10 | **10/10** | **10/10** | 10/10 | 3/10 |
| 3.000 linhas de progresso, tokens | 20.020 | **44** | **44** | 79 | 46 |
| Progresso + `DEBUG` intercalados (`MIXED`), tokens | 21.538 | 532 | **100** (`auto`) / **115** (prefixo) | 139 (`trim-2`) | **56** |
| Progresso + `DEBUG` intercalados (`MIXED`), evidências | 3/3 | 3/3 | **3/3** | 3/3 | 3/3 |

Referências usadas na comparação local: [Caveman Engine bin-v5.1.0](https://github.com/JuliusBrussee/caveman/releases/tag/bin-v5.1.0), [RTK OSS v1.3.0](https://github.com/rtk-ai/rtk/releases/tag/v1.3.0) e [sqz v2.2.0](https://github.com/ojuschugh1/sqz/tree/v2.2.0). Os dados completos dos 5 cenários iniciais (incluindo `sqz`) estão em [`engine.jsonl`](engine.jsonl).

---

## 4. Séries históricas de sessões (`engine-auto.jsonl`, `engine-sessions.jsonl`)

### 4.1 Hook automático em testes extensos ([`engine-auto.jsonl`](engine-auto.jsonl))

Oito sessões independentes (`gpt-5.6-luna`, esforço baixo, 2 repetições por braço; 8/8 verificadas):

| Cenário | Braço | Tokens totais (média) | Sem cache + saída (média) | Saída da suíte (chars) | Variação (totais) |
|---|---|---:|---:|---:|---:|
| **TAP (402 testes)** | Controle (`base`) | 197.516,5 | 42.444,5 | 74.351 | — |
| **TAP (402 testes)** | PRUNE hook (`auto`) | **104.402,5** | **10.450,5** | **2.819** | **−47,1%** |
| **Progresso ruidoso** | Controle (`base`) | 125.046,0 | 22.774,0 | 207.870 | — |
| **Progresso ruidoso** | PRUNE hook (`auto`) | **108.345,0** | **16.505,0** | **564** | **−13,4%** |
| **Média combinada** | Controle vs PRUNE | 161.281,3 → **106.373,8** | 32.609,3 → **13.477,8** | — | **−34,0%** |

### 4.2 Sessões comparativas anteriores ([`engine-sessions.jsonl`](engine-sessions.jsonl))

Vinte sessões (`gpt-5.6-luna`, esforço baixo, 2 repetições por configuração; 20/20 verificadas) anteriores à introdução do orçamento de turnos na `SKILL.md` (`v0.6.0-beta`) e das cadeias seguras `&&`/`;` no hook:

| Cenário | Braço | Tokens totais (média) | Sem cache + saída (média) | Saída do terminal (chars) | Reescritas / compactações |
|---|---|---:|---:|---:|---:|
| **`node-spec`** (`node --test`) | Controle | 129.528,5 | 21.368,5 | 22.573 | 0 / 0 |
| **`node-spec`** (`node --test`) | Caveman | 132.672,5 | 23.168,5 | 22.654 | 0 / 0 |
| **`node-spec`** (`node --test`) | PRUNE anterior (`beta-2`) | **120.797,0** (−6,7%) | **14.813,0** (**−30,7%**) | **3.668** (−83,8%) | 2–4 / 2 |
| **`grande-clean`** (1.000 módulos) | Controle | 156.964,0 | 22.564,0 | 112.244 | 0 / 0 |
| **`grande-clean`** (1.000 módulos) | Caveman | 149.351,5 | 23.207,5 | 111.559 | 0 / 0 |
| **`grande-clean`** (1.000 módulos) | Skill `v0.5` isolada | 130.955,0 | 24.715,0 | 59.807 | 0 / 0 |
| **`grande-clean`** (1.000 módulos) | PRUNE anterior (`beta-2`) | **107.586,5** (**−31,5%**) | **19.138,5** (−15,2%) | **6.244** (−94,4%) | 0–1 / 0 |
| **`grande-staged`** (1.000 staged) | **Controle** | **127.872,5** | **23.616,5** | **31.799** | 0 / 0 |
| **`grande-staged`** (1.000 staged) | PRUNE anterior (`beta-2`) | 178.839,5 | 28.567,5 | 55.639 | 1 / 0 |
| **`grande-staged`** (1.000 staged) | Caveman | 231.236,5 | 36.740,5 | 126.858 | 0 / 0 |

Na série atual (`turn-master-sessions.jsonl`), o orçamento de turnos da `SKILL.md` (`v0.6.0-beta`) e o suporte a cadeias seguras `&&`/`;` no hook reverteram a perda de `grande-staged` (**−37,8% vs controle**, com apenas `3,0` comandos e `24,57s`).

---

## 5. Limitações honestas

1. **Amostras pequenas (`n = 2` por célula):** os conjuntos ao vivo usam 2 repetições por célula em projetos controlados; demonstram consistência direcional entre cenários, mas não substituem medições em repositórios reais maiores.
2. **Escopo do braço `caveman` nas sessões ao vivo:** em `turn-master-sessions.jsonl` e `engine-sessions.jsonl`, `caveman` foi avaliado somente com sua `SKILL.md`, sem hook de terminal. A comparação de compactação pura do binário Caveman Engine (`trim-2`) consta na seção 3.
3. **Variedade de agentes e provedores:** a suíte de testes, o instalador multi-agente e o proxy cobrem Claude Code, Codex CLI, Gemini CLI, OpenCode e APIs Anthropic/OpenAI, mas as sessões ao vivo publicadas acima foram executadas em um único harness (`gpt-5.6-luna`). Medições ao vivo equivalentes em Claude Code, Gemini CLI e OpenCode são bem-vindas como contribuição.
