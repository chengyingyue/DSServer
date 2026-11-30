<#
.SYNOPSIS
    Colorized, low-noise view of a DSServer log file.

.DESCRIPTION
    Reads the plain-text console log that start_persistent.py writes and
    colors each line by severity. The log file itself stays plain text;
    coloring happens here at display time, so other tools can still read it.

    Lines from uvicorn's access log (if any) are dimmed; our own [chat] and
    [failure] lines are the primary signal.

.EXAMPLE
    .\scripts\log-view.ps1 -Config gemini
    .\scripts\log-view.ps1 -Config gemini -Follow
    .\scripts\log-view.ps1 -Config deepseek -Tail 50 -Follow
#>
param(
    [ValidateSet('gemini', 'deepseek')]
    [string]$Config = 'gemini',

    [ValidateSet('prod', 'test')]
    [string]$Env = 'prod',

    [int]$Tail = 40,

    [switch]$Follow
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$logPath = Join-Path $root "dsserver-$Config-$Env.log"

if (-not (Test-Path $logPath)) {
    Write-Host "Log not found: $logPath" -ForegroundColor Red
    exit 1
}

function Write-Line([string]$line) {
    $color = 'Gray'
    $useBg = $false

    if ($line -match '^\[failure\]') {
        $useBg = $true
        if ($line -match 'status=429') { $color = 'Yellow' }
        elseif ($line -match 'status=5\d\d') { $color = 'Red' }
        else { $color = 'DarkYellow' }
    }
    elseif ($line -match '^\[chat\]') {
        if ($line -match 'status=2\d\d') { $color = 'Green' }
        elseif ($line -match 'status=429') { $color = 'Yellow' }
        else { $color = 'DarkYellow' }
    }
    elseif ($line -match '^INFO:') {
        $color = 'DarkGray'
    }
    elseif ($line -match 'Serving on') {
        $color = 'Cyan'
    }

    if ($useBg) {
        Write-Host $line -ForegroundColor $color -BackgroundColor 'Black'
    } else {
        Write-Host $line -ForegroundColor $color
    }
}

Write-Host "=== $logPath (Ctrl+C to stop) ===" -ForegroundColor Cyan
# The log file is UTF-8; force that encoding so non-ASCII upstream messages
# render correctly even when the console codepage is GBK.
Get-Content -Path $logPath -Tail $Tail -Encoding UTF8 | ForEach-Object { Write-Line $_ }

if ($Follow) {
    Get-Content -Path $logPath -Wait -Tail 0 -Encoding UTF8 | ForEach-Object { Write-Line $_ }
}
