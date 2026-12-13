<#
.SYNOPSIS
Starts ClarityAI's PostgreSQL service and makes ragpython available in this shell.
.EXAMPLE
. .\Start-ClarityAI.ps1
#>

if ($MyInvocation.InvocationName -ne '.') {
    throw 'Run with a dot and a space: . .\Start-ClarityAI.ps1'
}

Set-Item -Path Function:ragpython -Value (& {
    param([string] $ProjectRoot)

    # Match the Ubuntu environment already configured for ClarityAI.
    $distro = 'Ubuntu'
    $python = '/home/vaidehi/.venvs/clarityai/bin/python'

    if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot 'docker-compose.yml') -PathType Leaf)) {
        throw 'Save Start-ClarityAI.ps1 in the ClarityAI project root next to docker-compose.yml.'
    }
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
        throw 'WSL was not found. Run this in Windows PowerShell.'
    }
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Docker was not found. Open Docker Desktop and check that docker is available in PowerShell.'
    }

    & wsl.exe -d $distro --cd $ProjectRoot --exec $python --version | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not run the ClarityAI Python environment in Ubuntu. PostgreSQL was not started by this script.'
    }

    & docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw 'Open Docker Desktop, wait for its engine to start, then run this script again.'
    }

    Push-Location -LiteralPath $ProjectRoot
    try {
        & docker compose up -d --wait postgres | Out-Host
        if ($LASTEXITCODE -ne 0) {
            throw 'PostgreSQL did not become ready. Check the Docker Compose output above.'
        }
    }
    finally {
        Pop-Location
    }

    # Keep the project path even if you change directories after startup.
    {
        & wsl.exe -d $distro --cd $ProjectRoot --exec $python @args
    }.GetNewClosure()
} $PSScriptRoot) -ErrorAction Stop

Write-Host 'ClarityAI is ready: PostgreSQL is healthy and ragpython is available in this shell.'
