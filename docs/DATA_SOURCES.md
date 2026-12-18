# Data sources and reuse

The [MIT license](../LICENSE) covers original project code. It grants no rights to third-party materials. The companies listed below supplied the disclosures archived by the SEC. This project does not claim ownership of those disclosures, model weights or tokenizer assets.

The SEC’s [webmaster FAQ](https://www.sec.gov/files/about/webmaster-faq.htm) permits reuse of public EDGAR filing content. This repository uses filing text and financial facts, without SEC site artwork. The FAQ does not govern separately sourced software or models.

The [manifest](../src/financial_rag/resources/documents.jsonl) records each accession number, source URL, cleaning limitations and SHA-256 hashes. Full HTML and normalized filings stay on the user's machine. Follow the [SEC access guidelines](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) when fetching files.

The [offline viewer](../src/financial_rag/resources/demo.html) includes four short excerpts (1,026 characters of normalized text in total) for checking answers. Table headings and spacing are simplified for display. Expand the source range for the exact text. Offsets are zero-based and exclude the end position. The [review exercise](review.md) repeats selected examples. Evaluation records include model responses, reference facts and reviewer judgments that can also quote source language. Check applicable terms before redistributing these materials.

The [Qwen tokenizer](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/resolve/cdbee75f17c01a7cc42f958dc650907174af0554/tokenizer.json) is pinned by revision and digest. Live inference uses [Qwen3 via Ollama](https://ollama.com/library/qwen3:4b-instruct). Neither artifact is distributed here.

## Filing index

| Issuer | Form | Filed or published | Source |
|---|---|---|---|
| NVIDIA | 10-K | 2026-02-25 | [NVDA-10K-20260225](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm) |
| NVIDIA | 10-Q | 2026-05-20 | [NVDA-10Q-20260520](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000052/nvda-20260426.htm) |
| NVIDIA | 10-Q | 2026-08-26 | [NVDA-10Q-20260826](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/nvda-20260726.htm) |
| NVIDIA | 8-K Exhibit 99.1 | 2026-05-20 | [NVDA-EARNINGS-20260520](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000051/q1fy27pr.htm) |
| NVIDIA | 8-K Exhibit 99.1 | 2026-08-26 | [NVDA-EARNINGS-20260826](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000073/q2fy27pr.htm) |
| Advanced Micro Devices | 10-K | 2026-02-04 | [AMD-10K-20260204](https://www.sec.gov/Archives/edgar/data/2488/000000248826000018/amd-20251227.htm) |
| Advanced Micro Devices | 10-Q | 2026-05-06 | [AMD-10Q-20260506](https://www.sec.gov/Archives/edgar/data/2488/000000248826000076/amd-20260328.htm) |
| Advanced Micro Devices | 10-Q | 2026-08-05 | [AMD-10Q-20260805](https://www.sec.gov/Archives/edgar/data/2488/000000248826000123/amd-20260627.htm) |
| Advanced Micro Devices | 8-K Exhibit 99.1 | 2026-05-05 | [AMD-EARNINGS-20260505](https://www.sec.gov/Archives/edgar/data/2488/000000248826000072/q12026991.htm) |
| Advanced Micro Devices | 8-K Exhibit 99.1 | 2026-08-04 | [AMD-EARNINGS-20260804](https://www.sec.gov/Archives/edgar/data/2488/000000248826000121/q22026991.htm) |
| Intel | 10-K | 2026-01-23 | [INTC-10K-20260123](https://www.sec.gov/Archives/edgar/data/50863/000005086326000011/intc-20251227.htm) |
| Intel | 10-Q | 2026-04-24 | [INTC-10Q-20260424](https://www.sec.gov/Archives/edgar/data/50863/000005086326000079/intc-20260328.htm) |
| Intel | 10-Q | 2026-07-24 | [INTC-10Q-20260724](https://www.sec.gov/Archives/edgar/data/50863/000005086326000157/intc-20260627.htm) |
| Intel | 8-K Exhibit 99.1 | 2026-04-23 | [INTC-EARNINGS-20260423](https://www.sec.gov/Archives/edgar/data/50863/000005086326000077/q126earningsrelease.htm) |
| Intel | 8-K Exhibit 99.1 | 2026-07-23 | [INTC-EARNINGS-20260723](https://www.sec.gov/Archives/edgar/data/50863/000005086326000155/q226earningsrelease.htm) |
| Broadcom | 10-K | 2025-12-18 | [AVGO-10K-20251218](https://www.sec.gov/Archives/edgar/data/1730168/000173016825000121/avgo-20251102.htm) |
| Broadcom | 10-Q | 2026-06-09 | [AVGO-10Q-20260609](https://www.sec.gov/Archives/edgar/data/1730168/000173016826000054/avgo-20260503.htm) |
| Broadcom | 10-Q | 2026-09-10 | [AVGO-10Q-20260910](https://www.sec.gov/Archives/edgar/data/1730168/000173016826000080/avgo-20260802.htm) |
| Broadcom | 8-K Exhibit 99.1 | 2026-06-03 | [AVGO-EARNINGS-20260603](https://www.sec.gov/Archives/edgar/data/1730168/000173016826000051/avgo-05032026x8kxex99.htm) |
| Broadcom | 8-K Exhibit 99.1 | 2026-09-02 | [AVGO-EARNINGS-20260902](https://www.sec.gov/Archives/edgar/data/1730168/000173016826000076/avgo-08022026x8kxex99.htm) |
