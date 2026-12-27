param(
    [string]$GameDir = "C:\Program Files\Steam\steamapps\common\文字遊戲：第零章",
    [switch]$Uninstall
)

$OverridePath = Join-Path $GameDir "override.cfg"
$BridgePath = (Resolve-Path (Join-Path $PSScriptRoot "..\godot_mod\GameJackBridge.gd")).Path -replace '\\', '/'

if ($Uninstall) {
    if (Test-Path $OverridePath) {
        Remove-Item $OverridePath -Force
        Write-Host "Removed $OverridePath"
    } else {
        Write-Host "No override.cfg found at $OverridePath"
    }
    exit 0
}

$Content = @"
[autoload]

GameJackBridge="*$BridgePath"
"@

[System.IO.File]::WriteAllText($OverridePath, $Content, [System.Text.UTF8Encoding]::new($false))
Write-Host "Deployed GameJackBridge override to $OverridePath"
Write-Host "Target script: $BridgePath"
