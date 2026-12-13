# Proxy local *cache-safe* do PRUNE (`1.0.0-beta.3`)

O proxy HTTP/SSE local do PRUNE (`plugins/prune-engine/engine/proxy.py`) intercepta requisições de API de LLMs em `localhost`, compacta **exclusivamente a saída de ferramenta mais recente** na fronteira do turno atual usando o mesmo motor determinístico `compact_auto` e encaminha respostas (inclusive streams SSE) diretamente do provedor.

Funciona com **qualquer cliente, agente ou SDK** compatível com APIs **Anthropic** ou **OpenAI** — incluindo Claude Code, Codex CLI, Cursor, Windsurf, Cline, Aider, OpenCode e scripts próprios em Python/Node.js — com **zero dependências externas**.

---

## Garantia de preservação do Prompt Cache (*cache-safe*)

A principal armadilha de proxies de compressão é reescrever mensagens antigas do histórico, o que invalida o prefixo de *prompt cache* do provedor e multiplica o custo de entrada. O proxy do PRUNE evita isso por construção:

- **Prefixo imutável:** `system`, `tools`, parâmetros da requisição e todos os turnos anteriores permanecem intactos byte a byte.
- **Somente fronteira do turno:** apenas a saída de ferramenta mais recente no fim da conversa é elegível para compactação:
  - **Anthropic Messages** (`*/messages`): somente o último bloco `tool_result` dentro da última mensagem com `role == "user"` (suporta `content` string ou lista de blocos `{"type": "text", "text": ...}`).
  - **OpenAI Chat Completions** (`*/chat/completions`): somente a última mensagem quando `role == "tool"` (string ou lista de partes `type == "text"`).
  - **OpenAI Responses** (`*/responses`): somente o último item de `input` quando `type == "function_call_output"`.
- **Fail-closed byte a byte:** payloads acima de `16 MiB`, JSON inválido, corpos comprimidos (`Content-Encoding`), formatos não reconhecidos ou saídas em que `compact_auto` não produz redução real passam exatamente os bytes originais sem reserialização.

---

## Streaming SSE e compatibilidade HTTP/1.1

- Respostas com `Transfer-Encoding: chunked` ou sem `Content-Length` (como streams `text/event-stream` de Anthropic e OpenAI) são retransmitidas em blocos (`read1(8192)`) com `flush()` imediato a cada pedaço, sem bufferizar o stream inteiro.
- Cabeçalhos hop-by-hop (`Connection`, `Transfer-Encoding`, `Keep-Alive`, `Upgrade`, etc.) são filtrados conforme RFC; códigos de status e cabeçalhos de aplicação/autenticação são preservados.
- `GET /health` responde localmente com `200 OK` e `{"status":"ok","proxy":"prune"}` sem contactar o upstream.

---

## Segurança e privacidade

- **Loopback por padrão:** o servidor aceita apenas endereços de loopback (`127.0.0.1`, `::1`, `localhost`). Expor em outra interface exige opt-in explícito (`--allow-non-loopback` ou `--proxy-allow-non-loopback`).
- **Zero logs de conteúdo:** o handler silencia `log_message` para nunca emitir chaves de API, cabeçalhos `Authorization`/`x-api-key` ou payloads de conversa em `stdout`/`stderr`.
- **Capturas privadas opcionais (`0600`):** com `--save-captures` (ou `--proxy-save-captures`), quando uma saída de ferramenta é reduzida, o proxy grava o texto bruto original em um arquivo temporário `prune-proxy-*.log` com permissão `0600` e anexa `[prune] Original output saved: <caminho>` somente se a saída continuar menor que a original (podendo ser inspecionada depois via `prune inspect`).
- **Estatísticas offline opcionais:** com `PRUNE_STATS=1` (ou `PRUNE_STATS_PATH`), cada compactação bem-sucedida registra apenas metadados (`tool: "proxy"`, `raw_bytes`, `out_bytes`, `shortened`, `status`), sem conteúdo.

---

## Como executar

Pela CLI unificada (`prune` instalado via `pyproject.toml` ou `python3 -B plugins/prune-engine/cli.py`):

```sh
# Anthropic Messages (Claude Code, SDK Anthropic, Cline, Aider, etc.)
python3 -B plugins/prune-engine/cli.py proxy \
  --upstream https://api.anthropic.com \
  --host 127.0.0.1 --port 8787

# Em outro terminal
export ANTHROPIC_BASE_URL="http://127.0.0.1:8787"
```

```sh
# OpenAI Chat Completions / Responses (Codex CLI, Cursor, Aider, SDK OpenAI, etc.)
python3 -B plugins/prune-engine/cli.py proxy \
  --upstream https://api.openai.com \
  --host 127.0.0.1 --port 8788 \
  --save-captures

# Em outro terminal
export OPENAI_BASE_URL="http://127.0.0.1:8788/v1"
```

Pelo ponto de entrada clássico `prune.py` (100% equivalente):

```sh
PRUNE_STATS=1 python3 -B plugins/prune-engine/prune.py \
  --proxy \
  --proxy-upstream https://api.anthropic.com \
  --proxy-host 127.0.0.1 \
  --proxy-port 8787 \
  --proxy-save-captures
```

Ao iniciar, o processo escreve um banner curto em `stderr` com o endereço vinculado (`[prune] cache-safe proxy listening on http://127.0.0.1:8787 -> https://api.anthropic.com`) e encerra de forma limpa ao receber `SIGINT` (`Ctrl+C`). Use `--port 0` / `--proxy-port 0` para porta efêmera em scripts e testes.

### Opções

| `prune proxy` (`cli.py`) | `prune.py` | Padrão | Descrição |
|---|---|---|---|
| `--upstream URL` | `--proxy-upstream URL` | obrigatório | URL base `http://` ou `https://` do provedor upstream. |
| `--host HOST` | `--proxy-host HOST` | `127.0.0.1` | Endereço de bind (restrito a loopback por padrão). |
| `--port PORT` | `--proxy-port PORT` | `8787` | Porta de escuta (`0`..`65535`). |
| `--save-captures` | `--proxy-save-captures` | desativado | Salva capturas temporárias `0600` das saídas compactadas. |
| `--allow-non-loopback` | `--proxy-allow-non-loopback` | desativado | Permite bind fora de loopback explicitamente. |

---

## Verificação local

```sh
python3 -B -m unittest tests/test_proxy.py tests/test_cli.py -v
```

[Guia do Engine e CLI](engine.md) · [Guia dos hooks multi-agente](hooks.md).
