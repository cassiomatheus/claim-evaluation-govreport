# Claim Evaluation — GovReport (v0.1.0)

> Baseline experimental de avaliação contextualizada de claims. A separação das entradas dos julgadores está planejada para a v0.2.0 e ainda não foi implementada.

## Objetivo

Construir um conjunto de referência Silver de elementos informacionais e avaliar a extração de claims em resumos do GovReport sem exigir correspondência textual exata ou granularidade fixa. A abordagem adapta Metropolitansky & Larson, *Towards Effective Extraction and Evaluation of Factual Claims* (ACL 2025), §§2, 5 e apêndice N.2 ([artigo](https://aclanthology.org/2025.acl-long.348/)). Os prompts são adaptações próprias para sumarização, não reprodução literal do Claimify.

Esta fase avalia a preservação das informações do **resumo**, não sua factualidade em relação ao documento longo.

## Arquitetura

```mermaid
flowchart TD
    A[Resumo e sentença GovReport] --> B[Gemma 4 12B: anotação Silver]
    A --> C[Qwen3 4B V2: claims previamente extraídas]
    B --> D[Cobertura]
    C --> D
    A --> D
    A --> E[Fidelidade]
    C --> E
    A --> F[Independência contextual]
    C --> F
    D --> G[Métricas e julgamentos]
    E --> G
    F --> G
```

Na baseline, os julgadores recebem contexto original. O diagnóstico contextual é uma adaptação de autossuficiência, não a reprodução do experimento de descontextualização do Claimify.

## Estrutura do projeto

```text
claim_evaluation/
├── data/
│   ├── govreport_records.jsonl
│   ├── reference_annotations.jsonl
│   ├── extracted_claims.jsonl
│   └── reference_elements.jsonl       # Gerado pelo build
├── prompts/
│   ├── elements.txt
│   ├── coverage.txt
│   ├── entailment.txt
│   └── context.txt
├── tests/
│   ├── controlled_cases.jsonl
│   └── test_project.py
├── results/                         # Saídas e snapshots experimentais
├── check_judge.py
├── project.py
└── README.md
```

### Dados

- `govreport_records.jsonl`: cinco resumos e 113 sentenças.
- `reference_annotations.jsonl`: anotações anteriores do Claude (199 claims de referência), preservadas para auditoria e não utilizadas nos prompts de construção ou julgamento atuais.
- `extracted_claims.jsonl`: 218 claims Qwen3 V2 recuperadas do log textual, alinhadas às sentenças; sem spans originais.
- `reference_elements.jsonl`: elementos gerados independentemente pelo anotador, atualmente com três sentenças no piloto.
- `controlled_cases.jsonl`: seis exemplos ilustrativos, com expectativas definidas antes das execuções iniciais. Não constituem um benchmark independente.

## Ambiente e configuração experimental

Linux, Python 3.10+ (biblioteca padrão) e Ollama local. Não há chamadas externas por padrão. `OLLAMA_URL` permite configurar o endereço do servidor (padrão: `http://localhost:11434`). Não é necessário carregar simultaneamente os modelos na GPU.

| Papel | Modelo |
|---|---|
| Extrator avaliado (saídas fixas) | `Qwen/Qwen3-4B-Instruct-2507` — V2 |
| Anotador Silver | `gemma4:12b` |
| Julgador principal provisório | `qwen3.5:9b` |
| Julgador comparativo | `granite4.2:8b` |

Configuração adotada no piloto mais recente, conforme alterações realizadas durante o desenvolvimento:

| Parâmetro | Valor |
|---|---|
| Thinking | `false` |
| Temperatura | 0 |
| Seed inicial | 42 |
| Seed de nova tentativa | 43 |
| `num_ctx` | 8192 |
| `num_predict` | 4096 |
| Formato da resposta | JSON |
| Tentativas máximas | 2 |
| Timeout por chamada | 300 s |

A identidade exata dos modelos, quantização, versão do Ollama, ambiente e hashes dos prompts devem ser arquivados junto com os resultados. Esses metadados não foram integralmente registrados nos logs compartilhados. Modelos com nomes diferentes não garantem independência de treinamento ou de vieses. O código impede igualdade entre o identificador do anotador e o do julgador.

## Execução

```bash
python -m unittest discover -s tests -v
ollama list
# Se necessário, baixar os modelos:
ollama pull gemma4:12b
ollama pull qwen3.5:9b
ollama pull granite4.2:8b
```

### 1. Testes controlados do julgador

```bash
python check_judge.py --model qwen3.5:9b
```

### 2. Construção do Silver piloto

```bash
python project.py build --model gemma4:12b --limit 3
```

Não execute novamente o build se desejar comparar julgadores sobre a mesma referência já gerada.

### 3. Avaliação piloto

```bash
python project.py evaluate --model qwen3.5:9b --limit 3
cat results/metrics.json
python -m json.tool --json-lines results/judgments.jsonl
```

### 4. Preservação e comparação

```bash
mkdir -p results/baseline_qwen
cp results/{metrics.json,judgments.jsonl,controlled_judge.jsonl} results/baseline_qwen/
cp data/reference_elements.jsonl results/baseline_qwen/

python check_judge.py --model granite4.2:8b
python project.py evaluate --model granite4.2:8b --limit 3
mkdir -p results/baseline_granite
cp results/{metrics.json,judgments.jsonl,controlled_judge.jsonl} results/baseline_granite/
cp data/reference_elements.jsonl results/baseline_granite/
```

Preserve arquivos existentes antes de repetir comandos: cada execução reinicia do zero e pode sobrescrever as saídas. Os comandos acima supõem que os resultados correspondem ao modelo indicado; não misture saídas de execuções diferentes.

### 5. Ampliação planejada

Após verificar a confiabilidade dos julgamentos, executar o primeiro documento (23 sentenças) e, posteriormente, os 113 registros. Estes experimentos ainda não foram concluídos.

```bash
python project.py build --model gemma4:12b --limit 23
python project.py evaluate --model qwen3.5:9b --limit 23
```

Para o conjunto completo, omitir `--limit` nos dois comandos. Arquivar o piloto antes de ampliar.

## Protocolo de avaliação

1. **Construção:** gerar elementos apenas da sentença em contexto, sem fornecer as predições V2. Preservar significado, modalidade, atribuição, negação, condições, quantidades e qualificadores. Evitar fragmentos lexicais isolados. `checkable_text` representa a parte verificável; spans devem ser substrings literais da sentença-alvo, enquanto o texto do elemento pode resolver referências. `ERROR` indica falha operacional ou estrutural; `needs_review` indica alerta de ambiguidade; `silver_candidate` indica candidato, não correção comprovada.
2. **Congelamento:** arquivar referências, prompts e identidade dos modelos antes de avaliar; não modificar referências para favorecer o extrator.
3. **Cobertura:** comparar cada elemento com todas as claims da sentença. Labels: `EXPLICIT`, `IMPLICIT`, `NOT_COVERED`, `INCONCLUSIVE`. O contexto deve apenas esclarecer referências, não fornecer informações omitidas pelas claims. Na baseline essa restrição é instruída, mas não garantida pela estrutura da entrada.
4. **Fidelidade:** comparar cada claim com a sentença em contexto. Labels: `ENTAILED`, `NOT_ENTAILED`, `INCONCLUSIVE`. Não consultar o documento longo.
5. **Independência contextual:** diagnosticar se a claim pode ser interpretada isoladamente. Labels: `SELF_CONTAINED`, `DEPENDENT`, `INCONCLUSIVE`. A baseline disponibiliza contexto ao julgador, o que pode mascarar dependências. A métrica não avalia impacto sobre recuperação externa ou veredito factual.
6. **Consolidação:** remover duplicatas textuais exatas por sentença; registrar julgamentos e contagens. O subconjunto `core` exclui alertas do anotador, mas não equivale a Gold. Erros de construção são contabilizados separadamente; falhas do julgador são inconclusivas. Taxas sem denominador são `null`.

### Métricas

| Métrica | Definição |
|---|---|
| `fidelity` | Claims ENTAILED / total de claims julgadas, incluindo inconclusivas |
| `coverage_verifiable` | TP / (TP + FN + INCONCLUSIVE_V) |
| `coverage_precision_decided` | TP / (TP + FP), considerando decisões |
| `context_diagnostic` | Claims SELF_CONTAINED / total de claims julgadas, incluindo inconclusivas |

Matriz de cobertura adaptada do artigo: elemento verificável explícita ou implicitamente coberto = TP; verificável omitido = FN; não verificável explicitamente coberto = FP; não verificável implícito ou ausente = TN. Inconclusivos são reportados à parte. A precisão de cobertura não é precisão factual nem prova da qualidade do Silver.

## Resultados preliminares (16–17/12/2026)

### Construção do Silver

| Configuração | Respostas estruturalmente válidas |
|---|---:|
| Gemma 4 12B inicial | 1/3 (33,33%) |
| Após ajuste do prompt e desativação do thinking | 3/3 (100%) |

Foram observados retornos vazios com `done_reason: length` e 4096 tokens gerados no campo de thinking. O prompt foi ajustado para preservar proposições completas, e a requisição passou a desabilitar thinking. As três saídas finais receberam `silver_candidate`. A inspeção qualitativa foi favorável, mas não constitui validação independente. O exemplo de correferência incluído no prompt faz parte desse piloto e não é um caso inédito.

### Testes controlados (seis casos, três dimensões)

| Dimensão | Qwen inicial | Granite | Qwen atual |
|---|---:|---:|---:|
| Fidelidade | 6/6 | 6/6 | 6/6 |
| Cobertura | 6/6 | 4/6 | 5/6 |
| Independência contextual | 4/6 | 4/6 | 5/6 |
| Total | 16/18 (88,89%) | 14/18 (77,78%) | 16/18 (88,89%) |

Cada verificação corresponde à concordância de uma dimensão em um caso, e pode incluir mais de uma claim ou elemento. Não se trata de acurácia por claim. A execução inicial do Qwen usou configuração anterior; a comparação com ela é descritiva. A versão atual do Qwen falhou em cobertura no caso de omissão e em contexto no caso de atribuição. O Granite falhou em cobertura nos casos de omissão e atribuição, e em contexto nos casos de correferência e atribuição. O caso de atribuição mistura perda semântica e referência não identificada; sua expectativa contextual merece revisão.

### Piloto integrado (três sentenças)

| Métrica reportada | Granite | Qwen atual |
|---|---:|---:|
| Fidelidade | 1.0 | 1.0 |
| Cobertura verificável | 1.0 | 1.0 |
| Precisão de cobertura decidida | 1.0 | 1.0 |
| Diagnóstico contextual | 1.0 | 1.0 |
| Erros de referência | 0 | 0 |

Ambos reportaram três claims ENTAILED, três elementos TP e três claims SELF_CONTAINED, sem predições vazias. A inspeção qualitativa, porém, identificou dependência contextual na claim `These products appear likely to become available to consumers in coming years.` A referência aos produtos depende da sentença anterior. Assim, a estimativa qualitativa de autossuficiência nesse piloto é 2/3 (66,67%), e não 3/3. A cobertura contextualizada permanece aceitável sob o critério de resolução de referências, embora o rótulo EXPLICIT mereça distinção em relação à cobertura isolada.

Os resultados demonstram viabilidade operacional, não confiabilidade científica ou generalização. A concordância entre dois julgadores não garante correção.

## Arquivos de saída e reprodução

- `results/judgments.jsonl`: julgamentos individuais e justificativas.
- `results/metrics.json`: métricas e contagens dos subconjuntos `all` e `core`.
- `results/controlled_judge.jsonl`: expectativas e decisões dos testes controlados.
- `results/inference_debug.jsonl`: diagnóstico de falhas de inferência, quando gerado; pode conter entradas, respostas e thinking. Não deve ser publicado sem revisão.

Os snapshots dos pilotos devem ser mantidos separados por modelo e protocolo. Antes de repetir a execução, guardar referências, prompts, código, resultados e metadados. Não há retomada automática de processamento.

## Limitações

- Silver gerado por LLM, sem garantia de completude, verificabilidade ou correção factual; não há revisão humana sistemática nem validação independente em textos naturais nesta versão.
- Os cinco registros já foram utilizados ou inspecionados durante o desenvolvimento. São dados piloto, não teste independente de generalização.
- Há possível viés compartilhado entre extrator Qwen3 e julgador Qwen3.5.
- Julgadores podem preencher omissões com informações do contexto e confundir resolução contextual com autossuficiência.
- O piloto de três sentenças não testa adequadamente decomposições complexas e não demonstra generalização.
- A taxonomia de erros factuais, recuperação de evidências e NLI em relação ao documento longo não fazem parte desta etapa.
- Nenhuma verificação externa da verdade das afirmações é realizada.

## Próxima versão — v0.2.0 (planejada)

Testar a separação das entradas mantendo modelos, claims, referências e parâmetros de inferência fixos:

| Dimensão | Baseline v0.1.0 | Proposta v0.2.0 |
|---|---|---|
| Fidelidade | Sentença, resumo e claims | Preservar o contexto necessário |
| Cobertura | Elementos, claims e contexto | Apenas elementos e claims, sem proveniência que revele a sentença original |
| Independência contextual | Claims e contexto | Uma claim por chamada, sem resumo, sentença ou outras claims |

A cobertura isolada mede um critério distinto da contextualizada e deve ser reportada separadamente. Manter `checkable_text` e as informações de verificabilidade relevantes, mas não fornecer spans originais ao julgador isolado. Investigar a justificativa das falhas em omissão; revisar o caso de atribuição e adicionar casos inéditos. Se entradas e prompts mudarem simultaneamente, o resultado representa o efeito combinado, não uma ablação isolada. Preservar o baseline para comparação.

Critério de encerramento: verificar o funcionamento e limitações em casos controlados e no piloto ampliado; selecionar um protocolo suficientemente confiável e congelá-lo sem otimização indefinida. Não reivindicar a confiabilidade do artigo original, que empregou revisão humana.

## Referência

Metropolitansky, D.; Larson, J. (2025). *Towards Effective Extraction and Evaluation of Factual Claims*. ACL 2025. https://aclanthology.org/2025.acl-long.348/
