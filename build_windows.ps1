param(
    [string]$Python = 'python',
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'windows-build')
)

$ErrorActionPreference = 'Stop'
$output = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $output | Out-Null
$name = 'SmashTracker'
$package = Join-Path $output "dist\$name"

Push-Location $PSScriptRoot
try {
    & $Python -m PyInstaller --noconfirm --onedir --console --noupx --name $name `
        --distpath (Join-Path $output 'dist') --workpath (Join-Path $output 'work') --specpath $output `
        --paths (Join-Path $PSScriptRoot 'engine') `
        --add-data (Join-Path $PSScriptRoot 'tracker.html:.') `
        --add-data (Join-Path $PSScriptRoot 'overlay.html:.') `
        --add-data ((Join-Path $PSScriptRoot 'engine\templates') + ':engine/templates') `
        --collect-data easyocr --copy-metadata torch --copy-metadata torchvision `
        (Join-Path $PSScriptRoot 'web_tracker.py')
    if ($LASTEXITCODE) { throw "PyInstaller failed ($LASTEXITCODE)." }

    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'engine\black_transition.mp4') -Destination $package
    @'
1. Extract the entire ZIP.
2. Start OBS and enable its WebSocket server.
3. Open SmashTracker.exe. Keep its console window open while using the tracker.
4. Connect to OBS from the page that opens, select the game scene, and start monitoring.
5. To enable replay, select it before starting monitoring and choose the OBS replay scene.
6. For an overlay, copy its URL from the tracker and use it as an OBS Browser source (640 x 120).

To use port 18765 instead, open Start on port 18765.cmd.
The public page supplies the latest interface and detection code every time you open it.
The browser may load an OCR model on first use.
'@ | Set-Content -LiteralPath (Join-Path $package 'Start Here.txt') -Encoding utf8
    @'
@echo off
"%~dp0SmashTracker.exe" --port 18765
if errorlevel 1 pause
'@ | Set-Content -LiteralPath (Join-Path $package 'Start on port 18765.cmd') -Encoding ascii
    $zip = Join-Path $output 'SmashTracker-Windows-x64.zip'
    & $Python -m zipfile -c $zip $package
    if ($LASTEXITCODE) { throw "ZIP creation failed ($LASTEXITCODE)." }
    Write-Output $zip
} finally {
    Pop-Location
}
