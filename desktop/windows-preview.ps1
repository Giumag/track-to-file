# Internal Windows x64 assembly experiment. Never upload the assembled binaries.
param([Parameter(Mandatory=$true)][string]$BuildRoot, [string]$AudioCandidateRoot)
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
# Use the signed artifact linked from the CPython release page, not the distinct
# embeddable-amd64 archive tested in CI #39/#40.
$pythonUrl = 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip'
$python = Fetch-Verified $pythonUrl 'python.zip' '9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38'
$fingerprint = '7ED10B6531D7C8E1BC296021FC624643487034E5'
$signature = Join-Path $downloads.FullName 'python.zip.asc'
$key = Join-Path $downloads.FullName 'python-release-key.asc'
Invoke-WebRequest "$pythonUrl.asc" -OutFile $signature
Invoke-WebRequest 'https://keybase.io/stevedower/pgp_keys.asc?fingerprint=7ed10b6531d7c8e1bc296021fc624643487034e5' -OutFile $key
$gpg = (Get-Command gpg.exe -CommandType Application | Select-Object -First 1).Source
New-Item -ItemType Directory -Path (Join-Path $downloads.FullName 'gnupg') | Out-Null
# Git for Windows GnuPG can use MSYS paths. Relative paths also work with native GnuPG.
Push-Location -LiteralPath $downloads.FullName
try {
    $gpgOptions = @('--no-options', '--homedir', './gnupg', '--batch', '--no-auto-key-retrieve')
    & $gpg @gpgOptions --import ./python-release-key.asc
    if ($LASTEXITCODE -ne 0) { throw 'CPython release key import failed' }
    $status = @(& $gpg @gpgOptions --status-fd 1 --verify ./python.zip.asc ./python.zip)
    $verifyExit = $LASTEXITCODE
} finally { Pop-Location }
$status | Write-Host
$valid = @($status | Where-Object { $_ -match '^\[GNUPG:\] VALIDSIG ' })
$bad = @($status | Where-Object { $_ -match '^\[GNUPG:\] (BADSIG|ERRSIG|EXPSIG|EXPKEYSIG|REVKEYSIG|KEYEXPIRED|SIGEXPIRED|KEYREVOKED|NO_PUBKEY)\b' })
if ($verifyExit -ne 0 -or $valid.Count -ne 1 -or $bad.Count -ne 0) { throw 'CPython release signature verification failed' }
$fields = $valid[0] -split '\s+'
# GnuPG VALIDSIG ends with the primary-key fingerprint when a subkey signed.
if ($fields.Count -lt 12 -or $fields[-1] -cne $fingerprint) { throw 'Unexpected CPython primary signing key' }
Write-Host "PASS: CPython release signature verified against $fingerprint"
if (-not $AudioCandidateRoot) {
    $ffmpeg = Fetch-Verified 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip' 'ffmpeg.zip' 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
}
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
New-Item -ItemType Directory -Path $ff | Out-Null
if ($AudioCandidateRoot) {
    # Only use the candidate built and tested earlier in this same CI job.
    $candidate = Join-Path $AudioCandidateRoot 'ffmpeg.exe'
    $evidence = Join-Path $AudioCandidateRoot 'evidence'
    $record = (Get-Content -LiteralPath (Join-Path $evidence 'binary-sha256.txt') -Raw).Trim()
    if ($record -notmatch '^([0-9a-fA-F]{64})\s+.+$') { throw 'Invalid candidate checksum record' }
    $expected = $Matches[1]
    $actual = (Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash
    if ($actual -ne $expected) { throw 'Source-built FFmpeg checksum mismatch' }
    Copy-Item -LiteralPath $candidate -Destination $ff
    foreach ($notice in @('COPYING.LGPLv2.1', 'COPYING.LGPLv3', 'LICENSE.md')) {
        Copy-Item -LiteralPath (Join-Path $evidence $notice) -Destination $ff
    }
    Copy-Item -LiteralPath (Join-Path $evidence 'licenses') -Destination $ff -Recurse
    Copy-Item -LiteralPath (Join-Path $evidence 'ffmpeg-license.txt') -Destination $ff
    # Verify actual installed notices, including legacy wheels without License-File metadata.
    & $hostPython (Join-Path $PSScriptRoot 'windows-wheel-notices.py') (Join-Path $py 'site-packages') (Join-Path $build.FullName 'wheel-report.json') (Join-Path $build.FullName 'wheel-notices.json')
    if ($LASTEXITCODE -ne 0) { throw 'Installed wheel license notice check failed' }
    # Retain exact audio sources plus the GPL-covered Mutagen source separately.
    $sourceKit = New-Item -ItemType Directory -Path (Join-Path $build.FullName 'source-kit')
    Copy-Item -LiteralPath (Join-Path $AudioCandidateRoot 'sources') -Destination (Join-Path $sourceKit.FullName 'audio') -Recurse
    foreach ($name in @('config.log','config.h','toolchain.txt','binary-sha256.txt','ffmpeg-license.txt','licenses','COPYING.LGPLv2.1','COPYING.LGPLv3','LICENSE.md')) {
        Copy-Item -LiteralPath (Join-Path $evidence $name) -Destination (Join-Path $sourceKit.FullName 'audio') -Recurse
    }
    $mutagen = Fetch-Verified 'https://files.pythonhosted.org/packages/81/e6/64bc71b74eef4b68e61eb921dcf72dabd9e4ec4af1e11891bbd312ccbb77/mutagen-1.47.0.tar.gz' 'mutagen-1.47.0.tar.gz' '719fadef0a978c31b4cf3c956261b3c58b6948b32023078a2117b1de09f0fc99'
    Copy-Item -LiteralPath $mutagen -Destination $sourceKit.FullName
    Copy-Item -LiteralPath (Join-Path $source 'THIRD_PARTY_NOTICES.md') -Destination $sourceKit.FullName
    Copy-Item -LiteralPath (Join-Path $build.FullName 'wheel-report.json') -Destination $sourceKit.FullName
    Copy-Item -LiteralPath (Join-Path $build.FullName 'wheel-notices.json') -Destination $sourceKit.FullName
    & git -c core.autocrlf=false -c core.eol=lf -C $source archive --format=zip "--output=$($sourceKit.FullName)/track-to-file-source.zip" HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Application source snapshot failed' }
    $commit = & git -C $source rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve source commit' }
    Set-Content -LiteralPath (Join-Path $sourceKit.FullName 'app-commit.txt') -Encoding ascii -Value $commit
    $sourceArchive = Join-Path $build.FullName 'Track-to-File-alpha-corresponding-sources.zip'
    Compress-Archive -Path (Join-Path $sourceKit.FullName '*') -DestinationPath $sourceArchive
    Write-Host "SOURCE_KIT_SHA256 $((Get-FileHash -LiteralPath $sourceArchive -Algorithm SHA256).Hash)"
    foreach ($notice in @('LICENSE','LICENSES.chromium.html','resources/python/LICENSE.txt')) {
        if (-not (Test-Path -LiteralPath (Join-Path $package $notice) -PathType Leaf)) { throw "Missing runtime notice: $notice" }
    }
    Write-Host "PREVIEW_FFMPEG_SOURCE signed-source-candidate SHA256 $actual"
} else {
    Expand-Archive -LiteralPath $ffmpeg -DestinationPath (Join-Path $downloads.FullName 'ffmpeg')
    $ffroot = @(Get-ChildItem (Join-Path $downloads.FullName 'ffmpeg') -Directory)
    if ($ffroot.Count -ne 1) { throw 'Unexpected FFmpeg archive layout' }
    Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName 'bin/ffmpeg.exe') -Destination $ff
    foreach ($notice in @('LICENSE', 'README.txt')) {
        Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName $notice) -Destination $ff
        Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName $notice) -Destination (Join-Path $build.FullName "ffmpeg-$notice")
    }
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
    if ($mode -eq 'local-menu') { $launchArgs += '--smoke-local-menu'; $env:TTF_SMOKE_SCREENSHOT = Join-Path $build.FullName 'local-window.png' }
    $stdout = Join-Path $build.FullName "$mode.log"
    $stderr = Join-Path $build.FullName "$mode-stderr.log"
    $proc = Start-Process -FilePath $exe -ArgumentList $launchArgs -WorkingDirectory $build.FullName -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru -Wait
    Get-Content -LiteralPath $stdout
    Get-Content -LiteralPath $stderr
    if ($proc.ExitCode -ne 0) { throw "Packaged smoke failed: $mode" }
    $marker = if ($mode -eq 'window') { 'PASS: real Electron window, worker EOF and temporary cleanup on window close' } else { 'PASS: native local menu accepted export drained on close; retained outputs and original hashes verified' }
    if (-not (Select-String -LiteralPath $stdout -SimpleMatch $marker -Quiet)) { throw "Missing assertion: $mode" }
}
foreach ($shot in @('window.png', 'local-window.png')) {
    if (-not (Test-Path -LiteralPath (Join-Path $build.FullName $shot))) { throw "Missing screenshot: $shot" }
}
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
