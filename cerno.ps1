# SPDX-License-Identifier: AGPL-3.0-or-later
# Cerno launcher for a source checkout (Windows PowerShell 5.1+ / PowerShell 7).
#   .\cerno.ps1 up        build the web UI if needed, then start on http://localhost:3000
#   .\cerno.ps1 dev       hot reload: Vite :5173 + API :8000
#   .\cerno.ps1 doctor    check the environment
#   .\cerno.ps1 <cmd>     any other `cerno` command
# No Python toolchain? `docker compose up` needs only Docker Desktop.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Fail([string]$Message) {
    Write-Host $Message -ForegroundColor Red
    exit 1
}

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

function Initialize-WebDeps {
    if (-not (Get-Command pnpm -ErrorAction SilentlyContinue) -and (Get-Command corepack -ErrorAction SilentlyContinue)) {
        corepack enable 2>$null
    }
    if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
        Fail 'pnpm is required for the web UI: install Node 22+, then run: corepack enable'
    }
    if (-not (Test-Path -LiteralPath 'node_modules')) {
        Invoke-Checked pnpm @('install', '--frozen-lockfile')
    }
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Fail "uv is required: https://docs.astral.sh/uv/getting-started/installation/`n(or run with Docker: docker compose up)"
}

$Command = if ($args.Count -gt 0) { [string]$args[0] } else { 'up' }
$Rest = if ($args.Count -gt 1) { [string[]]$args[1..($args.Count - 1)] } else { [string[]]@() }

switch ($Command) {
    'up' {
        if (-not (Test-Path -LiteralPath 'web/dist/index.html')) {
            Write-Host 'Building the web UI (first run only)...'
            Initialize-WebDeps
            Invoke-Checked pnpm @('build')
        }
        Invoke-Checked uv (@('run', 'cerno', 'up') + $Rest)
    }
    'dev' {
        Initialize-WebDeps
        Invoke-Checked uv (@('run', 'cerno', 'dev') + $Rest)
    }
    default {
        Invoke-Checked uv (@('run', 'cerno', $Command) + $Rest)
    }
}
exit $LASTEXITCODE
