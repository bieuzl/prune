# PRUNE Engine

O Engine é um plugin opcional para o Codex. Detecta saídas conhecidas de testes, reduz as repetições e preserva o código de saída do teste e seus diagnósticos. Usa Python 3.10 ou superior e a biblioteca padrão.

## Instalar pelo Codex

```sh
codex plugin marketplace add bieuzl/prune --ref engine-beta-1
codex plugin add prune-engine@prune
```

Abra uma nova sessão e peça ao Codex para usar `$prune-engine:prune-engine` ao executar um teste com saída extensa.

## Usar no terminal

Clone o repositório ou extraia [prune-engine.zip](https://github.com/bieuzl/prune/releases/download/engine-beta-1/prune-engine.zip). Na raiz do checkout ou do arquivo extraído, rode o comando abaixo e substitua os argumentos depois de `--` pelo comando do seu projeto.

```sh
python3 -B plugins/prune-engine/prune.py --format auto --keep-failure-log \
  -- node --test --test-reporter=tap
```

O modo automático reconhece TAP completo do Node e sequências de progresso com prefixo conhecido e contagem consecutiva. Ele exibe a saída desconhecida na íntegra. Se um teste falhar e sua saída for reduzida, o PRUNE imprime o caminho de um arquivo temporário privado com o texto original. Remova o arquivo depois de consultá-lo. Para guardar a captura em qualquer resultado, troque `--keep-failure-log` por `--capture CAMINHO_NOVO`.

A redução foi feita para leitura pelo agente ou por uma pessoa. Para alimentar um parser TAP, use a captura original. A saída aparece quando o comando termina. Acima de 16 MiB, o motor exibe a saída integral.

## Verificar a instalação

Na raiz do checkout, execute os testes:

```sh
python3 -B -m unittest discover -s tests
python3 -B tests/check_plugin.py
```

O segundo comando usa um perfil temporário do Codex e testa o plugin a partir da instalação. [Veja os resultados e o que ainda precisa melhorar](../benchmarks/engine.md).
