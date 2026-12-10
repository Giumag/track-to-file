# Internal Windows x64 assembly experiment. Never upload the assembled binaries.
param([Parameter(Mandatory=$true)][string]$BuildRoot, [string]$AudioCandidateRoot, [string]$ProviderCandidateRoot, [switch]$LocalProviderTrial, [switch]$CITrialSmoke)
$ErrorActionPreference = 'Stop'
# The provider experiment remains internal and must use the source-built audio candidate.
if ($CITrialSmoke -and (-not $LocalProviderTrial -or $env:GITHUB_ACTIONS -ne 'true')) { throw 'Invalid CI trial smoke mode' }
if ($LocalProviderTrial -and (($env:GITHUB_ACTIONS -eq 'true' -and -not $CITrialSmoke) -or -not $ProviderCandidateRoot -or $AudioCandidateRoot)) { throw 'Local provider trial requires a personal build or internal smoke with the pinned upstream FFmpeg archive' }
if ($ProviderCandidateRoot -and -not $AudioCandidateRoot -and -not $LocalProviderTrial) { throw 'Provider preview requires verified source-built FFmpeg' }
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
# CPython 3.14+ uses Sigstore exclusively. Pin the official release archive
# and verify the bundle against the PSF's published release-manager identity.
$pythonUrl = 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip'
$python = Fetch-Verified $pythonUrl 'python.zip' '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
$signature = Join-Path $downloads.FullName 'python.zip.sigstore'
Invoke-WebRequest "$pythonUrl.sigstore" -OutFile $signature
$cosign = (Get-Command cosign.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
& $cosign verify-blob --bundle $signature --certificate-identity 'hugo@python.org' --certificate-oidc-issuer 'https://github.com/login/oauth' $python
if ($LASTEXITCODE -ne 0) { throw 'CPython Sigstore release verification failed' }
Write-Host 'PASS: CPython 3.14.11 release signature verified'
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
Set-Content -LiteralPath (Join-Path $py 'python314._pth') -Encoding ascii -Value @('python314.zip', '.', 'site-packages', '../app')
if ($ProviderCandidateRoot) {
    $providerWheel = Join-Path $ProviderCandidateRoot 'spotapi-1.2.8-py3-none-any.whl'
    if ((Get-FileHash -LiteralPath $providerWheel -Algorithm SHA256).Hash -ne '5671f8857a51d5d5744a890e418c9ece92484ecad84278ed032509aa6497fbb2') { throw 'Unexpected source-built SpotAPI wheel' }
    & $hostPython -m pip --isolated --disable-pip-version-check install --no-index --find-links $ProviderCandidateRoot --require-hashes --only-binary=:all: --target (Join-Path $py 'site-packages') --report (Join-Path $build.FullName 'wheel-report.json') -r (Join-Path $ProviderCandidateRoot 'runtime-candidate.txt')
} else {
    & $hostPython -m pip --isolated --disable-pip-version-check install --index-url https://pypi.org/simple --require-hashes --only-binary=:all: --target (Join-Path $py 'site-packages') --report (Join-Path $build.FullName 'wheel-report.json') -r (Join-Path $source 'desktop/windows-preview-requirements.txt')
}
if ($LASTEXITCODE -ne 0) { throw 'Wheel installation failed' }
$ff = Join-Path $resources 'ffmpeg'
New-Item -ItemType Directory -Path $ff | Out-Null
if ($AudioCandidateRoot) {
    # Only use the candidate built and tested earlier in this same CI job.
    $evidence = Join-Path $AudioCandidateRoot 'evidence'
    $records = @(Get-Content -LiteralPath (Join-Path $evidence 'binary-sha256.txt'))
    if ($records.Count -ne 2) { throw 'Expected FFmpeg and ffprobe checksums' }
    foreach ($program in @('ffmpeg.exe', 'ffprobe.exe')) {
        # GNU sha256sum uses a space for text mode and '*' for binary mode.
        $pattern = '^([0-9a-fA-F]{64}) [ *]' + [regex]::Escape($program) + '$'
        $record = @($records | Where-Object { $_ -cmatch $pattern })
        if ($record.Count -ne 1) { throw "Invalid checksum record: $program" }
        $expected = [regex]::Match($record[0], $pattern).Groups[1].Value
        $candidate = Join-Path $AudioCandidateRoot $program
        $actual = (Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash
        if ($actual -ne $expected) { throw "Source-built checksum mismatch: $program" }
        Copy-Item -LiteralPath $candidate -Destination $ff
        Write-Host "PREVIEW_AUDIO_SOURCE $program SHA256 $actual"
    }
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
    if ($ProviderCandidateRoot) {
        # The provider lock differs from the offline lock, including Mutagen.
        # This archive is evidence only, not a corresponding-source package.
        Set-Content -LiteralPath (Join-Path $sourceKit.FullName 'INCOMPLETE-PROVIDER-SOURCES.txt') -Encoding ascii -Value 'Internal evidence only. Exact corresponding sources and redistribution review for provider dependencies are outstanding. Do not distribute this installer.'
    } else {
        $mutagen = Fetch-Verified 'https://files.pythonhosted.org/packages/81/e6/64bc71b74eef4b68e61eb921dcf72dabd9e4ec4af1e11891bbd312ccbb77/mutagen-1.47.0.tar.gz' 'mutagen-1.47.0.tar.gz' '719fadef0a978c31b4cf3c956261b3c58b6948b32023078a2117b1de09f0fc99'
        Copy-Item -LiteralPath $mutagen -Destination $sourceKit.FullName
    }
    Copy-Item -LiteralPath $signature -Destination $sourceKit.FullName
    Copy-Item -LiteralPath (Join-Path $source 'THIRD_PARTY_NOTICES.md') -Destination $sourceKit.FullName
    Copy-Item -LiteralPath (Join-Path $build.FullName 'wheel-report.json') -Destination $sourceKit.FullName
    Copy-Item -LiteralPath (Join-Path $build.FullName 'wheel-notices.json') -Destination $sourceKit.FullName
    & git -c core.autocrlf=false -c core.eol=lf -C $source archive --format=zip "--output=$($sourceKit.FullName)/track-to-file-source.zip" HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Application source snapshot failed' }
    $commit = & git -C $source rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve source commit' }
    Set-Content -LiteralPath (Join-Path $sourceKit.FullName 'app-commit.txt') -Encoding ascii -Value $commit
    $archiveName = if ($ProviderCandidateRoot) { 'Track-to-File-provider-source-evidence.zip' } else { 'Track-to-File-alpha-corresponding-sources.zip' }
    $sourceArchive = Join-Path $build.FullName $archiveName
    Compress-Archive -Path (Join-Path $sourceKit.FullName '*') -DestinationPath $sourceArchive
    Write-Host "SOURCE_KIT_SHA256 $((Get-FileHash -LiteralPath $sourceArchive -Algorithm SHA256).Hash)"
    foreach ($notice in @('LICENSE','LICENSES.chromium.html','resources/python/LICENSE.txt')) {
        if (-not (Test-Path -LiteralPath (Join-Path $package $notice) -PathType Leaf)) { throw "Missing runtime notice: $notice" }
    }
    Write-Host "PREVIEW_FFMPEG_SOURCE signed-source-candidate"
} else {
    Expand-Archive -LiteralPath $ffmpeg -DestinationPath (Join-Path $downloads.FullName 'ffmpeg')
    $ffroot = @(Get-ChildItem (Join-Path $downloads.FullName 'ffmpeg') -Directory)
    if ($ffroot.Count -ne 1) { throw 'Unexpected FFmpeg archive layout' }
    Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName 'bin/ffmpeg.exe') -Destination $ff
    if ($LocalProviderTrial) {
        Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName 'bin/ffprobe.exe') -Destination $ff
        Write-Host 'Personal-use trial only: pinned upstream FFmpeg; do not redistribute.'
    }
    foreach ($notice in @('LICENSE', 'README.txt')) {
        Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName $notice) -Destination $ff
        Copy-Item -LiteralPath (Join-Path $ffroot[0].FullName $notice) -Destination (Join-Path $build.FullName "ffmpeg-$notice")
    }
}
foreach ($file in @('app.py','audio_export.py','track_matcher.py','user_state.py','instance_lock.py','provider_environment.py','spotify_links.py','musicbrainz_preview.py','commons_audio.py','spotdl_catalog.py','VERSION','LICENSE','THIRD_PARTY_NOTICES.md','static','templates')) {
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
& $embedded -c 'import sys, flask, waitress, mutagen; assert sys.version_info[:3] == (3, 14, 11); print(sys.version); print(sys.executable)'
if ($LASTEXITCODE -ne 0) { throw 'Embedded Python import failed' }
if ($ProviderCandidateRoot) {
    # Exercise the actual staged app modules, not the checkout's app.py.
    $testDir = New-Item -ItemType Directory -Path (Join-Path $app.FullName 'tests')
    $contract = Join-Path $testDir.FullName 'spotdl_runtime_m2.py'
    Copy-Item -LiteralPath (Join-Path $source 'tests/spotdl_runtime_m2.py') -Destination $contract
    & $embedded $contract 2>&1 | Tee-Object -FilePath (Join-Path $build.FullName 'provider-contract.log')
    if ($LASTEXITCODE -ne 0) { throw 'Embedded provider contract failed' }
    Write-Host 'PASS: source-built spotDL runtime in the actual embedded Windows package (offline contract)'
    & $embedded $contract --audio-contract 2>&1 | Tee-Object -FilePath (Join-Path $build.FullName 'provider-audio-contract.log')
    if ($LASTEXITCODE -ne 0) { throw 'Embedded spotDL audio contract failed' }
    & $embedded $contract --audio-contract --webm-fixture 2>&1 | Tee-Object -FilePath (Join-Path $build.FullName 'provider-webm-contract.log')
    if ($LASTEXITCODE -ne 0) { throw 'Embedded spotDL WebM contract failed' }
}
& (Join-Path $ff 'ffmpeg.exe') -version
if ($LASTEXITCODE -ne 0) { throw 'Bundled FFmpeg failed' }
if ($AudioCandidateRoot -or $LocalProviderTrial) {
    & (Join-Path $ff 'ffprobe.exe') -version
    if ($LASTEXITCODE -ne 0) { throw 'Bundled ffprobe failed' }
}
# Use the actual bundled engine and FFmpeg for all supported output formats.
& $embedded (Join-Path $source 'desktop/windows-preview-formats.py')
if ($LASTEXITCODE -ne 0) { throw 'Bundled conversion regression failed' }
$exe = Join-Path $package 'Track to File.exe'
$env:TTF_SMOKE_SCREENSHOT = Join-Path $build.FullName 'window.png'
foreach ($mode in @('window', 'local-menu', 'unified')) {
    $launchArgs = @('--smoke')
    if ($mode -eq 'local-menu') { $launchArgs += '--smoke-local-menu'; $env:TTF_SMOKE_SCREENSHOT = Join-Path $build.FullName 'local-window.png' }
    if ($mode -eq 'unified') {
        $launchArgs += '--smoke-persistent-profile'
        $env:TTF_SMOKE_PROFILE = (New-Item -ItemType Directory -Path (Join-Path $build.FullName 'unified-smoke-profile')).FullName
        Remove-Item Env:TTF_SMOKE_SCREENSHOT -ErrorAction SilentlyContinue
    }
    $stdout = Join-Path $build.FullName "$mode.log"
    $stderr = Join-Path $build.FullName "$mode-stderr.log"
    $proc = Start-Process -FilePath $exe -ArgumentList $launchArgs -WorkingDirectory $build.FullName -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru -Wait
    Get-Content -LiteralPath $stdout
    Get-Content -LiteralPath $stderr
    if ($proc.ExitCode -ne 0) { throw "Packaged smoke failed: $mode" }
    $marker = if ($mode -eq 'window') { 'PASS: real Electron window, worker EOF and temporary cleanup on window close' } else { 'PASS: native local menu accepted export drained on close; retained outputs and original hashes verified' }
    if ($mode -eq 'unified') {
        $marker = 'PASS: worker uses persistent test profile'
        Remove-Item Env:TTF_SMOKE_PROFILE -ErrorAction SilentlyContinue
    }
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
