<div align="center">

# PRUNE

**Menos contexto desperdiçado. Mais inteligência em qualquer agente de IA.**

[![Release](https://img.shields.io/badge/Release-v0.6.0--beta-23654c)](https://github.com/bieuzl/prune/releases/tag/v0.6.0-beta)
[![SKILL.md](https://img.shields.io/badge/SKILL.md-566_tokens-334155)](SKILL.md)
[![Dependências](https://img.shields.io/badge/depend%C3%AAncias-0-23654c)](#4-formas-de-usar-com-qualquer-ia)
[![Compatibilidade](https://img.shields.io/badge/IA-Claude_%C2%B7_Codex_%C2%B7_Gemini_%C2%B7_OpenCode_%C2%B7_Cursor_%C2%B7_API-0f766e)](#4-formas-de-usar-com-qualquer-ia)
[![CI](https://github.com/bieuzl/prune/actions/workflows/ci.yml/badge.svg)](https://github.com/bieuzl/prune/actions/workflows/ci.yml)

[4 formas de usar](#4-formas-de-usar-com-qualquer-ia) · [Resultados medidos](#resultados-medidos) · [Motor & CLI](#motor-auditoria-e-proxy) · [Comparação](#comparação-de-motores-e-ferramentas-reais) · [Verificação](#verificação) · [Limitações](#limitações)

</div>

O **PRUNE** (`v0.6.0-beta` · Engine `1.0.0-beta.3`) reduz o total de tokens gastos por sessão em **qualquer IA ou agente de programação** — **Claude Code, Codex CLI, Gemini CLI, OpenCode, Cursor, Windsurf, Cline, GitHub Copilot, Aider** ou qualquer cliente direto de **API Anthropic / OpenAI** — preservando diagnósticos byte a byte, totais e o código de saída real, com **zero dependências externas** (apenas Python 3.10+ stdlib).

Cada turno extra de shell reenvia todo o prefixo da conversa (~15k–30k tokens). O PRUNE ataca o desperdício nas duas frentes: **orçamento de turnos e anti-dump na `SKILL.md` (566 tokens)** e **compactação determinística *fail-closed*** via hooks, CLI unificada ou proxy HTTP local *cache-safe*.

---

## 4 formas de usar com qualquer IA

Escolha uma camada ou combine todas — elas são independentes e não exigem chaves de API, banco de dados nem telemetria.

| Modo | Ideal para | Onde funciona | Instalação rápida |
|---|---|---|---|
| **1. Skill universal** (`SKILL.md`, 566 tok) | Reduzir turnos extras, leituras redundantes e despejos de terminal | Claude Code, Codex CLI, Gemini CLI, OpenCode, Cursor, Windsurf, Cline, Copilot, Aider ou qualquer system prompt | 1 arquivo (`curl` ou ZIP) |
| **2. Hooks multi-agente** (`auto_test.py`) | Compactação automática e transparente de testes, Git e linters (isolados e cadeias seguras `&&`/`;`) | Claude Code, Codex CLI, Gemini CLI e OpenCode | `./scripts/install.sh <projeto> --agent all` |
| **3. CLI unificada** (`prune`) | Rodar comandos, inspecionar logs, auditar `AGENTS.md`/`CLAUDE.md` e ver estatísticas offline | Qualquer terminal, script CI, Aider, Cursor/Windsurf terminal | `pip install -e .` ou `python3 -B plugins/prune-engine/cli.py` |
| **4. Proxy HTTP *cache-safe*** (`prune proxy`) | Compactar `tool_result` mais recente direto na rede sem invalidar o Prompt Cache | Qualquer cliente/SDK **Anthropic** (`/v1/messages`) ou **OpenAI** (`/v1/chat/completions`, `/v1/responses`) | `prune proxy --upstream https://api.anthropic.com` |

### 1 · Skill universal (`SKILL.md`, 566 tokens)

Funciona em qualquer agente que leia instruções em Markdown:

- **Claude Code:** `.claude/skills/prune/SKILL.md` (ou incorpore em `CLAUDE.md`)
- **Codex CLI, OpenCode, Cursor, Windsurf, GitHub Copilot:** `.agents/skills/prune/SKILL.md`
- **Gemini CLI:** `.gemini/skills/prune/SKILL.md`
- **Cline, Aider ou qualquer chat/API:** cole o conteúdo de [`SKILL.md`](SKILL.md) nas regras do projeto ou no prompt de sistema

Na raiz do projeto, instale a versão `v0.6.0-beta` sem sobrescrever arquivos existentes (ajuste `dir` para `.claude/skills/prune`, `.gemini/skills/prune` ou `.agents/skills/prune` conforme o agente):

```sh
(
  set -eu
  dir=.agents/skills/prune
  mkdir -p "$dir"
  tmp=$(mktemp "$dir/.download.XXXXXX")
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL https://raw.githubusercontent.com/bieuzl/prune/v0.6.0-beta/SKILL.md -o "$tmp"
  ln "$tmp" "$dir/SKILL.md"
)
```

Prefere baixar o pacote? [Baixe `prune-v0.6.0-beta.zip`](https://github.com/bieuzl/prune/releases/download/v0.6.0-beta/prune-v0.6.0-beta.zip) e extraia `SKILL.md` na pasta de skills do seu agente. Você pode [ler todas as instruções](SKILL.md) antes de instalar.

### 2 · Hooks automáticos multi-agente

Baixe e extraia [`prune-engine.zip`](https://github.com/bieuzl/prune/releases/download/v0.6.0-beta/prune-engine.zip) (ou clone este repositório) e execute o instalador único apontando para o seu projeto:

```sh
# Simule primeiro sem alterar arquivos
./scripts/install.sh /caminho/do/projeto --agent all --dry-run

# Instale skill + hook automático (claude | codex | gemini | opencode | all)
./scripts/install.sh /caminho/do/projeto --agent all

# Ou apenas para um agente específico
./scripts/install.sh /caminho/do/projeto --agent claude

# Desinstale com segurança (preserva arquivos personalizados pelo usuário)
./scripts/install.sh /caminho/do/projeto --agent all --uninstall
```

O hook intercepta comandos isolados e **cadeias seguras com `&&` ou `;`** (combinando testes/Git/linters com leituras seguras como `pwd`, `ls`, `head`, `tail`, `wc`, `cat`) em modo estritamente *fail-closed*. Também é possível instalar como plugin no Codex CLI via `codex plugin marketplace add bieuzl/prune --ref v0.6.0-beta && codex plugin add prune-engine@prune`. [Guia completo dos hooks multi-agente](docs/hooks.md).

### 3 · CLI unificada (`prune`)

Zero dependências externas (Python 3.10+ stdlib puro). Instale o comando `prune` via `pyproject.toml` ou execute `cli.py` diretamente:

```sh
# Instalação opcional em ambiente virtual / pipx (zero dependências)
python3 -m pip install --no-build-isolation --no-deps -e .

# 1. Executar qualquer comando com compactação automática + log privado em falha
prune run -- pytest -v
prune run -- node --test

# 2. Inspecionar apenas o trecho relevante de um log salvo em falha (0600)
prune inspect /tmp/prune-xxxx.log --match "AssertionError" --context 4
prune inspect /tmp/prune-xxxx.log --lines 120:180

# 3. Auditar arquivos de contexto (custo por 10/30 turnos, seções pesadas, blocos longos, duplicações)
prune audit AGENTS.md CLAUDE.md SKILL.md

# 4. Estatísticas locais 100% offline (opt-in com PRUNE_STATS=1)
PRUNE_STATS=1 prune run -- cargo test
prune stats

# 5. Instalar ou remover skill + hooks em um projeto
prune init /caminho/do/projeto --agent all
prune uninstall /caminho/do/projeto --agent all
```

Sem instalar pacote, substitua `prune` por `python3 -B plugins/prune-engine/cli.py` (o ponto de entrada clássico `plugins/prune-engine/prune.py` permanece 100% compatível). [Guia completo do Engine e da CLI](docs/engine.md).

### 4 · Proxy HTTP local *cache-safe* (`prune proxy`)

Para **qualquer cliente, editor ou SDK** que fale com APIs **Anthropic** (`/v1/messages`) ou **OpenAI** (`/v1/chat/completions`, `/v1/responses`), com streaming SSE intacto e **preservação total do Prompt Cache**:

```sh
# Terminal 1: suba o proxy local (loopback por padrão, zero logs de conteúdo)
prune proxy --upstream https://api.anthropic.com --host 127.0.0.1 --port 8787

# Terminal 2: aponte seu cliente/agente para o proxy local
export ANTHROPIC_BASE_URL="http://127.0.0.1:8787"
```

Para clientes OpenAI (`OPENAI_BASE_URL="http://127.0.0.1:8788/v1"`), use `--upstream https://api.openai.com --port 8788`. O proxy **nunca altera `system`, `tools` nem turnos anteriores** — compacta exclusivamente o `tool_result` mais recente na fronteira do turno atual e retransmite bytes originais em *fail-closed* quando não há ganho. [Guia completo do Proxy cache-safe](docs/proxy.md).

---

## Resultados medidos

Todos os números abaixo vêm de arquivos JSONL públicos e verificáveis localmente via [`benchmarks/verify.py`](benchmarks/verify.py). Não fazemos projeções para projetos não testados.

### 32 sessões ao vivo pareadas (`benchmarks/turn-master-sessions.jsonl`)

Comparamos 4 configurações em **4 cenários distintos** (`grande-clean`, `grande-staged`, `logs`, `node-spec`), com 2 repetições por célula (**32 sessões no total**, **32/32 correções verificadas**, `gpt-5.6-luna`, esforço baixo):

| Configuração | Tokens totais/sessão | vs Controle | vs Caveman | vs v0.5 | Sem cache + saída | Comandos/sessão | Tempo médio | Aprovação |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Controle (sem skill/hook) | 152.339,0 | — | +0,4% | +18,2% | 27.827,0 | 4,75 | 41,11s | 8/8 |
| Caveman (`SKILL.md`, 1.158 tok)* | 151.786,9 | −0,4% | — | +17,7% | 24.170,9 | 4,75 | 53,75s | 8/8 |
| PRUNE `v0.5` (`SKILL.md`, 304 tok) | 128.915,9 | −15,4% | −15,1% | — | 21.411,9 | 4,88 | 51,11s | 8/8 |
| **PRUNE `v0.6.0-beta` (566 tok + hook)** | **111.742,4** | **−26,6%** | **−26,4%** | **−13,3%** | **21.374,4** | **3,88** | **32,19s** | **8/8** |

**Desempenho por cenário (média de tokens totais por sessão — PRUNE `v0.6.0-beta` vence controle e Caveman nos 4 de 4 cenários):**

| Cenário | Controle | Caveman* | PRUNE `v0.5` | **PRUNE `v0.6.0-beta`** | Variação vs Controle |
|---|---:|---:|---:|---:|---:|
| **`grande-clean`** (1.000 módulos, Git limpo) | 163.006,5 | 193.854,0 | 147.415,0 | **105.801,0** | **−35,1%** |
| **`grande-staged`** (1.000 módulos staged) | 216.950,0 | 140.044,5 | 128.755,0 | **135.016,0** | **−37,8%** |
| **`logs`** (3.000 linhas de progresso nos testes) | 107.178,0 | 130.963,0 | 114.992,5 | **89.556,5** | **−16,4%** |
| **`node-spec`** (`node --test`, reporter `spec`) | 122.221,5 | 142.286,0 | 124.501,0 | **116.596,0** | **−4,6%** |
| **Média dos 4 cenários (32 sessões)** | **152.339,0** | **151.786,9** | **128.915,9** | **111.742,4** | **−26,6%** |

\* Nas sessões ao vivo, o braço `caveman` foi medido apenas com sua `SKILL.md` (1.158 tokens), sem hook externo. Na comparação de compactação pura de terminal logo abaixo, medimos também o binário oficial do Caveman Engine (`trim-2`) e o RTK OSS diretamente.

---

## Comparação de motores e ferramentas reais

### Compactação em 7 ferramentas reais ([`benchmarks/engine-realworld.jsonl`](benchmarks/engine-realworld.jsonl))

Saída do terminal em `o200k_base` com `--format auto --keep-failure-log` (100% de preservação do código de saída e reescrita pelo hook):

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

### Motores locais: PRUNE vs Caveman Engine vs RTK OSS ([`benchmarks/engine.jsonl`](benchmarks/engine.jsonl))

| Cenário (`o200k_base`) | Sem filtro | PRUNE Engine | Caveman Engine | RTK OSS | Evidências preservadas |
|---|---:|---:|---:|---:|---|
| **TAP com 122 testes** | 6.224 | **1.003** (−83,9% vs Caveman) | 6.224 | 41 | **PRUNE 10/10** · Caveman 10/10 · RTK 3/10 |
| **Logs intercalados `INFO` + `DEBUG`** (`MIXED`) | 21.538 | **100** (`auto`) / **115** (prefixo) | 139 (`trim-2`) | **56** | **3/3 em todos** |
| **3.000 linhas de progresso** | 20.020 | **44** | 79 | 46 | **3/3 em todos** |

Veja todas as séries detalhadas (inclusive o histórico completo do hook automático e sessões anteriores) em [`benchmarks/engine.md`](benchmarks/engine.md).

---

## Motor, auditoria e proxy

O PRUNE Engine (`1.0.0-beta.3`) cobre 4 capacidades no mesmo pacote zero-dependências:

- **Compactação determinística *fail-closed* (`prune run` / `--format auto`):** reconhece **Node.js TAP**, **Node.js `spec`**, **`pytest`** (incl. `xdist`), **`vitest`/`jest`**, **`cargo test`**, **`go test -v`**, **`git status`** (longo/short/porcelain), **`git diff`** (omite lockfiles e `.min.*`/`.map` preservando código-fonte), **logs `INFO`/`DEBUG`/`TRACE` intercalados**, **builds (`Vite`, `Webpack`, `Docker` BuildKit, barras `\r`)** e **linters (`tsc`, `eslint`, `ruff`)**. Acima de 16 MiB ou em formato desconhecido, encaminha a saída original intacta.
- **Inspeção cirúrgica e logs privados `0600` (`prune inspect` / `--inspect`):** quando um comando falha e sua saída foi reduzida, o original fica em um arquivo temporário `0600` (limpeza automática após 24h) para consultas pontuais via `--match`, `--regex`, `--lines` e `--context`.
- **Auditoria de arquivos de contexto (`prune audit` / `--audit`):** mede tokens de `AGENTS.md`, `CLAUDE.md`, `SKILL.md` e documentos de instruções, projeta o custo acumulado em **10 e 30 turnos**, e sinaliza seções pesadas, blocos de código extensos, parágrafos prolixos e linhas duplicadas — com saída humana ou `--json`.
- **Proxy HTTP/SSE *cache-safe* (`prune proxy` / `--proxy`):** escuta em `127.0.0.1` por padrão, nunca registra chaves nem payloads, preserva o streaming SSE e compacta exclusivamente o último `tool_result` (Anthropic Messages, OpenAI Chat Completions e OpenAI Responses).

### Histórico da skill isolada (`v0.4` / `v0.5`) e Mini Loja

Nas 18 medições originais da skill isolada ([`benchmarks/trials.jsonl`](benchmarks/trials.jsonl), `gpt-6.3-astra`, esforço médio, 2 execuções/célula):

| Cenário | Controle | PRUNE `v0.4` | PRUNE `v0.5` |
|---|---:|---:|---:|
| 1.000 módulos preparados para commit | 94.094 | 94.415,5 | **65.405** (−30,5%) |
| 3.000 linhas de saída dos testes | 82.650 | **65.943** | 74.500,5 |
| Os mesmos 1.000 módulos, com o Git limpo | **64.474** | 97.798,5 | 97.838,5 |

A evolução da skill em `v0.6.0-beta` resolveu justamente a regressão histórica de `grande-clean`: agora, combinada com o hook, cai para **105.801,0 tokens (−35,1% vs controle)** no conjunto pareado mais recente.

**Experimentar na Mini Loja (funciona com qualquer agente de IA):**

[Baixe a Mini Loja](https://github.com/bieuzl/prune/releases/download/v0.5.0-beta/mini-loja-v05.zip), extraia o ZIP e abra a pasta no seu agente preferido (requer Node.js). A Mini Loja começa com 8 testes aprovados e 4 falhas intencionais:

> Leia `TAREFA.md` e corrija o cálculo do frete grátis. Preserve os testes e os formatos do recibo e do pedido. Execute `node --test loja.test.cjs` e informe o resultado.

---

## Verificação

Todo o repositório pode ser validado offline, sem acesso à internet e sem chaves de API:

```sh
# 1. Suíte completa: Engine, hooks, instalador, auditoria, proxy e CLI unificada
python3 -B -m unittest discover -s tests -v

# 2. Integridade da SKILL.md (SHA-256), 18 medições de trials.jsonl e 32 sessões de turn-master-sessions.jsonl
python3 -B benchmarks/verify.py

# 3. Construção determinística do pacote de release do Engine
python3 -B scripts/package_engine.py

# 4. Teste de ponta a ponta em perfil isolado (opcional, requer Codex CLI instalado)
python3 -B tests/check_plugin.py --zip dist/prune-engine-v1.0.0-beta.3.zip
```

Documentação detalhada:
- [`docs/engine.md`](docs/engine.md) — CLI unificada, formatos compactados, `--inspect`, `--audit` e `--stats`
- [`docs/hooks.md`](docs/hooks.md) — Hooks multi-agente (Claude Code, Codex CLI, Gemini CLI, OpenCode), cadeias seguras `&&`/`;` e desinstalação
- [`docs/proxy.md`](docs/proxy.md) — Proxy local *cache-safe* para APIs Anthropic e OpenAI com streaming SSE
- [`benchmarks/engine.md`](benchmarks/engine.md) — Metodologia completa e tabelas de todas as medições

---

## Limitações

- **Comandos compostos complexos no hook (*fail-closed*):** o hook suporta comandos isolados e cadeias simples com `&&`/`;` formadas apenas por comandos da lista permitida e leituras seguras (`pwd`, `ls`, `head`, `tail`, `wc`, `cat`). Qualquer comando com pipes (`|`), `||`, redirecionamentos (`>`, `<`), subshells (`$(...)`), aspas, globs ou variáveis passa intocado para nunca alterar a semântica do shell.
- **Comparação ao vivo contra o Caveman:** nas 32 sessões ao vivo de [`turn-master-sessions.jsonl`](benchmarks/turn-master-sessions.jsonl), o braço `caveman` usou apenas a `SKILL.md` oficial (1.158 tokens), sem o binário de compressão em hook. A comparação direta de motores de compressão (incluindo Caveman `trim-2` e RTK) está separada em [`benchmarks/engine.jsonl`](benchmarks/engine.jsonl).
- **Amostras pequenas (`n = 2` por célula):** os benchmarks de sessão completa usam 2 repetições por célula em cenários controlados e em um único harness de agente/modelo (`gpt-5.6-luna`). Eles comprovam a direção e a reprodutibilidade do ganho, mas não substituem medições no seu próprio repositório e provedor.
- **Saída entregue ao término do comando:** o Engine captura o processo completo antes de compactar e devolver o código de saída (comandos longos não exibem progresso linha a linha; saídas acima de 16 MiB são retransmitidas intactas). Para parsers que exigem TAP/JSON bruto, execute o comando diretamente ou leia o arquivo salvo via `--capture`.

Encontrou um caso em que o PRUNE gera trabalho extra ou omite uma informação importante? [Abra uma issue](https://github.com/bieuzl/prune/issues/new) com um exemplo mínimo, o agente/modelo usado, o comando executado e o resultado esperado (remova credenciais e código privado antes de publicar).
