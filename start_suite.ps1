param(
    [int]$SpectatorPort = 8782,
    [int]$GatewayPort = 8783,
    [string]$GameWsUri = "ws://127.0.0.1:8769",
    [string]$RecordJsonl = "",
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$modDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPy = Join-Path $modDir "..\gamejack-protocol\.venv\Scripts\python.exe"
if (Test-Path $venvPy) {
    $py = (Resolve-Path $venvPy).Path
} else {
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pyCmd) {
        throw "Python executable not found. Install Python 3.10+ or create ..\gamejack-protocol\.venv."
    }
    $py = $pyCmd.Source
}

$gw = Join-Path $modDir "..\gamejack-protocol\mcp_http_gateway.py"
$spec = Join-Path $modDir "wordgame_spectator_web.py"
if (-not (Test-Path $gw)) {
    throw "mcp_http_gateway.py not found at $gw. Clone gamejack-protocol next to wordgame-gj-mod."
}

$specUrl = "http://127.0.0.1:$SpectatorPort"
$thoughtUrl = "$specUrl/thought"
$dirUrl = "$specUrl/directives"

$tokenFile = Join-Path $modDir "mcp_token.txt"
$specArgs = @($spec, "--sample", "--port", "$SpectatorPort", "--uri", "$GameWsUri", "--mcp-url", "http://127.0.0.1:$GatewayPort/mcp", "--token-file", $tokenFile)
if ($RecordJsonl -ne "") {
    $specArgs += @("--record-jsonl", $RecordJsonl)
}

Write-Host "Starting WordGame Spectator Web on $specUrl..." -ForegroundColor Cyan
Start-Process -FilePath $py -ArgumentList $specArgs -WorkingDirectory $modDir

Start-Sleep -Milliseconds 800
if (-not $NoBrowser) {
    Start-Process $specUrl
}

Write-Host "Starting GameJack MCP HTTP Gateway on http://127.0.0.1:$GatewayPort/mcp -> $GameWsUri" -ForegroundColor Green
Write-Host "Auth token file: $(Join-Path $modDir 'mcp_token.txt')" -ForegroundColor DarkGray
& $py $gw `
    --host 127.0.0.1 `
    --port $GatewayPort `
    --uri $GameWsUri `
    --token-file (Join-Path $modDir "mcp_token.txt") `
    --log-file (Join-Path $modDir "mcp_gateway.log") `
    --spectator-thought-url $thoughtUrl `
    --spectator-directives-url $dirUrl
