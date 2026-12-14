<div align="center">

# PRUNE

**Menos contexto desperdiçado. Mais inteligência em qualquer agente de IA.**

[![Release](https://img.shields.io/badge/Release-v0.6.1-23654c)](https://github.com/bieuzl/prune/releases/tag/v0.6.1)
[![Engine](https://img.shields.io/badge/Engine-1.0.0-0f766e)](https://github.com/bieuzl/prune/releases/tag/v0.6.1)
[![SKILL.md](https://img.shields.io/badge/SKILL.md-566_tokens-334155)](SKILL.md)
[![Dependências](https://img.shields.io/badge/depend%C3%AAncias-0-23654c)](#4-formas-de-usar-com-qualquer-ia)
[![Compatibilidade](https://img.shields.io/badge/IA-Antigravity_%C2%B7_Claude_%C2%B7_Codex_%C2%B7_Gemini_%C2%B7_OpenCode_%C2%B7_API-0f766e)](#4-formas-de-usar-com-qualquer-ia)
[![CI](https://github.com/bieuzl/prune/actions/workflows/ci.yml/badge.svg)](https://github.com/bieuzl/prune/actions/workflows/ci.yml)

[Como usar](#4-formas-de-usar-com-qualquer-ia) · [Resultados reais](#resultados-reais) · [Evolução](#evolução-das-versões) · [Recursos](#motor-auditoria-e-proxy) · [Verificação](#verificação) · [Limitações](#limitações)

</div>

O **PRUNE** (`v0.6.1` · Engine `1.0.0`) reduz o consumo real de tokens em **qualquer IA ou agente de programação** — **Google Antigravity (`agy`), Claude Code, Codex CLI, Gemini CLI, OpenCode, Cursor, Windsurf, Cline, GitHub Copilot, Aider** ou clientes diretos de **API Anthropic / OpenAI** — mantendo **100% dos diagnósticos, totais e códigos de saída** e **zero dependências externas** (apenas Python 3.10+ stdlib).

Cada turno extra de terminal reenvia todo o prefixo da conversa (~15k–30k tokens). O PRUNE combina **orçamento explícito de turnos e anti-dump (`SKILL.md`, 566 tokens)** com **compactação determinística *fail-closed*** via hooks, CLI unificada e proxy HTTP *cache-safe*.

---

## 4 formas de usar com qualquer IA

Use apenas uma camada ou combine todas — são independentes, offline e sem telemetria.

| Camada | O que resolve | Onde funciona | Instalação rápida |
|---|---|---|---|
| **1. Skill universal** (`SKILL.md`, 566 tok) | Corta turnos extras, leituras repetidas e despejos de terminal | Antigravity, Claude Code, Codex CLI, Gemini CLI, OpenCode, Cursor, Windsurf, Cline, Copilot, Aider ou qualquer prompt de sistema | 1 arquivo (`curl` ou ZIP) |
| **2. Hooks multi-agente** (`auto_test.py`) | Compacta automaticamente testes, Git, builds e linters (isolados e cadeias seguras `&&`/`;`) | Antigravity (`agy`), Claude Code, Codex CLI, Gemini CLI e OpenCode | `./scripts/install.sh <projeto> --agent all` |
| **3. CLI unificada** (`prune`) | Executa comandos compactados, inspeciona logs `0600`, audita `AGENTS.md`/`CLAUDE.md` e exibe stats offline | Qualquer terminal, CI, Aider, Cursor/Windsurf | `pip install --no-deps -e .` ou `python3 -B plugins/prune-engine/cli.py` |
| **4. Proxy HTTP *cache-safe*** (`prune proxy`) | Compacta apenas o `tool_result` mais recente sem quebrar o Prompt Cache | Qualquer cliente/SDK **Anthropic** (`/v1/messages`) ou **OpenAI** (`/v1/chat/completions`, `/v1/responses`) | `prune proxy --upstream https://api.anthropic.com` |

### 1 · Skill universal (`SKILL.md`, 566 tokens)

Funciona em qualquer agente que leia instruções em Markdown:
- **Claude Code:** `.claude/skills/prune/SKILL.md` (ou incorpore em `CLAUDE.md`)
- **Antigravity (`agy`), Codex CLI, OpenCode, Cursor, Windsurf, GitHub Copilot:** `.agents/skills/prune/SKILL.md`
- **Gemini CLI:** `.gemini/skills/prune/SKILL.md`
- **Cline, Aider ou qualquer chat/API:** cole [`SKILL.md`](SKILL.md) nas regras do projeto ou no system prompt

Na raiz do projeto (troque `dir` conforme o agente):

```sh
(
  set -eu
  dir=.agents/skills/prune
  mkdir -p "$dir"
  tmp=$(mktemp "$dir/.download.XXXXXX")
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL https://raw.githubusercontent.com/bieuzl/prune/v0.6.1/SKILL.md -o "$tmp"
  ln "$tmp" "$dir/SKILL.md"
)
```

Ou baixe [`prune-v0.6.1.zip`](https://github.com/bieuzl/prune/releases/download/v0.6.1/prune-v0.6.1.zip) e extraia `SKILL.md` na pasta de skills do seu agente.

### 2 · Hooks automáticos multi-agente

Baixe e extraia [`prune-engine.zip`](https://github.com/bieuzl/prune/releases/download/v0.6.1/prune-engine.zip) (ou clone este repositório) e execute o instalador único:

```sh
# Simule sem alterar arquivos
./scripts/install.sh /caminho/do/projeto --agent all --dry-run

# Instale skill + hook automático (antigravity | claude | codex | gemini | opencode | all)
./scripts/install.sh /caminho/do/projeto --agent all

# Desinstale com segurança (preserva arquivos editados pelo usuário)
./scripts/install.sh /caminho/do/projeto --agent all --uninstall
```

No Codex CLI também é possível instalar via marketplace: `codex plugin marketplace add bieuzl/prune --ref v0.6.1 && codex plugin add prune-engine@prune`. [Guia completo dos hooks](docs/hooks.md).

### 3 · CLI unificada (`prune`)

```sh
# Instalação opcional (zero dependências externas)
python3 -m pip install --no-build-isolation --no-deps -e .

# Executar testes/Git/linters com compactação automática + captura privada em falha (0600)
prune run -- pytest -v
prune run -- node --test

# Consultar só o trecho da falha no log original salvo (streaming, sem carregar tudo em RAM)
prune inspect /tmp/prune-xxxx.log --match "AssertionError" --context 4
prune inspect /tmp/prune-xxxx.log --lines 120:180

# Auditar custo de arquivos de instruções (10/30 turnos, seções pesadas, blocos longos, duplicações)
prune audit AGENTS.md CLAUDE.md SKILL.md

# Estatísticas locais 100% offline (opt-in com PRUNE_STATS=1)
PRUNE_STATS=1 prune run -- cargo test
prune stats
```

Sem instalar pacote, substitua `prune` por `python3 -B plugins/prune-engine/cli.py`. [Guia completo do Engine e CLI](docs/engine.md).

### 4 · Proxy HTTP local *cache-safe* (`prune proxy`)

```sh
# Terminal 1 (loopback 127.0.0.1 por padrão, SSE streaming intacto, zero logs de conteúdo)
prune proxy --upstream https://api.anthropic.com --host 127.0.0.1 --port 8787

# Terminal 2
export ANTHROPIC_BASE_URL="http://127.0.0.1:8787"
```

Para APIs OpenAI, use `--upstream https://api.openai.com --port 8788` e `OPENAI_BASE_URL="http://127.0.0.1:8788/v1"`. O proxy **nunca altera `system`, `tools` nem turnos anteriores** — compacta exclusivamente o último `tool_result` na fronteira do turno atual. [Guia completo do Proxy](docs/proxy.md).

---

## Resultados reais

Todos os números abaixo vêm de arquivos JSONL públicos auditáveis offline via `python3 -B benchmarks/verify.py`, medindo exclusivamente o PRUNE frente ao agente sem PRUNE e à saída bruta do terminal.

### 1. Projeto pesado multi-módulo em dois agentes e dois modelos

Backend realista com **10 módulos interdependentes**, **600 arquivos *staged*** no Git, `package-lock.json` modificado no `git diff`, **259 testes reais** com **8 falhas distantes em 3 arquivos**, **3 bugs cruzados** e verificador independente com **541 asserções** nas duas ordens de execução (`n=2` por braço em cada agente):

#### A · Codex CLI (`gpt-6.2-sol`, esforço médio — [`benchmarks/ledger-heavy.jsonl`](benchmarks/ledger-heavy.jsonl))

| Configuração | Tokens totais/acerto | Economia vs Sem PRUNE | Sem cache + saída | Comandos | Saída (chars) | Tempo médio | Aprovação (541 asserts) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sem PRUNE (controle) | 338.904 | — | 38.808 | 14,50 | 136.208 | 81,9 s | 2/2 |
| **PRUNE (566 tok + hook)** | **145.753** | **−57,0%** | **28.633 (−26,2%)** | **4,50 (−69,0%)** | **55.631 (−59,2%)** | **56,7 s (−30,9%)** | **2/2** |

*Repetições:* Sem PRUNE gastou `342.815` e `334.993` tokens (`14` e `15` comandos); **PRUNE** gastou `123.799` e `167.707` tokens (`4` e `5` comandos), editando exatamente os 3 arquivos corretos em ambas as rodadas.

#### B · Google Antigravity (`agy` · `gemini-4-neon-high` — [`benchmarks/ledger-heavy-agy.jsonl`](benchmarks/ledger-heavy-agy.jsonl))

| Configuração | Tokens totais/acerto | Economia vs Sem PRUNE | Sem cache + saída | Chamadas de tool | Tempo médio | Aprovação (541 asserts) |
|---|---:|---:|---:|---:|---:|---:|
| Sem PRUNE (controle) | 376.774 | — | 65.490 | 25,5 | 101,1 s | 2/2 |
| **PRUNE (566 tok + hook `agy`)** | **186.036** | **−50,6%** | **53.843 (−17,8%)** | **13,0 (−49,0%)** | **81,3 s (−19,6%)** | **2/2** |

*Repetições:* Sem PRUNE gastou `370.313` e `383.235` tokens (`23` e `28` tool calls); **PRUNE** gastou `185.764` e `186.309` tokens (`12` e `14` tool calls — variação de apenas `0,3%` entre rodadas, com 0 quebra de prompt cache e os 3 arquivos corretos alterados).

### 2. Quatro cenários ao vivo: Sem PRUNE vs `v0.5` vs `v0.6.0` (`benchmarks/turn-master-sessions.jsonl`)

Vinte e quatro sessões pareadas (`gpt-5.6-luna`, esforço baixo, `n=2` por célula, **24/24 aprovadas**):

| Cenário | Sem PRUNE | PRUNE `v0.5` (304 tok) | **PRUNE `v0.6.0` (566 tok + hook)** | Economia vs Sem PRUNE |
|---|---:|---:|---:|---:|
| **`grande-clean`** (1.000 módulos, Git limpo) | 163.007 | 147.415 | **105.801** (`4,0` cmds) | **−35,1%** |
| **`grande-staged`** (1.000 módulos staged) | 216.950 | 128.755 | **135.016** (`3,0` cmds · 24,6 s) | **−37,8%** |
| **`logs`** (3.000 linhas de progresso nos testes) | 107.178 | 114.993 | **89.557** (`3,5` cmds) | **−16,4%** |
| **`node-spec`** (402 testes `node --test` padrão) | 122.222 | 124.501 | **116.596** (`5,3 KB` stdout) | **−4,6%** |
| **Média dos 4 cenários (8 sessões/braço)** | **152.339** | **128.916** (−15,4%) | **111.742** (`3,88` cmds · 32,2 s) | **−26,6%** |

### 3. Compactação em 7 ferramentas reais (`benchmarks/engine-realworld.jsonl`)

Redução medida em `o200k_base` com `--format auto --keep-failure-log` (código de saída e diagnósticos preservados 100%, hook reescrito em 7/7):

| Cenário | Comando | Bruto (tokens) | PRUNE (tokens) | Redução | Evidências | `--inspect` |
|---|---|---:|---:|---:|---:|---:|
| 1.000 arquivos staged | `git status --short` | 10.013 | **105** | **−99,0%** | 4/4 | — |
| Diff com lockfile + código | `git diff` | 5.382 | **211** | **−96,1%** | 6/6 | — |
| 120 testes Node (`spec`) | `node --test suite.test.cjs` | 2.189 | **741** | **−66,1%** | 10/10 | 96 tok |
| 200 testes Python (`-v`) | `pytest -v` | 4.373 | **585** | **−86,6%** | 9/9 | 72 tok |
| 100 suítes Vitest | `vitest run` | 2.091 | **649** | **−69,0%** | 6/6 | 77 tok |
| 150 testes Rust | `cargo test` | 2.187 | **371** | **−83,0%** | 8/8 | 69 tok |
| 120 testes Go (`-v`) | `go test -v ./...` | 2.571 | **249** | **−90,3%** | 7/7 | 72 tok |
| **Total (7 cenários)** | — | **28.806** | **2.911** | **−89,9%** | **50/50** | — |

### 4. Impacto isolado do hook automático em suítes extensas (`benchmarks/engine-auto.jsonl`)

Oito sessões pareadas usando a mesma skill, mudando apenas a ativação do hook (`gpt-5.6-luna`, esforço baixo, 8/8 aprovadas):

| Cenário | Sem hook | Com hook PRUNE | Economia na sessão | Saída da suíte (chars) |
|---|---:|---:|---:|---:|
| **TAP com 402 testes** | 197.517 | **104.403** | **−47,1%** | 74.351 → **2.819** |
| **Log com 5.000 linhas/execução** | 125.046 | **108.345** | **−13,4%** | 207.870 → **564** |
| **Média combinada** | **161.281** | **106.374** | **−34,0%** | 141.111 → **1.692** |

---

## Evolução das versões

| Versão | Skill (`o200k_base`) | O que entrou | Marco medido |
|---|---:|---|---|
| **`v0.4.0-beta`** | 295 tok | Diagnóstico de causa raiz, chamadores compartilhados e coordenação | −20,2% em logs extensos ([`trials.jsonl`](benchmarks/trials.jsonl)); ainda sofria regressão em repos com Git limpo |
| **`v0.5.0-beta`** | 304 tok | Leitura agrupada de arquivos pequenos e limite em listagens/`git status` | −30,5% com 1.000 módulos *staged* ([`trials.jsonl`](benchmarks/trials.jsonl)) |
| **`engine-beta-1` / `beta-2`** | 304 tok + Engine | Motor Python stdlib, redutores reais, hooks multi-agente, `--inspect` e `--stats` | −89,9% em 7 ferramentas (50/50 evidências) e −47,1% em TAP via hook ([`engine-auto.jsonl`](benchmarks/engine-auto.jsonl)) |
| **`v0.6.0` (Engine `1.0.0`)** | 566 tok + Engine | Orçamento explícito de turnos na `SKILL.md`, cadeias seguras `&&`/`;`, CLI `prune`, `prune audit`, `prune proxy` *cache-safe* e endurecimento de segurança | **−57,0%** no projeto pesado (`gpt-6.2-sol`, 541 asserções) e **−26,6%** na média dos 4 cenários (invertendo `grande-clean` para **−35,1%**) |
| **`v0.6.1` (atual · Engine `1.0.0`)** | **566 tok + Engine** | Suporte nativo ao hook `PreToolUse` do **Google Antigravity (`agy`)** no `auto_test.py`, `configure_auto.py` e instalador multi-agente | **−50,6%** no projeto pesado rodando ao vivo no Antigravity (`gemini-4-neon-high`, `−49,0%` tool calls, `541/541` asserções) |

Veja todas as tabelas detalhadas e séries históricas em [`benchmarks/engine.md`](benchmarks/engine.md).

---

## Motor, auditoria e proxy

- **Compactação determinística *fail-closed* (`prune run`):** reconhece **Node.js TAP e `spec`**, **`pytest`**, **`vitest`/`jest`**, **`cargo test`**, **`go test -v`**, **`git status`**, **`git diff`** (omite lockfiles e `.min.*`/`.map` mantendo código-fonte intacto), **logs `INFO`/`DEBUG`/`TRACE` intercalados**, **builds (`Vite`, `Webpack`, `Docker`, barras `\r`)** e **linters (`tsc`, `eslint`, `ruff`)**. Acima de 16 MiB ou em formato desconhecido, entrega a saída original intacta.
- **Inspeção cirúrgica e logs privados `0600` (`prune inspect`):** em falhas compactadas, guarda o original em arquivo temporário `0600` (limpeza automática após 24h) para consultas em streaming via `--match`, `--regex`, `--lines` e `--context`.
- **Auditoria de contexto (`prune audit`):** mede custo por seção e projeção em 10/30 turnos para `AGENTS.md`, `CLAUDE.md`, `SKILL.md` e `.cursorrules`, sinalizando seções pesadas, blocos de código extensos e duplicações sem alterar o arquivo.
- **Proxy HTTP/SSE *cache-safe* (`prune proxy`):** loopback-only (`127.0.0.1`), validação estrita de framing HTTP (`CL`/`TE`/chunked), zero log de segredos ou payloads, streaming SSE chunk a chunk e compactação apenas no último `tool_result` (Anthropic Messages, OpenAI Chat Completions e OpenAI Responses).

---

## Verificação

Todo o repositório é verificável offline, sem rede e sem chaves de API:

```sh
# 1. Suíte completa (110 testes: Engine, hooks, instalador, auditoria, proxy, CLI e segurança)
python3 -B -m unittest discover -s tests -v

# 2. Integridade da SKILL.md (SHA-256) e recálculo de todas as médias publicadas
python3 -B benchmarks/verify.py

# 3. Construção determinística do pacote de release
python3 -B scripts/package_engine.py
```

Documentação técnica:
- [`docs/engine.md`](docs/engine.md) — CLI unificada, formatos suportados, `--inspect`, `--audit` e `--stats`
- [`docs/hooks.md`](docs/hooks.md) — Hooks multi-agente (Antigravity, Claude Code, Codex CLI, Gemini CLI, OpenCode), cadeias seguras e desinstalação
- [`docs/proxy.md`](docs/proxy.md) — Proxy local *cache-safe* para APIs Anthropic e OpenAI com streaming SSE
- [`benchmarks/engine.md`](benchmarks/engine.md) — Metodologia completa e dados históricos

---

## Limitações

- **Comandos compostos complexos no hook (*fail-closed*):** o hook suporta comandos isolados e cadeias `&&`/`;` com leituras seguras sem dotfiles (`pwd`, `ls`, `head`, `tail`, `wc`, `cat`). Comandos com pipes (`|`), `||`, redirecionamentos (`>`, `<`), subshells (`$(...)`), aspas, globs ou variáveis passam intocados para preservar a semântica exata do shell.
- **Amostras controladas (`n = 2` por célula):** os ensaios ao vivo medem 2 repetições por configuração em cenários reproduzíveis (`gpt-6.2-sol`, `gemini-4-neon-high` e `gpt-5.6-luna`). Eles demonstram ganho consistente nesses cenários, mas o resultado varia conforme o repositório, modelo e provedor.
- **Saída entregue ao término do comando:** o Engine captura o processo completo antes de compactar e devolver o código de saída (saídas acima de 16 MiB passam integrais). Para parsers que exigem TAP/JSON bruto, execute diretamente ou leia a captura via `--capture`.

Encontrou um caso em que o PRUNE gera trabalho extra ou omite alguma evidência? [Abra uma issue](https://github.com/bieuzl/prune/issues/new) com um exemplo mínimo, o agente/modelo usado e o comando executado (remova credenciais e código privado antes de publicar).
