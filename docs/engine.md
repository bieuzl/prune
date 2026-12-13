# PRUNE Engine (`engine-beta-2`)

O **PRUNE Engine** é um compactador determinístico de saída de terminal para agentes de programação. Ele reconhece formatos comuns de testes, Git, builds, logs e linters, remove linhas repetitivas de sucesso/progresso e preserva diagnósticos, avisos, totais e o código de saída real do processo filho.

Usa **Python 3.10+** e apenas a biblioteca padrão — **zero dependências externas**.

---

## Instalação

### Pelo marketplace do Codex

```sh
codex plugin marketplace add bieuzl/prune --ref engine-beta-2
codex plugin add prune-engine@prune
```

Abra uma nova sessão e peça ao Codex para usar `$prune-engine:prune-engine` em comandos com saída extensa, ou ative a interceptação automática com o instalador multi-agente.

### Pelo instalador multi-agente (skill + hook)

Baixe e extraia [prune-engine.zip](https://github.com/bieuzl/prune/releases/download/engine-beta-2/prune-engine.zip) (ou clone o repositório) e rode:

```sh
./scripts/install.sh /caminho/do/projeto --agent codex
```

Agentes suportados: `codex`, `claude`, `gemini`, `opencode` ou `all`. Veja todas as opções (`--dry-run`, `--skill-only`, `--hook-only`, `--uninstall`) em [hooks.md](hooks.md).

---

## Uso direto no terminal

Na raiz do repositório ou do ZIP extraído, substitua os argumentos depois de `--` pelo comando do seu projeto:

```sh
python3 -B plugins/prune-engine/prune.py --format auto --keep-failure-log \
  -- node --test --test-reporter=tap
```

### Opções principais de execução

| Opção | Descrição |
|---|---|
| `--format auto` | Detecta automaticamente o formato pela saída e pelo comando após `--`. Requer `--keep-failure-log` ou `--capture`. |
| `--format node-tap` | Aplica o redutor de Node TAP explicitamente (opcionalmente com `--summarize-passes`). |
| `--format plain` | Padrão; mantém a saída inalterada, exceto quando combinado com `--progress-prefix`. |
| `--progress-prefix STR` | Compacta sequências consecutivas iniciadas pelo prefixo literal informado (em uma linha). |
| `--keep-failure-log` | Salva a saída integral em um arquivo temporário privado (`0600`) **somente** quando o comando falha (`exit != 0`) e a saída foi reduzida, imprimindo `[prune] Original failure log: <caminho>` em `stderr`. |
| `--capture CAMINHO` | Salva a saída original integral em um novo arquivo privado (`0600`) em qualquer resultado. Recusa sobrescrever arquivos existentes ou seguir symlinks. |

---

## Formatos reconhecidos em `--format auto`

O modo automático opera em **fail-closed**: se o conteúdo não corresponder a uma assinatura reconhecida ou se parecer conter diagnósticos inesperados, as linhas originais são preservadas na íntegra.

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

## Inspeção cirúrgica de logs (`--inspect`)

Quando um comando falha e o PRUNE imprime `[prune] Original failure log: /tmp/prune-xxxx.log`, evite abrir o arquivo inteiro no contexto do agente. Use `--inspect` para ler o arquivo em streaming (sem carregá-lo inteiro na memória e sem seguir symlinks):

```sh
# Visão geral (primeiras 20 e últimas 20 linhas + tamanho total)
python3 -B plugins/prune-engine/prune.py --inspect /tmp/prune-xxxx.log

# Buscar por texto (case-insensitive) com contexto ao redor
python3 -B plugins/prune-engine/prune.py --inspect /tmp/prune-xxxx.log --match "ERR_ASSERTION" --context 5

# Buscar com expressão regular
python3 -B plugins/prune-engine/prune.py --inspect /tmp/prune-xxxx.log --match "FAIL|Traceback" --regex --max-lines 80

# Ler um intervalo específico de linhas (1-based, inclusivo)
python3 -B plugins/prune-engine/prune.py --inspect /tmp/prune-xxxx.log --lines 240:300
```

Opções aceitas com `--inspect`: `--match PATTERN`, `--regex`, `--lines START:END`, `--context N` (0..50, padrão 3) e `--max-lines N` (1..1000, padrão 120).

---

## Privacidade, captura `0600` e limpeza automática

- Todos os arquivos de log criados por `--keep-failure-log` ou `--capture` são abertos exclusivamente com permissão **`0600`** (somente leitura/escrita pelo dono) e recusam symlinks.
- Ao iniciar `--keep-failure-log`, o Engine faz limpeza silenciosa de arquivos `prune-*.log` do mesmo usuário com mais de **24 horas** no diretório temporário.
- Quando o comando termina com código `0` ou quando a saída não foi reduzida, `--keep-failure-log` apaga imediatamente o arquivo temporário.
- A saída é liberada ao término do processo filho. Acima de **16 MiB**, o motor ignora a compactação e retransmite a saída original integralmente.

---

## Estatísticas locais offline (`--stats`, opt-in)

O PRUNE não coleta telemetria e não faz nenhuma requisição de rede. O registro local de economia é **desativado por padrão** e só grava dados quando você ativa explicitamente:

```sh
export PRUNE_STATS=1
# Opcional: escolher outro caminho para o JSONL local
# export PRUNE_STATS_PATH="$HOME/.local/share/prune/stats.jsonl"
```

Cada execução grava apenas metadados sem caminhos de projeto ou conteúdo do log (`ts`, `tool`, `raw_bytes`, `out_bytes`, `shortened`, `status`) em `~/.local/share/prune/stats.jsonl` (permissão `0600`, diretório `0700`).

```sh
# Resumo legível no terminal
python3 -B plugins/prune-engine/prune.py --stats

# Saída estruturada em JSON
python3 -B plugins/prune-engine/prune.py --stats-json

# Remover o arquivo local de estatísticas
python3 -B plugins/prune-engine/prune.py --stats-reset
```

---

## Verificação local

Na raiz do checkout:

```sh
python3 -B -m unittest discover -s tests -v
python3 -B scripts/package_engine.py
python3 -B tests/check_plugin.py --zip dist/prune-engine-v1.0.0-beta.2.zip
```

O último comando usa um perfil temporário isolado do Codex (`CODEX_HOME`) para testar a instalação do marketplace, a descoberta da skill e a execução do CLI instalado sem tocar no seu perfil pessoal.

[Veja os resultados completos e as limitações medidas](../benchmarks/engine.md) · [Guia dos hooks multi-agente](hooks.md).
