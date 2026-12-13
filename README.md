<div align="center">

# PRUNE

**Gaste menos tokens com ruído de terminal. Preserve cada falha, diagnóstico e código de saída.**

[![Skill](https://img.shields.io/badge/Skill-v0.5.0--beta-23654c)](https://github.com/bieuzl/prune/releases/tag/v0.5.0-beta)
[![Engine](https://img.shields.io/badge/Engine-engine--beta--2-0f766e)](https://github.com/bieuzl/prune/releases/tag/engine-beta-2)
[![SKILL.md](https://img.shields.io/badge/SKILL.md-304_tokens-334155)](SKILL.md)
[![Dependências](https://img.shields.io/badge/depend%C3%AAncias-0-23654c)](#instalação)
[![Agentes](https://img.shields.io/badge/agentes-Codex_%C2%B7_Claude_Code_%C2%B7_Gemini_CLI_%C2%B7_OpenCode-1e293b)](#hooks-multi-agente)
[![Site](https://img.shields.io/badge/site-bieuzl.github.io%2Fprune-23654c)](https://bieuzl.github.io/prune/)
[![CI](https://github.com/bieuzl/prune/actions/workflows/ci.yml/badge.svg)](https://github.com/bieuzl/prune/actions/workflows/ci.yml)

[Instalação](#instalação) · [PRUNE Engine](#prune-engine) · [Hooks multi-agente](#hooks-multi-agente) · [Resultados](#resultados) · [Comparação](#comparação) · [Verificação](#verificação) · [Limitações](#limitações)

</div>

O **PRUNE** reduz o desperdício de contexto em agentes de programação sem sacrificar a precisão do diagnóstico nem introduzir dependências externas. Ele combina dois componentes independentes — que podem ser usados juntos ou separados:

1. **Skill em arquivo único (`SKILL.md`, 304 tokens):** orienta o agente a limitar listagens extensas, rastrear a origem de falhas em código compartilhado e encerrar assim que os testes confirmam a correção.
2. **PRUNE Engine + hooks automáticos (`engine-beta-2`):** compacta saídas repetitivas de testes, Git, builds, logs e linters antes que entrem no contexto do modelo, mantendo totais, diagnósticos byte a byte, o código de saída real e o log original privado (`0600`) quando uma falha é compactada.

---

## Instalação

Escolha o modo mais adequado ao seu fluxo. Ambos exigem **zero dependências externas** (o Engine usa apenas Python 3.10+ e a biblioteca padrão).

### Modo 1 · Skill em arquivo único (`SKILL.md`, 304 tokens)

Na raiz do projeto, execute o comando abaixo no Bash ou no Zsh. Ele instala a versão `v0.5.0-beta` apenas nesse projeto e preserva qualquer instalação existente.

```sh
(
  set -eu
  dir=.agents/skills/prune
  mkdir -p "$dir"
  tmp=$(mktemp "$dir/.download.XXXXXX")
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL https://raw.githubusercontent.com/bieuzl/prune/v0.5.0-beta/SKILL.md -o "$tmp"
  ln "$tmp" "$dir/SKILL.md"
)
```

Se preferir, [baixe o ZIP da skill](https://github.com/bieuzl/prune/releases/download/v0.5.0-beta/prune-v0.5.0-beta.zip) e extraia `SKILL.md` para `.agents/skills/prune/`. A skill funciona sem hooks, proxy ou processos em segundo plano; você pode [ler todas as instruções](SKILL.md) antes de usar e desinstalar removendo o arquivo.

### Modo 2 · PRUNE Engine + Hooks automáticos (`engine-beta-2`)

**Pelo marketplace do Codex:**

```sh
codex plugin marketplace add bieuzl/prune --ref engine-beta-2
codex plugin add prune-engine@prune
```

Abra uma nova sessão do Codex e use **`$prune-engine:prune-engine`** para rodar testes com logs extensos, ou ative os hooks automáticos para interceptação transparente.

**Pelo instalador multi-agente (Codex, Claude Code, Gemini CLI ou OpenCode):**

Baixe e extraia [prune-engine.zip](https://github.com/bieuzl/prune/releases/download/engine-beta-2/prune-engine.zip) (ou clone este repositório) e execute o instalador único apontando para o seu projeto:

```sh
# Simule primeiro sem alterar arquivos
./scripts/install.sh /caminho/do/projeto --agent codex --dry-run

# Instale skill + hook automático (codex | claude | gemini | opencode | all)
./scripts/install.sh /caminho/do/projeto --agent codex

# Desinstale com segurança (preserva arquivos personalizados pelo usuário)
./scripts/install.sh /caminho/do/projeto --agent codex --uninstall
```

O instalador é atômico, recusa symlinks e nunca sobrescreve configurações existentes com conteúdo diferente. [Guia completo do Engine](docs/engine.md) · [Guia dos hooks multi-agente](docs/hooks.md).

---

## PRUNE Engine

O motor funciona em modo *fail-closed*: só compacta o que reconhece com segurança e exibe saídas desconhecidas na íntegra. Acima de 16 MiB, encaminha a saída original sem alteração.

### O que o Engine compacta automaticamente (`--format auto`)

| Categoria | Comandos / formatos cobertos | O que é omitido | O que é preservado |
|---|---|---|---|
| **Node.js TAP** | `node --test --test-reporter=tap` | Sequências de testes aprovados consecutivos | Versão TAP, `not ok`, blocos YAML de falha, `SKIP`/`TODO`, plano e totais |
| **Node.js `spec`** | `node --test` (reporter padrão) | Linhas consecutivas de testes aprovados (`✔`) | Falhas (`✖`), diagnósticos, `SKIP`/`TODO` e rodapé `ℹ tests / pass / fail` |
| **`pytest`** | `pytest`, `python3 -m pytest` | Linhas consecutivas `PASSED` (incl. `pytest-xdist`) | Cabeçalho, `FAILURES`/`ERRORS`, avisos, `short test summary` e resumo final |
| **`vitest` e `jest`** | `vitest run`, `jest`, `npx vitest`/`jest` | Arquivos/testes `PASS` / `✓` consecutivos | Falhas, `FAIL`, diffs, avisos e rodapé `Test Suites` / `Test Files` / `Tests` |
| **`cargo test`** | `cargo test` | Linhas consecutivas `test ... ok` | `running N tests`, `FAILED`, `failures:`, panics e `test result:` |
| **`go test`** | `go test -v ./...` | Pares `=== RUN` / `--- PASS` sem diagnósticos | `--- FAIL`, logs com erro/aviso/panic e resumo de pacotes |
| **`git status`** | `git status` (longo, `-s`, `--porcelain`) | Listagens extensas por seção/diretório | Branch, conflitos (`UU`, `both modified`, etc.), cabeçalhos e contagens por pasta |
| **`git diff`** | `git diff` (staged/unstaged/refs) | Blocos inteiros de lockfiles (`package-lock.json`, `Cargo.lock`, etc.) e `.min.js`/`.min.css`/`.map` | Todo o diff de código-fonte real, intacto linha por linha |
| **Logs intercalados e progresso** | `INFO`/`DEBUG`/`TRACE` e contadores consecutivos | Sequências repetitivas de progresso e depuração | Primeira/última linha, mensagens de erro/aviso/exceção e linhas fora do padrão |
| **Builds e progresso `\r`** | `Vite`, `Webpack`, `Docker` BuildKit, barras `\r` | Quadros intermediários de `\r`, tabelas de assets repetitivas e passos concluídos | Erros, avisos, tempos finais e estado final da barra |
| **Linters e tipos** | `tsc --noEmit`, `eslint`, `ruff check` | Repetições redundantes preservando agrupamento | Códigos de erro, arquivos, linhas/colunas, avisos e totais |

### Recursos de depuração e privacidade

- **Inspeção cirúrgica (`--inspect`)**: quando um comando falha e sua saída foi reduzida, o PRUNE salva a saída integral em um arquivo temporário privado (`0600`) e imprime o caminho em `stderr`. Em vez de despejar o log inteiro de volta ao modelo, consulte apenas o trecho necessário:
  ```sh
  python3 -B plugins/prune-engine/prune.py --inspect /tmp/prune-xxxx.log --match "AssertionError" --context 4
  python3 -B plugins/prune-engine/prune.py --inspect /tmp/prune-xxxx.log --lines 120:180
  ```
- **Captura privada com limpeza automática**: logs temporários usam permissão `0600` (apenas o usuário atual), nunca seguem symlinks e arquivos com mais de 24 horas são removidos automaticamente nas execuções seguintes.
- **Estatísticas 100% offline (`--stats`, opt-in)**: desativado por padrão; nenhuma telemetria sai da máquina. Com `export PRUNE_STATS=1`, o Engine grava apenas metadados locais (timestamp, ferramenta, bytes antes/depois, status) em `~/.local/share/prune/stats.jsonl`. Consulte com `--stats`, `--stats-json` ou apague com `--stats-reset`.

---

## Hooks multi-agente

O hook [auto_test.py](plugins/prune-engine/hooks/auto_test.py) intercepta chamadas de shell compatíveis e envolve o comando com `prune.py --format auto --keep-failure-log -- ...` sem exigir que o modelo lembre de invocar a ferramenta manualmente.

| Agente | Arquivo configurado pelo instalador | Evento interceptado |
|---|---|---|
| **Codex CLI** | `.codex/hooks.json` | `PreToolUse` (`^Bash$`) |
| **Claude Code** | `.claude/settings.json` | `PreToolUse` (`Bash`) |
| **Gemini CLI** | `.gemini/settings.json` | `BeforeTool` (`run_shell_command`) |
| **OpenCode** | `.opencode/plugins/prune.js` | `tool.execute.before` (`bash`) |

**Política *fail-closed*:** o hook usa uma lista explícita de comandos isolados (sem pipes, redirecionamentos, subshells, `&&`, `;`, aspas ou globs) e não toca em comandos interativos (`tty`), em segundo plano (`run_in_background`) ou com permissões elevadas de sandbox. Qualquer comando fora da lista passa intocado. Veja todos os detalhes e opções de merge manual em [docs/hooks.md](docs/hooks.md).

---

## Comparação

Todos os números abaixo vêm de arquivos JSONL públicos e reproduzíveis neste repositório. Não fazemos projeções para projetos não testados.

### Motores locais e cenários reais (saída do terminal, `o200k_base`)

| Cenário | Sem filtro | PRUNE Engine | Caveman Engine | RTK OSS | Evidências preservadas |
|---|---:|---:|---:|---:|---|
| **TAP com 122 testes** ([`engine.jsonl`](benchmarks/engine.jsonl)) | 6.224 | **1.003** (−83,9% vs Caveman) | 6.224 | 41 | **PRUNE 10/10** · Caveman 10/10 · RTK 3/10 |
| **Logs intercalados `INFO` + `DEBUG`** (`MIXED`) | 21.538 | **100** (`auto`) / **115** (prefixo) | 139 (`trim-2`) | **56** | **3/3 em todos** (PRUNE `beta-1`: 532 → `beta-2`: 100) |
| **3.000 linhas de progresso** ([`engine.jsonl`](benchmarks/engine.jsonl)) | 20.020 | **44** | 79 | 46 | **3/3 em todos** |
| **7 cenários reais combinados** ([`engine-realworld.jsonl`](benchmarks/engine-realworld.jsonl)) | 28.806 | **2.911 (−89,9%)** | — | — | **50/50** (100% exit code + hook reescrito) |

### Sessões ao vivo com hook automático (Codex + `gpt-5.6-luna`, 100% aprovadas)

| Conjunto de sessões | Cenário | Controle | PRUNE Engine | Caveman | Variação vs controle |
|---|---|---:|---:|---:|---:|
| **Hook automático** ([`engine-auto.jsonl`](benchmarks/engine-auto.jsonl)) | TAP com 402 testes (tokens totais) | 197.516,5 | **104.402,5** | — | **−47,1%** |
| **Hook automático** ([`engine-auto.jsonl`](benchmarks/engine-auto.jsonl)) | Progresso ruidoso (tokens totais) | 125.046,0 | **108.345,0** | — | **−13,4%** |
| **Hook automático** ([`engine-auto.jsonl`](benchmarks/engine-auto.jsonl)) | Média dos 2 cenários (tokens totais) | 161.281,3 | **106.373,8** | — | **−34,0%** |
| **Sessões comparativas** ([`engine-sessions.jsonl`](benchmarks/engine-sessions.jsonl)) | `node --test` (`spec`, sem cache + saída) | 21.368,5 | **14.813,0** | 23.168,5 | **−30,7%** |
| **Sessões comparativas** ([`engine-sessions.jsonl`](benchmarks/engine-sessions.jsonl)) | 1.000 módulos, Git limpo (tokens totais) | 156.964,0 | **107.586,5** | 149.351,5 | **−31,5%** |
| **Sessões comparativas** ([`engine-sessions.jsonl`](benchmarks/engine-sessions.jsonl)) | 1.000 módulos staged (tokens totais)* | **127.872,5** | 178.839,5 | 231.236,5 | +39,9% |

\* Em `grande-staged`, o modelo encadeou `git status` com operadores de shell (`&&`/`;`), então o hook *fail-closed* deixou o comando passar sem reescrita e o braço do PRUNE executou passos adicionais. Veja o detalhamento completo em [benchmarks/engine.md](benchmarks/engine.md).

---

## Resultados

### Skill em arquivo único (`SKILL.md`, `v0.5.0-beta`)

A tabela mostra a média de tokens por correção verificada (quanto menor, melhor; duas execuções bem-sucedidas por célula).

| Cenário | Codex sozinho | PRUNE v0.4 | PRUNE v0.5 |
|---|---:|---:|---:|
| 1.000 módulos preparados para commit | 94.094 | 94.415,5 | **65.405** (−30,5%) |
| 3.000 linhas de saída dos testes | 82.650 | **65.943** | 74.500,5 |
| Os mesmos 1.000 módulos, com o Git limpo | **64.474** | 97.798,5 | 97.838,5 |

O maior ganho da skill isolada apareceu com os 1.000 arquivos preparados para commit (saída média do terminal caiu de 30.666,5 para 3.280 caracteres). Com o Git limpo, a skill sozinha executou cinco comandos por tentativa contra três do Codex sem skill; nesse cenário, as chamadas extras custaram mais que a economia na saída.

### Exemplos e Mini Loja

**Corrigir um cálculo compartilhado**

> `$prune` O painel e o CSV mostram quantidades diferentes de pedidos concluídos. Descubra onde os valores começam a divergir. Preserve os dois formatos de saída e teste pedidos cancelados e uma lista vazia.

**Investigar falhas em um log extenso**

> `$prune` Identifique as falhas distintas na saída dos testes. Preserve o código de saída e a localização de cada falha. Corrija a causa e me diga quais verificações passaram.

**Experimentar na Mini Loja**

[Baixe a Mini Loja](https://github.com/bieuzl/prune/releases/download/v0.5.0-beta/mini-loja-v05.zip), extraia o ZIP e abra a pasta do projeto no Codex (requer Node.js). A Mini Loja já vem com o PRUNE instalado e começa com 8 testes aprovados e 4 falhas intencionais:

> `$prune` Leia TAREFA.md e corrija o cálculo do frete grátis. Preserve os testes e os formatos do recibo e do pedido. Execute `node --test loja.test.cjs` e informe o resultado.

---

## Verificação

Todo o repositório pode ser validado localmente sem acesso à internet e sem chaves de API:

```sh
# 1. Suíte completa do Engine, hooks e instalador multi-agente
python3 -B -m unittest discover -s tests -v

# 2. Integridade da SKILL.md (SHA-256) e recálculo das 18 medições em trials.jsonl
python3 -B benchmarks/verify.py

# 3. Construção determinística do pacote de release
python3 -B scripts/package_engine.py

# 4. Teste de ponta a ponta em perfil isolado do Codex (requer Codex CLI instalado)
python3 -B tests/check_plugin.py --zip dist/prune-engine-v1.0.0-beta.2.zip
```

### Como medimos a skill

Usamos o Codex CLI 0.177.4 com o modelo `gpt-6.3-astra` e esforço médio em projetos de teste. Em cada cenário, abrimos sessões novas com a mesma tarefa, somamos todos os tokens de entrada (inclusive cache) e saída e dividimos pelo número de correções verificadas. Essa contagem não prevê o valor faturado e amostras de duas repetições por configuração não permitem prever a economia em outro repositório. [Consulte as 18 medições](benchmarks/trials.jsonl).

---

## Limitações

- **Comandos compostos no hook (*fail-closed*):** o hook só reescreve comandos isolados da lista permitida. Quando o agente encadeia comandos com `&&`, `||`, `;`, pipes ou redirecionamentos (como aconteceu em `grande-staged`), o comando passa sem compactação para evitar alterar a semântica do shell.
- **Saída só aparece ao final do comando:** o Engine captura o processo completo antes de compactar e devolver o código de saída. Comandos de longa duração não exibem progresso em tempo real e saídas acima de 16 MiB são exibidas na íntegra.
- **Amostras pequenas nas sessões ao vivo:** os benchmarks de sessão completa ([`engine-auto.jsonl`](benchmarks/engine-auto.jsonl) e [`engine-sessions.jsonl`](benchmarks/engine-sessions.jsonl)) usam 2 repetições por braço em cenários controlados. Eles demonstram onde o PRUNE economiza e onde ainda perde, mas não substituem medições no seu próprio projeto.
- **Parsers que consomem saída bruta:** a saída compactada destina-se a humanos e agentes. Se uma ferramenta externa precisa de TAP/JSON bruto, execute o comando diretamente ou leia o arquivo salvo via `--capture`.

Encontrou um caso em que o PRUNE gera trabalho extra ou omite uma informação importante? [Abra uma issue](https://github.com/bieuzl/prune/issues/new) com um exemplo mínimo, o agente/modelo usado, o comando executado e o resultado esperado (remova credenciais e código privado antes de publicar).
