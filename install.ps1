<#
.SYNOPSIS
  ai-gitignore-audit installer (Windows / PowerShell)

.DESCRIPTION
  Copies the standard Agent Skill package (SKILL.md + assets/ + references/)
  from skills/ into detected AI tool skill directories.

  Supported core AI tools (see README for the authoritative path map):
    - Claude Code      : $env:USERPROFILE\.claude\skills\
    - Antigravity      : $env:USERPROFILE\.gemini\config\skills\
    - Antigravity IDE  : $env:USERPROFILE\.gemini\antigravity\skills\
    - Codex            : $env:USERPROFILE\.agents\skills\   (official USER scope)
    - VS Code (Copilot): $env:USERPROFILE\.agents\skills\   (same shared copy)

  Legacy-compat paths, never created — only refreshed when already present:
    - $env:USERPROFILE\.codex\skills\
    - $env:USERPROFILE\.copilot\skills\

  Tip: You can also install via the open Agent Skills CLI:
    npx skills add ldsAS/ai-gitignore-audit

  Behaviour: COPY mode (not symlink). Re-run after git pull to sync updates.
  Each copy is verified in a staging directory first; the installed version is
  only replaced after that, and is restored if the swap fails.

.PARAMETER Mode
  auto         (default) Install to all detected AI tools
  claude       Only install to ~/.claude/skills/
  antigravity  Install to detected Antigravity global paths
  codex        Install to ~/.agents/skills/ (and ~/.codex/skills/ only if already present)
  vscode       Force-install to ~/.copilot/skills/ (VS Code Copilot personal dir)
  generic      Alias for auto (kept for backwards compatibility)
  project      Install ONE copy into <ProjectPath>\.agents\skills\ (cross-tool path)

.PARAMETER ProjectPath
  Target repo for 'project' mode. Defaults to the current directory.

.EXAMPLE
  .\install.ps1
  .\install.ps1 claude
  .\install.ps1 antigravity
  .\install.ps1 codex
  .\install.ps1 project
  .\install.ps1 project C:\path\to\repo
#>

param(
    [Parameter(Position = 0)]
    [ValidateSet('auto', 'claude', 'antigravity', 'codex', 'vscode', 'generic', 'project')]
    [string]$Mode = 'auto',

    [Parameter(Position = 1)]
    [string]$ProjectPath = ''
)

$ErrorActionPreference = 'Stop'

# ---- paths ----------------------------------------------------------
$ScriptDir           = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsDir           = Join-Path $ScriptDir 'skills'
$LegacySkillName     = 'ai-git-ignore-strategy'

$ClaudeTarget        = Join-Path $env:USERPROFILE '.claude\skills'
$AntigravityTargetV2 = Join-Path $env:USERPROFILE '.gemini\config\skills'       # Antigravity CLI / App / IDE 現行全域
$AntigravityTargetV1 = Join-Path $env:USERPROFILE '.gemini\antigravity\skills'  # Antigravity IDE 舊相容全域（C-111）
$CodexTarget         = Join-Path $env:USERPROFILE '.codex\skills'               # 舊版相容（不主動建立，C-12）
$AgentsTarget        = Join-Path $env:USERPROFILE '.agents\skills'              # 官方 USER 路徑（跨工具共用）
$VSCodeTarget        = Join-Path $env:USERPROFILE '.copilot\skills'             # Copilot 個人路徑（不主動建立，C-77）

function Write-Info  { param($msg) Write-Host "[info] $msg" -ForegroundColor Cyan }
function Write-Ok    { param($msg) Write-Host "[ ok ] $msg" -ForegroundColor Green }
function Write-Warn2 { param($msg) Write-Host "[warn] $msg" -ForegroundColor Yellow }
function Write-Err2  { param($msg) Write-Host "[err ] $msg" -ForegroundColor Red }

# 相容路徑的判準是「該目錄裡已經有本專案裝過的技能」，不是「目錄存在」——
# ~/.codex/skills 底下有 Codex 內建 .system/，該目錄永遠存在（C-82）。
function Test-SkillInstalledIn {
    param([string]$Target)
    if (-not (Test-Path $Target)) { return $false }
    foreach ($d in Get-ChildItem -Path $SkillsDir -Directory) {
        if (Test-Path (Join-Path $Target $d.Name)) { return $true }
    }
    return $false
}

function Warn-IfLegacyExists {
    param([string]$Target)
    $legacyPath = Join-Path $Target $LegacySkillName
    if (Test-Path $legacyPath) {
        Write-Warn2 "偵測到舊版技能 $legacyPath；建議手動移除以避免與新名稱重複觸發"
    }
}

# ---- detection ------------------------------------------------------
$HasClaude        = Test-Path (Join-Path $env:USERPROFILE '.claude')
$HasAntigravityV1 = Test-Path (Join-Path $env:USERPROFILE '.gemini\antigravity')
$HasAntigravityV2 = Test-Path (Join-Path $env:USERPROFILE '.gemini\config')
$HasCodex         = Test-Path (Join-Path $env:USERPROFILE '.codex')
$HasVSCode        = ((Get-Command code -ErrorAction SilentlyContinue) -ne $null) -or (Test-Path (Join-Path $env:USERPROFILE '.copilot'))
$HasCodexLegacy   = Test-SkillInstalledIn $CodexTarget
$HasVSCodeLegacy  = Test-SkillInstalledIn $VSCodeTarget
$NeedsAgentsTarget = $HasCodex -or $HasVSCode

if ($Mode -ne 'project') {
    Write-Info '偵測到的 AI 工具（四大核心工具）：'
    if ($HasClaude)        { Write-Ok    "Claude Code       → $ClaudeTarget" }        else { Write-Warn2 'Claude Code       → 未偵測到 ~/.claude' }
    if ($HasAntigravityV2) { Write-Ok    "Antigravity       → $AntigravityTargetV2" } else { Write-Warn2 'Antigravity       → 未偵測到 ~/.gemini/config' }
    if ($HasAntigravityV1) { Write-Ok    "Antigravity IDE   → $AntigravityTargetV1" } else { Write-Warn2 'Antigravity IDE   → 未偵測到 ~/.gemini/antigravity' }
    if ($HasCodex)         { Write-Ok    "Codex             → $AgentsTarget" }        else { Write-Warn2 'Codex             → 未偵測到 ~/.codex' }
    if ($HasVSCode)        { Write-Ok    "VS Code Copilot   → 經 $AgentsTarget（Copilot 亦讀此路徑）" } else { Write-Warn2 'VS Code Copilot   → 未偵測到 code 指令或 ~/.copilot，仍可用 vscode 模式強制安裝' }
    if ($HasCodexLegacy)   { Write-Warn2 "  └ 相容路徑       → $CodexTarget（已裝過才續寫，不主動建立）" }
    if ($HasVSCodeLegacy)  { Write-Warn2 "  └ 相容路徑       → $VSCodeTarget（已裝過才續寫，不主動建立）" }

    if (-not $HasClaude -and -not $HasAntigravityV1 -and -not $HasAntigravityV2 -and -not $HasCodex -and -not $HasVSCode) {
        Write-Err2 '沒有偵測到任何支援的 AI 工具。請先安裝 Claude Code、Antigravity、Codex 或 VS Code (Copilot)。'
        exit 1
    }
}

# ---- install one skill package to one target ------------------------
# 不用 Get-FileHash：從 PowerShell 7 的終端機間接啟動 5.1（例如執行 update-skills.bat）時，
# 5.1 會沿用 7 的 PSModulePath 而載入不相容的模組，該指令因此不存在。
function Get-Sha256 {
    param([string]$Path)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $stream = $null
    try {
        $stream = [System.IO.File]::OpenRead($Path)
        return [System.BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
    } finally {
        if ($stream) { $stream.Dispose() }
        $sha.Dispose()
    }
}

# 技能目錄本身可能是 junction／symlink；改名不能跨磁碟，要以實際位置決定暫存目錄。
function Resolve-TargetDirectory {
    param([string]$Path)
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.LinkType) {
        $linked = @($item.Target)[0]
        if ($linked) {
            if (-not [System.IO.Path]::IsPathRooted($linked)) {
                $linked = Join-Path (Split-Path -Parent $item.FullName) $linked
            }
            return [System.IO.Path]::GetFullPath($linked)
        }
    }
    return $item.FullName
}

function Install-SkillPackage {
    param(
        [string]$SkillDir,
        [string]$Target
    )
    $skillName = Split-Path -Leaf $SkillDir
    $srcSkill  = Join-Path $SkillDir 'SKILL.md'
    $dst       = Join-Path $Target $skillName

    if (-not (Test-Path $srcSkill)) { return $false }

    if (-not (Test-Path $Target)) { New-Item -ItemType Directory -Path $Target -Force | Out-Null }

    # 暫存目錄放在技能目錄的「上一層」：同一顆磁碟，替換只是改名；
    # 又不在工具會掃描的技能目錄內，中途被中斷也不會多出一份同名技能。
    $realTarget = Resolve-TargetDirectory -Path $Target
    $realDst    = Join-Path $realTarget $skillName
    $stage      = Join-Path (Split-Path -Parent $realTarget) (".$skillName.install." + [guid]::NewGuid().ToString('N').Substring(0, 8))
    $staged     = Join-Path $stage 'new'
    $backup     = Join-Path $stage 'old'

    try {
        New-Item -ItemType Directory -Path $staged -Force | Out-Null
        Copy-Item -Path "$SkillDir\*" -Destination $staged -Recurse -Force

        # 逐檔驗證來源與暫存複本 SHA256 一致
        $srcFiles = @(Get-ChildItem -LiteralPath $SkillDir -File -Recurse)
        foreach ($f in $srcFiles) {
            $rel = $f.FullName.Substring($SkillDir.Length + 1)
            $stagedFile = Join-Path $staged $rel
            if (-not (Test-Path -LiteralPath $stagedFile)) {
                throw "安裝驗證失敗：暫存複本缺少 $rel；未更動 $dst"
            }
            $srcHash = Get-Sha256 -Path $f.FullName
            $stagedHash = Get-Sha256 -Path $stagedFile
            if ($srcHash -ne $stagedHash) {
                throw "安裝驗證失敗：$rel 的 SHA256 與來源不一致；未更動 $dst"
            }
        }

        # 全部通過才替換；失敗時由 finally 還原舊版。
        # 不用 Move-Item：PowerShell 5.1 改名失敗時會退回逐檔搬移，檔案使用中時舊版會只剩一部分。
        if (Test-Path -LiteralPath $realDst) { [System.IO.Directory]::Move($realDst, $backup) }
        [System.IO.Directory]::Move($staged, $realDst)
    } finally {
        $keepStage = $false
        if ((Test-Path -LiteralPath $backup) -and -not (Test-Path -LiteralPath $realDst)) {
            try {
                [System.IO.Directory]::Move($backup, $realDst)
            } catch {
                $keepStage = $true
                Write-Err2 "無法還原舊版，備份保留在 $backup"
            }
        }
        if (-not $keepStage -and (Test-Path -LiteralPath $stage)) {
            try {
                Remove-Item -LiteralPath $stage -Recurse -Force
            } catch {
                Write-Warn2 "暫存目錄未能清除，可手動刪除：$stage"
            }
        }
    }

    $mainHash = Get-Sha256 -Path $srcSkill
    Write-Ok "  └ $skillName → $dst [SKILL.md SHA256 $($mainHash.Substring(0, 12))，共 $($srcFiles.Count) 檔]"
    Warn-IfLegacyExists -Target $Target
    return $true
}

function Install-AllForTool {
    param(
        [string]$Label,
        [string]$Target
    )
    Write-Info "安裝到 $Label ($Target) ..."
    $count = 0
    Get-ChildItem -Path $SkillsDir -Directory | ForEach-Object {
        if (Install-SkillPackage -SkillDir $_.FullName -Target $Target) {
            $count++
        } else {
            Write-Warn2 "  └ $($_.Name)：缺少 SKILL.md，略過"
        }
    }
    Write-Ok "完成：$count 個 skill 已安裝到 $Label"
}

# ---- project-scoped install -----------------------------------------
function Install-Project {
    param([string]$Root)

    if (-not $Root) { $Root = (Get-Location).Path }
    if (-not (Test-Path $Root)) { Write-Err2 "找不到目錄：$Root"; exit 1 }
    $Root = (Resolve-Path $Root).Path

    $inGit = $false
    if (Get-Command git -ErrorAction SilentlyContinue) {
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & git -C $Root rev-parse --show-toplevel 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $inGit = $true }
        $ErrorActionPreference = $prevEap
    }
    if (-not $inGit) { Write-Warn2 "$Root 不是 git repo；安裝照做，但下方的 .gitignore 提示要 git init 之後才有意義" }

    Install-AllForTool -Label 'project' -Target (Join-Path $Root '.agents\skills')

    Write-Host ''
    Write-Info '還有兩件事要手動做：'
    Write-Host ''
    Write-Host '  1. 在專案 .gitignore 放行剛裝的技能'
    Write-Host '     本 skill 自己的範本會擋掉 .agents/skills/* —— 不放行的話它會把自己藏起來：'
    Write-Host ''
    Get-ChildItem -Path $SkillsDir -Directory | ForEach-Object {
        Write-Host "       !.agents/skills/$($_.Name)/"
        Write-Host "       !.agents/skills/$($_.Name)/**"
    }
    Write-Host ''
    Write-Host '     驗證：git check-ignore --no-index -v -- .agents/skills/ai-gitignore-audit/SKILL.md'
    Write-Host '     （輸出以 ! 開頭＝已放行；無輸出＝沒被任何規則命中，也算放行）'
    Write-Host ''
    Write-Host '  2. 在專案 AGENTS.md 寫明使用時機'
    Write-Host ''
    Write-Host '       ## 專案技能'
    Write-Host '       - 要檢核或調整 .gitignore／.gitattributes，或 commit 前確認提交清單時，'
    Write-Host '         使用 .agents/skills/ai-gitignore-audit/'
    Write-Host ''
    if ($inGit) { Write-Ok "專案層安裝完成：$Root\.agents\skills\" }
}

# ---- main -----------------------------------------------------------
switch ($Mode) {
    { $_ -in @('auto', 'generic') } {
        if ($HasClaude)         { Install-AllForTool -Label 'claude'        -Target $ClaudeTarget }
        if ($HasAntigravityV2)  { Install-AllForTool -Label 'antigravity'   -Target $AntigravityTargetV2 }
        if ($HasAntigravityV1)  { Install-AllForTool -Label 'antigravity'   -Target $AntigravityTargetV1 }
        if ($NeedsAgentsTarget) { Install-AllForTool -Label 'shared'        -Target $AgentsTarget }
        if ($HasCodexLegacy)    { Install-AllForTool -Label 'codex-compat'  -Target $CodexTarget }
        if ($HasVSCodeLegacy)   { Install-AllForTool -Label 'vscode-compat' -Target $VSCodeTarget }
    }
    'claude' {
        if (-not $HasClaude) { Write-Err2 '未偵測到 ~/.claude/'; exit 1 }
        Install-AllForTool -Label 'claude' -Target $ClaudeTarget
    }
    'antigravity' {
        if (-not $HasAntigravityV1 -and -not $HasAntigravityV2) {
            Write-Err2 '未偵測到 ~/.gemini/config/ 或 ~/.gemini/antigravity/'; exit 1
        }
        if ($HasAntigravityV2) { Install-AllForTool -Label 'antigravity' -Target $AntigravityTargetV2 }
        if ($HasAntigravityV1) { Install-AllForTool -Label 'antigravity' -Target $AntigravityTargetV1 }
    }
    'codex' {
        if (-not $HasCodex) { Write-Err2 '未偵測到 ~/.codex/'; exit 1 }
        Install-AllForTool -Label 'codex' -Target $AgentsTarget
        if ($HasCodexLegacy) { Install-AllForTool -Label 'codex-compat' -Target $CodexTarget }
    }
    'vscode' {
        Install-AllForTool -Label 'vscode' -Target $VSCodeTarget
    }
    'project' {
        Install-Project -Root $ProjectPath
    }
}

Write-Host ''
Write-Ok '全部完成！'
