# 跨平台環境雜訊正規化（第五階段 5a / 5b）

開發環境常見「Linux VM + Windows SSHFS 掛載」或「Windows 開發但部署到 Linux」的組合，會產生兩種跟程式碼內容無關的 git diff 雜訊：**行尾轉換（CRLF ↔ LF）** 與 **檔案權限漂移（File Mode）**。兩者都必須拆成獨立 commit 處理，**嚴禁混入功能變更**。

---

## 5a. 行尾正規化（Line Endings）

Git 預設會依 `core.autocrlf` 在 checkout / commit 時轉換行尾，造成：

- `git status` 每次都滿江紅（0 byte 幽靈異動）
- Merge conflict 發生在純行尾差異
- `.sh` 腳本在 Linux 端因為 CRLF 噴 `\r: command not found`

### 檢測

執行 `git diff --stat` 尋找顯示 `0 insertions, 0 deletions` 的修改檔案（過濾時 PowerShell 用 `Select-String`，POSIX shell 用 `grep`）。若 `git diff` 看不到任何 hunk 卻被標為 modified，再執行 `git diff --summary` 確認無 `mode change`，即為行尾問題。

### 解法：建立 `.gitattributes`

```text
# 預設：文字檔一律 LF
* text=auto eol=lf

# Windows 專用腳本：保留 CRLF
*.bat  text eol=crlf
*.cmd  text eol=crlf
*.ps1  text eol=crlf
*.vbs  text eol=crlf

# Binary 明確標記
*.pdf  binary
*.png  binary
*.jpg  binary
*.jpeg binary
*.ico  binary
*.woff binary
*.woff2 binary
```

### 套用

建立 `.gitattributes` 後執行：

```bash
git add --renormalize .
git status
git commit -m "chore: 導入 .gitattributes 強制 LF"
```

> ⚠️ **Renormalize 會造成大量 diff**：所有曾以 CRLF 存在的檔案都會顯示整檔重寫，這是預期行為，**務必拆成獨立 commit**。

### Renormalize 修不到的「工作樹殘留」

`git add --renormalize .` 只修**入庫側（index）**；工作樹的實體檔案不會被動。Git 只在 checkout 瞬間套用 eol 轉換，因此在規則導入前就存在於工作樹、內容與 index 一致的檔案永遠不會被自動重寫——例如 `.gitattributes` 寫了 `*.bat eol=crlf`，硬碟上卻仍是 LF 且 `git status` 完全乾淨。

實際後果（真實案例）：LF 的 `.bat` 若含中文，Windows `cmd`（CP950）會把中文尾位元組與 LF 配對吞掉，導致行黏合、指令腰斬（如 `'pull' 不是內部或外部命令`）。

```bash
# 1. 檢測：逐檔列出 index (i/)、工作樹 (w/)、attr 三方行尾，找 attr 與 w/ 不一致者
git ls-files --eol
# 例：i/lf  w/lf  attr/text eol=crlf  update-skills.bat   ← w/ 應為 crlf，中招

# 2. 修復前先確認沒有未提交變更（兩條 diff 皆須無輸出，否則不可刪檔）
git diff -- update-skills.bat
git diff --cached -- update-skills.bat

# 3. 修復：只對「內容乾淨但行尾殘留」的檔案刪除後重新 checkout，強制觸發轉換（無 diff）
rm update-skills.bat              # POSIX shell
# Remove-Item update-skills.bat   # PowerShell
git checkout -- update-skills.bat
```

### `.gitattributes` 進階用法速查

| 語法 | 用途 |
| :--- | :--- |
| `* text=auto eol=lf` | 所有文字檔強制 LF |
| `*.sh text eol=lf` | shell 腳本必須 LF |
| `*.ps1 text eol=crlf` | Windows 腳本強制 CRLF |
| `*.pdf binary` | 標記為 binary，禁止行尾轉換 |
| `*.md diff=markdown` | 使用 markdown-aware 的 diff 演算法 |

---

## 5b. 檔案權限漂移（File Mode on SSHFS / cross-platform）

### 症狀與成因

- **症狀**：`git diff --stat` 顯示 `0 insertions, 0 deletions`、`git diff` 無 hunk，但 `git diff --summary` 出現大量 `mode change 100644 => 100755 <file>`。
- **常見成因**：Windows 透過 **SSHFS** 掛載 Linux 目錄後，經 Windows 側編輯器或 AI 工具寫檔，SSHFS 的預設 `fmask`/`umask` 會把 Linux 側檔案翻成 `0755`。這是掛載層行為，Git 本身無誤。

### 檢測

```bash
git diff --summary
git config --get core.fileMode    # 預設 true
```

### 三種解法（由建議到次選）

1. **🥇 Repo 層關閉 mode 追蹤（首選，最乾淨）**

   ```bash
   git config core.fileMode false
   ```

   僅影響當前 repo，不影響 global。關掉後 SSHFS 翻權限不再產生雜訊。

   > ⚠️ **Trade-off**：`.sh` / shebang 腳本的 exec bit 不再由 Git 傳承。部署端或新 clone 須於 `DEPLOY.md` / `README.md` 明確記錄 `chmod +x <script>`，否則執行會遇 `Permission denied`。

2. **🥈 單檔 index 修正**

   ```bash
   git update-index --chmod=-x <file>    # 取消 index 中的 exec bit（不動工作樹）
   git update-index --chmod=+x <file>    # 加上 exec bit
   ```

   適合少量檔案或仍想保留 mode 追蹤的情境。

3. **🥉 Working tree 批次修回**

   ```bash
   find . -type f \( -name '*.py' -o -name '*.md' -o -name '*.html' -o -name '*.json' \) -exec chmod 644 {} \;
   chmod +x scripts/*.sh
   ```

   治標不治本，下次 SSHFS 寫檔又會翻，僅在前兩招不適用時使用。

**SSHFS 源頭解法（進階）**：若能控制 mount 選項，`sshfs ... -o idmap=user,umask=022,fmask=133` 可鎖定 `fmask=644`。Windows 側（WinFsp / SSHFS-Win）多數不易調整此參數，直接採用 `core.fileMode false` 最實際。
