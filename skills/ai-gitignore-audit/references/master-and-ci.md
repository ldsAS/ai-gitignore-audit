# 專案追蹤決定表（`git-tracking/MASTER.md`）與 CI 鎖定

`assets/gitignore.template` 是**起點**，不是每個專案的最終答案。各專案的特殊產物與刻意偏離必須留在該專案裡，否則每次健檢都會重問一輪，而刻意的偏離會被誤判為漂移。

**原則：技能是方法，決定留在專案。**

---

## 跨工具單一真相來源硬規則

所有 AI 工具（Antigravity、Claude Code、Codex、Copilot⋯⋯）**必須讀取同一份 `<repo>/git-tracking/MASTER.md`**；取得修改授權後也只能更新該檔。**不得建立** `MASTER.claude.md`、`MASTER.codex.md` 等工具專屬副本。

---

## 三方比對模型

```text
① git-tracking/MASTER.md        這個專案先前的決定
② 本技能目前的路徑事實          工具官方怎麼定位這條路徑（隨改版更新）
③ git check-ignore --no-index   .gitignore 現在實際上擋不擋（不受 index 追蹤狀態干擾）
```

**三者一致 → 不必報告。任兩者不一致 → 列進報告，不自動修改。**

| 不一致 | 意思 | 該做什麼 |
| :--- | :--- | :--- |
| ① ≠ ③ | 決定過，但 `.gitignore` 沒照做（或後來被改壞） | 修正 `.gitignore` |
| ② ≠ ③、① 沒記載 | 工具有這條路徑，本專案從沒決定過 | 問開發者，決定後記進 ①（**最常見**） |
| ② 變了、① 有記載 | 工具改版，原決定的前提可能不成立 | 帶著新事實重新確認一次 |

> 沒有 ① 的專案，第一次執行時先建立它——把現行 `.gitignore` 的既有決定補記進去，而不是推倒重來。

---

## `git-tracking/MASTER.md` 標準格式

```markdown
# Git 追蹤決定表 (MASTER)

> **LOGIC**：本檔記錄「這個專案」對各路徑的追蹤決定，**優先於技能的預設範本**。
> 技能每次執行時做三方比對（本檔 ↔ 技能的路徑事實 ↔ git check-ignore --no-index），
> 只報告不一致處，不自動修改。

**專案**：<專案名>
**建立**：YYYY-MM-DD
**最後比對**：YYYY-MM-DD

## A. AI 工具路徑

| 路徑 | 決定 | 理由 | 決定日 |
| :--- | :--- | :--- | :--- |
| .claude/skills/<自建技能>/ | 提交 | 自建團隊技能，需跨裝置同步 | YYYY-MM-DD |
| .agents/skills/thirdparty/ | 排除 | CLI 安裝，安裝指令記於 DEPLOY.md | YYYY-MM-DD |

## B. 本專案特有的產出物

| 路徑 | 決定 | 理由 | 決定日 |
| :--- | :--- | :--- | :--- |
| data/*（保留 .gitkeep） | 排除 | runtime 資料，非原始碼 | YYYY-MM-DD |

## C. 刻意偏離技能預設之處 ⭐

| 路徑 | 技能預設 | 本專案 | 為什麼 |
| :--- | :--- | :--- | :--- |
| .claude/settings.json | 提交（團隊共用） | 排除 | 本專案不共用權限設定 |

## D. 尚未決定

| 路徑 | 卡在哪 |
| :--- | :--- |
| .claude/launch.json | 需先確認裡面沒有個人絕對路徑 |
```

> **C 節最重要**：沒有記錄的偏離，下次比對會一直被當成待辦重問；記下來之後，它就是受保護的有意決定。本檔應提交進 Git 供團隊與未來健檢使用。

---

## 用 CI 鎖住決定（避開三種靜默失效坑）

### ❌ 會靜默失效的直覺寫法

```yaml
- shell: bash
  run: |
    ! git check-ignore --no-index -q -- .claude/launch.json  # ❌ `!` 讓失敗不觸發 set -e
```

GitHub Actions 的 `shell: bash` 等同 `bash -eo pipefail`，而 `set -e` 明載例外包含「**回傳值被 `!` 反轉時不中止**」。因此無論結果如何，這行都不會擋下 CI，決定失效了仍亮綠燈。

此外，不加 `--no-index` 時，`git check-ignore` 會跳過已在 index 的追蹤檔案——CI checkout 後原本應放行的檔案多半已追蹤，即使白名單被誤刪仍回傳 1，造成第二種綠燈假象。若要確認檔案已追蹤，應另用 `git ls-files --error-unmatch`。

### ✅ 可用的 CI 斷言寫法

```yaml
- shell: bash
  run: |
    fail=0
    check_policy() {  # $1=路徑  $2=預期（ignored / allowed）
      if git check-ignore --no-index -q -- "$1"; then
        actual=ignored
      else
        rc=$?
        if [ "$rc" -eq 1 ]; then
          actual=allowed
        else
          echo "❌ git check-ignore 執行失敗：$1（exit $rc）"
          fail=1
          return
        fi
      fi
      if [ "$actual" != "$2" ]; then
        echo "❌ $1：預期 $2，實際 $actual"
        fail=1
      fi
    }
    check_policy .claude/settings.json               allowed
    check_policy .claude/skills/thirdparty/          ignored
    # monorepo 子目錄：根目錄規則錨定在 .gitignore 所在層級，靠 **/ 覆蓋（C-97）
    check_policy apps/web/.claude/settings.local.json ignored
    exit $fail
```

> ⚠️ **三個獨立坑總結**：
> 1. `-v` 只要命中任何規則（**包含 `!` 放行規則**）就回傳 0；
> 2. `! cmd` 讓失敗不觸發 `set -e`；
> 3. 未加 `--no-index` 會跳過已追蹤檔案。
>
> **驗收必做**：寫完斷言後故意破壞一條規則（例如暫刪一條 `!` 放行），確認 CI 真的轉紅。沒被驗證過的斷言等於沒有斷言。
