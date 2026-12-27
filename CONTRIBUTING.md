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

## 💻 跨平台開發注意（Windows + SSHFS）

本 repo 同時包含 `install.sh`（LF）與 `install.ps1` / `update-skills.bat`（CRLF）。若你以 Windows 透過 SSHFS 掛載 Linux 目錄進行開發，建議 clone 後先於本 repo 執行：

```bash
git config core.fileMode false
```

詳情見 [`skills/ai-gitignore-audit/references/cross-platform-noise.md`](./skills/ai-gitignore-audit/references/cross-platform-noise.md)。
