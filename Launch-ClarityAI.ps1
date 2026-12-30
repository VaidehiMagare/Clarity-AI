# Windows PowerShell 5.1 or PowerShell 7. Run from the ClarityAI repository.
[CmdletBinding()]
param(
    [switch]$NoBrowser,
    [ValidateSet('Launch', 'Backend', 'Frontend')]
    [string]$Service = 'Launch'
)
$ErrorActionPreference = 'Stop'
$api = 'http://127.0.0.1:8000'
$web = 'http://127.0.0.1:3000'

function Test-ClarityHealth([string]$Url) {
    try {
        $info = Invoke-RestMethod -Uri $Url -Method Get -TimeoutSec 5 -MaximumRedirection 0
        return ($info.status -eq 'ok' -and $info.service -eq 'ClarityAI')
    } catch { return $false }
}

function Test-ClarityListener([int]$Port) {
    $socket = New-Object System.Net.Sockets.TcpClient
    try {
        $task = $socket.ConnectAsync('127.0.0.1', $Port)
        return ($task.Wait(1200) -and $socket.Connected)
    } catch { return $false }
    finally { $socket.Dispose() }
}

function Start-ClarityService([string]$Name, [int]$Port, [string]$Health) {
    if (Test-ClarityHealth $Health) {
        Write-Host "$Name already responds on port $Port."
        return
    }
    if (Test-ClarityListener $Port) {
        throw "Port $Port is occupied but the ClarityAI health check failed. Check the existing server and retry. No process was stopped."
    }
    $shell = if ($PSVersionTable.PSEdition -eq 'Core') { 'pwsh.exe' } else { 'powershell.exe' }
    $arguments = @('-NoProfile', '-NoExit', '-File', ('"' + $PSCommandPath + '"'), '-Service', $Name)
    Write-Host "Starting $Name on port $Port..."
    $child = Start-Process -FilePath (Join-Path $PSHOME $shell) -WorkingDirectory $PSScriptRoot -ArgumentList $arguments -PassThru
    $deadline = [DateTime]::UtcNow.AddSeconds(100)
    do {
        Start-Sleep -Seconds 2
        if (Test-ClarityHealth $Health) { return }
        if ($child.HasExited) { break }
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "$Name did not become ready. Check its terminal for errors."
}

Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Service -eq 'Frontend') {
        Set-Location -LiteralPath (Join-Path $PSScriptRoot 'frontend')
        npm.cmd run dev '--' '--port' 3000
        return
    }
    if ($Service -eq 'Backend') {
        . .\Start-ClarityAI.ps1
        ragpython -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
        return
    }

    foreach ($file in @('.env','Start-ClarityAI.ps1','frontend/package.json','frontend/node_modules/next/package.json')) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            throw "Missing $file. Complete the README setup before launching."
        }
    }
    Get-Command npm.cmd -ErrorAction Stop | Out-Null
    . .\Start-ClarityAI.ps1
    if (Test-Path -LiteralPath 'scripts/check_handover.py' -PathType Leaf) {
        ragpython -m scripts.check_handover --database
    } else {
        Write-Host 'Checking database connectivity using Alembic...'
        ragpython -m alembic current
    }
    if ($LASTEXITCODE -ne 0) { throw 'Database check failed. Check the output above.' }
    Start-ClarityService 'Backend' 8000 "$api/health"
    Start-ClarityService 'Frontend' 3000 "$web/api/health"
    $page = Invoke-WebRequest -Uri "$web/" -UseBasicParsing -TimeoutSec 45 -MaximumRedirection 0
    if ($page.StatusCode -ne 200 -or $page.Content -notmatch 'ClarityAI') {
        throw 'Frontend homepage verification failed.'
    }
    Write-Host "ClarityAI ready at $web" -ForegroundColor Green
    if (-not $NoBrowser) { Start-Process -FilePath $web }
} finally {
    Pop-Location
}
