# What the scores measure

Twenty SEC documents and exhibits contain 501,144 cleaned words. The earlier 60 questions comprise 30 pilots, 20 development additions and 10 originally reserved items. The paired results reported here use a separate R3 set on the same four issuers.

The original study ran 120 episodes. This export keeps 24 questions × two languages × two methods. It excludes 24 Chinese no-direct ablation episodes. Direct lookup never fired in the 48 Structure-aware BM25 cases, so that comparison cannot measure its benefit. Request records here count stages including reuse. They are not independent model calls.

## Recompute the headline

[Reviews](../src/financial_rag/resources/reviews.jsonl) contain prompts at the question level, raw outputs, output hashes and consensus labels. [Traces](../src/financial_rag/resources/traces.jsonl) contain request keys, responses, prompt lengths, display text and source positions. Two separate model reviews examined the evidence before consulting the reference answers. Human reviewers have not independently scored the full set.

Count a raw answer only when content is correct and citations are supported. For unanswerable cases a citation label of not applicable also qualifies. Unresolved answers stay in the denominator. Review language adherence separately. Although English questions yielded 17/24 joint passes for Structure-aware BM25, only 8/24 outputs followed the requested Traditional Chinese language instruction.

## Paired outcomes

![Joint passes by pair, Chinese 9 both, 6 structure-aware only, 1 baseline only, 8 neither. English 10, 7, 1, 6.](images/pairs.svg)

Each row is grouped by outcome. The columns do not align question IDs across languages. A non-pass includes unresolved judgments.

| Question language | Structure-aware only | Baseline only |
|---|---|---|
| Chinese | N006, R001, R007, X003, X005, X006 | N009 |
| English | N003, N009, N023, R001, X003, X005, X006 | X001 |

To inspect the two regressions, filter the review file for `R3-N009` in Chinese or `R3-X001` in English. Each language compares the same 24 questions. No additional questions are counted here.

### Intel R3-R007

The Chinese baseline answer combines two different segments. In the [Q2 filing](https://www.sec.gov/Archives/edgar/data/50863/000005086326000157/intc-20260627.htm), the $4.8 billion quarterly profit refers to Intel Products and the $4,526 million six-month loss to Intel Foundry. Neither represents consolidated operating income.

| Context in the archived trace | Normalized 10-Q character range, end exclusive |
|---|---|
| Baseline (Chinese), Intel Products discussion | 125712–128051 |
| Baseline (Chinese), Intel Foundry table | 129645–131923 |
| Structure-aware (both languages), consolidated title and period headings | 13560–13614, 13615–13663, 13664–13787 |
| Structure-aware (both languages), operating income (loss) | 14336–14424 |

The Chinese structure-aware answer cites the [earnings release](https://www.sec.gov/Archives/edgar/data/50863/000005086326000155/q226earningsrelease.htm) for the quarter and the 10-Q for the half year. The English answer gets the quarter right but gives +254 instead of −1,340 for the half year, in millions of dollars. The traces show what the model received. They cannot establish which passage determined its answer.

## Failure analysis

* **Missing context.** In R3-R001 the Chinese baseline failed to identify two wafer suppliers. A negative claim based on missing passages can overstate what the full filing says. Inspect both methods in the review file.
* **Evidence is insufficient as a success metric.** Structure-aware BM25 had sufficient context on 20/22 answerable Chinese questions. Across all 24 Chinese questions, 15 were correct, three incorrect, one partial and five unresolved. The denominators differ.
* **Scale.** The NVIDIA R&D example loses both a factor of ten and the lower-bound qualifier. A future check should normalize amounts into a base currency unit and preserve inequalities before comparison.
* **Scope.** NVIDIA's lease note distinguishes $7,207 million undiscounted, $5,494 million present value and $4,985 million long-term liabilities. The demo answer picks the last amount without clarifying the intended definition.
* **Confounding.** Structure-aware BM25 and BM25 differ in routing, draft calls and actual context length. Equal token ceilings alone cannot isolate the effect of retrieval.

The four viewer examples are selected illustrations. Three come from R3 (N004, N002 and Z001) and one from R2. They add no observations to the paired study. Later informal checks did not change the frozen scores.

## Latency

One fresh Chinese Structure-aware BM25 run on an Apple M4 with 16 GB of memory took about 42.1 seconds for the AMD employee question. Ollama reported the following times in seconds.

| Stage | Prompt tokens | Model load | Prompt processing | Output generation |
|---|---:|---:|---:|---:|
| Translation | 294 | 2.83 | 1.04 | 0.75 |
| Draft | 3,842 | 0.79 | 14.65 | 1.56 |
| Final answer | 3,910 | 0.79 | 15.13 | 1.83 |

A second timed run of the installed CLI returned the same employee count in 42.79 seconds. The table describes the first run only.

The remaining time includes initialization, retrieval, transport and unloading. This single observation is not a service guarantee. In the earlier R3 study, 24 English questions with no cached calls had median elapsed times of 26.9 seconds for BM25 and 78.1 seconds for Structure-aware BM25. The Chinese runs mixed fresh and cached stages, so their medians do not estimate fresh CLI latency. A useful next experiment is to measure how often a shorter context preserves the evidence and the answer.

### Draft cost

![Request breakdown. Draft requests fall from 48 to 4 with 54 translation requests and 96 final readers.](images/requests.svg)

The 44 omitted draft stages reduce the archived request count by 22.2%. The paired replay verifies request identity and evidence order. It does not time live inference.

The original reader never sees the draft text. The draft affects the space available for passages during packing. [Fast mode](architecture.md#draft-scheduling) skips that call when there is enough room. Removing the call unconditionally changed the selected evidence in two archived cases.

| Local trial on the same Chinese AMD question | Structure-aware BM25 | Structure-aware BM25 fast |
|---|---:|---:|
| Initial runs, partial overlap with offline checks | 52.01 s | 24.46 s and 36.97 s |
| Sequential runs, original first | 79.64 s | 36.00 s |
| Model requests per run | 3 | 2 |

All five runs returned approximately 31,000 employees with AMD-10K-20260204. The first draft request consumed 3,842 prompt tokens in the instrumented baseline. Timings include pipeline initialization and model unloading. They vary substantially on this laptop. One question cannot establish a typical speedup. The final refactor also deduplicates table scans within a query, after these measurements.

A separate test kept the model loaded across the three stages of one question. The run took 43.28 seconds versus 45.22 seconds with per-call unloading. This was a single pair with different initial load times, so the release retains the original unload policy.
