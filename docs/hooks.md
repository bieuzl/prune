# Hooks multi-agente e instalador único

Os hooks do PRUNE interceptam comandos compatíveis antes da execução no shell do agente e reescrevem a chamada para passar pelo `prune.py --format auto --keep-failure-log -- ...`. Qualquer agente compatível continua executando os comandos normais do projeto (`pytest`, `node --test`, `git status`, `cargo test`, `go test`, `vitest`, `eslint`, `ruff`, etc.) e recebe saídas compactadas automaticamente.

---

## Agentes suportados

| Agente | Skill instalada | Hook / plugin instalado | Evento interceptado |
|---|---|---|---|
| **Claude Code** (`claude`) | `.claude/skills/prune/SKILL.md` | `.claude/settings.json` | `PreToolUse` (`Bash`) |
| **Codex CLI** (`codex`) | `.agents/skills/prune/SKILL.md` | `.codex/hooks.json` | `PreToolUse` (`^Bash$`) |
| **Antigravity (`agy`)** (`antigravity`) | `.agents/skills/prune/SKILL.md` | `.agents/hooks.json` | `PreToolUse` (`run_command`) |
| **Gemini CLI** (`gemini`) | `.gemini/skills/prune/SKILL.md` | `.gemini/settings.json` | `BeforeTool` (`run_shell_command`) |
| **OpenCode** (`opencode`) | `.agents/skills/prune/SKILL.md` | `.opencode/plugins/prune.js` | `tool.execute.before` (`bash`) |

> [!TIP]
> Usa **Cursor, Windsurf, Cline, GitHub Copilot, Aider** ou outro agente sem hook de shell? Instale a `SKILL.md` em `.agents/skills/prune/SKILL.md` (ou nas regras do projeto) e, para compactação transparente via rede, use o [proxy HTTP local *cache-safe*](proxy.md).

---

## Instalação rápida (`./scripts/install.sh` ou `prune init`)

Baixe e extraia [`prune-engine.zip`](https://github.com/bieuzl/prune/releases/download/v0.6.1/prune-engine.zip) (ou clone o repositório) e execute o instalador a partir da pasta extraída:

```sh
# 1. Visualize exatamente o que será gravado (não altera o disco)
./scripts/install.sh /caminho/do/projeto --agent all --dry-run

# 2. Instale skill + hook para todos os 5 agentes de uma vez
./scripts/install.sh /caminho/do/projeto --agent all

# 3. Ou instale apenas para o agente que você usa
./scripts/install.sh /caminho/do/projeto --agent antigravity
./scripts/install.sh /caminho/do/projeto --agent claude
./scripts/install.sh /caminho/do/projeto --agent codex
./scripts/install.sh /caminho/do/projeto --agent gemini
./scripts/install.sh /caminho/do/projeto --agent opencode
```

Pela CLI unificada (a partir de um checkout ou ZIP extraído), `prune init /caminho/do/projeto --agent all` e `prune uninstall /caminho/do/projeto --agent all` executam o mesmo instalador com as mesmas garantias.

### Flags úteis do instalador

| Flag | Comportamento |
|---|---|
| `--agent <nome>` | `antigravity`, `claude`, `codex` (padrão), `gemini`, `opencode` ou `all`. |
| `--dry-run` | Mostra todas as ações planejadas e eventuais conflitos sem gravar ou remover nada. |
| `--skill-only` | Instala ou remove apenas o arquivo `SKILL.md` do(s) agente(s). |
| `--hook-only` | Instala ou remove apenas o arquivo de hook/plugin do(s) agente(s). |
| `--uninstall` | Remove apenas arquivos gerenciados pelo PRUNE cujo conteúdo não foi alterado, limpando diretórios vazios criados na instalação. |

> [!NOTE]
> No **Codex CLI**, após instalar o hook em um projeto, abra uma sessão nova e execute `/hooks` para revisar e autorizar o hook do PRUNE.

---

## Merge manual e configuração por sessão (`configure_auto.py`)

Se o seu projeto já possui `.agents/hooks.json`, `.claude/settings.json`, `.codex/hooks.json`, `.gemini/settings.json` ou `.opencode/plugins/prune.js` com conteúdo próprio, o instalador **aborta atomicamente sem modificar nenhum arquivo** e indica o comando para exibir o trecho de configuração:

```sh
# Imprimir a configuração pronta para mesclar manualmente
python3 -B scripts/configure_auto.py --agent antigravity --print
python3 -B scripts/configure_auto.py --agent claude --print
python3 -B scripts/configure_auto.py --agent codex --print
python3 -B scripts/configure_auto.py --agent gemini --print
python3 -B scripts/configure_auto.py --agent opencode --print

# Testar o hook em uma única sessão do Codex CLI sem gravar arquivo no projeto
codex -c "$(python3 -B scripts/configure_auto.py --agent codex --session-config)"
```

---

## Segurança e política *fail-closed*

O hook [`auto_test.py`](../plugins/prune-engine/hooks/auto_test.py) foi projetado para nunca alterar a semântica do shell nem executar código arbitrário:

### 1. Comandos isolados interceptados automaticamente

Palavras simples (sem operadores de shell perigosos) pertencentes à lista explícita abaixo:

- **Node.js:** `node --test` (com `--test-reporter=tap` ou `--test-reporter=spec` e caminhos relativos de teste) e `node <arquivo.test|spec.cjs|mjs|js>`.
- **Python (`pytest`):** `pytest` e `python`/`python3 -m pytest` com flags seguras (`-v`, `-vv`, `-q`, `-x`, `--tb=...`, `--maxfail=N`, `-k PALAVRA`, alvos relativos `arquivo.py::caso`).
- **JS/TS (`vitest`, `jest`):** `vitest run`, `vitest --run`, `jest` (direto ou via `npx`) com flags não-interativas.
- **Rust (`cargo test`):** `cargo test` com `--lib`, `--bins`, `--tests`, `--workspace`, `--all-targets`, `--no-fail-fast`, `--color=never`, `-p`/`--package` e filtro seguro.
- **Go (`go test`):** `go test` com `-v`, `-race`, `-count=1`, `-short`, `-failfast`, `-run` e pacotes relativos (`./...`).
- **Git:** `git status` (flags de exibição seguras e caminhos relativos) e `git diff` (flags somente leitura, refs seguras e caminhos relativos).
- **Linters e tipos:** `tsc --noEmit` (direto ou via `npx`), `eslint` (direto ou via `npx`, sem `--fix`) e `ruff check` (sem `--fix`).

### 2. Cadeias seguras com `&&` ou `;` (*fail-closed*)

O hook também reescreve cadeias simples separadas exclusivamente por `&&` ou `;` (ex.: `pwd && git status --short` ou `ls -la && node --test suite.test.cjs && git diff --stat`) **somente quando**:

- **todo** segmento da cadeia é um comando PRUNE elegível da lista acima (que é envolvido com `prune.py`) **ou** um comando auxiliar somente leitura aprovado (`pwd`, `ls`, `head`, `tail`, `wc`, `cat` com caminhos relativos e flags seguras, que permanece sem wrapper), **e**
- pelo menos um segmento da cadeia é envolvido com `prune.py`.

Se qualquer segmento da cadeia for desconhecido ou usar sintaxe fora da lista, **a cadeia inteira passa intocada** (*fail-closed*).

### 3. O que sempre passa intocado (sem reescrita)

- Qualquer comando com pipes (`|`), `||`, redirecionamentos (`>`, `<`), subshells (`$(...)`, `` `...` ``), aspas, globs (`*`, `?`), variáveis (`$VAR`) ou comentários (`#`).
- Comandos com `tty: true`, `run_in_background: true` ou permissões elevadas de sandbox (`sandbox_permissions` diferente de padrão).
- Caminhos absolutos, `..` (traversal) ou flags fora da lista revisada (como `vitest` em modo watch, `tsc` sem `--noEmit`, `eslint --fix` ou `ruff check --fix`).
- Erros de parsing JSON ou timeout no plugin OpenCode: a falha no hook nunca bloqueia a execução do comando original.

---

## Desinstalação segura

```sh
# Confira primeiro o que será removido e o que será mantido
./scripts/install.sh /caminho/do/projeto --agent all --uninstall --dry-run

# Remova os arquivos não modificados do PRUNE
./scripts/install.sh /caminho/do/projeto --agent all --uninstall
```

Qualquer arquivo editado manualmente por você é identificado como `skipped (customized)` e permanece intacto. Diretórios criados pela instalação só são removidos se ficarem completamente vazios, e symlinks são recusados em todas as etapas.

[Guia do Engine e CLI](engine.md) · [Guia do proxy cache-safe](proxy.md).
