# SEC 財報問答

[English](README.md) · [離線展示](src/financial_rag/resources/demo.html) · [系統架構](docs/architecture.md) · [評估方法](docs/evaluation.md)

本專案以 AMD、博通、Intel 與 NVIDIA 向美國證券交易委員會（SEC）提交的 20 份財報與財報新聞稿為資料來源，支援中英文提問。模型採用 Qwen3 4B，透過 Ollama 在本機執行。

實驗比較兩種檢索方式。一種直接用 BM25 找出相關段落，另一種加入公司與會計期間篩選，並在擷取財報表格時保留欄位標題。每段證據都能回查原始文件。專案也附上評估題目、模型回答、評分紀錄及原文位置。

## 問答範例

> NVIDIA 2026 財年的產品保固負債，在期初、當期新增、當期使用與期末各是多少百萬美元？

NVIDIA 的 [2026 會計年度年報](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm) 將三個年度並列。下表整理模型的回答，對應到截至 2026 年 1 月 25 日的那一欄。

| 產品保固負債 | 金額（百萬美元） |
|---|---:|
| 期初餘額 | 1,290 |
| 本期新增 | 2,474 |
| 本期使用 | (957) |
| 期末餘額 | 2,807 |

用這四個數字可以手動核對期末餘額，1,290 ＋ 2,474 − 957 ＝ 2,807。下載[離線展示頁](src/financial_rag/resources/demo.html)後，用瀏覽器開啟即可查看這題和另外三題的模型原答與財報段落。

## 評估結果

同一組 24 題分別以中英文提問。回答須完整、正確，且需要引用時有充分的原文依據，才算通過。

| 檢索方式 | 中文提問 | 英文提問 |
|---|---:|---:|
| BM25，每段 400 字詞，取前五段 | 10/24 | 11/24 |
| 結構感知 BM25，加入公司與期間篩選、表格處理 | 15/24 | 17/24 |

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
