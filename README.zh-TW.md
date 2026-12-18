# SEC 財報問答

[English](README.md) · [離線展示](src/financial_rag/resources/demo.html) · [系統架構](docs/architecture.md) · [評估方法](docs/evaluation.md)

本機執行的中英文財報問答系統，涵蓋四家半導體公司的 20 份 SEC 文件。命令列與 Python 共用同一套檢索流程。重播時，程式會核對模型請求與證據位置，再讀取已保存的回答。

## 系統架構

![固定切段與結構感知檢索共用 Qwen3 回答模型](docs/images/pipeline-zh.svg)

基準版擷取五段文字。結構感知版依可用的 token 數選取證據。快速模式在 48 組結構感知案例中略過 44 次草稿生成。重播核對了所有最終請求，沒有重新生成回答。[流程圖與實作](docs/architecture.md)

## Intel 單季與上半年營業損益

「Intel 在 2026 年第二季與上半年的營業損益各是多少？」

基準版取了 Intel Products 的單季利益和 Intel Foundry 的半年損失。結構感知版找到了 [10-Q](https://www.sec.gov/Archives/edgar/data/50863/000005086326000157/intc-20260627.htm) 合併損益表的期間欄位和對應數字。

![Intel 中文題，事業部數字 +4,800、−4,526，合併數字 +1,796、−1,340 百萬美元。](docs/images/intel-zh.svg)

改用英文提問時，模型拿到相同的合併損益列，仍將上半年虧損 1,340 百萬美元答成獲利 254 百萬美元。[原文位置與判讀](docs/evaluation.md#intel-r3-r007)

<details>
<summary>離線展示 · NVIDIA 產品保固負債</summary>

> NVIDIA 2026 財年的產品保固負債，在期初、當期新增、當期使用與期末各是多少百萬美元？

NVIDIA 的 [2026 會計年度年報](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm) 將三個年度並列。綠色欄位為截至 2026 年 1 月 25 日的會計年度。

![單位為百萬美元。2026 年期初 1,290、新增 2,474、使用 957、期末 2,807。](docs/images/warranty-zh.svg)

下載[離線展示頁](src/financial_rag/resources/demo.html)後，用瀏覽器開啟即可查看這題和另外三題的模型原答與財報段落。

</details>

## 評估結果

同一組 24 題分別以中英文提問。回答須完整、正確，且需要引用時有充分的原文依據，才算通過。

![每組 24 題，中文通過 10 與 15 題，英文通過 11 與 17 題。](docs/images/results-zh.svg)

基準版未通過的題目中，結構感知版在中文通過了 6 題，英文通過了 7 題。兩種語言也各有 1 題從通過變為未通過。

<details>
<summary>兩套流程的逐題比較</summary>

![依序為皆通過、僅結構感知版、僅基準版、皆未通過。中文 9、6、1、8，英文 10、7、1、6。](docs/images/pairs-zh.svg)

兩列分別依結果排序，上下格子不對應同一題。[題號與判讀](docs/evaluation.md#paired-outcomes)

</details>

兩套系統使用相同的模型產生最終答案。評分由同一家族的語言模型分開執行兩次，判斷不一致的題目仍計入總題數。這些結果反映兩套完整流程在四家公司文件上的表現。評分標準、回答語言與錯誤案例詳見[評估紀錄](docs/evaluation.md)。

## 安裝

適用於 macOS 或 Linux，需 Python 3.11 以上版本。實測環境為 macOS、Python 3.14.7。以下指令在專案根目錄執行。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
financial-rag score
financial-rag demo
python -m unittest discover -s tests -v
```

基本功能只需 Python 標準函式庫。`score` 會依既有評分紀錄重新計分，`demo` 會印出本機展示頁的網址。

## 資料準備

執行檢索或即時問答前，需安裝分詞器並下載[財報文件](src/financial_rag/resources/documents.jsonl)。請依 [SEC 存取說明](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)，將以下範例換成實際的組織名稱與聯絡信箱。

```sh
python -m pip install '.[live]'
export SEC_USER_AGENT='Your Organization your-real-contact@example.com'
financial-rag prepare
```

程式會核對原始 HTML、清理後的文字及[分詞器](src/financial_rag/resources/tokenizer-source.json)的 SHA-256。若本機已有 `data/raw/` 和 `tokenizer.json`，可改用 `financial-rag prepare --from-dir /path/to/snapshot`。

若 SEC 回傳 HTTP 403，請先核對聯絡資訊與存取規範。稍後重新執行時會沿用已驗證的檔案。離線展示和分數統計不需要下載財報。

## 使用方式

啟動本機 Ollama 服務，位址為 `127.0.0.1:11434`。程式會核對[模型雜湊值](src/financial_rag/resources/config.json)。若同名模型已更新，需取得原版本才能即時問答，離線重播則不受影響。

```sh
ollama pull qwen3:4b-instruct
financial-rag ask 'AMD 截至 2025 年 12 月 27 日，全球大約有多少名員工？' --method structured-fast --timing
financial-rag ask 'How many employees did AMD have on December 27, 2025?' --method bm25
```

| 方法 | 說明 |
|---|---|
| `structured`（預設） | 沿用原始評估流程 |
| `structured-fast` | 所有證據都放得下且仍有足夠餘裕時，略過草稿生成 |
| `bm25` | 固定長度切段，相鄰兩段重疊 80 個字詞 |

加上 `--timing` 可查看耗時、模型請求次數，以及略過草稿的原因。JSON 會分列模型原答和最後顯示的文字。`context_sources` 列出送給模型的所有文件，實際引用的文件可能較少。

每次呼叫後，程式都會要求 Ollama 卸載模型。建議使用獨立的 Ollama 服務。同一資料目錄已有問答執行時，程式會拒絕新的請求。

## 實驗重播

資料準備完成後，以下兩個指令都能在未啟動 Ollama 的情況下執行。

```sh
financial-rag replay
financial-rag replay --fast
```

第一個指令核對 96 組案例、198 次請求的雜湊值，以及 1,685 個原文區段的位置與順序。第二個指令將 結構感知 BM25 換成快速版。在這批資料中，快速版略過了 48 次中的 44 次草稿生成，所有最終請求仍與原始紀錄相符。重播沿用既有模型回答，即時推論的實測結果另見[驗收紀錄](docs/verification.md)。

## 限制

即使引用了正確的財報，金額仍可能出錯。例如模型把「over $76.7 billion」寫成「76.7 億美元」，正確換算應為「超過 767 億美元」。[錯誤分析](docs/evaluation.md)另收錄營業租賃口徑不明與檢索證據不足的案例。

專案保留部分原文摘錄和評估紀錄。完整財報、模型權重和分詞器檔案需另行取得。原創程式碼採用 [MIT 授權](LICENSE)，第三方內容另見[資料來源與使用範圍](docs/DATA_SOURCES.md)。
