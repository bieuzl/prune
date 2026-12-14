# Medições do PRUNE (`v0.6.0` · Engine `1.0.0`)

Este documento reúne os resultados públicos e reproduzíveis do **PRUNE** em quatro camadas de medição:

1. **Sessões ao vivo pareadas (`turn-master-sessions.jsonl`)** — avaliação da release `v0.6.0` (`SKILL.md` 566 tokens + hook `1.0.0`) frente ao agente sem PRUNE e à `v0.5` em 4 cenários.
2. **7 cenários reais de ferramentas de desenvolvimento (`engine-realworld.jsonl`)** — redução de tokens, preservação de evidências, código de saída e reescrita pelo hook automático.
3. **Logs extensos e TAP (`engine.jsonl`)** — redução direta da saída bruta preservando diagnósticos e código de saída.
4. **Séries históricas (`engine-auto.jsonl`, `engine-sessions.jsonl`, `trials.jsonl`)** — medições anteriores mantidas para rastreabilidade da evolução do projeto.

Todas as contagens de saída de terminal usam `o200k_base`. Para recalcular e auditar integridade localmente sem chaves de API, execute `python3 -B benchmarks/verify.py`.

---

## 1. Projeto pesado multi-módulo (`ledger-heavy.jsonl`)

Avaliação em um backend multi-moeda realista (`10` módulos sob `src/`, `600` adaptadores legados *staged*, `package-lock.json` modificado no `git diff`, `259` testes reais com `8` falhas distantes em 3 arquivos e `3` bugs cruzados: alocação de centavos/desconto zero, vazamento de estado FX dependente de ordem e reconciliação divergente), verificado por suíte oculta de **541 asserções** nas duas ordens de execução (`gpt-6.2-sol`, esforço médio, `n=2` por braço):

| Braço | Tokens totais/acerto | vs Sem PRUNE | Sem cache + saída | Comandos | Saída (chars) | Tempo médio | Aprovação |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sem PRUNE (controle) | 338.904,0 | — | 38.808,0 | 14,50 | 136.208,0 | 81,94s | 2/2 |
| **PRUNE `v0.6.0` (566 tok + hook)** | **145.753,0** | **−57,0%** | **28.633,0 (−26,2%)** | **4,50 (−69,0%)** | **55.631,0 (−59,2%)** | **56,66s (−30,9%)** | **2/2** |

---

## 1.1 Release `v0.6.0`: 24 sessões ao vivo pareadas (`turn-master-sessions.jsonl`)

Vinte e quatro sessões completas ao vivo (`gpt-5.6-luna`, esforço baixo, 2 repetições por célula, **24/24 correções verificadas**) em quatro cenários (`grande-clean`, `grande-staged`, `logs`, `node-spec`):

- **`controle`**: sem skill e sem hook.
- **`v05`**: skill `v0.5.0-beta` (304 tokens), sem hook.
- **`turn-master` (PRUNE `v0.6.0`)**: `SKILL.md` (566 tokens) + PRUNE Engine `1.0.0` com hook automático.

### Média geral nos 4 cenários (8 sessões por braço)

| Braço | Tokens totais | vs Sem PRUNE | vs `v0.5` | Sem cache + saída | Comandos/sessão | Tempo médio | Saída terminal (chars) | Aprovação |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Sem PRUNE (controle) | 152.339,0 | — | +18,2% | 27.827,0 | 4,75 | 41,11s | 71.409,8 | 8/8 |
| PRUNE `v0.5` (304 tok) | 128.915,9 | −15,4% | — | 21.411,9 | 4,88 | 51,11s | 32.676,2 | 8/8 |
| **PRUNE `v0.6.0` (566 tok + hook)** | **111.742,4** | **−26,6%** | **−13,3%** | **21.374,4** | **3,88** | **32,19s** | **28.855,4** | **8/8** |

### Detalhamento por cenário (2 sessões por braço)

| Cenário | Braço | Tokens totais (média) | vs Sem PRUNE | Sem cache + saída | Comandos | Tempo médio | Saída (chars) | Reescritas / compactações |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`grande-clean`** | Sem PRUNE | 163.006,5 | — | 27.262,5 | 4,5 | 43,37s | 121.196,0 | 0 / 0 |
| **`grande-clean`** | PRUNE `v0.5` | 147.415,0 | −9,6% | 27.991,0 | 5,0 | 52,59s | 27.359,0 | 0 / 0 |
| **`grande-clean`** | **PRUNE `v0.6.0`** | **105.801,0** | **−35,1%** | **16.137,0** | **4,0** | **41,02s** | **11.671,0** | 0 / 0 |
| **`grande-staged`** | Sem PRUNE | 216.950,0 | — | 46.262,0 | 5,5 | 32,27s | 140.166,5 | 0 / 0 |
| **`grande-staged`** | PRUNE `v0.5` | **128.755,0** | −40,7% | **17.779,0** | 4,5 | 42,86s | **38.281,5** | 0 / 0 |
| **`grande-staged`** | **PRUNE `v0.6.0`** | **135.016,0** | **−37,8%** | 29.672,0 | **3,0** | **24,57s** | 56.183,5 | 0 / 0 |
| **`logs`** | Sem PRUNE | 107.178,0 | — | **13.546,0** | 4,5 | 29,68s | **1.731,0** | 0 / 0 |
| **`logs`** | PRUNE `v0.5` | 114.992,5 | +7,3% | 17.840,5 | 5,5 | 67,64s | 42.501,0 | 0 / 0 |
| **`logs`** | **PRUNE `v0.6.0`** | **89.556,5** | **−16,4%** | 15.316,5 | **3,5** | **29,46s** | 42.289,0 | 0–1 / 0–1 |
| **`node-spec`** | Sem PRUNE | 122.221,5 | — | 24.237,5 | **4,5** | 59,12s | 22.545,5 | 0 / 0 |
| **`node-spec`** | PRUNE `v0.5` | 124.501,0 | +1,9% | 22.037,0 | **4,5** | 41,37s | 22.563,5 | 0 / 0 |
| **`node-spec`** | **PRUNE `v0.6.0`** | **116.596,0** | **−4,6%** | 24.372,0 | 5,0 | **33,72s** | **5.278,0** | **3 / 2** |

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

## 3. Logs extensos e TAP (`engine.jsonl`)

Redução direta sobre a saída bruta em cenários sintéticos com Node.js ([`engine.jsonl`](engine.jsonl)), verificando diagnósticos, avisos, totais e estados como `SKIP` ou `TODO`:

| Cenário | Sem filtro | PRUNE `beta-1` | PRUNE atual (`1.0.0`) | Redução | Evidências |
|---|---:|---:|---:|---:|---:|
| TAP com 122 testes | 6.224 | 1.003 | **1.003** | **−83,9%** | **10/10** |
| 3.000 linhas de progresso | 20.020 | 44 | **44** | **−99,8%** | **3/3** |
| Progresso + `DEBUG` intercalados (`MIXED`) | 21.538 | 532 | **100** (`auto`) / **115** (prefixo) | **−99,5%** | **3/3** |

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

### 4.2 Sessões anteriores à `v0.6.0` ([`engine-sessions.jsonl`](engine-sessions.jsonl))

Quatorze sessões (`gpt-5.6-luna`, esforço baixo, 2 repetições por configuração; 14/14 verificadas) anteriores ao orçamento de turnos da `SKILL.md` (`v0.6.0`) e às cadeias seguras `&&`/`;` no hook:

| Cenário | Braço | Tokens totais (média) | Sem cache + saída (média) | Saída do terminal (chars) | Reescritas / compactações |
|---|---|---:|---:|---:|---:|
| **`node-spec`** (`node --test`) | Sem PRUNE | 129.528,5 | 21.368,5 | 22.573 | 0 / 0 |
| **`node-spec`** (`node --test`) | PRUNE anterior (`beta-2`) | **120.797,0** (−6,7%) | **14.813,0** (**−30,7%**) | **3.668** (−83,8%) | 2–4 / 2 |
| **`grande-clean`** (1.000 módulos) | Sem PRUNE | 156.964,0 | 22.564,0 | 112.244 | 0 / 0 |
| **`grande-clean`** (1.000 módulos) | Skill `v0.5` isolada | 130.955,0 | 24.715,0 | 59.807 | 0 / 0 |
| **`grande-clean`** (1.000 módulos) | PRUNE anterior (`beta-2`) | **107.586,5** (**−31,5%**) | **19.138,5** (−15,2%) | **6.244** (−94,4%) | 0–1 / 0 |
| **`grande-staged`** (1.000 staged) | **Sem PRUNE** | **127.872,5** | **23.616,5** | **31.799** | 0 / 0 |
| **`grande-staged`** (1.000 staged) | PRUNE anterior (`beta-2`) | 178.839,5 | 28.567,5 | 55.639 | 1 / 0 |

Na série atual (`turn-master-sessions.jsonl`), o orçamento de turnos da `SKILL.md` (`v0.6.0`) e o suporte a cadeias seguras `&&`/`;` no hook reverteram a perda de `grande-staged` (**−37,8% vs sem PRUNE**, com apenas `3,0` comandos e `24,57s`).

---

## 5. Limitações honestas

1. **Amostras pequenas (`n = 2` por célula):** os conjuntos ao vivo usam 2 repetições por célula em projetos controlados; demonstram consistência direcional entre cenários, mas não substituem medições em repositórios reais maiores.
2. **Variedade de agentes e provedores:** a suíte de testes, o instalador multi-agente e o proxy cobrem Claude Code, Codex CLI, Gemini CLI, OpenCode e APIs Anthropic/OpenAI, mas as sessões ao vivo publicadas acima foram executadas em um único harness (`gpt-5.6-luna`). Medições equivalentes em Claude Code, Gemini CLI e OpenCode são bem-vindas como contribuição.
