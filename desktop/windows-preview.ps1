# Internal Windows x64 assembly experiment. Never upload the assembled binaries.
param([Parameter(Mandatory=$true)][string]$BuildRoot)
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ARCH -ne 'X64' -or $env:OS -ne 'Windows_NT') { throw 'Windows x64 runner required' }
if (Test-Path -LiteralPath $BuildRoot) { throw 'Build directory must not exist' }
$source = Split-Path $PSScriptRoot -Parent
$hostPython = Join-Path $env:pythonLocation 'python.exe'
if (-not (Test-Path -LiteralPath $hostPython -PathType Leaf)) { throw 'setup-python interpreter not found' }
$build = New-Item -ItemType Directory -Path $BuildRoot
$downloads = New-Item -ItemType Directory -Path (Join-Path $build.FullName 'downloads')
$package = Join-Path $build.FullName 'Track to File'
function Fetch-Verified($url, $name, $sha) {
    $file = Join-Path $downloads.FullName $name
    Invoke-WebRequest $url -OutFile $file
    $actual = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    if ($actual -ne $sha) { throw "Checksum mismatch: $name expected $sha actual $actual" }
    Write-Host "Verified SHA256 $name $actual"
    return $file
}
$electron = Fetch-Verified 'https://github.com/electron/electron/releases/download/v45.6.1/electron-v45.6.1-win32-x64.zip' 'electron.zip' 'e7677a96d51a3c6f4eb6b3d9fc68600f50720e31b9d9ce2f5afab1bbe091348d'
$python = Fetch-Verified 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-embeddable-amd64.zip' 'python.zip' '0ba1ee4bfcbdc3a559d27e2e9ce76d04a7839947a23f46375872c755c0d463b8'
$ffmpeg = Fetch-Verified 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip' 'ffmpeg.zip' 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
Expand-Archive -LiteralPath $electron -DestinationPath $package
Rename-Item -LiteralPath (Join-Path $package 'electron.exe') -NewName 'Track to File.exe'
$resources = Join-Path $package 'resources'
$app = New-Item -ItemType Directory -Path (Join-Path $resources 'app')
$py = Join-Path $resources 'python'
Expand-Archive -LiteralPath $python -DestinationPath $py
# _pth isolates imports from the registry, user site and PYTHONPATH.
Set-Content -LiteralPath (Join-Path $py 'python313._pth') -Encoding ascii -Value @('python313.zip', '.', 'site-packages', '../app')
& $hostPython -m pip --isolated --disable-pip-version-check install --index-url https://pypi.org/simple --require-hashes --only-binary=:all: --target (Join-Path $py 'site-packages') --report (Join-Path $build.FullName 'wheel-report.json') -r (Join-Path $source 'desktop/windows-preview-requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Wheel installation failed' }
$ff = Join-Path $resources 'ffmpeg'
Expand-Archive -LiteralPath $ffmpeg -DestinationPath (Join-Path $downloads.FullName 'ffmpeg')
$ffroot = @(Get-ChildItem (Join-Path $downloads.FullName 'ffmpeg') -Directory)
if ($ffroot.Count -ne 1) { throw 'Unexpected FFmpeg archive layout' }
New-Item -ItemType Directory -Path $ff | Out-Null
Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName 'bin/ffmpeg.exe') -Destination $ff
foreach ($notice in @('LICENSE', 'README.txt')) {
    Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName $notice) -Destination $ff
}
foreach ($file in @('app.py','audio_export.py','track_matcher.py','user_state.py','instance_lock.py','provider_environment.py','spotify_links.py','VERSION','LICENSE','THIRD_PARTY_NOTICES.md','static','templates')) {
    Copy-Item -LiteralPath (Join-Path $source $file) -Destination $app.FullName -Recurse
}
$desktop = New-Item -ItemType Directory -Path (Join-Path $app.FullName 'desktop')
foreach ($file in @('main.cjs','preload.cjs','local_menu_smoke.cjs','export_fixture.py')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $desktop.FullName
}
Set-Content -LiteralPath (Join-Path $app.FullName 'package.json') -Encoding ascii -Value '{"name":"track-to-file","productName":"Track to File","version":"0.1.0-alpha.1","main":"desktop/main.cjs","private":true}'
$env:PATH = "$ff;$env:SystemRoot\System32;$env:SystemRoot"
Remove-Item Env:TTF_PYTHON -ErrorAction SilentlyContinue
$embedded = Join-Path $py 'python.exe'
& $embedded -c 'import sys, flask, waitress, mutagen; print(sys.version); print(sys.executable)'
if ($LASTEXITCODE -ne 0) { throw 'Embedded Python import failed' }
& (Join-Path $ff 'ffmpeg.exe') -version
if ($LASTEXITCODE -ne 0) { throw 'Bundled FFmpeg failed' }
# Use the actual bundled engine and FFmpeg for all supported output formats.
& $embedded (Join-Path $source 'desktop/windows-preview-formats.py')
if ($LASTEXITCODE -ne 0) { throw 'Bundled conversion regression failed' }
$exe = Join-Path $package 'Track to File.exe'
$env:TTF_SMOKE_SCREENSHOT = Join-Path $build.FullName 'window.png'
foreach ($mode in @('window', 'local-menu')) {
    $launchArgs = @('--smoke')
    if ($mode -eq 'local-menu') { $launchArgs += '--smoke-local-menu'; $env:TTF_SMOKE_SCREENSHOT = '' }
    $stdout = Join-Path $build.FullName "$mode.log"
    $stderr = Join-Path $build.FullName "$mode-stderr.log"
    $proc = Start-Process -FilePath $exe -ArgumentList $launchArgs -WorkingDirectory $build.FullName -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru -Wait
    Get-Content -LiteralPath $stdout
    Get-Content -LiteralPath $stderr
    if ($proc.ExitCode -ne 0) { throw "Packaged smoke failed: $mode" }
    $marker = if ($mode -eq 'window') { 'PASS: real Electron window, worker EOF and temporary cleanup on window close' } else { 'PASS: native local menu accepted export drained on close; retained outputs and original hashes verified' }
    if (-not (Select-String -LiteralPath $stdout -SimpleMatch $marker -Quiet)) { throw "Missing assertion: $mode" }
}
if (-not (Test-Path -LiteralPath (Join-Path $build.FullName 'window.png'))) { throw 'Missing screenshot' }
$size = (Get-ChildItem -LiteralPath $package -Recurse -File | Measure-Object -Property Length -Sum).Sum
$componentTotal = 0
foreach ($name in @('app', 'python', 'ffmpeg')) {
    $bytes = (Get-ChildItem -LiteralPath (Join-Path $resources $name) -Recurse -File | Measure-Object -Property Length -Sum).Sum
    $componentTotal += $bytes
    Write-Host "PREVIEW_COMPONENT_BYTES $name $bytes"
}
Write-Host "PREVIEW_COMPONENT_BYTES electron_and_other $($size - $componentTotal)"
Write-Host "PREVIEW_PACKAGE_BYTES $size"
Write-Host 'PASS: assembled Windows preview (no distribution)'
