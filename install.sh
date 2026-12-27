#!/usr/bin/env bash
# ai-gitignore-audit installer (Linux / macOS)
#
# Usage:
#   ./install.sh                 # auto-detect installed AI tools and install to matching paths
#   ./install.sh claude          # only install to ~/.claude/skills/
#   ./install.sh antigravity     # install to BOTH Antigravity global paths:
#                                #   ~/.gemini/config/skills/ (CLI/App) and ~/.gemini/antigravity/skills/ (IDE)
#   ./install.sh codex           # install to ~/.agents/skills/ (official USER path);
#                                #   ~/.codex/skills/ only if a copy is already installed there
#   ./install.sh vscode          # force-install to ~/.copilot/skills/ (GitHub Copilot personal dir)
#   ./install.sh --project [dir] # install ONE copy into <dir>/.agents/skills/ (default: cwd)
#                                #   cross-tool path — Codex / Copilot / Antigravity all read it
#   ./install.sh --help          # show this help
#
# Tip: You can also install via the open Agent Skills CLI:
#   npx skills add ldsAS/ai-gitignore-audit
#
# Behaviour: COPY mode (not symlink). Re-run after git pull to sync updates.
#   Each copy is verified in a staging directory first; the installed version is
#   only replaced after that, and is restored if the swap fails.

set -euo pipefail

# ---- colour helpers -------------------------------------------------
if [[ -t 1 ]]; then
  C_RESET=$'\033[0m'; C_BOLD=$'\033[1m'; C_OK=$'\033[32m'; C_INFO=$'\033[36m'; C_WARN=$'\033[33m'; C_ERR=$'\033[31m'
else
  C_RESET=''; C_BOLD=''; C_OK=''; C_INFO=''; C_WARN=''; C_ERR=''
fi
info()  { printf '%s[info]%s %s\n' "$C_INFO" "$C_RESET" "$*"; }
ok()    { printf '%s[ ok ]%s %s\n' "$C_OK"   "$C_RESET" "$*"; }
warn()  { printf '%s[warn]%s %s\n' "$C_WARN" "$C_RESET" "$*"; }
err()   { printf '%s[err ]%s %s\n' "$C_ERR"  "$C_RESET" "$*" >&2; }

# ---- paths ----------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_DIR="$SCRIPT_DIR/skills"
LEGACY_SKILL_NAME="ai-git-ignore-strategy"

CLAUDE_TARGET="$HOME/.claude/skills"
ANTIGRAVITY_TARGET_V2="$HOME/.gemini/config/skills"       # Antigravity CLI / App / IDE 現行全域
ANTIGRAVITY_TARGET_V1="$HOME/.gemini/antigravity/skills"  # Antigravity IDE 舊相容全域（C-111）
CODEX_TARGET="$HOME/.codex/skills"                        # 舊版相容（不主動建立，C-12）
AGENTS_TARGET="$HOME/.agents/skills"                      # 官方 USER 路徑（Codex / Copilot / Antigravity CLI 共用）
VSCODE_TARGET="$HOME/.copilot/skills"                     # Copilot 個人路徑（不主動建立，C-77）

MODE="${1:-auto}"

show_help() {
  sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
}
if [[ "$MODE" == "--help" || "$MODE" == "-h" ]]; then
  show_help
  exit 0
fi
case "$MODE" in
  auto|""|generic|claude|antigravity|codex|vscode|--project) ;;
  *)
    err "未知選項：$MODE"
    show_help >&2
    exit 2
    ;;
esac

# ---- helpers --------------------------------------------------------
# 判準是「該目錄裡已經有本專案裝過的技能」，不是「目錄存在」——
# ~/.codex/skills 底下有 Codex 內建 .system/，該目錄永遠存在（C-82）。
skill_installed_in() {
  local target="$1" d
  [[ -d "$target" ]] || return 1
  for d in "$SKILLS_DIR"/*/; do
    [[ -d "$d" ]] || continue
    [[ -d "$target/$(basename "${d%/}")" ]] && return 0
  done
  return 1
}

warn_if_legacy_exists() {
  local target="$1"
  if [[ -d "$target/$LEGACY_SKILL_NAME" ]]; then
    warn "偵測到舊版技能 $target/$LEGACY_SKILL_NAME；建議手動移除以避免與新名稱重複觸發"
  fi
}

# ---- detection ------------------------------------------------------
has_claude=false
has_antigravity_v1=false
has_antigravity_v2=false
has_codex=false
has_vscode=false
has_codex_legacy=false
has_vscode_legacy=false
needs_agents_target=false

[[ -d "$HOME/.claude" ]]              && has_claude=true
[[ -d "$HOME/.gemini/antigravity" ]]  && has_antigravity_v1=true
[[ -d "$HOME/.gemini/config" ]]       && has_antigravity_v2=true
[[ -d "$HOME/.codex" ]]               && has_codex=true
{ command -v code >/dev/null 2>&1 || [[ -d "$HOME/.copilot" ]]; } && has_vscode=true
skill_installed_in "$CODEX_TARGET"    && has_codex_legacy=true
skill_installed_in "$VSCODE_TARGET"   && has_vscode_legacy=true

if $has_codex || $has_vscode; then
  needs_agents_target=true
fi

if [[ "$MODE" != "--project" ]]; then
  info "偵測到的 AI 工具（四大核心工具）："
  $has_claude         && ok "Claude Code       → $CLAUDE_TARGET"         || warn "Claude Code       → 未偵測到 ~/.claude"
  $has_antigravity_v2 && ok "Antigravity       → $ANTIGRAVITY_TARGET_V2" || warn "Antigravity       → 未偵測到 ~/.gemini/config"
  $has_antigravity_v1 && ok "Antigravity IDE   → $ANTIGRAVITY_TARGET_V1" || warn "Antigravity IDE   → 未偵測到 ~/.gemini/antigravity"
  $has_codex          && ok "Codex             → $AGENTS_TARGET"         || warn "Codex             → 未偵測到 ~/.codex"
  $has_vscode         && ok "VS Code Copilot   → 經 $AGENTS_TARGET（Copilot 亦讀此路徑）" || warn "VS Code Copilot   → 未偵測到 code 指令或 ~/.copilot，仍可用 vscode 模式強制安裝"
  $has_codex_legacy   && warn "  └ 相容路徑       → $CODEX_TARGET（已裝過才續寫，不主動建立）" || true
  $has_vscode_legacy  && warn "  └ 相容路徑       → $VSCODE_TARGET（已裝過才續寫，不主動建立）" || true

  if ! $has_claude && ! $has_antigravity_v1 && ! $has_antigravity_v2 && ! $has_codex && ! $has_vscode; then
    err "沒有偵測到任何支援的 AI 工具。請先安裝 Claude Code、Antigravity、Codex 或 VS Code (Copilot)。"
    exit 1
  fi
fi

# ---- install one skill package to one target ------------------------
# 暫存目錄放在技能目錄的「上一層」：同一個檔案系統，替換只是改名；
# 又不在工具會掃描的技能目錄內，中途被中斷也不會多出一份同名技能。
STAGE_DIR=""
STAGE_DST=""
INSTALL_FAILED=false

# 清掉暫存目錄；若舊版已移走而新版還沒就位，先還原舊版。EXIT 時也會執行。
finish_stage() {
  [[ -n "$STAGE_DIR" ]] || return 0
  if [[ -e "$STAGE_DIR/old" || -L "$STAGE_DIR/old" ]] && [[ ! -e "$STAGE_DST" && ! -L "$STAGE_DST" ]]; then
    if ! mv "$STAGE_DIR/old" "$STAGE_DST"; then
      err "無法還原舊版，備份保留在 $STAGE_DIR/old"
      STAGE_DIR=""
      return 0
    fi
  fi
  rm -rf "$STAGE_DIR"
  STAGE_DIR=""
}
trap finish_stage EXIT

# 回傳 0＝已安裝；1＝安裝失敗（舊版保持可用）；2＝不是技能目錄
install_skill() {
  local skill_dir="$1"   # e.g. /repo/skills/ai-gitignore-audit
  local target="$2"      # e.g. ~/.claude/skills

  local skill_name; skill_name="$(basename "$skill_dir")"
  local dst="$target/$skill_name"

  if [[ ! -f "$skill_dir/SKILL.md" ]]; then
    return 2
  fi

  # 技能目錄本身可能是指向他處的 symlink，要以實際位置決定暫存目錄
  local real_target
  if ! mkdir -p "$target" || ! real_target="$(cd "$target" && pwd -P)"; then
    err "無法建立目錄：$target"
    return 1
  fi
  STAGE_DST="$real_target/$skill_name"
  if ! STAGE_DIR="$(mktemp -d "$(dirname "$real_target")/.$skill_name.install.XXXXXX")"; then
    STAGE_DIR=""
    err "無法在 $(dirname "$real_target") 建立暫存目錄"
    return 1
  fi

  local staged="$STAGE_DIR/new"
  if ! mkdir "$staged" || ! cp -r "$skill_dir"/. "$staged"/; then
    err "複製失敗：$skill_dir → $staged；未更動 $dst"
    finish_stage
    return 1
  fi

  # 逐檔驗證複製內容與來源 byte-identical
  local src_file rel
  while IFS= read -r -d '' src_file; do
    rel="${src_file#"$skill_dir"/}"
    if [[ ! -f "$staged/$rel" ]] || ! cmp -s "$src_file" "$staged/$rel"; then
      err "安裝驗證失敗：$rel 與來源不一致；未更動 $dst"
      finish_stage
      return 1
    fi
  done < <(find "$skill_dir" -type f -print0)

  # 全部通過才替換；任何一步失敗都由 finish_stage 還原舊版
  if [[ -e "$STAGE_DST" || -L "$STAGE_DST" ]] && ! mv "$STAGE_DST" "$STAGE_DIR/old"; then
    err "無法移開舊版：$dst"
    finish_stage
    return 1
  fi
  if ! mv "$staged" "$STAGE_DST"; then
    err "無法替換：$dst"
    finish_stage
    return 1
  fi
  finish_stage

  ok "  └ $skill_name → $dst"
  warn_if_legacy_exists "$target"
  return 0
}

install_all_for_tool() {
  local label="$1"
  local target="$2"

  info "安裝到 $label ($target) ..."
  local count=0 failed=0 d rc
  for d in "$SKILLS_DIR"/*/; do
    [[ -d "$d" ]] || continue
    d="${d%/}"
    rc=0
    install_skill "$d" "$target" || rc=$?
    case "$rc" in
      0) count=$((count+1)) ;;
      2) warn "  └ $(basename "$d")：缺少 SKILL.md，略過" ;;
      *) failed=$((failed+1)) ;;
    esac
  done
  # 其餘工具照常安裝，最後才以非 0 結束，讓呼叫端知道有失敗
  if (( failed > 0 )); then
    INSTALL_FAILED=true
    err "$label：$failed 個 skill 安裝失敗"
  else
    ok "完成：$count 個 skill 已安裝到 $label"
  fi
}

# ---- project-scoped install -----------------------------------------
install_project() {
  local root="$1"
  [[ -d "$root" ]] || { err "找不到目錄：$root"; exit 1; }
  root="$(cd "$root" && pwd)"

  local in_git=true
  git -C "$root" rev-parse --show-toplevel >/dev/null 2>&1 || in_git=false
  $in_git || warn "$root 不是 git repo；安裝照做，但下方的 .gitignore 提示要 git init 之後才有意義"

  install_all_for_tool "project" "$root/.agents/skills"
  if $INSTALL_FAILED; then return 0; fi

  echo
  info "${C_BOLD}還有兩件事要手動做：${C_RESET}"
  echo
  echo "  ${C_BOLD}1. 在專案 .gitignore 放行剛裝的技能${C_RESET}"
  echo "     本 skill 自己的範本會擋掉 .agents/skills/* —— 不放行的話它會把自己藏起來："
  echo
  local d n
  for d in "$SKILLS_DIR"/*/; do
    [[ -d "$d" ]] || continue
    n="$(basename "${d%/}")"
    echo "       !.agents/skills/$n/"
    echo "       !.agents/skills/$n/**"
  done
  echo
  echo "     ${C_INFO}驗證：git check-ignore --no-index -v -- .agents/skills/ai-gitignore-audit/SKILL.md${C_RESET}"
  echo "     （輸出以 ! 開頭＝已放行；無輸出＝沒被任何規則命中，也算放行）"
  echo
  echo "  ${C_BOLD}2. 在專案 AGENTS.md 寫明使用時機${C_RESET}"
  echo
  echo "       ## 專案技能"
  echo "       - 要檢核或調整 .gitignore／.gitattributes，或 commit 前確認提交清單時，"
  echo "         使用 .agents/skills/ai-gitignore-audit/"
  echo
  if $in_git; then ok "專案層安裝完成：$root/.agents/skills/"; fi
}

# ---- main -----------------------------------------------------------
case "$MODE" in
  auto|""|generic)
    $has_claude          && install_all_for_tool "claude"      "$CLAUDE_TARGET"
    $has_antigravity_v2  && install_all_for_tool "antigravity" "$ANTIGRAVITY_TARGET_V2"
    $has_antigravity_v1  && install_all_for_tool "antigravity" "$ANTIGRAVITY_TARGET_V1"
    $needs_agents_target && install_all_for_tool "shared"      "$AGENTS_TARGET"
    $has_codex_legacy    && install_all_for_tool "codex-compat"  "$CODEX_TARGET"
    $has_vscode_legacy   && install_all_for_tool "vscode-compat" "$VSCODE_TARGET"
    ;;
  claude)
    if ! $has_claude; then err "未偵測到 ~/.claude/"; exit 1; fi
    install_all_for_tool "claude" "$CLAUDE_TARGET"
    ;;
  antigravity)
    if ! $has_antigravity_v1 && ! $has_antigravity_v2; then
      err "未偵測到 ~/.gemini/config/ 或 ~/.gemini/antigravity/"; exit 1
    fi
    $has_antigravity_v2 && install_all_for_tool "antigravity" "$ANTIGRAVITY_TARGET_V2"
    $has_antigravity_v1 && install_all_for_tool "antigravity" "$ANTIGRAVITY_TARGET_V1"
    ;;
  codex)
    if ! $has_codex; then err "未偵測到 ~/.codex/"; exit 1; fi
    install_all_for_tool "codex" "$AGENTS_TARGET"
    $has_codex_legacy && install_all_for_tool "codex-compat" "$CODEX_TARGET"
    ;;
  vscode)
    install_all_for_tool "vscode" "$VSCODE_TARGET"
    ;;
  --project)
    install_project "${2:-$PWD}"
    ;;
esac

echo
if $INSTALL_FAILED; then
  err "有項目安裝失敗，請查看上方訊息；原本已安裝的版本沒有被移除"
  exit 1
fi
ok "${C_BOLD}全部完成！${C_RESET}"
