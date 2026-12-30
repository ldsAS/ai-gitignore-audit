# AGENTS.md

本文件提供給所有協作本倉庫的 AI 代理工具（**Antigravity**、**Claude Code**、**Codex**、**VS Code / GitHub Copilot**）與開發者共同遵守的入口規則、架構邊界與驗證方式。

---

## 1. 專案定位

- **`ldsAS/ai-gitignore-audit`** 是一個面向四大核心 AI 開發工具（Antigravity、Claude Code、Codex、VS Code / GitHub Copilot）的標準化 **Agent Skill**（`skills/ai-gitignore-audit/`），並內建每週自動執行的分級上游文件監控與回歸測試。
- 歷史前身為公開倉庫 `ldsAS/dev-ai-skills`（2026-04 至 2026-12 演進紀錄與 60+ 份實測輪次）；本倉庫內指向舊倉庫的歷史連結皆為刻意保留的追溯依據，請勿擅自刪除或改寫。

---

## 2. 開工前必讀與閱讀順序

1. **先同步遠端**：動手前先執行 `git pull`（每週六 UTC 05:00／台北 13:00 的監控工作流會自動把最新基準線寫回 `main` 的 `scripts/last_checked.json`）。
2. **依序閱讀核心文件**：
   - [`README.md`](./README.md) — 專案架構、安裝方式與四大工具路徑對照
   - [`CONTRIBUTING.md`](./CONTRIBUTING.md) — PR 自我檢核清單與本機驗證指令
   - [`verification/README.md`](./verification/README.md) — 分級降噪策略、基準線損壞保護、三段最小權限工作流與帳本規範
   - [`skills/ai-gitignore-audit/SKILL.md`](./skills/ai-gitignore-audit/SKILL.md) — 技能本體（修改規則時同步對照 `assets/gitignore.template` 與 `references/`）

---

## 3. 修改前必守的硬不變式

### 3.1 發佈包純淨與工具無關
- `skills/ai-gitignore-audit/` 是 `npx skills add` 與安裝腳本的純淨發佈包，**只放** `SKILL.md`、`assets/`、`references/`；驗證帳本、監控腳本與測試一律留在 repo 根目錄（`verification/`、`scripts/`、`tests/`）。
- `skills/ai-gitignore-audit/SKILL.md` 維持工具無關敘述，**不可**硬編碼單一 AI 工具的內部函式名（如 `Read`、`view_file`、`exec_command`）。
- 本倉庫為 **Public 公開專案**：所有追蹤檔嚴禁出現個人帳號（公開倉庫擁有者名稱 `ldsAS` 除外）、本機個人路徑、私人 IP／hostname、憑證、Cookies 或本機 AI session ID。

### 3.2 `.gitignore` 範本與帳本同步
修改 [`skills/ai-gitignore-audit/assets/gitignore.template`](./skills/ai-gitignore-audit/assets/gitignore.template) 時，必須同步完成以下四項：
1. 所有 `#` 註解獨立成行（嚴禁行尾註解，避免靜默失效）。
2. 同步更新根目錄 [`.gitignore`](./.gitignore) 的 AI 規則段。
3. 在 [`scripts/verify_gitignore_template.py`](./scripts/verify_gitignore_template.py) 補齊正反邊界案例。
4. 若涉及外部工具路徑事實，依 [`verification/README.md`](./verification/README.md) 規範更新 [`verification/CLAIMS.md`](./verification/CLAIMS.md)（維持 7 欄 GFM 表格、結論推翻時新增 `C-XX` 並將舊列改標 `被取代→C-XX`、同步文首統計表）。

### 3.3 上游監控與基準線（`scripts/last_checked.json`）
- `scripts/last_checked.json` 為正式監控基準線：本機測試與乾跑一律加 `--dry-run`，不得意外改寫正式基準線。
- 若調整 [`scripts/check_updates.py`](./scripts/check_updates.py) 的 `canonical_token()`，必須**同步換寫** `scripts/last_checked.json` 與 `tests/fixtures/monitor-baseline.json` 中既有的對應 token（`tests/test_monitor_sources.py` 會驗證此不變式），避免下次排程誤報假異動。
- 基準線檔案損壞或結構非法時必須輸出 `[SIGNAL: CHECK_FAILED]` 並保留原檔不覆寫，不可靜默重建；僅在檔案不存在或舊版 schema 1 時才允許重建。

### 3.4 三段最小權限工作流（`.github/workflows/check-updates.yml`）
- 頂層維持 `permissions: {}`，嚴格切分三個 job：
  - `check`（`contents: read`，`persist-credentials: false`）
  - `summarize`（僅 `copilot-requests: write`，**不可 checkout repo**、**禁止 `--yolo` / `--allow-*`**、明確停用 CLI 工具）
  - `deliver`（`contents: write` ＋ `issues: write`，不直接連外抓取也不呼叫模型）
- AI 摘要視為不可信輸入，寫入 Issue 前必須經 [`scripts/monitor_ci_policy.py`](./scripts/monitor_ci_policy.py) 清理（去內部標記、`@` 提及與隱藏連結並限長）；摘要失敗或被略過時不可阻擋規則式報告通知或讓執行誤判失敗。

### 3.5 安裝腳本與跨平台行尾（`.gitattributes`）
- `install.sh` 與 `install.ps1` 一律採「於技能目錄上一層暫存目錄驗證 → 通過才改名替換 → 失敗還原舊版」流程；安裝失敗或傳入未知選項必須回傳非 0。
- `install.sh` 維持無 BOM + `LF`（`100755`）；`install.ps1` 維持單一 UTF-8 BOM + `CRLF` 且相容 Windows PowerShell 5.1（不依賴 `Get-FileHash`，改用 `.NET SHA256`）；`update-skills.bat` 維持 `CRLF`。

---

## 4. 提交前必跑驗證

```bash
# 0. 全新 Python 環境需先安裝離線測試依賴（PyYAML）
python -m pip install -r tests/requirements.txt

# 1. 範本與根目錄 .gitignore 邊界驗證
python -X utf8 scripts/verify_gitignore_template.py

# 2. 全套離線回歸測試（含帳本、監控策略、三段 workflow 守門與安裝腳本）
python -X utf8 -m unittest discover -s tests -p 'test_*.py'

# 3. 監控涵蓋率檢查（確認未意外增加盲區）
python -X utf8 scripts/check_updates.py --coverage
```

- 修改監控來源或抽取規則時，另以 `python -X utf8 scripts/check_updates.py --dry-run` 確認線上抓取正常且未修改 `scripts/last_checked.json`。
- 修改 `.github/workflows/check-updates.yml` 需在暫時分支以正式模式（`dry_run=false`）實跑驗證時，完成後務必關閉測試 Issue 並刪除暫時分支，保持 `main` 零污染。

---

## 5. 協作與 Git 紀律

- **單寫入原則**：同一工作目錄同一時間只由一位開發者／AI 寫入，其餘以唯讀審查或獨立 Git worktree 協作。
- **走分支與 PR**：不直接推送 `main`，改動一律開分支送 PR，待該 PR **有觸發的** CI 檢查（`Verify gitignore Template`、`Verify Update Monitor` 含 Ubuntu 與 Windows 測試）全綠後再合併；因路徑過濾未觸發者，以第 4 節的本機驗證結果為準。
- **精準暫存與明確授權**：使用 `git add <specific-files>`（不使用無差別 `git add .`），未經維護者明確同意不執行 `git push` 或合併 PR。
- **`main` 分支保護（GitHub Ruleset）**：`main` 已啟用 `Protect main branch` 規則，禁止刪除與 force push，且任何人都不能略過（含維護者）。這是防手滑的護欄，持有管理員憑證的 AI 仍有能力透過 API 停用它，因此**未經維護者明確要求，不得停用、放寬或刪除此規則**。規則中刻意不強制走 PR（`pull_request`），以免擋住每週監控直接推送基準線，但協作者仍須依上述規定走分支與 PR；也刻意不強制 CI 通過（`required_status_checks`），以免純文件 PR 因路徑過濾未觸發 CI 而無法合併。
- **Codex PR 自動審查（刻意關閉）**：本倉庫已在 ChatGPT 的 Codex 程式碼審查設定關閉自動審查，PR 品質由跨 AI 互審與 CI 把關；需要時可在 PR 留言 `@codex review`。未經維護者明確要求，不得重新啟用。
- **版本與發佈紀律（GitHub Releases）**：本倉庫維持 `npx skills add` 與 repo 內離線安裝腳本，**不**在 Releases 另行分發安裝檔；Releases 僅作為 SemVer 版本里程碑與單一更新日誌來源（不另建 `CHANGELOG.md`）。僅當 `skills/ai-gitignore-audit/` 或安裝腳本（`install.sh`、`install.ps1`、`update-skills.bat`）有實質改動時才發版（純監控、CI、測試、文件與每週基準線自動 commit 不發版）。發版一律以完整 commit SHA 建 Draft 檢查再 Publish；目前刻意不啟用 Immutable Releases（待開始附掛資產、引導釘 tag 安裝或有外部引用 tag 時再重評；若日後啟用，Release 存在期間 tag 不可移動或刪除，且刪後同名 tag 無法重用）。未經維護者明確同意不建立或發佈 tag／Release；詳細判準見 [`CONTRIBUTING.md`](./CONTRIBUTING.md)。
