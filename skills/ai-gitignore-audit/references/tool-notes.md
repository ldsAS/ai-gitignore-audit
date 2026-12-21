# 四大工具路徑細節、白名單依據與語法備忘

本檔補充 [`SKILL.md`](../SKILL.md) 與 [`assets/gitignore.template`](../assets/gitignore.template) 中各工具的細部規則依據與實戰教訓。完整證據摘錄見本專案根目錄的 `verification/CLAIMS.md`（若你正在檢視單獨安裝的 skill，可至 `https://github.com/ldsAS/ai-gitignore-audit` 查閱）。

---

## 1. Claude Code 細節

- **專案指令（C-103、C-109）**：除根目錄 `CLAUDE.md` 與 `AGENTS.md` 外，範本精準放行 `.claude/CLAUDE.md` 與 `.claude/AGENTS.md`。後者自 2.1.277 起且功能可用時才支援（預設在當前與上層無 `CLAUDE.md`、`.claude/CLAUDE.md` 或 `CLAUDE.local.md` 時載入，不保證所有 session 都會讀）。
- **Hooks 與記憶（C-104、C-105）**：`.claude/hooks/` 供團隊設定引用，預設放行但提交前必須逐檔審核可執行內容；私人 hook 須另列精準排除。`.claude/agent-memory/` 是 `memory: project` 團隊共享記憶；`memory: local` 寫入 `.claude/agent-memory-local/`，範本以 `**/.claude/agent-memory-local/` 跨子目錄排除。
- **Output Styles（C-122）**：`.claude/output-styles/` 供團隊共享（自 working directory 至 repo root 每層載入）；個人 style 在 `~/.claude/output-styles/`，目前選用的 style 寫在 `.claude/settings.local.json`（仍排除）。output style 會改寫 Claude 指令，提交前比照規則檔審查。
- **個人本機檔與 Monorepo 錨定坑（C-97、C-106、C-107）**：
  - `CLAUDE.local.md` 不帶斜線，涵蓋根目錄與所有子目錄。
  - 必須寫 `**/.claude/settings.local.json` 而非 `.claude/settings.local.json`，因含中段 `/` 的規則會錨定在 `.gitignore` 所在層級，擋不到 `apps/web/.claude/settings.local.json`。
  - `.claude/scheduled_tasks.json` 綁定 session，由 `.claude/*` 排除。
- **Worktrees 與 Symlink 風險（C-09、C-62）**：`.claude/worktrees/` 為執行期工作目錄，必須排除；切勿提交指向外部的 `.claude` 或 `.claude/worktrees` symlink。
- **Opt-in 項目 `.claude/launch.json`（C-83）**：地位等同 `.vscode/launch.json`（無 `.local.json` 後綴），因可能含個人絕對路徑或專案不想公開啟動指令，範本預設註解；確認為相對路徑後再取消註解。
- **保留技能名 `synced`（C-92）**：`.claude/skills/synced/` 為保留名稱，自撰專案技能不可取名為 `synced`。

---

## 2. Antigravity 細節

- **`.agents/` 是跨工具共用目錄（C-60）**：不只 Antigravity，Codex 與 Copilot 也會讀取 `.agents/skills/`（Codex 並讀取 `.agents/plugins/marketplace.json`）。不要將 `.agents/` 誤判成單一工具殘留。
- **規則與四大登記檔（C-57、C-115、C-119、C-120、C-121）**：
  - 放行 `.agents/rules/`、`.agent/rules/`（向後相容）、`.agents/AGENTS.md`、`.agents/GEMINI.md` 與 `.agents/mcp_config.json`（C-58）。
  - 精準放行四個工作區 manifest：`.agents/rules.json`、`.agents/skills.json`、`.agents/agents.json`、`.agents/plugins.json`。
  - **提交前必查**：`rules.json` / `skills.json` 等可能含 `../`、絕對路徑或 `~/` 參照，須核對隊友環境可用性；放行登記檔本身**不代表**所指的 agent 或外掛目錄自動放行（外掛可含 hooks 與 MCP server，須逐項審核）。
- **共用 Repo 個人資料夾設定 `.gemini/config.json`（C-124，取代 C-116）**：
  - 官方用途為 `"personal_customization_dir": "people/{user}"`，`{user}` 於各人環境展開為 OS 帳號（`USER` / Windows `USERNAME`）。不提交隊友會讀不到，故範本預設放行。
  - **提交前防呆**：確認只使用 `{user}` 模板、不可寫死單一個人路徑；個人資料夾名須與帳號一致，否則靜默失效。注意該目錄內的自訂優先於專案 `.agents/`。
- **逐字對話紀錄防護（C-55、C-117）**：Antigravity 會將使用者訊息逐字寫入 `.agents/ORIGINAL_REQUEST.md`（或子目錄下同名檔）。除 `.agents/*` 外，範本顯式加上 `.agents/ORIGINAL_REQUEST.md`、`.agents/**/ORIGINAL_REQUEST.md` 與 `**/.agents/**/ORIGINAL_REQUEST.md` 防禦。
- **Opt-in 項目**：
  - `# !.agents/agents/`（C-54、C-87）：路徑模板與 protobuf 結構顯示為角色宣告，但尚未目視實體目錄全貌，維持註解待確認。
  - `# !.agents/hooks.json`（C-44）：含可執行指令，依專案安全政策決定是否放行。
- **舊版殘留**：`.antigravitycli/`（C-45）已淘汰，保留排除供舊專案；`.agent/skills/`（C-114）保留向後相容逐案放行結構，無此目錄可整組移除。

---

## 3. Codex 與 VS Code / GitHub Copilot 細節

- **Codex（C-11～C-17）**：
  - 放行 `.codex/config.toml`、`.codex/hooks.json`、`.codex/hooks/`、`.codex/rules/`、`.codex-plugin/plugin.json` 與 `.agents/plugins/marketplace.json`（外掛本體另放於 repo-local 目錄，不在 `.agents/plugins/` 下）。
  - 官方 REPO 技能位置為 `.agents/skills/`（C-12、C-13）；`.codex/skills/` 非官方 scope 表路徑，僅保留舊相容區段。
  - 勿誤排除 `.codex/rollout.jsonl`：那是官方 hooks 文件中的範例 payload，真實 rollout 存於 `$CODEX_HOME/sessions/`（家目錄）。
- **VS Code / GitHub Copilot（C-70～C-78）**：
  - `.github/copilot-instructions.md`、`.github/prompts/*.prompt.md`、`.github/instructions/*.instructions.md`、`.github/agents/*.agent.md`、`.github/skills/`、`.github/hooks/*.json` 均屬專案共享（hooks 含可執行指令，提交前審查）。
  - Copilot 亦跨工具讀取 `.claude/skills/`、`.agents/skills/` 與部分 `.claude/` 設定（C-77）；執行期 session 與 cache 存於 VS Code user data（`User/workspaceStorage/`、`User/globalStorage/github.copilot-chat/`），不在專案內（C-78）。

---

## 4. 真實案例：為什麼技能「份數」比位置更關鍵

維護者在實務專案使用第三方技能（如 `ui-ux-pro-max`）時，曾逐工具各裝一次（`--ai claude` + `--ai antigravity` + ⋯），在同一個 repo 留下 6 份複本（`.agent/skills/`、`.agents/skills/`、`.claude/skills/`、`.codex/skills/`、`.gemini/skills/`、`.github/prompts/`）。數月後實查證實不同複本的 `SKILL.md` hash 已分歧漂移——且**沒有任何工具報錯**，本機實際載入哪一份不可預期。

**教訓**：不論專案層或全域，都應優先收斂到跨工具單一路徑（如 `.agents/skills/`），避免同功能多份複本各自過期。審查時若發現多份同名技能，先問「為什麼有多份」，再談「要不要提交」。

---

## 5. `.gitignore` 常見語法與白名單陷阱速查

| 語法 | 含義 | 範例 |
| :--- | :--- | :--- |
| `folder/` | 忽略整個資料夾（**無法用 `!` 救回其下檔案**） | `.antigravitycli/` |
| `folder/*` | 忽略資料夾的直接子項，讓下方 `!` 白名單得以生效 | `.claude/*` |
| `!path` | 白名單：從忽略規則中放行特定路徑 | `!.claude/settings.json` |
| `**/pattern` | 任意層級遞迴比對（解決 monorepo 子目錄錨定問題） | `**/.claude/settings.local.json` |
| `*.ext` | 檔案型規則，可直接搭配 `!file.ext` 放行 | `*.log` |

> 💡 **白名單三步驟範例**（只放行單一自撰專案技能）：
> ```gitignore
> .agents/*
> !.agents/skills/
> .agents/skills/*
> !.agents/skills/<project-skill>/
> !.agents/skills/<project-skill>/**
> ```
> 若漏掉父目錄 `!.agents/skills/`，下方子目錄白名單完全無效；若漏掉 `.agents/skills/*`，會把該目錄裡所有第三方技能一併提交。
