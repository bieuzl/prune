# Hooks multi-agente e instalador único

Os hooks do PRUNE interceptam comandos compatíveis antes da execução no shell do agente e reescrevem a chamada para passar pelo `prune.py --format auto --keep-failure-log -- ...`. O agente continua usando os comandos normais do projeto (`pytest`, `node --test`, `git status`, `cargo test`, etc.) e recebe saídas compactadas automaticamente.

---

## Agentes suportados

| Agente | Skill instalada | Hook / plugin instalado | Evento interceptado |
|---|---|---|---|
| **Codex CLI** (`codex`) | `.agents/skills/prune/SKILL.md` | `.codex/hooks.json` | `PreToolUse` (`^Bash$`) |
| **Claude Code** (`claude`) | `.claude/skills/prune/SKILL.md` | `.claude/settings.json` | `PreToolUse` (`Bash`) |
| **Gemini CLI** (`gemini`) | `.gemini/skills/prune/SKILL.md` | `.gemini/settings.json` | `BeforeTool` (`run_shell_command`) |
| **OpenCode** (`opencode`) | `.agents/skills/prune/SKILL.md` | `.opencode/plugins/prune.js` | `tool.execute.before` (`bash`) |

---

## Instalação rápida (`./scripts/install.sh`)

Baixe e extraia [prune-engine.zip](https://github.com/bieuzl/prune/releases/download/engine-beta-2/prune-engine.zip) (ou clone o repositório) e execute o instalador a partir da pasta extraída:

```sh
# 1. Visualize exatamente o que será gravado (não altera o disco)
./scripts/install.sh /caminho/do/projeto --agent codex --dry-run

# 2. Instale skill + hook para um agente específico
./scripts/install.sh /caminho/do/projeto --agent codex
./scripts/install.sh /caminho/do/projeto --agent claude
./scripts/install.sh /caminho/do/projeto --agent gemini
./scripts/install.sh /caminho/do/projeto --agent opencode

# 3. Ou instale para todos os 4 agentes de uma vez
./scripts/install.sh /caminho/do/projeto --agent all
```

### Flags úteis do instalador

| Flag | Comportamento |
|---|---|
| `--agent <nome>` | `codex` (padrão), `claude`, `gemini`, `opencode` ou `all`. |
| `--dry-run` | Mostra todas as ações planejadas e eventuais conflitos sem gravar ou remover nada. |
| `--skill-only` | Instala ou remove apenas o arquivo `SKILL.md` do(s) agente(s). |
| `--hook-only` | Instala ou remove apenas o arquivo de hook/plugin do(s) agente(s). |
| `--uninstall` | Remove apenas arquivos gerenciados pelo PRUNE cujo conteúdo não foi alterado, limpando diretórios vazios criados na instalação. |

> [!NOTE]
> Depois de instalar no **Codex CLI**, abra uma sessão nova no projeto e execute `/hooks` para revisar e autorizar o hook do PRUNE.

---

## Merge manual e configuração por sessão (`configure_auto.py`)

Se o seu projeto já possui `.codex/hooks.json`, `.claude/settings.json`, `.gemini/settings.json` ou `.opencode/plugins/prune.js` com conteúdo próprio, o instalador **aborta atomicamente sem modificar nenhum arquivo** e indica o comando para exibir o trecho de configuração:

```sh
# Imprimir a configuração pronta para mesclar manualmente
python3 -B scripts/configure_auto.py --agent claude --print
python3 -B scripts/configure_auto.py --agent gemini --print
python3 -B scripts/configure_auto.py --agent opencode --print

# Testar o hook em uma única sessão do Codex sem gravar arquivo no projeto
codex -c "$(python3 -B scripts/configure_auto.py --agent codex --session-config)"
```

---

## Segurança e política *fail-closed*

O hook [auto_test.py](../plugins/prune-engine/hooks/auto_test.py) foi projetado para nunca alterar a semântica do shell nem executar código arbitrário:

### O que é interceptado automaticamente

Somente comandos **isolados** (palavras simples, sem operadores de shell) pertencentes à lista explícita abaixo:

- **Node.js:** `node --test` (com `--test-reporter=tap` ou `--test-reporter=spec` e caminhos relativos de teste) e `node <arquivo.test|spec.cjs|mjs|js>`.
- **Python (`pytest`):** `pytest` e `python`/`python3 -m pytest` com flags seguras (`-v`, `-vv`, `-q`, `-x`, `--tb=...`, `--maxfail=N`, `-k PALAVRA`, alvos relativos `arquivo.py::caso`).
- **JS/TS (`vitest`, `jest`):** `vitest run`, `vitest --run`, `jest` (direto ou via `npx`) com flags não-interativas.
- **Rust (`cargo test`):** `cargo test` com `--lib`, `--bins`, `--tests`, `--workspace`, `--all-targets`, `--no-fail-fast`, `--color=never`, `-p`/`--package` e filtro seguro.
- **Go (`go test`):** `go test` com `-v`, `-race`, `-count=1`, `-short`, `-failfast`, `-run` e pacotes relativos (`./...`).
- **Git:** `git status` (flags de exibição seguras e caminhos relativos) e `git diff` (flags somente leitura, refs seguras e caminhos relativos).
- **Linters e tipos:** `tsc --noEmit` (direto ou via `npx`), `eslint` (direto ou via `npx`, sem `--fix`) e `ruff check` (sem `--fix`).

### O que passa intocado (sem reescrita)

- Qualquer comando com operadores de shell: `&&`, `||`, `;`, `|`, redirecionamentos (`>`, `<`), subshells (`$(...)`, `` `...` ``), aspas, globs (`*`, `?`) ou variáveis (`$VAR`).
- Comandos com `tty: true`, `run_in_background: true` ou permissões especiais de sandbox (`sandbox_permissions` diferente de padrão).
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
