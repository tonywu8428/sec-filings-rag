# Architecture

```mermaid
flowchart TD
    A["Question"] --> B["Resolve issuer and period"]
    B -->|Ambiguous| C["Request clarification"]
    B -->|In scope| D["Translate Chinese input and check constraints"]
    D --> E{"Method"}
    E -->|BM25| F["Retrieve five passages"]
    E -->|Structured BM25| G{"Direct table match?"}
    G -->|Yes| H["Select columns and headers"]
    G -->|No| I["Retrieve passages and restore captions"]
    I --> J{"Fast mode and sufficient space?"}
    J -->|Yes| K["Keep all packets"]
    J -->|No| L["Generate draft and budget packets"]
    F --> M["Verify offsets and reader budget"]
    H --> M
    K --> M
    L --> M
    M --> N["Run reader and check displayed units"]
```

## Package layout

| Original dependency | Release path | Reason |
|---|---|---|
| Delivery CLI → R2 ask → historical script | cli.main → pipeline.Pipeline.answer | One in-process call usable from Python |
| Policy selected through experiment folders | factory.build_app and resources/config.json | BM25 and Structure-aware BM25 share the reader. Fast mode changes draft scheduling. |
| Old experiment cache search | Fresh temporary directory per question | No accidental reuse across live questions |
| R2 display wrapper | factory.render_guarded and safe_unit_guard | Preserve raw text separately from any display edit |
| R3 reviewer files and model receipts | resources/reviews.jsonl and traces.jsonl | Recompute counts and check prompt parity without private paths |

## Follow one question

1. [Pipeline](../src/financial_rag/pipeline.py) checks the manifest and passes a runtime to the [factory](../src/financial_rag/factory.py). The runtime contract supplies a tokenizer, per-run output directory and call method. The implementation assumes the Qwen response schema.
2. [ConfiguredChineseRAG](../src/financial_rag/configured_chinese_rag.py) handles scope resolution, ambiguity, translation validation and evidence selection. Versioned frontend modules still call earlier validators. Removing them changes translation behavior.
3. BM25 uses 400-word chunks, 80-word overlap and top five. Structure-aware BM25 combines structural retrieval, issuer and period constraints, column handling and a draft step when direct lookup returns nothing. See [retrieval planning](../src/financial_rag/retrieval_v3.py) and [column handling](../src/financial_rag/header_complete_column_source.py).
4. The reader checks exact clean-body offsets, drops trailing packets to fit the shared 8,192-token ceiling and reserves 512 tokens for output. The model runs at temperature 0, seed 42 with thinking disabled. The [runtime](../src/financial_rag/chinese_runtime.py) checks actual prompt counts.
5. The [unit guard](../src/financial_rag/safe_unit_guard.py) can veto formatting when dimensions disagree. It cannot certify a financial claim. The [replay adapter](../src/financial_rag/evaluation.py) uses saved responses only after request verification. Live inference never reads review labels.

## Inspect the evidence from Python

```python
from pathlib import Path
from financial_rag.pipeline import Pipeline

result = Pipeline(Path(".rag")).answer("How many employees did AMD have on December 27, 2025?")
for packet in result["context"]:
    print(packet["document_id"], packet["source_url"])
    for span in packet["source_spans"]:
        print(span["start_char"], span["end_char"], span["text"][:120])
```

Offsets count Python characters in normalized text. The end is exclusive. The offline demo shows one selected excerpt per example. The CLI lists context URLs separately from citations in the answer.

## Draft scheduling

The archived pipeline generates a draft after structural retrieval unless a direct table match is available. The table repair step uses the question and original documents. The text of the draft contributes to the token count of a candidate revision prompt. The final reader receives a separate prompt containing the selected evidence and questions. It never receives the draft.

For `structured-fast`, the pipeline first tries packing with an empty draft. It skips generation only if no packet was omitted and the packed prompt leaves at least 1,024 tokens in the 7,600-token revision budget. This heuristic reserves the 512-token output limit twice to allow for retokenization. The final reader's separate 8,192-token limit still applies. Near the threshold the original draft path runs unchanged.

In an exploratory comparison on all 48 archived Structure-aware BM25 cases, unconditional removal changed evidence selection on both languages of R3-R007. The conditional rule was checked on the same cases. It is a regression check, not a held-out estimate of quality or savings.

## Archived identifiers

The CLI accepts `structured` and `structured-fast`. They map to `g6h` and `g6h-fast` internally. The historical names remain valid for older commands and archived records. The baseline is `bm25`.

## Index lifetime and empty results

A structured pipeline builds one full-corpus BM25 index. The query planner reads issuer aliases from the same retriever. Fiscal-period subsets get their own cached index keyed by document IDs so that document frequencies remain specific to that subset. The cache lives for the lifetime of a pipeline. Reuse the Python object for repeated queries, since each CLI invocation starts a new process.

If retrieval returns no usable packets or none fit the final prompt, the pipeline returns `no_evidence` without calling the final reader. Earlier stages such as translation may already have run.
