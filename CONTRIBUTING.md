# 貢獻指南 (Contributing)

感謝你協助維護與改進 `ai-gitignore-audit`！本文件說明專案的單一標準 Skill 結構、修改範本與監控時的驗證規範。

---

## 🏗 Skill 結構（Progressive Disclosure）

本專案採用 [agentskills.io](https://agentskills.io) 單一工具無關結構，不再維護五份重複變體：

```text
skills/ai-gitignore-audit/
├── SKILL.md                     # 核心五階段審查流程（維持精簡約 14 KB，不硬編碼單一工具函式名）
├── assets/
│   └── gitignore.template       # 唯一真相來源：標準化 .gitignore 範本
└── references/
    ├── cross-platform-noise.md  # 第五階段 5a / 5b（跨平台訊號命中時按需載入）
    ├── master-and-ci.md         # git-tracking/MASTER.md 範本與 CI 防靜默失效斷言
    └── tool-notes.md            # 四大核心工具細部依據與案例
```

> ⚠️ **發佈包純淨原則**：驗證帳本、測試與監控腳本一律放在 repo 根目錄（`verification/`、`scripts/`、`tests/`），**不可**放進 `skills/ai-gitignore-audit/`，以確保 `npx skills add` 與安裝腳本只複製純淨技能檔。

---

## ✅ 送 PR 前的自我檢核清單

- [ ] `skills/ai-gitignore-audit/SKILL.md` 維持標準 frontmatter（`name: ai-gitignore-audit` + 清楚的 `description` 與領域切割）
- [ ] 不在 `SKILL.md` 硬編碼特定工具內部函式名（如 `view_file`、`Read`、`exec_command`），維持工具無關敘述
- [ ] 不含任何個人環境資訊（真實帳號、IP、hostname、私人絕對路徑）
- [ ] 修改 `.gitignore` 範本規則時：
  - [ ] 所有 `#` 註解獨立成行（嚴禁行尾註解）
  - [ ] 同步更新根目錄 [`.gitignore`](./.gitignore) 的 AI 規則段
  - [ ] 同步在 [`scripts/verify_gitignore_template.py`](./scripts/verify_gitignore_template.py) 補上對應正反邊界案例
  - [ ] 若涉及外部工具路徑事實，先查閱並同步更新 [`verification/CLAIMS.md`](./verification/CLAIMS.md)
- [ ] 執行過全部本機驗證且全數綠燈：
  ```bash
  python -X utf8 scripts/verify_gitignore_template.py
  python -X utf8 -m unittest discover -s tests -p 'test_*.py'
  ```
- [ ] 若修改過安裝腳本，以暫存目錄驗證 `--project` / `project` 模式並確認複製檔案 SHA-256 一致；失敗與還原情境由 `tests/test_installers.py` 覆蓋（`install.ps1` 的部分只在 Windows 執行）
- [ ] 若修改過 `check_updates.py` 的 `canonical_token()`，同步換寫 `scripts/last_checked.json` 與 `tests/fixtures/monitor-baseline.json` 的既有 token，否則下次排程會誤報異動
- [ ] （建議）若 PR 影響使用者，為其貼上對應 GitHub 標籤（`enhancement`、`bug` 或 `documentation`），供發版時 [`.github/release.yml`](./.github/release.yml) 自動分類（未貼標籤仍會歸入「其他變更」）

---

## 🧪 本機驗證指令

### 1. 範本邊界與監控回歸測試

```bash
python -m pip install -r tests/requirements.txt
python -X utf8 scripts/verify_gitignore_template.py
python -X utf8 -m unittest discover -s tests -p 'test_*.py'
python -X utf8 scripts/check_updates.py --coverage
python -X utf8 scripts/check_updates.py --dry-run
```

### 2. 安裝器暫存驗證（不動既有全域設定）

**Linux / macOS**：
```bash
test_target="$(mktemp -d)"
bash ./install.sh --project "$test_target"
ls -la "$test_target/.agents/skills/ai-gitignore-audit/"
rm -rf "$test_target"
```

**Windows (PowerShell)**：
```powershell
$testTarget = Join-Path $env:TEMP ('skill-install-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $testTarget | Out-Null
powershell -ExecutionPolicy Bypass -File .\install.ps1 project $testTarget
Get-ChildItem -Recurse -LiteralPath (Join-Path $testTarget '.agents\skills\ai-gitignore-audit')
Remove-Item -Recurse -Force -LiteralPath $testTarget
```

---

## 🏷️ 版本發佈（GitHub Releases）

本專案維持 `npx skills add` 與 repo 內離線安裝腳本為唯一安裝途徑，**不**在 Releases 另行分發安裝檔。GitHub Releases 僅作為 **SemVer 版本里程碑與單一更新日誌來源**（不另維護 `CHANGELOG.md`）。

### 發版觸發邊界（以「使用者有感」為唯一判準）

| 變動類型 | 是否發版 | 版號 |
| :--- | :---: | :--- |
| 不改變既定策略與流程的缺陷修正：修正 `.gitignore` 範本既有規則誤殺／漏擋 bug、安裝腳本（`install.sh`、`install.ps1`、`update-skills.bat`）相容性或錯誤處理修復、`SKILL.md`／`references/` 誤導敘述修正 | ✅ 發版 | **Patch**（`vX.Y.(Z+1)`） |
| 向下相容的能力擴充或策略演進：`SKILL.md`／`references/` 新增審查階段、流程或排障指引；新增或變更工具白名單／黑名單策略；安裝器新增模式／功能或對應官方新路徑 | ✅ 發版 | **Minor**（`vX.(Y+1).0`） |
| 破壞性變更：技能名稱或發佈目錄結構變更、移除核心工具支援、安裝器既有參數或行為不向下相容 | ✅ 發版 | **Major**（`v(X+1).0.0`） |
| 每週 `check-updates.yml` 自動推送 `scripts/last_checked.json`，或純監控腳本（`scripts/`）、CI、測試、文件調整 | ❌ 不發版 | — |

### 發版流程

1. 確認目標改動已透過 PR 合併進 `main`，且本機／CI 驗證全數通過，並記下要發版的**完整 commit SHA**。
2. 在 GitHub Releases 建立 **Draft Release**，填寫對應 SemVer tag（如 `v1.0.0`）並將 **Target 指定為該完整 commit SHA**（網頁可在 Target 下拉選單選 **Recent commits**，CLI 用 `gh release create --target <full-sha>`）；勿直接指浮動的 `main`，以免草稿期間遇上每週六自動基準線更新導致 Publish 時 tag 偏移。點選 **Generate release notes** 時只會彙整已合併的 PR（每週直接推送 `main` 的基準線 commit 本身不會列入）並套用 [`.github/release.yml`](./.github/release.yml)（額外排除未來由機器人發起的 PR，並依 `enhancement`／`bug`／`documentation` 分類，未貼標籤者歸入「其他變更」）。
3. 確認 **Target commit SHA** 與更新說明無誤後，再按下 **Publish release**（草稿階段尚未建立 tag，按下 Publish 當下才會建立；已發佈的說明文字日後仍可編輯）。
   - **關於 Immutable Releases（目前刻意不啟用）**：目前 Releases 不附掛下載資產，且 `README.md` 的安裝方式皆指向 `main`，現階段幾乎無保護效益；日後若出現以下任一條件再重新評估開啟：(1) 開始於 Release 附掛 ZIP 或校驗檔、(2) `README.md` 開始引導指定 tag 安裝、(3) 有外部專案或 CI 固定引用 tag。若日後啟用，僅套用於啟用後新發佈的 Release（不回溯舊版）：Release 存在期間 tag 不可移動或刪除，且即使刪除整個 Release 與 tag，**該同名 tag 亦無法重新使用**（若發佈後才發現遺漏，須改發下一個 Patch 版號）。

---

## 💻 跨平台開發注意（Windows + SSHFS）

本 repo 同時包含 `install.sh`（LF）與 `install.ps1` / `update-skills.bat`（CRLF）。若你以 Windows 透過 SSHFS 掛載 Linux 目錄進行開發，建議 clone 後先於本 repo 執行：

```bash
git config core.fileMode false
```

詳情見 [`skills/ai-gitignore-audit/references/cross-platform-noise.md`](./skills/ai-gitignore-audit/references/cross-platform-noise.md)。
