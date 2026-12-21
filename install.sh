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
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
}
[[ "$MODE" == "--help" || "$MODE" == "-h" ]] && show_help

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
install_skill() {
  local skill_dir="$1"   # e.g. /repo/skills/ai-gitignore-audit
  local target="$2"      # e.g. ~/.claude/skills

  local skill_name; skill_name="$(basename "$skill_dir")"
  local dst="$target/$skill_name"

  if [[ ! -f "$skill_dir/SKILL.md" ]]; then
    return 1
  fi

  mkdir -p "$target"
  rm -rf "$dst"
  mkdir -p "$dst"
  cp -r "$skill_dir"/. "$dst"/

  # 逐檔驗證複製內容與來源 byte-identical
  local src_file rel
  while IFS= read -r -d '' src_file; do
    rel="${src_file#"$skill_dir"/}"
    if [[ ! -f "$dst/$rel" ]] || ! cmp -s "$src_file" "$dst/$rel"; then
      err "安裝驗證失敗：$src_file 與 $dst/$rel 不一致"
      return 1
    fi
  done < <(find "$skill_dir" -type f -print0)

  ok "  └ $skill_name → $dst"
  warn_if_legacy_exists "$target"
  return 0
}

install_all_for_tool() {
  local label="$1"
  local target="$2"

  info "安裝到 $label ($target) ..."
  local count=0 d
  for d in "$SKILLS_DIR"/*/; do
    [[ -d "$d" ]] || continue
    d="${d%/}"
    if install_skill "$d" "$target"; then
      count=$((count+1))
    else
      warn "  └ $(basename "$d")：缺少 SKILL.md，略過"
    fi
  done
  ok "完成：$count 個 skill 已安裝到 $label"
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
  *)
    err "未知選項：$MODE"
    show_help
    ;;
esac

echo
ok "${C_BOLD}全部完成！${C_RESET}"
