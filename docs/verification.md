# Verification

Local acceptance on macOS arm64, Python 3.14.7. Run commands from the root after the setup in the README.

| Check | Observed result |
|---|---|
| Original R2, R3 and follow-up manifests | 1,073 + 2,143 + 19 entries verified |
| Original delivery before excerpt reduction | 8 release pins and 113 demo source spans verified |
| Input reconstruction | 20/20 raw and cleaned SHA-256 pairs matched using local HTML |
| Base wheel in an isolated environment | CLI score and demo URI succeeded with no runtime packages |
| Unit and regression suite | 26 passed |
| Paired raw review aggregation | Chinese 10 → 15, English 11 → 17, each out of 24 |
| Full replay using the pinned local tokenizer | 96 cases, 198 requests, 1,685 ordered spans, zero model calls |
| Fast replay | 96 cases, 154 requests, 1,685 ordered spans, 44 drafts skipped, zero model calls |
| Live Structure-aware BM25 smoke | AMD employee question returned approximately 31,000 with AMD-10K-20260204 and no truncation |

The migration also compared full context objects with the original archive. Last-digit floating-point differences in ranking scores were allowed below 1e-10. Terms are now sorted before summing. The public replay requires exact request keys and ordered spans. It never permits approximate text matching.

Installation from PyPI and the pinned tokenizer download succeeded independently. The first SEC request returned HTTP 403. Full reconstruction used a local snapshot. All four shortened viewer excerpts matched their source URLs and exact normalized text ranges. No independent human rescoring or fresh 96-case generation was performed.

For a source checkout use `python -m unittest discover -s tests -v`. The machine-readable expected counts and output hashes are in the packaged resources. The local release excludes original run directories, absolute paths, personal identity settings and model caches.

## Retrieval checks

Three alternating cold-process trials compared commit `5bd116f` with the shared-index implementation on macOS arm64. Each trial constructed `Pipeline(Path(".rag"), "structured-fast")` and prepared the first retrieval with `pipeline.app.inner.source.draft("How many employees did AMD have on December 27, 2025?")`. The measured interval starts after imports and ends when the draft *input* is ready. It excludes model inference.

| Local measurement | Previous | Shared index |
|---|---:|---:|
| Initialization plus retrieval, seconds | 1.890, 1.921, 1.930 | 0.608, 0.648, 0.621 |
| Routed BM25 index constructions during 96-case fast replay | 22 | 5 |

Tests also cover empty structured retrieval, removal of the last packet to meet the reader budget, reuse of fiscal-period indexes and token counts after a rejected packet.
