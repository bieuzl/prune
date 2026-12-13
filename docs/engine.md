# PRUNE Engine (`1.0.0-beta.3` · Release `v0.6.0-beta`)

O **PRUNE Engine** é um conjunto determinístico com **zero dependências externas** (Python 3.10+ stdlib puro) projetado para **qualquer agente de IA ou fluxo de terminal** — Claude Code, Codex CLI, Gemini CLI, OpenCode, Cursor, Windsurf, Cline, GitHub Copilot, Aider e clientes diretos de API.

Ele reúne no mesmo pacote:

1. **Compactação de saída de terminal** (`prune run` / `prune.py`) para testes, Git, builds, logs e linters, preservando diagnósticos byte a byte, totais e o código de saída real.
2. **Inspeção cirúrgica de logs salvos** (`prune inspect` / `--inspect`) em streaming com permissão privada `0600`.
3. **Auditoria de arquivos de contexto** (`prune audit` / `--audit`) para `AGENTS.md`, `CLAUDE.md`, `SKILL.md` e documentos de regras.
4. **Proxy HTTP/SSE local *cache-safe*** (`prune proxy` / `--proxy`) para APIs Anthropic e OpenAI — veja [proxy.md](proxy.md).
5. **Estatísticas 100% offline** (`prune stats` / `--stats`, opt-in).

---

## Instalação

### 1. Instalar a CLI `prune` via `pyproject.toml` (zero dependências)

```sh
python3 -m pip install --no-build-isolation --no-deps -e .
prune version
```

Se não quiser instalar nada no ambiente Python, execute `python3 -B plugins/prune-engine/cli.py <subcomando>` ou o ponto de entrada clássico `python3 -B plugins/prune-engine/prune.py ...` diretamente a partir do repositório ou do [`prune-engine.zip`](https://github.com/bieuzl/prune/releases/download/v0.6.0-beta/prune-engine.zip) extraído.

### 2. Instalar skill + hooks automáticos em um projeto

```sh
./scripts/install.sh /caminho/do/projeto --agent all
# ou usando a CLI unificada a partir de um checkout / ZIP extraído:
prune init /caminho/do/projeto --agent all
```

Agentes com hook automático suportado: `claude`, `codex`, `gemini`, `opencode` ou `all` (e a `SKILL.md` pode ser usada em Cursor, Windsurf, Cline, Copilot, Aider ou qualquer prompt de sistema). No Codex CLI, também há suporte ao marketplace:

```sh
codex plugin marketplace add bieuzl/prune --ref v0.6.0-beta
codex plugin add prune-engine@prune
```

Veja todas as opções de hooks e desinstalação em [hooks.md](hooks.md).

---

## CLI unificada (`prune` / `cli.py`)

| Subcomando | Equivalente em `prune.py` | Descrição |
|---|---|---|
| `prune run -- <cmd>` | `prune.py --format auto --keep-failure-log -- <cmd>` | Executa e compacta automaticamente; salva log `0600` apenas em falhas compactadas. |
| `prune inspect <log>` | `prune.py --inspect <log>` | Lê resumo, faixa `--lines` ou busca `--match`/`--regex` com `--context`. |
| `prune audit <arquivos...>` | `prune.py --audit <arquivos...>` | Audita custo de tokens (10/30 turnos), seções pesadas, blocos longos e duplicações (`--json` suportado). |
| `prune proxy --upstream <url>` | `prune.py --proxy --proxy-upstream <url>` | Sobe o proxy HTTP/SSE local *cache-safe* para APIs Anthropic ou OpenAI. |
| `prune stats [--json\|--reset]` | `prune.py --stats [--stats-json\|--stats-reset]` | Exibe ou limpa estatísticas locais offline (requer `PRUNE_STATS=1`). |
| `prune init [projeto] --agent <agente>` | `./scripts/install.sh` | Instala skill + hook no projeto (requer checkout ou ZIP extraído). |
| `prune uninstall [projeto] --agent <agente>` | `./scripts/install.sh --uninstall` | Remove arquivos gerenciados não modificados pelo usuário. |
| `prune version` | — | Imprime a versão instalada do PRUNE Engine (`1.0.0-beta.3`). |

### Opções principais de `prune run` / `prune.py`

| Opção | Descrição |
|---|---|
| `--format auto` | Padrão em `prune run`. Detecta o formato pela saída e pelo comando após `--`. Em `prune.py`, exige `--keep-failure-log` ou `--capture`. |
| `--format node-tap` | Aplica o redutor de Node TAP explicitamente (opcionalmente com `--summarize-passes`). |
| `--format plain` | Padrão em `prune.py`; mantém a saída intacta, exceto quando combinado com `--progress-prefix`. |
| `--progress-prefix STR` | Compacta sequências consecutivas iniciadas pelo prefixo literal informado (em uma linha). |
| `--keep-failure-log` | Salva a saída integral em um arquivo temporário privado (`0600`) **somente** quando o comando falha (`exit != 0`) e a saída foi reduzida, imprimindo `[prune] Original failure log: <caminho>` em `stderr`. |
| `--capture CAMINHO` | Salva a saída original integral em um novo arquivo privado (`0600`) em qualquer resultado. Recusa sobrescrever arquivos existentes ou seguir symlinks. |

---

## Formatos reconhecidos em `--format auto`

O modo automático opera em **fail-closed**: se o conteúdo não corresponder a uma assinatura reconhecida ou se parecer conter diagnósticos inesperados, as linhas originais são preservadas na íntegra. Acima de **16 MiB**, o motor retransmite a saída original sem alteração.

1. **Testes:**
   - **Node.js TAP** (`TAP version 13/14` com plano e contagens): agrupa testes aprovados consecutivos e preserva `not ok`, YAML de diagnóstico, `SKIP`/`TODO` e totais.
   - **Node.js `spec`** (`node --test` padrão): colapsa sequências de `✔` e preserva `✖`, detalhes de falha, `SKIP`/`TODO` e o bloco `ℹ tests / pass / fail / duration_ms`.
   - **`pytest`** (incluindo `pytest-xdist`): colapsa linhas `PASSED` consecutivas e mantém `FAILURES`, `ERRORS`, avisos e resumo final.
   - **`vitest` e `jest`**: colapsa arquivos/testes `PASS`/`✓` consecutivos e mantém falhas, diffs e rodapé `Test Suites` / `Test Files` / `Tests`.
   - **`cargo test`**: colapsa linhas `test ... ok` consecutivas e preserva `FAILED`, panics e `test result:`.
   - **`go test -v`**: colapsa pares `=== RUN` / `--- PASS` sem avisos ou erros e mantém falhas e resumo dos pacotes.
2. **Git:**
   - **`git status`** (formato longo, `-s`/`--short` e `--porcelain`): agrupa listagens extensas por diretório mantendo branch, conflitos (`UU`, `AA`, `both modified`, etc.) e resumo de contagens.
   - **`git diff`**: substitui hunks volumosos de lockfiles conhecidos (`package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `Cargo.lock`, `poetry.lock`, `uv.lock`, `composer.lock`, `Gemfile.lock`) e arquivos gerados (`.min.js`, `.min.css`, `.map`) por um resumo compacto, mantendo 100% do diff de código-fonte.
3. **Logs, builds e linters:**
   - **Logs `INFO` / `DEBUG` / `TRACE` intercalados e contadores de progresso:** reduz sequências repetitivas (inclusive quando `INFO` e `DEBUG` se alternam), preservando qualquer linha com erro, aviso, exceção ou texto fora do padrão.
   - **Builds (`Vite`, `Webpack`, `Docker` BuildKit) e barras `\r`:** resolve atualizações sobrescritas com retorno de carro (`\r`), colapsa listas repetitivas de assets/etapas concluídas e mantém avisos, erros e tempo final.
   - **Linters e tipos (`tsc`, `eslint`, `ruff`):** compacta blocos repetitivos preservando arquivo, linha, coluna, código da regra e totais.

---

## Inspeção cirúrgica de logs (`prune inspect` / `--inspect`)

Quando um comando falha e o PRUNE imprime `[prune] Original failure log: /tmp/prune-xxxx.log`, evite despejar o arquivo inteiro de volta no contexto da IA. Leia apenas o trecho necessário em streaming (sem carregar o arquivo inteiro na memória e sem seguir symlinks):

```sh
# Visão geral (primeiras 20 e últimas 20 linhas + tamanho total)
prune inspect /tmp/prune-xxxx.log

# Buscar por texto (case-insensitive) com contexto ao redor
prune inspect /tmp/prune-xxxx.log --match "ERR_ASSERTION" --context 5

# Buscar com expressão regular
prune inspect /tmp/prune-xxxx.log --match "FAIL|Traceback" --regex --max-lines 80

# Ler um intervalo específico de linhas (1-based, inclusivo)
prune inspect /tmp/prune-xxxx.log --lines 240:300
```

Opções aceitas: `--match PATTERN`, `--regex`, `--lines START:END`, `--context N` (`0..50`, padrão `3`) e `--max-lines N` (`1..1000`, padrão `120`).

---

## Auditoria de arquivos de contexto (`prune audit` / `--audit`)

Arquivos de instruções (`AGENTS.md`, `CLAUDE.md`, `SKILL.md`, regras do Cursor/Windsurf) são reenviados em **todos os turnos** da sessão. O auditor determinístico (somente leitura, recusa symlinks e arquivos > 4 MiB) mede esse impacto antes que ele vire custo invisível:

```sh
# Relatório legível no terminal
prune audit AGENTS.md CLAUDE.md SKILL.md

# Saída estruturada em JSON (ideal para CI e revisões)
prune audit AGENTS.md CLAUDE.md --json
```

O relatório calcula tokens por arquivo (usando `o200k_base` se `tiktoken` estiver instalado localmente ou estimador calibrado em stdlib puro), projeta o **custo acumulado em 10 e 30 turnos** e aponta automaticamente:

- arquivos extensos (`> 1.000` / `> 2.500` tokens),
- seções Markdown pesadas (`> 350` / `> 700` tokens),
- blocos de código longos (`>= 20` / `>= 40` linhas),
- parágrafos prolixos e linhas duplicadas.

---

## Privacidade, captura `0600` e estatísticas offline

- **Logs `0600` com limpeza automática:** arquivos criados por `--keep-failure-log`, `--capture` ou pelo proxy usam permissão **`0600`** (somente o usuário atual), recusam symlinks e arquivos `prune-*.log` com mais de **24 horas** são removidos automaticamente nas execuções seguintes.
- **Limpeza imediata em sucesso:** quando o comando termina com código `0` ou quando a saída não foi reduzida, `--keep-failure-log` apaga imediatamente o arquivo temporário.
- **Estatísticas 100% offline (`--stats`, opt-in):** desativado por padrão; nenhuma telemetria sai da máquina. Com `export PRUNE_STATS=1` (e opcionalmente `PRUNE_STATS_PATH`), o Engine grava apenas metadados locais (`ts`, `tool`, `raw_bytes`, `out_bytes`, `shortened`, `status`) em `~/.local/share/prune/stats.jsonl` (`0600`, diretório `0700`). Consulte com `prune stats`, `prune stats --json` ou apague com `prune stats --reset`.

---

## Verificação local

Na raiz do repositório:

```sh
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/verify.py
python3 -B scripts/package_engine.py
python3 -B tests/check_plugin.py --zip dist/prune-engine-v1.0.0-beta.3.zip
```

[Guia dos hooks multi-agente](hooks.md) · [Guia do proxy cache-safe](proxy.md) · [Medições completas](../benchmarks/engine.md).
