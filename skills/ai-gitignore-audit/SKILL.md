---
name: ai-gitignore-audit
description: 針對 AI 代理工具生態（Antigravity、Claude Code、Codex、VS Code / GitHub Copilot 及通用原則）進行 Git 追蹤健檢與 .gitignore 審查，防止專案庫被 AI 暫存、對話紀錄或機密污染，同時正確保留團隊共用的 AI 指令、規則、設計藍圖與部署參考；亦按需支援跨平台（Linux VM ↔ Windows SSHFS）行尾正規化與 fileMode 漂移排障。當使用者要求「檢核 gitignore」「gitignore 健檢」「哪些檔案不該進 git」「commit 前確認會提交哪些檔案」「整理 repo 的 AI 產生物」「清理 AI 追蹤紀錄」「行尾 CRLF 問題」「0 byte diff」「file mode 漂移」時觸發。本 skill 只判斷檔案該不該被 git 追蹤，不做程式碼安全稽核，也不做重構或簡化 —— 那兩類請交給對應的 skill。
---

# AI Gitignore Audit（AI 時代 Git 追蹤健檢）

當專案使用代理型 AI 開發工具（Antigravity、Claude Code、Codex、GitHub Copilot⋯⋯）時，工作區常同時存在**必須共享的團隊規則／設定**與**不該入庫的暫存／個人檔**。粗暴排除會讓團隊機制無聲失效，漏擋則會造成 Repo 膨脹、Merge 衝突或敏感資訊外洩。

> **核心原則：絕不粗暴把所有「看起來像 AI 產物」的檔案一律排除。**
> 必須先讀取檔案內容、理解用途，向開發者報告並確認後才執行修改。

### 參考與資產（按需讀取）

- **標準化 `.gitignore` 範本（唯一真相來源）**：[`assets/gitignore.template`](./assets/gitignore.template)
- **跨平台行尾與 File Mode 排障（第五階段 5a / 5b）**：[`references/cross-platform-noise.md`](./references/cross-platform-noise.md)（僅在跨平台訊號命中或使用者主動提問時載入）
- **專案決定表 `git-tracking/MASTER.md` 與 CI 鎖定斷言**：[`references/master-and-ci.md`](./references/master-and-ci.md)
- **四大工具路徑細節、白名單依據與語法備忘**：[`references/tool-notes.md`](./references/tool-notes.md)

---

## 工作流程

當使用者要求檢核 `.gitignore`、整理 repo 的 AI 產生物、或 commit 前確認會提交哪些檔案時，**嚴格**依以下流程執行（使用當前 AI 工具提供的讀檔、列目錄、搜尋、shell 與編輯能力）。

### 第一階段：診斷 (Diagnose)

> 📒 **先檢查 `git-tracking/MASTER.md`**（若專案存在）—— 這是此專案先前的追蹤決定。
> 目標是比對三方不一致：**① `git-tracking/MASTER.md` ↔ ② 本技能路徑事實 ↔ ③ `git check-ignore --no-index` 實際行為**，只報告不一致處，不從零重問，也不自動改寫。格式與三方處置見 [`references/master-and-ci.md`](./references/master-and-ci.md)。
>
> **跨工具單一真相來源硬規則**：所有 AI 工具都必須讀寫同一份 `<repo>/git-tracking/MASTER.md`，**嚴禁**建立 `MASTER.claude.md`、`MASTER.codex.md` 等工具專屬副本。

1. **讀取現有規則**：讀取 `.gitignore`（與 `.gitattributes`，如存在）。
2. **取得 Git 狀態**：執行下列指令（輸出過長時，PowerShell 用 `Select-Object -First 100`，POSIX shell 用 `head -100`）：
   - `git status`
   - `git ls-files`
   - `git ls-files --others --ignored --exclude-standard`（反向驗證：檢視規則實際攔下了什麼，抓誤殺）
   - `git diff --stat`（內容 diff 量）
   - `git diff --summary`（抓 `mode change` / `rename-only` 變動，`--stat` 看不到）
   - `git log --oneline -10`
3. **整理盤點表**：將待審查檔案整理為表格（檔案路徑、所在目錄、推測用途、是否已被追蹤、diff 大小）。
4. **跨平台訊號 fingerprint 檢查**：檢查以下 5 項訊號：
   - 同一 repo 共存 `.sh` 與 `.ps1`（或 `.bat` / `.cmd` / `.vbs`）
   - 根目錄有 `Dockerfile` / `docker-compose.yml`
   - `.gitattributes` 同時指定多種 `eol`（`eol=lf` 與 `eol=crlf`）
   - `README.md` / `DEPLOY.md` 提及 VM、SSHFS、Linux VM、Tailscale、systemd
   - `.gitattributes` 有 `binary` 標記並混合多平台腳本
   - **命中 0–1 項**：純單一 OS 專案，跳過預防性提示，無需載入 `cross-platform-noise.md`。
   - **命中 ≥ 2 項，或 `git diff --stat` 出現 0 byte 修改 / `--summary` 出現 `mode change`**：讀取 [`references/cross-platform-noise.md`](./references/cross-platform-noise.md)，並在第三階段報告加入對應建議（環境雜訊嚴禁混入功能 commit）。

---

### 第二階段：逐一審查 (Review)

對每個「看起來可能不需要提交」的檔案，**必先讀取內容**再分類。需要套用標準規則或查核各工具細部白名單時，請讀取 [`assets/gitignore.template`](./assets/gitignore.template) 與 [`references/tool-notes.md`](./references/tool-notes.md)。

#### 🟢 應該提交 (Keep & Commit)

- **專案原始碼、設計藍圖與維運文件**：原始碼、`design-system/MASTER.md`、`DEPLOY.md`、`README.md`、`CHANGELOG.md`、`docs/`、排程／容器／CI 設定、跨平台設定（`.gitattributes`、`.editorconfig`、`.nvmrc`）。
- **資料備份檔**：若 `.gitignore` 排除了 `*.json`，`.json.bak` 可能是唯一傳承管道——須對照 `DEPLOY.md` 確認。
- **團隊共享 AI 指令與設定**：
  - 根目錄指令：`CLAUDE.md`、`AGENTS.md`、`GEMINI.md`、`.github/copilot-instructions.md`
  - **Claude Code**：`.claude/settings.json`、`.claude/commands/`、`.claude/agents/`、`.claude/rules/`、`.claude/workflows/`、`.claude/output-styles/`、`.claude/CLAUDE.md`、`.claude/AGENTS.md`、`.claude/hooks/`（逐檔審可執行內容）、`.claude/agent-memory/`（`memory: project`）、`.claude/skills/verify/`、`.mcp.json`、`.claude-plugin/`
  - **Antigravity**：`.agents/rules/`、`.agent/rules/`、`.agents/mcp_config.json`、`.agents/AGENTS.md`、`.agents/GEMINI.md`、`.agents/rules.json`、`.agents/skills.json`、`.agents/agents.json`、`.agents/plugins.json`、`.gemini/config.json`（須確認只含 `{user}` 模板、無寫死個人路徑）
  - **Codex**：`.codex/config.toml`、`.codex/hooks.json`、`.codex/hooks/`、`.codex/rules/`、`.codex-plugin/plugin.json`、`.agents/plugins/marketplace.json`
  - **VS Code / GitHub Copilot**：`.github/prompts/*.prompt.md`、`.github/instructions/*.instructions.md`、`.github/agents/*.agent.md`、`.github/skills/`、`.github/hooks/*.json`（逐檔審可執行指令）
  - **本技能專案決定表**：`git-tracking/MASTER.md`

> **白名單誤殺的代價是「團隊機制無聲失效」**：例如誤擋 `.claude/skills/verify/SKILL.md`、`.claude/settings.json` 或 `AGENTS.md`，工具不會報錯，但團隊會失去共用的建置紀錄與權限設定。**絕不可用「一律擋掉比較安全」的心態處理白名單。**

#### 🔴 應該排除 (Ignore)

- **AI 個人本機設定與執行期產物**：
  - `CLAUDE.local.md`、`**/.claude/settings.local.json`、`**/.claude/agent-memory-local/`、`.claude/scheduled_tasks.json`、`.claude/worktrees/`
  - `.agents/ORIGINAL_REQUEST.md`、`.agents/**/ORIGINAL_REQUEST.md`、`**/.agents/**/ORIGINAL_REQUEST.md`（逐字記錄對話，具機密外洩風險）
  - `.agent/` / `.agents/` / `.codex/` / `.gemini/` 內非白名單的快取、暫存與子代理工作目錄、舊版 `.antigravitycli/`
  - 注意：多數工具的對話紀錄存於使用者家目錄（如 `~/.claude/projects/`、`~/.gemini/antigravity/conversations/`），不在專案內；專案內 dot 目錄多數含刻意共享檔，必須用 `dir/*` + `!` 白名單而非整包 `dir/` 封殺。
- **機密、依賴、日誌與環境雜訊**：`.env`、`.env.*`（搭配 `!.env.example`）、`*.pem`、`*.key`、`certs/`、`credentials.json`、`venv/`、`.venv/`、`node_modules/`、`__pycache__/`、`*.log`、覆寫型 runtime 狀態檔（如 `last_*.txt`）、大型 binary、`.DS_Store`、`Thumbs.db`、`.idea/`、`.vscode/settings.json`。

> **與安全審查機制的分工**：安全審查（如 `security-review`）屬**事後內容偵測**（抓已提交檔案裡的硬編碼金鑰）；本 skill 屬**事前追蹤阻擋**（防未追蹤 `.env` 被 `git add .` 掃進去）。兩者互補，不可互相取代。

#### ⚠️ 需要跟開發者確認 (Ask)

- **AI 技能目錄（`.claude/skills/`、`.agents/skills/`、`.agent/skills/`、`.codex/skills/`）**：依下方「技能來源判準」先詢問來源，不可憑目錄名一刀切。
- **預設註解（Opt-in）高風險白名單**：`.claude/launch.json`（確認為相對路徑且願公開啟動指令再啟用）、`.agents/agents/`（尚未確認實體檔內容與其他伴隨檔）、`.agents/hooks.json`（含可執行指令，依專案政策決定）。
- **已移出核心維護範圍的工具（獨立 Gemini CLI、Cursor）**：套用本範本後，`.gemini/*` 會擋下 `.gemini/settings.json` 與 `.gemini/skills/`；若專案有使用獨立 Gemini CLI（或 Cursor），請與開發者確認後自行補上對應放行規則（如 `!.gemini/settings.json`、`.gemini/skills/` 或 `.cursor/*` ＋ `!.cursor/rules/`）。
- **可再生設定檔、大型 PDF / 雲端文件靜態快照、用途不明檔案**：一律先讀內容再與開發者確認。

#### 📦 技能庫 (Skills) 的三類來源判準

| 來源 | 處置 | 理由 |
| :--- | :--- | :--- |
| CLI 安裝的第三方技能（如 `uipro init`） | **不提交**，於文件記錄安裝指令 | 釘進 repo 後上游更新即發生漂移 |
| 開發者自撰的客製技能 | **提交**（scoped allowlist 精準放行） | 屬專案資產，無其他傳承管道 |
| 工具自動產生且官方明文定位共享 | **提交**（例：`.claude/skills/verify/`） | 官方明載供後續執行與其他 agent 沿用 |

**必問開發者**：「這個技能是透過 CLI 安裝的、您自行撰寫的，還是工具自動記錄的？」若專案中同時出現多份同名技能複本（例如同時存在於 `.agent/skills/`、`.agents/skills/`、`.claude/skills/`），先指明**多份複本會靜默漂移**，再確認要收斂哪一份（詳見 [`references/tool-notes.md`](./references/tool-notes.md)）。

---

### 第三階段：向開發者報告 (Report)

**在修改 `.gitignore` 或執行任何寫入動作之前**，必先呈現以下四區塊表格等待開發者逐一確認：

```markdown
## 📋 Git 追蹤審查報告

### ✅ 建議提交的檔案
| 檔案 | 原因 |
| :--- | :--- |

### 🚫 建議排除的檔案
| 檔案 | 原因 |
| :--- | :--- |

### ⚠️ 建議微調（非緊急）
| 規則 / 檔案 | 現狀 | 建議 | 理由 |
| :--- | :--- | :--- | :--- |

### ❓ 需要您確認的檔案
| 檔案 | 疑問 |
| :--- | :--- |
```

> ⚠️ 區塊常用檢查項：單一 `.env` → 改三件套（`.env` + `.env.*` + `!.env.example`）；廣域 `*.json` 無註解或敏感檔未重複顯式列名；第一階段跨平台 fingerprint 命中時的預防性 `core.fileMode false` 提示；根目錄散落 runtime 檔（提供方案 A 就地 ignore；方案 B 集中到 `data/` 屬架構重構、超出本 skill 範圍僅供評估）。

**等待開發者明確確認後**，才進入第四階段。

---

### 第四階段：執行 (Execute)

1. **修改 `.gitignore`**：套用確認後的規則（參考 [`assets/gitignore.template`](./assets/gitignore.template)，**所有 `#` 註解獨立成行，嚴禁行尾註解**）。
2. **移除已誤追蹤檔案（保留本機檔案）**：
   - `git rm --cached --ignore-unmatch <path>`（目錄加 `-r`；多路徑必加 `--ignore-unmatch`，切勿整包移除含共享設定的 `.claude` / `.agents` / `.codex`）。
3. **規則邊界驗證（每改完規則必跑，未通過不得進入下一步）**：
   ```bash
   git check-ignore --no-index -v -- <should-be-blocked>   # 應輸出命中規則（非 ! 開頭）
   git check-ignore --no-index -v -- <should-be-allowed>   # 應無輸出，或輸出 ! 開頭放行規則
   ```
   > ⚠️ **三個獨立坑**：(1) `-v` 命中 `!` 放行規則也會輸出且 exit 0，必須看輸出是否以 `!` 開頭；(2) 未加 `--no-index` 會忽略已追蹤檔案造成假放行；(3) 用 exit code 判定一律用 `git check-ignore --no-index -q -- <path>`（exit 0 = 被擋、1 = 放行、其他 = 錯誤）。
4. **補文件前先搜尋**：若需記錄 clone 後設定步驟（如技能重裝、`core.fileMode false`、`chmod +x`、或動態資料搬移安全順序「停服務 → 拉代碼 → 搬舊資料 → 啟動服務」），先搜尋 `README.md` / `DEPLOY.md` / `CONTRIBUTING.md`，已存在則告知位置不重複寫入，不存在先問寫入位置。
5. **選擇性暫存與檢視**：使用 `git add <specific-files>`（**不要** `git add .`），提交前請開發者檢視 `git status` 與 `git diff --cached --summary`。若出現 `mode change` 或純行尾雜訊，獨立拆 commit 交由第五階段處理。
6. **明確授權才 Push**：commit 完成後**必須取得開發者明確同意**才可 `git push`。

---

### 第五階段：跨平台環境雜訊正規化（按需載入）

若第一階段偵測到 0 byte diff、`.sh` 報 `\r: command not found`、`git diff --summary` 出現 `mode change 100644 => 100755`，或使用者明確要求處理行尾／SSHFS 權限漂移，請**立即讀取 [`references/cross-platform-noise.md`](./references/cross-platform-noise.md)** 依 5a（`.gitattributes` + `git add --renormalize .` + `git ls-files --eol` 工作樹殘留修復）與 5b（`core.fileMode false` 三種解法）執行。

---

## 🚑 終極救援指令 (Remediation)

若 AI 暫存或機密檔案已被推上遠端：

```bash
# 1. 精準移除追蹤（保留本機檔案；先確認非團隊共享設定，切勿整包移除 .claude / .agents）
git rm -r --cached --ignore-unmatch <path/to/confirmed-ai-runtime-dir>
git rm --cached --ignore-unmatch '*.log'

# 2. 套用正確 .gitignore 並以 git check-ignore --no-index 驗證邊界
# 3. 若歷史已被大檔或機密污染，另行評估 git-filter-repo（機密外洩須立即輪換憑證）
# 4. 選擇性暫存與提交（禁止 git add .；未授權不可 push）
git add .gitignore
git commit -m "chore: 清理 AI 追蹤紀錄並套用最佳化 gitignore 規則"
```
