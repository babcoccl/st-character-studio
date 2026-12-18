param([switch]$Dev, [switch]$Mock)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Run([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed ($LASTEXITCODE)" }
}
if ($Mock) { $env:MOCK_EXTERNAL = '1' }
if (!(Test-Path .venv\Scripts\python.exe)) {
    Run 'python' @('-m','venv','.venv')
}
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
Run $python @('-m','pip','install','-q','-r','backend/requirements.txt')
Run 'npm.cmd' @('--prefix','frontend','ci','--no-audit','--no-fund')
if ($Dev) {
    $server = Start-Process -FilePath $python -ArgumentList 'backend/serve.py' -NoNewWindow -PassThru
    try { Run 'npm.cmd' @('--prefix','frontend','run','dev') }
    finally { if (!$server.HasExited) { $server.Kill() } }
} else {
    Run 'npm.cmd' @('--prefix','frontend','run','build')
    Run $python @('backend/serve.py')
}
