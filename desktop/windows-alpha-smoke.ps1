# Build, install, exercise and uninstall the already verified internal preview.
param([Parameter(Mandatory=$true)][string]$BuildRoot, [switch]$ProviderCandidate)
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ARCH -ne 'X64' -or $env:OS -ne 'Windows_NT') { throw 'Windows x64 runner required' }
$package = Join-Path $BuildRoot 'Track to File'
# Keep the internal provider experiment separate from offline release-candidate evidence.
$providerContract = 'resources/app/tests/spotdl_runtime_m2.py'
$hasProvider = Test-Path -LiteralPath (Join-Path $package $providerContract) -PathType Leaf
if ($ProviderCandidate.IsPresent -ne $hasProvider -or
    $hasProvider -ne (Test-Path -LiteralPath (Join-Path $package 'resources/python/site-packages/spotdl/__init__.py') -PathType Leaf)) { throw 'Provider candidate mode does not match staged package' }
$installerDir = Join-Path $BuildRoot 'installer'
$install = Join-Path $BuildRoot 'installed alpha'
if ((Test-Path -LiteralPath $install) -or (Test-Path -LiteralPath $installerDir)) { throw 'Disposable directories must not exist' }
$compiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) { throw 'Runner Inno Setup 6 compiler not found' }
Write-Host "INSTALLER_COMPILER $((Get-Item -LiteralPath $compiler).VersionInfo.FileVersion)"
Write-Host "INSTALLER_COMPILER_SHA256 $((Get-FileHash -LiteralPath $compiler -Algorithm SHA256).Hash)"
New-Item -ItemType Directory -Path $installerDir | Out-Null
& $compiler "/DPackageDir=$package" "/DInstallerDir=$installerDir" (Join-Path $PSScriptRoot 'windows-alpha.iss')
if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed' }
$setup = Join-Path $installerDir 'Track-to-File-0.1.0-alpha.1-windows-x64.exe'
Write-Host "INSTALLER_BYTES $((Get-Item -LiteralPath $setup).Length)"
$testedHash = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash
Write-Host "INSTALLER_SHA256 $testedHash"
$log = Join-Path $BuildRoot 'install.log'
$p = Start-Process -FilePath $setup -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/DIR="{0}"' -f $install),('/LOG="{0}"' -f $log)) -PassThru -Wait
if ($p.ExitCode -ne 0) { throw "Installer exit $($p.ExitCode)" }
$exe = Join-Path $install 'Track to File.exe'
foreach ($file in @('Track to File.exe','resources/ffmpeg/ffmpeg.exe','resources/python/python.exe')) {
    if ((Get-FileHash -LiteralPath (Join-Path $install $file)).Hash -ne (Get-FileHash -LiteralPath (Join-Path $package $file)).Hash) { throw "Installed file mismatch: $file" }
}
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
Remove-Item Env:TTF_PYTHON -ErrorAction SilentlyContinue
if ($ProviderCandidate) {
    $embedded = Join-Path $install 'resources/python/python.exe'
    $contract = Join-Path $install $providerContract
    if ((Get-FileHash -LiteralPath $contract).Hash -ne (Get-FileHash -LiteralPath (Join-Path $package $providerContract)).Hash) { throw 'Installed provider test mismatch' }
    if ((Get-FileHash -LiteralPath (Join-Path $install 'resources/ffmpeg/ffprobe.exe')).Hash -ne (Get-FileHash -LiteralPath (Join-Path $package 'resources/ffmpeg/ffprobe.exe')).Hash) { throw 'Installed ffprobe mismatch' }
    # Check every installed provider/runtime file, not just python.exe.
    $runtimeRoot = Join-Path $package 'resources/python'
    foreach ($file in (Get-ChildItem -LiteralPath $runtimeRoot -Recurse -File)) {
        $relative = [IO.Path]::GetRelativePath($package, $file.FullName)
        $installedFile = Join-Path $install $relative
        if (-not (Test-Path -LiteralPath $installedFile -PathType Leaf) -or
            (Get-FileHash -LiteralPath $installedFile).Hash -ne (Get-FileHash -LiteralPath $file.FullName).Hash) { throw "Installed provider runtime mismatch: $relative" }
    }
    $env:PATH = "$(Join-Path $install 'resources/ffmpeg');$env:SystemRoot\System32;$env:SystemRoot"
    try {
        & $embedded $contract 2>&1 | Tee-Object -FilePath (Join-Path $BuildRoot 'installed-provider-contract.log')
        if ($LASTEXITCODE -ne 0) { throw 'Installed provider catalog contract failed' }
        & $embedded $contract --audio-contract 2>&1 | Tee-Object -FilePath (Join-Path $BuildRoot 'installed-provider-audio-contract.log')
        if ($LASTEXITCODE -ne 0) { throw 'Installed provider audio contract failed' }
        & $embedded $contract --audio-contract --webm-fixture 2>&1 | Tee-Object -FilePath (Join-Path $BuildRoot 'installed-provider-webm-contract.log')
        if ($LASTEXITCODE -ne 0) { throw 'Installed provider WebM contract failed' }
        Write-Host 'PASS: installed source-built spotDL and actual audio pipeline (synthetic loopback fixture)'
    } finally { $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot" }
}
$env:TTF_SMOKE_SCREENSHOT = Join-Path $BuildRoot 'installed-window.png'
$stdout = Join-Path $BuildRoot 'installed-window.log'
$stderr = Join-Path $BuildRoot 'installed-window-stderr.log'
$p = Start-Process -FilePath $exe -ArgumentList @('--smoke','--smoke-local-menu') -WorkingDirectory $BuildRoot -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru -Wait
Get-Content -LiteralPath $stdout
Get-Content -LiteralPath $stderr
if ($p.ExitCode -ne 0 -or -not (Select-String -LiteralPath $stdout -SimpleMatch 'PASS: native local menu accepted export drained on close; retained outputs and original hashes verified' -Quiet)) { throw 'Installed local export smoke failed' }
if (-not (Test-Path -LiteralPath $env:TTF_SMOKE_SCREENSHOT)) { throw 'Missing installed screenshot' }
# Uninstall must preserve files that were not installed by Setup.
$sentinel = Join-Path $install 'user-owned-sentinel.txt'
Set-Content -LiteralPath $sentinel -Value 'preserve' -Encoding ascii
$uninstallLog = Join-Path $BuildRoot 'uninstall.log'
$p = Start-Process -FilePath (Join-Path $install 'unins000.exe') -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/LOG="{0}"' -f $uninstallLog)) -PassThru -Wait
if ($p.ExitCode -ne 0) { throw "Uninstaller exit $($p.ExitCode)" }
if ((Test-Path -LiteralPath $exe) -or (Get-Content -LiteralPath $sentinel -Raw).Trim() -ne 'preserve') { throw 'Uninstall failed or removed user-owned file' }
# Only emit a release-candidate manifest after installation and uninstall succeed.
if ((Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash -ne $testedHash) { throw 'Tested installer changed during smoke' }
if ($ProviderCandidate) {
    if ((Test-Path -LiteralPath (Join-Path $install $providerContract)) -or
        (Test-Path -LiteralPath (Join-Path $install 'resources/python/site-packages/spotdl/__init__.py'))) { throw 'Provider runtime not uninstalled' }
    # The internal provider package is not cleared for redistribution. Do not
    # produce an alpha-SHA256SUMS.txt or publish the installer as an artifact.
    Write-Host 'PASS: internal Windows provider installer, installed runtime/audio and uninstall preserving unowned file (no distribution)'
    return
}
$sourceArchive = Join-Path $BuildRoot 'Track-to-File-alpha-corresponding-sources.zip'
$sourceHash = (Get-FileHash -LiteralPath $sourceArchive -Algorithm SHA256).Hash
Set-Content -LiteralPath (Join-Path $BuildRoot 'alpha-SHA256SUMS.txt') -Encoding ascii -Value @(
    "$($testedHash.ToLowerInvariant())  installer/$(Split-Path $setup -Leaf)",
    "$($sourceHash.ToLowerInvariant())  $(Split-Path $sourceArchive -Leaf)"
)
Write-Host 'PASS: internal Windows installer, installed local conversion and uninstall preserving unowned file (no distribution)'
