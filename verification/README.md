# 路徑主張帳本與上游監控機制

`ai-gitignore-audit` 的規則建立在一組可驗證的**路徑事實**上（例如 `.claude/settings.local.json` 為個人檔、`.agents/ORIGINAL_REQUEST.md` 逐字記錄對話、`.gemini/config.json` 為團隊共用模板）。本目錄集中維護這些證據，並與 `skills/ai-gitignore-audit/` 實體分離，確保 `npx skills add` 與安裝腳本不會把驗證資料帶入使用者環境。

> 🕰️ **歷史演進與早期實測紀錄**：2026-04 至 2026-12 期間的 60+ 份跨工具實測輪次、交接包與 PR 審查過程完整封存於舊倉庫 [`ldsAS/dev-ai-skills` — `verification/rounds/`](https://github.com/ldsAS/dev-ai-skills/tree/main/skills/ai-git-ignore-strategy/verification/rounds)。本倉庫保留純化後的 [`CLAIMS.md`](./CLAIMS.md) 並延續既有 `C-XX` 編號方便對照。

---

## 三種漂移與處置分工

| 漂移類型 | 偵測方式 | 機制 |
| :--- | :--- | :--- |
| (a) 官方文件**增刪路徑** | 自動（每週） | `.github/workflows/check-updates.yml` 比對四大核心工具 29 個官方來源 |
| (b) 官方文件**搬家／改版失效** | 自動（每週） | 同上，抓取失敗、空集合保護或結構解析異常會輸出 `CHECK_FAILED` |
| (c) 官方文件與**實機行為不符** | 人工抽驗 | 低頻依風險或 major 改版時在實機複驗，同步更新 `CLAIMS.md` |

---

## 分級降噪規則（Tiered Signal Filtering）

為了兼顧「掌握自己使用的 AI 工具機制異動」與「避免一人維護被假告警洗版」，`scripts/check_updates.py` 將偵測到的路徑變化分為兩級：

1. **高訊號（Actionable → 觸發 `[SIGNAL: UPDATE_DETECTED]` 開 Issue、執行 AI 摘要並更新 baseline）**：
   - **專案層真正新增或消失的路徑**（非家目錄，且不屬於同工具其他現行文件頁已有的跨頁搬移／複製；`*/changelog` 屬歷史累積紀錄，不參與跨頁去重）；
   - **範本預設註解（Opt-in）待確認路徑**（動態讀取 `assets/gitignore.template` 中的獨立 `# !<path>` 規則，目前為 `.agents/hooks.json`、`.agents/agents/`、`.claude/launch.json`）：即使同工具他頁已有，仍維持高訊號，避免漏接新用途說明；
   - **安裝器關鍵家目錄路徑**（精準比對 6 個目錄：`~/.claude/skills`、`~/.agents/skills`、`~/.gemini/config/skills`、`~/.gemini/antigravity/skills`、`~/.codex/skills`、`~/.copilot/skills`，不含其下範例或暫存子路徑）的真正新增或消失；
   - **主版號（major）跨越**；
   - **來源抓取或結構解析失敗**（觸發 `[SIGNAL: CHECK_FAILED]`）。
2. **低訊號（Informational → 收折在報告內 `<details>` 區塊，不開 Issue、不跑 AI 摘要）**：
   - **同工具現行文件跨頁搬移／複製**：同一工具內另一個非 changelog 來源早已有（新增時）或本輪仍已證實存在（消失時）的非 opt-in 路徑；
   - **一般家目錄快取／範例／內部路徑**：非上述 6 個安裝器目錄精準比對的 `~/` 異動（`$HOME/`、`%USERPROFILE%\` 等寫法一律先統一成 `~/` 再比對與保存）；
   - **patch / minor 版本跳動**。
   - **基準線寫回策略**：低訊號**路徑異動**會輸出 `[SIGNAL: BASELINE_CHANGED]`（不輸出 `[SIGNAL: UPDATE_DETECTED]`），於每週排程安靜同步回 `scripts/last_checked.json`，避免後續週次重複顯示或在他頁暫時失敗時誤報「消失」；純 patch / minor 版本變動則不單獨寫回基準線。

> 📌 排程頻率為**每週六 UTC 05:00（台灣時間 13:00）**；手動透過 `workflow_dispatch` 觸發時預設 `dry_run: true`（不開 Issue、不寫回 baseline）。

### 基準線損壞時的處理

只有 `scripts/last_checked.json` **不存在**，或為僅記錄版本號的 schema 1 舊格式時，才會重新建立。檔案存在但無法解析（例如殘留合併衝突標記）、schema 不明或結構不完整時，本次檢查輸出 `[SIGNAL: CHECK_FAILED]` 並開失敗 Issue，**不比對、不重建、不覆寫**。請從 Git 歷史還原最後一份正常版本後重跑。

### 執行權限分工

`check-updates.yml` 預設不給任何權限，拆成三個 job，讓「讀外部網頁」「讀外部文字的 AI」與「可寫入 repo 的權杖」不會同時出現：

| Job | 做什麼 | 權限 |
| :--- | :--- | :--- |
| `check` | 抓取官方來源並比對 | 唯讀 repo |
| `summarize` | 把規則式報告交給 Copilot CLI 摘要；不 checkout，並停用 CLI 工具 | 僅 `copilot-requests: write` |
| `deliver` | 開 Issue、寫回基準線 | 可寫 contents 與 issues |

AI 摘要只輔助閱讀，不參與判定。摘要依序嘗試 `auto` 與 CLI 預設模型，單次最多 120 秒；失敗時仍照常以規則式報告通知，也不會讓整次執行變紅。摘要視為不可信輸入，寫進 Issue 前會限制長度，並清掉內部標記、`@` 提及與連結。

---

## 帳本維護規範（[`CLAIMS.md`](./CLAIMS.md)）

### 狀態定義

| 狀態 | 意義 | 參與自動比對 |
| :--- | :--- | :---: |
| `已驗證` | 有官方文件摘錄或含版本號之實機證據 | ✅ |
| `有疑` | 依據彼此矛盾或尚待實機補證 | ✅ |
| `結構性` | 讓白名單得以生效的結構規則（如 `.claude/*`） | ✅ |
| `被取代→C-XX` | 已被新結論取代，原列保留追溯 | ❌ |
| `移出範圍` | 該工具已移出核心維護範圍（Cursor、獨立 Gemini CLI），保留歷史 | ❌ |

### 修改原則

1. 結論推翻時**新增一列新 `C-XX` 編號**並將舊列標記為 `被取代→C-XX`，不覆寫歷史。
2. 所有主張列必須維持 7 欄標準 GFM 表格格式（`ID | 路徑 | 主張 | 依據 | 取證日 | 版本 | 狀態`），並同步更新文首統計表（由 `tests/test_claims_ledger.py` 自動驗證）。
3. 確認為正式機制並更新範本時，同步更新 [`skills/ai-gitignore-audit/assets/gitignore.template`](../skills/ai-gitignore-audit/assets/gitignore.template)、根目錄 [`.gitignore`](../.gitignore) 與 [`scripts/verify_gitignore_template.py`](../scripts/verify_gitignore_template.py)。

---

## 本機驗證與查核指令

```bash
# 安裝離線測試依賴
python -m pip install -r tests/requirements.txt

# 驗證範本與本 repo .gitignore 邊界
python -X utf8 scripts/verify_gitignore_template.py

# 執行全套監控與帳本回歸測試
python -X utf8 -m unittest discover -s tests -p 'test_*.py'

# 檢視帳本主張的自動監控涵蓋率（區分「可觸發告警／僅低訊號記錄／監控盲區」，不連網）
python -X utf8 scripts/check_updates.py --coverage

# 即時抓取 29 個來源但不寫回 baseline（隔離驗證）
python -X utf8 scripts/check_updates.py --dry-run
```
