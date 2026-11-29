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
    & $Python -m PyInstaller --noconfirm --onedir --windowed --noupx --name $name `
        --distpath (Join-Path $output 'dist') --workpath (Join-Path $output 'work') --specpath $output `
        --paths (Join-Path $PSScriptRoot 'engine') `
        --add-data (Join-Path $PSScriptRoot 'tracker.html:.') `
        --add-data (Join-Path $PSScriptRoot 'overlay.html:.') `
        --add-data ((Join-Path $PSScriptRoot 'engine\templates') + ':engine/templates') `
        --add-data ((Join-Path $PSScriptRoot 'engine\black_transition.mp4') + ':engine') `
        --collect-data easyocr --copy-metadata torch --copy-metadata torchvision `
        (Join-Path $PSScriptRoot 'web_tracker.py')
    if ($LASTEXITCODE) { throw "PyInstaller failed ($LASTEXITCODE)." }

    $zip = Join-Path $output 'SmashTracker-Windows-x64.zip'
    & $Python -m zipfile -c $zip $package
    if ($LASTEXITCODE) { throw "ZIP creation failed ($LASTEXITCODE)." }
    Write-Output $zip
} finally {
    Pop-Location
}
