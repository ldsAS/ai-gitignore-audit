# ai-gitignore-audit

> 針對 AI 開發工具生態（**Antigravity**、**Claude Code**、**Codex**、**VS Code / GitHub Copilot** 與通用原則）設計的 **Agent Skill**：提供五階段 Git 追蹤健檢流程、已實測的 `.gitignore` 白名單範本、`git-tracking/MASTER.md` 專案決定表、以及按需載入的跨平台行尾／SSHFS `fileMode` 排障指南。
>
> 同時內建每週執行的分級上游文件監控雷達，持續追蹤四大工具官方路徑與機制變動。

---

## ✨ 為什麼需要這個 Skill

一般的 `.gitignore` 範本只列「該擋什麼」，但在 AI 代理開發工具普及後，專案內 `.claude/`、`.agents/`、`.codex/`、`.gemini/` 等目錄同時混雜了**團隊必須共享的設定／規則**與**會撐爆 repo 或外洩機密的個人／執行期檔案**：

- **粗暴整包排除** → 讓團隊共享的 `.claude/settings.json`、`.claude/skills/verify/`、`.agents/rules/`、`.gemini/config.json` **無聲失效**。
- **漏擋個人或對話紀錄** → 讓 `CLAUDE.local.md`、monorepo 子目錄的 `.claude/settings.local.json` 或逐字記錄對話的 `.agents/ORIGINAL_REQUEST.md` 被推上遠端。
- **本技能的核心作法**：
  1. **五階段審查流程**（診斷 → 逐檔審查 → 報告確認 → 執行與 `git check-ignore --no-index` 邊界驗證 → 按需處理跨平台行尾／`fileMode`）。
  2. **三方比對機制**：以專案內的 `git-tracking/MASTER.md` 作為跨工具單一真相來源，只報告不一致處。
  3. **漸進式揭露（Progressive Disclosure）**：主檔 [`SKILL.md`](./skills/ai-gitignore-audit/SKILL.md) 保持精簡（約 14 KB、約 170 行），範本與長文拆至 `assets/` 與 `references/` 按需載入。
  4. **自動化邊界驗證**：[`scripts/verify_gitignore_template.py`](./scripts/verify_gitignore_template.py) 直接以 `git check-ignore --no-index` 實測範本與本 repo 自己的 `.gitignore`。

---

## 🚀 快速安裝

### 方式一：透過開放 Agent Skills CLI（推薦）

本 repo 遵循 [agentskills.io](https://agentskills.io) 標準目錄結構（`skills/ai-gitignore-audit/` 為純淨發佈包，不含驗證與監控腳本）：

```bash
# 安裝到目前專案或全域（依 CLI 互動選擇）
npx skills add ldsAS/ai-gitignore-audit
```

### 方式二：本機安裝腳本（零 Node 依賴、完整支援 Antigravity 雙路徑）

#### Linux / macOS

```bash
git clone https://github.com/ldsAS/ai-gitignore-audit.git
cd ai-gitignore-audit

./install.sh                 # 自動偵測四大工具並安裝
./install.sh claude          # 僅安裝到 ~/.claude/skills/
./install.sh antigravity     # 安裝到 Antigravity 雙全域路徑
./install.sh codex           # 安裝到 ~/.agents/skills/
./install.sh vscode          # 強制安裝到 ~/.copilot/skills/
./install.sh --project       # 專案層單一份：寫入 <repo>/.agents/skills/
```

#### Windows (PowerShell)

```powershell
git clone https://github.com/ldsAS/ai-gitignore-audit.git
cd ai-gitignore-audit

# 若遇到 Execution Policy 限制，改用：powershell -ExecutionPolicy Bypass -File .\install.ps1
.\install.ps1
.\install.ps1 claude
.\install.ps1 antigravity
.\install.ps1 codex
.\install.ps1 project
.\install.ps1 project C:\path\to\repo
```

> 🛟 **更新失敗不會弄丟舊版**：安裝腳本先把新版複製到暫存目錄並逐檔驗證，全部通過才替換；任何一步失敗都保留原版，並以非 0 結束。
>
> 💡 **Windows 雙擊更新**：Clone 後之後只需雙擊 [`update-skills.bat`](./update-skills.bat)（自動 `git pull` + `install.ps1`）。
> 若你曾安裝過舊版 `ai-git-ignore-strategy`，安裝器偵測到時會印出提醒，建議手動刪除舊資料夾以避免同功能技能重複觸發。

---

## 📂 安裝路徑對照（四大核心工具）

本技能維持**一個工具一份**原則，避免同名技能在多路徑各自漂移：

| AI 工具 | 讀取路徑 | 安裝器寫入 | 帳本依據 |
| :--- | :--- | :--- | :--- |
| Claude Code | `~/.claude/skills/` | ✅ 標準包 | C-06 |
| Antigravity（CLI / App / IDE 現行） | `~/.gemini/config/skills/` | ✅ 標準包 | C-110、C-111 |
| Antigravity IDE（舊相容） | `~/.gemini/antigravity/skills/` | ✅ 標準包（偵測到才寫） | C-111 |
| Codex | `~/.agents/skills/` | ✅ 標準包 | C-12、C-64 |
| VS Code / GitHub Copilot | `~/.agents/skills/` | ↑ **同一份**，不重複裝 | C-77、C-86 |

- **舊版相容路徑**（`~/.codex/skills/`、`~/.copilot/skills/`）：不主動建立，僅在該目錄已存在本技能複本時才續寫（判準見 C-82）。
- **專案層安裝**（`--project` / `project`）：只寫入 `<repo>/.agents/skills/ai-gitignore-audit/` 單一份；安裝完後請依終端提示在 `.gitignore` 精準放行並於 `AGENTS.md` 註明使用時機。

### 喚起方式

- **Claude Code**：輸入 `/ai-gitignore-audit`，或以自然語言觸發（「幫我做 gitignore 健檢」「哪些檔案不該進 git」「commit 前確認會提交哪些檔案」）。
- **Antigravity / Codex / GitHub Copilot**：依 `SKILL.md` 的 YAML `description` 關鍵字自動載入。

---

## 🔍 路徑主張帳本與每週上游監控

本技能的每條路徑規則皆有對應依據，記錄於根目錄 [`verification/CLAIMS.md`](./verification/CLAIMS.md)（延續原 `C-XX` 編號體系）。

- **範本邊界 CI**：[`verify-template.yml`](./.github/workflows/verify-template.yml) 於每次改動執行 `python scripts/verify_gitignore_template.py`，防止 `.gitignore` 行尾註解或目錄白名單靜默失效。
- **每週上游監控雷達**：[`check-updates.yml`](./.github/workflows/check-updates.yml) 每週六（UTC 05:00／台灣時間 13:00）檢查四大核心工具的 29 個官方文件來源與版本，採**分級降噪**策略：
  - **高訊號（開 Issue＋AI 摘要）**：專案層真正新增／消失路徑（`*/changelog` 不壓抑告警，範本註解式 opt-in 路徑免除跨頁降噪）、6 個安裝器關鍵家目錄精準異動、major 版號跨越或來源失效。
  - **低訊號（收折呈現、不開 Issue 與 AI 摘要）**：同工具現行文件跨頁搬移、一般家目錄快取／範例路徑異動（每週安靜同步回 baseline 防誤報），以及 patch／minor 版號更新。

詳細規則見 [`verification/README.md`](./verification/README.md)。

---

## 🕰️ 演進歷史與原規劃對照

本專案獨立重構自舊倉庫 **[`ldsAS/dev-ai-skills`](https://github.com/ldsAS/dev-ai-skills)** 中的 `ai-git-ignore-strategy` 技能。舊倉庫完整保留 2026-04 至 2026-12 的所有演進紀錄、PR 討論與 60+ 份跨工具實測輪次（[`verification/rounds/`](https://github.com/ldsAS/dev-ai-skills/tree/main/skills/ai-git-ignore-strategy/verification/rounds)），隨時可回頭對照設計脈絡。

| 面向 | 舊架構（`dev-ai-skills`） | 新架構（`ai-gitignore-audit`） |
| :--- | :--- | :--- |
| **Skill 結構** | 5 份工具專用變體（各 48–53 KB），須手動五版同構 | 單一工具無關標準包：`SKILL.md`（約 14 KB）＋ `assets/` ＋ `references/` |
| **發佈相容性** | 僅靠自製 `install.sh` / `install.ps1` | 原生相容 `npx skills add` ＋ 保留精簡版安裝腳本 |
| **驗證資料位置** | 置於 `skills/<name>/verification/` | 抽離至根目錄 `verification/`，確保發佈包 100% 純淨 |
| **核心工具範圍** | 5 工具（含獨立 Gemini CLI 監控） | 聚焦 4 大工具（Antigravity / Claude Code / Codex / Copilot）＋ 通用原則 |
| **上游監控策略** | 每日排程、所有家目錄與跨頁搬移皆開 Issue | 每週六排程 ＋ 分級降噪（聚焦專案層與安裝器關鍵路徑） |

---

## 📁 Repo 結構

```text
ai-gitignore-audit/
├── AGENTS.md                          # 跨 AI 工具共用開發規則與硬不變式
├── README.md
├── CONTRIBUTING.md
├── LICENSE
├── install.sh / install.ps1 / update-skills.bat
├── skills/
│   └── ai-gitignore-audit/            # 純淨 Skill 發佈包（npx skills add 目標）
│       ├── SKILL.md                   # 核心五階段審查流程（約 14 KB）
│       ├── assets/
│       │   └── gitignore.template     # 唯一真相來源：標準化 .gitignore 範本
│       └── references/
│           ├── cross-platform-noise.md # 5a 行尾正規化 + 5b SSHFS fileMode
│           ├── master-and-ci.md        # git-tracking/MASTER.md 與 CI 斷言
│           └── tool-notes.md           # 四大工具細部規則與案例
├── verification/                      # 路徑主張帳本（不隨 Skill 安裝）
│   ├── README.md
│   └── CLAIMS.md
├── scripts/                           # 範本驗證與每週上游監控腳本
└── tests/                             # 全套離線回歸測試
```

---

## 📜 授權

[MIT License](./LICENSE)
