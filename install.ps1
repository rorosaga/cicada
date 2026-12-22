<#
.SYNOPSIS
Cicada's installer for Windows (G187): a source checkout, as install.sh is on a Mac and on Linux.

.DESCRIPTION
One idempotent script: every step checks before it acts, so it is safe to run again. It makes the Python venv
(uv sync), the memory folder as a git repository, api\.env's missing keys (never overwriting one), the launchers in
%USERPROFILE%\.cicada\bin (cicada.cmd, cicada-mcp.cmd, cicada-hook.cmd), Claude Code's MCP entry and hooks (and
Codex's, when the codex command is here), and a task that starts the backend on 127.0.0.1 when you sign in.

  .\install.ps1              install
  .\install.ps1 -DryRun      print every action, change nothing
  .\install.ps1 -NoService   no sign-in task (start the backend yourself: cicada-backend.cmd)
  .\install.ps1 -Uninstall   remove the hooks, the MCP entry, the launchers and the task (the memory stays)

Claude Code runs a hook's command in Git Bash on Windows, so the hook commands are install.sh's own, with this
checkout's Windows paths. The Cicada plugin for Claude Code does not run on Windows yet (its MCP server is a shell
script): this script registers Claude Code itself either way.

Not on Windows yet: the on-device search model's fetch (search falls back until it is fetched), the tailnet node, and
the Mac's own sources.

Overrides (default to the real places): CICADA_REPO, CICADA_MEMORY_PATH, CICADA_HOME, CICADA_PORT, CLAUDE_CLI,
CLAUDE_SETTINGS, CODEX_HOOKS, CICADA_ENV_FILE, CICADA_RECALL=off (no recall hooks).
#>
[CmdletBinding()]
param([switch]$DryRun, [switch]$Uninstall, [switch]$NoService)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3

function Pick([string]$value, [string]$fallback) { if ([string]::IsNullOrWhiteSpace($value)) { $fallback } else { $value } }

$Repo = Pick $env:CICADA_REPO $PSScriptRoot
$UserHome = Pick $env:USERPROFILE $HOME
$Memory = Pick $env:CICADA_MEMORY_PATH (Join-Path $UserHome 'cicada\memory')
$CicadaHome = Pick $env:CICADA_HOME (Join-Path $UserHome '.cicada')
$Bin = Join-Path $CicadaHome 'bin'
$Port = Pick $env:CICADA_PORT '8000'
$ClaudeCli = Pick $env:CLAUDE_CLI 'claude'
$ClaudeSettings = Pick $env:CLAUDE_SETTINGS (Join-Path $UserHome '.claude\settings.json')
$CodexHooks = Pick $env:CODEX_HOOKS (Join-Path $UserHome '.codex\hooks.json')
$ApiDir = Join-Path $Repo 'api'
$Py = Join-Path $ApiDir '.venv\Scripts\python.exe'
$Registry = Join-Path $ApiDir 'hooks\registry.py'
$EnvFile = Pick $env:CICADA_ENV_FILE (Join-Path $ApiDir '.env')
$TaskName = 'Cicada backend'
$SourceEditMatcher = 'Edit|Write|MultiEdit|NotebookEdit'
$RecallOff = ((Pick $env:CICADA_RECALL '').ToLowerInvariant() -eq 'off')

# The command a harness settings file runs: install.sh's hook_command, character for character, with this checkout's
# paths (runtime_layout.hook_command builds the same string, so the backend reads the install as current).
function Hook-Command([string]$kind, [string]$harness) { '"{0}" "{1}/api/hooks/{2}.py" --harness {3}' -f $Py, $Repo, $kind, $harness }

function Step([string]$text) { Write-Host "  -> $text" }
function Ok([string]$text) { Write-Host "  ok $text" }
function Warn([string]$text) { Write-Host "  !  $text" }
function Have([string]$name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

# Run a program, or only print it with -DryRun. $true when it exits 0.
function Run([string]$exe, [string[]]$argv) {
    if ($DryRun) { Write-Host "  [dry-run] $exe $($argv -join ' ')"; return $true }
    & $exe @argv
    return ($LASTEXITCODE -eq 0)
}

function Register-Hook([string]$settings, [string]$event, [string]$command, [string]$matcher = '') {
    $argv = @($Registry, 'install', '--settings', $settings, '--event', $event, '--command', $command)
    if ($matcher) { $argv += @('--matcher', $matcher) }
    if (Run $Py $argv) { Ok "$event hook in $settings" } else { Warn "Could not register the $event hook in $settings; fix the file and run install.ps1 again" }
}

# A launcher in %USERPROFILE%\.cicada\bin: a command script that runs this checkout's Python. Each passes its own
# arguments through (%*); none is handed a request to reread (the hooks take theirs on standard input).
function Write-Launcher([string]$name, [string]$body) {
    $path = Join-Path $Bin "$name.cmd"
    $text = "@echo off`r`nrem Cicada (install.ps1, G187): written for the checkout at $Repo.`r`nset ""CICADA_HOME=$CicadaHome""`r`nset ""PYTHONUTF8=1""`r`n$body`r`n"
    if ((Test-Path $path) -and ((Get-Content -Raw $path) -eq $text)) { return }
    Step "writing $path"
    if (-not $DryRun) { [IO.File]::WriteAllText($path, $text, [Text.UTF8Encoding]::new($false)) }
}

Write-Host "Cicada for Windows"
Write-Host "  repo:   $Repo"
Write-Host "  memory: $Memory"

# ============================================================ uninstall
if ($Uninstall) {
    if (Test-Path $Py) {
        foreach ($settings in @($ClaudeSettings, $CodexHooks)) {
            if (Test-Path $settings) { if (Run $Py @($Registry, 'uninstall', '--settings', $settings)) { Ok "Cicada's hooks removed from $settings" } }
        }
    }
    if (Have $ClaudeCli) { [void](Run $ClaudeCli @('mcp', 'remove', 'cicada', '-s', 'user')) }
    foreach ($name in @('cicada', 'cicada-mcp', 'cicada-hook', 'cicada-backend')) {
        $path = Join-Path $Bin "$name.cmd"
        if (Test-Path $path) { Step "removing $path"; if (-not $DryRun) { Remove-Item $path } }
    }
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Step "removing the task '$TaskName'"
        if (-not $DryRun) { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false }
    }
    Ok "Uninstalled. Your memory stays in $Memory."
    exit 0
}

# ============================================================ 1. tools
$missing = @()
foreach ($tool in @('uv', 'git')) { if (-not (Have $tool)) { $missing += $tool } }
if ($missing) {
    Warn "Missing: $($missing -join ', '). Install uv (https://docs.astral.sh/uv/) and Git for Windows, then run install.ps1 again."
    exit 1
}

# ============================================================ 2. venv
if (Test-Path $Py) { Ok "venv present" }
else {
    Step "Creating the venv (uv sync)"
    if (-not $DryRun) {
        Push-Location $ApiDir
        try { uv sync; if ($LASTEXITCODE -ne 0) { throw "uv sync failed" } } finally { Pop-Location }
        if (-not (Test-Path $Py)) { throw "uv sync did not make $Py" }
    }
}

# ============================================================ 3. memory folder
foreach ($sub in @('entities', 'nudges', 'clarifications', 'inbox', 'episodes', 'hubs', 'sources')) {
    $dir = Join-Path $Memory $sub
    if (-not (Test-Path $dir)) { Step "mkdir $sub"; if (-not $DryRun) { [void](New-Item -ItemType Directory -Force $dir) } }
}
if (Test-Path (Join-Path $Memory '.git')) { Ok "memory is a git repository" }
else {
    Step "git init memory + first commit"
    if (-not $DryRun) {
        git -C $Memory init -q
        # The bank's files are kept byte for byte (git_service.keep_bank_bytes): no line-end conversion.
        git -C $Memory config core.autocrlf false
        git -C $Memory -c user.useConfigOnly=true var GIT_AUTHOR_IDENT *> $null
        if ($LASTEXITCODE -ne 0) { git -C $Memory config user.name Cicada; git -C $Memory config user.email cicada@localhost }
        git -C $Memory commit -q --allow-empty -m 'Initial Cicada memory'
    }
}

# ============================================================ 4. api\.env (missing keys only)
$existing = if (Test-Path $EnvFile) { Get-Content $EnvFile } else { @() }
$wanted = [ordered]@{ 'CICADA_MEMORY_PATH' = $Memory; 'CICADA_EMBEDDING_MODE' = 'local'; 'CICADA_LITELLM_MODEL' = 'gpt-5.4-mini'; 'CICADA_LITELLM_DISAMBIGUATION_MODEL' = 'gpt-5.4-nano' }
$add = @()
foreach ($key in $wanted.Keys) { if (-not ($existing | Where-Object { $_ -match "^$key=" })) { $add += "$key=$($wanted[$key])" } }
if ($add) {
    Step "api\.env: adding $(($add | ForEach-Object { $_.Split('=')[0] }) -join ', ')"
    if (-not $DryRun) { [IO.File]::AppendAllText($EnvFile, (($add -join "`n") + "`n"), [Text.UTF8Encoding]::new($false)) }
} else { Ok "api\.env has its keys" }

# ============================================================ 5. launchers
if (-not $DryRun) { [void](New-Item -ItemType Directory -Force $Bin) }
Write-Launcher 'cicada' "set ""CICADA_CHECKOUT=$Repo""`r`nset ""PYTHONPATH=$Repo""`r`n""$Py"" -P -m api.cli %*"
Write-Launcher 'cicada-mcp' """$Py"" ""$Repo\mcp\server.py"" %*"
Write-Launcher 'cicada-hook' "set ""name=%~1""`r`nif ""%name%""==""source-edit"" set ""name=source_edit""`r`nshift`r`n""$Py"" ""$Repo\api\hooks\%name%.py"" %1 %2 %3 %4 %5 %6 %7 %8 %9"
Write-Launcher 'cicada-backend' "cd /d ""$Repo""`r`n""$Py"" -m uvicorn api.main:app --host 127.0.0.1 --port $Port %*"
Ok "launchers in $Bin (add it to your PATH to type 'cicada')"

# ============================================================ 6. Claude Code and Codex
$pluginState = if (-not $DryRun -and (Test-Path $Py)) { & $Py -B $Registry plugin --settings $ClaudeSettings 2>$null } else { '' }
if ("$pluginState" -match '^(on|broken):') { Warn "The Cicada plugin is enabled in Claude Code. It does not run on Windows yet (its MCP server is a shell script), so this script registers Claude Code itself: turn the plugin off in /plugin so no hook fires twice." }

if (Have $ClaudeCli) {
    Step "Registering 'cicada' with claude mcp add"
    [void](Run $ClaudeCli @('mcp', 'remove', 'cicada', '-s', 'user'))
    if (Run $ClaudeCli @('mcp', 'add', 'cicada', '-s', 'user', '-e', "CICADA_MEMORY_PATH=$Memory", '--', $Py, "$Repo\mcp\server.py")) { Ok "Claude Code's MCP entry" }
    else { Warn "claude mcp add failed; run install.ps1 again once Claude Code works" }
} else { Warn "No claude command here: Claude Code's MCP entry is not registered" }

foreach ($event in @('Stop', 'PreCompact', 'SessionEnd')) { Register-Hook $ClaudeSettings $event (Hook-Command 'capture' 'claude-code') }
Register-Hook $ClaudeSettings 'PostToolUse' (Hook-Command 'source_edit' 'claude-code') $SourceEditMatcher
if (-not $RecallOff) { foreach ($event in @('SessionStart', 'UserPromptSubmit', 'Interrupt', 'StopFailure', 'PostToolBatch')) { Register-Hook $ClaudeSettings $event (Hook-Command 'recall' 'claude-code') } }

if (Have 'codex') {
    foreach ($event in @('Stop', 'PreCompact', 'SessionEnd')) { Register-Hook $CodexHooks $event (Hook-Command 'capture' 'codex') }
    if (-not $RecallOff) { foreach ($event in @('SessionStart', 'UserPromptSubmit', 'Interrupt', 'PostToolUse')) { Register-Hook $CodexHooks $event (Hook-Command 'recall' 'codex') } }
}

# ============================================================ 7. the backend at sign-in
if ($NoService) { Ok "No sign-in task (-NoService): start the backend with $Bin\cicada-backend.cmd" }
elseif (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { Ok "task '$TaskName' present" }
else {
    Step "Registering the task '$TaskName' (starts the backend on 127.0.0.1:$Port when you sign in)"
    if (-not $DryRun) {
        $action = New-ScheduledTaskAction -Execute (Join-Path $Bin 'cicada-backend.cmd')
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
        [void](Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description 'Cicada: the memory backend on this computer only (127.0.0.1).')
        Start-ScheduledTask -TaskName $TaskName
    }
}

Ok "Done. Check it with: $Bin\cicada.cmd status"
