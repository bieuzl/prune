<div align="center">

# PRUNE

**Gaste menos tokens para encontrar o erro. Mantenha os testes que comprovam a correção.**

[![Versão](https://img.shields.io/badge/vers%C3%A3o-v0.5.0--beta-23654c)](https://github.com/bieuzl/prune/releases/tag/v0.5.0-beta)
[![Tamanho da skill](https://img.shields.io/badge/SKILL.md-304_tokens-334155)](SKILL.md)
[![Dependências](https://img.shields.io/badge/depend%C3%AAncias-0-23654c)](#como-instalar)

[Como instalar](#como-instalar) · [PRUNE Engine](#prune-engine) · [Exemplos](#exemplos) · [Como funciona](#como-funciona) · [Resultados](#resultados) · [Próximos passos](#próximos-passos)

</div>

A skill do PRUNE para agentes de programação cabe em um único arquivo Markdown. Ele orienta o agente a escolher quais arquivos ler, rastrear a origem de erros em código compartilhado e encerrar a tarefa assim que os testes confirmarem a correção.

Em um projeto com **1.000 módulos preparados para commit**, o Codex com PRUNE usou **30,5% menos tokens por correção verificada** que o Codex sozinho. As duas configurações passaram nos testes em ambas as tentativas. Com o mesmo projeto e o Git limpo, o Codex sozinho foi mais econômico. [Confira os resultados](#resultados).

## Como instalar

Na raiz do projeto, execute o comando abaixo no Bash ou no Zsh. Ele instala a versão v0.5.0-beta apenas nesse projeto e preserva qualquer instalação existente.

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

Se preferir, [baixe o ZIP](https://github.com/bieuzl/prune/releases/download/v0.5.0-beta/prune-v0.5.0-beta.zip) e extraia o arquivo `SKILL.md` para `.agents/skills/prune/`. Depois, abra uma nova sessão do Codex no projeto.

O PRUNE funciona sem hooks, proxy ou processos em segundo plano. Você pode [ler todas as instruções](SKILL.md) antes de usar. Para desinstalar, remova o arquivo que você instalou.

## PRUNE Engine

O **PRUNE Engine** executa testes e compacta saídas repetitivas antes que cheguem ao Codex. Ele preserva o código de saída, os totais e os diagnósticos. Quando há uma falha e a saída foi reduzida, o plugin informa onde ficou o log integral.

```sh
codex plugin marketplace add bieuzl/prune --ref engine-beta-1
codex plugin add prune-engine@prune
```

Abra uma nova sessão do Codex e use **`$prune-engine:prune-engine`** para executar testes com logs extensos. O plugin requer Python 3.10 ou superior. A [instalação da skill em arquivo único](#como-instalar) continua disponível. [Guia do Engine](docs/engine.md) · [Baixar a primeira beta pública](https://github.com/bieuzl/prune/releases/tag/engine-beta-1).

Na suíte TAP com 122 testes, o PRUNE exibiu **1.003 tokens contra 6.224 do Caveman Engine**, com 10 de 10 evidências preservadas nos dois casos. A diferença de **83,9%** vale para a saída do terminal nesse cenário. [Método, resultados e limitações](benchmarks/engine.md).

## Exemplos

**Corrigir um cálculo compartilhado**

> $prune O painel e o CSV mostram quantidades diferentes de pedidos concluídos. Descubra onde os valores começam a divergir. Preserve os dois formatos de saída e teste pedidos cancelados e uma lista vazia.

**Investigar falhas em um log extenso**

> $prune Identifique as falhas distintas na saída dos testes. Preserve o código de saída e a localização de cada falha. Corrija a causa e me diga quais verificações passaram.

**Experimentar na Mini Loja**

[Baixe a Mini Loja](https://github.com/bieuzl/prune/releases/download/v0.5.0-beta/mini-loja-v05.zip), extraia o ZIP e abra a pasta do projeto no Codex. O exemplo já vem com o PRUNE instalado. Você precisa do Node.js para executar os testes.

> $prune Leia TAREFA.md e corrija o cálculo do frete grátis. Preserve os testes e os formatos do recibo e do pedido. Execute `node --test loja.test.cjs` e informe o resultado.

A Mini Loja começa com 8 testes aprovados e 4 falhas intencionais. Depois da correção, os 12 testes devem passar.

## Como funciona

Imagine que o erro esteja em uma única linha do cálculo de pedidos, em um repositório com mil módulos sem relação com o problema.

| Decisão | Como o PRUNE orienta o agente |
|---|---|
| Por onde começar | Limitar listagens extensas antes de enviá-las ao modelo. Ler o código relevante e seus testes em conjunto. |
| O que alterar | Rastrear o primeiro valor incorreto e conferir quais partes do sistema dependem do comportamento atual. |
| Como lidar com logs extensos | Preservar o código de saída, os totais, as falhas distintas e suas localizações. Recuperar detalhes ausentes antes de repetir o comando. |
| Quando dividir o trabalho | Delegar apenas com autorização e quando houver vantagem. Definir um responsável por editar cada arquivo compartilhado e verificar o resultado integrado. |
| Quando encerrar | Testar o comportamento solicitado e um caso próximo que possa revelar um erro. Informar o que ainda ficou incerto. |

A skill orienta o modelo. Ela não impõe limites aos comandos nem garante economia. O arquivo ocupa 304 tokens na codificação `o200k_base`.

## Resultados

A tabela mostra a média de tokens por correção verificada. Quanto menor, melhor. Cada célula representa duas execuções bem-sucedidas.

| Cenário | Codex sozinho | PRUNE v0.4 | PRUNE v0.5 |
|---|---:|---:|---:|
| 1.000 módulos preparados para commit | 94.094 | 94.415,5 | **65.405** |
| 3.000 linhas de saída dos testes | 82.650 | **65.943** | 74.500,5 |
| Os mesmos 1.000 módulos, com o Git limpo | **64.474** | 97.798,5 | 97.838,5 |

O maior ganho apareceu com os arquivos preparados para commit. A saída média do terminal caiu de 30.666,5 para 3.280 caracteres. Com o Git limpo, o Codex com PRUNE executou cinco comandos por tentativa e o Codex sozinho executou três. Nesse cenário, as chamadas extras consumiram mais tokens do que a redução da saída economizou.

### Como medimos

Usamos o Codex CLI 0.177.4 com o modelo `gpt-6.3-astra` e esforço de raciocínio médio em projetos de teste. Para cada cenário, abrimos sessões novas com a mesma tarefa. Nas sessões com skill, carregamos o texto completo pelo `AGENTS.md` para medir o efeito das instruções. Em um teste separado, confirmamos a ativação explícita com `$prune` em um projeto local.

Somamos os tokens de entrada, inclusive os que vieram do cache, e os de saída de todas as tentativas. Dividimos esse total pelo número de correções verificadas. Essa contagem não prevê o valor da cobrança. Duas repetições por configuração são insuficientes para prever a economia em outro projeto.

[Consulte as 18 medições](benchmarks/trials.jsonl) ou execute `python3 benchmarks/verify.py` na raiz do repositório clonado para conferir a integridade da skill e recalcular a tabela sem acesso à internet.

## Próximos passos

- **Reduzir o custo da sessão completa.** A compressão de logs foi comprovada. Os testes com um modelo leve também mostraram que chamadas extras podem consumir mais tokens do que a compressão economiza. A primeira beta simplifica a captura, e o impacto dessa mudança precisa ser medido em novas sessões.
- **Expandir o reconhecimento de logs.** O modo automático cobre o TAP do Node e alguns contadores de progresso. Logs misturados com mensagens de depuração foram mais bem compactados por outras ferramentas na comparação.
- **Aumentar a cobertura dos testes.** Repetir as comparações em projetos diferentes e medir tokens por correção verificada, taxa de aprovação, tempo e preservação dos diagnósticos. Também queremos reduzir leituras extras quando o Git está limpo.

Encontrou um caso em que o PRUNE gera trabalho extra? [Abra uma issue](https://github.com/bieuzl/prune/issues/new) com um exemplo mínimo, o modelo usado, os testes executados e a quantidade de comandos. Remova credenciais e código privado antes de publicar.
