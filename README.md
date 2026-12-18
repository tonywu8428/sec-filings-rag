# SEC Filings RAG

[繁體中文](README.zh-TW.md) · [Offline demo](src/financial_rag/resources/demo.html) · [Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md)

Local question answering in English and Chinese over 20 SEC documents from four semiconductor companies. The CLI and Python interface share a pipeline. Replay checks model requests and source offsets before using saved responses.

## Architecture

![Fixed passages and structure-aware retrieval share a Qwen3 reader](docs/images/pipeline.svg)

The baseline retrieves five overlapping passages. The structure-aware pipeline packs evidence within a token budget. Fast mode skipped 44 draft requests across 48 structure-aware cases. Replay matched every final reader request without generating new answers. [Pipeline diagram and implementation](docs/architecture.md)

## Intel’s quarterly and year-to-date results

A Chinese question asked for Intel’s operating income in Q2 and the first half of 2026. The baseline mixed Intel Products with Intel Foundry. The structure-aware context included the period headers and consolidated row from the [10-Q](https://www.sec.gov/Archives/edgar/data/50863/000005086326000157/intc-20260627.htm).

![Chinese answers for Intel Q2 and H1. Segment figures +4,800 and −4,526 vs consolidated +1,796 and −1,340 million USD.](docs/images/intel.svg)

With the English question, the same row was available but the model reported a first-half profit of $254 million. Intel reported a loss of $1,340 million. [Evidence and offsets](docs/evaluation.md#intel-r3-r007)

<details>
<summary>Offline demo · NVIDIA warranty liabilities</summary>

> NVIDIA 2026 財年的產品保固負債，在期初、當期新增、當期使用與期末各是多少百萬美元？

The [FY2026 10-K](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm) reports three years side by side. The highlighted figures use the column for the year ended January 25, 2026.

![FY2026 warranty liability in USD millions. Opening 1,290 plus 2,474 less 957 yields 2,807.](docs/images/warranty.svg)

The [demo](src/financial_rag/resources/demo.html) includes the original response and selected source excerpts for this and three other examples. Download the HTML and open it locally.

</details>

## Results

Each language uses the same 24 questions. A pass requires a complete, correct answer and adequate citations where required.

![Joint passes per 24 questions. Chinese 10 to 15, English 11 to 17.](docs/images/results.svg)

Of the questions that the baseline missed, the structure-aware pipeline passed six in Chinese and seven in English. It also missed one baseline pass in each language. [Paired outcomes](docs/evaluation.md#paired-outcomes)

Both pipelines used the same reader. Two separate reviews used models from the same family. Disagreements stayed in the denominator. The comparison covers the full pipelines on these four issuers. See [scoring and limitations](docs/evaluation.md) for the review procedure, language compliance and known errors.

## Installation

Python 3.11 or later on macOS or Linux. Tested on macOS with Python 3.14.7. Run from the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
financial-rag score
financial-rag demo
python -m unittest discover -s tests -v
```

The base installation has no third-party runtime dependencies. `score` aggregates recorded judgments. `demo` prints a local file URL.

## Data

For retrieval and live inference, install the tokenizer and download the [filings](src/financial_rag/resources/documents.jsonl). Replace the placeholder with a real contact per the [SEC access guidelines](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data).

```sh
python -m pip install '.[live]'
export SEC_USER_AGENT='Your Organization your-real-contact@example.com'
financial-rag prepare
```

Preparation checks the SHA-256 hashes of the HTML, cleaned text and [tokenizer](src/financial_rag/resources/tokenizer-source.json). To use a local snapshot containing `data/raw/` and `tokenizer.json`, run `financial-rag prepare --from-dir /path/to/snapshot`.

If the SEC returns HTTP 403, check your contact details and the access guidelines before retrying. Preparation reuses verified files. The demo and score summary work without these downloads.

## Usage

Start Ollama on `127.0.0.1:11434`. The runtime checks the [model digest](src/financial_rag/resources/config.json). If the current tag points to another build, use the original snapshot or run the offline replay.

```sh
ollama pull qwen3:4b-instruct
financial-rag ask 'AMD 截至 2025 年 12 月 27 日，全球大約有多少名員工？' --method structured-fast --timing
financial-rag ask 'How many employees did AMD have on December 27, 2025?' --method bm25
```

| Method | Behavior |
|---|---|
| `structured` (default) | Original evaluation pipeline |
| `structured-fast` | Skips the draft call when all passages fit with a safety margin |
| `bm25` | Fixed chunks with an 80-word overlap |

`--timing` reports elapsed seconds, request count and the reason for any skipped draft. The JSON output separates the raw answer from the displayed answer. `context_sources` lists all retrieved documents, including any the answer did not cite.

Use a dedicated local Ollama instance. The runtime requests an unload after each model call and rejects concurrent questions in the same data directory.

## Reproducibility

After data preparation, both commands run without Ollama.

```sh
financial-rag replay
financial-rag replay --fast
```

The first command checks 96 cases, 198 request hashes and 1,685 ordered source spans against the archive. The second uses `structured-fast`. It skipped 44 of 48 drafts and reproduced every final request. Replay uses recorded responses. [Verification](docs/verification.md) lists the separate live tests.

## Limitations

A correct citation can accompany an incorrect amount. In the R&D example the model translated *over $76.7 billion* as *76.7 億美元*, understating the amount tenfold. The [failure analysis](docs/evaluation.md) also covers ambiguous lease definitions and missing evidence.

The repository contains selected excerpts and evaluation records. Full filings, model weights and tokenizer binaries are excluded. See [MIT license](LICENSE) and [data sources and reuse](docs/DATA_SOURCES.md).
