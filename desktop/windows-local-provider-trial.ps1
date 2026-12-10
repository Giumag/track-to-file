# Build a personal-use Windows x64 development preview locally. Do not upload it.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SpotApiCandidateZip,
    [Parameter(Mandatory=$true)][string]$PythonExe,
    [string]$BuildRoot = (Join-Path $env:LOCALAPPDATA 'TrackToFile-DeveloperTrial'),
    [switch]$CITrialSmoke
)
$ErrorActionPreference = 'Stop'
if ($CITrialSmoke.IsPresent -ne ($env:GITHUB_ACTIONS -eq 'true')) { throw 'CI trial mode is for the internal test only.' }
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 required.' }
$PythonExe = (Resolve-Path -LiteralPath $PythonExe).Path
$SpotApiCandidateZip = (Resolve-Path -LiteralPath $SpotApiCandidateZip).Path
$BuildRoot = [IO.Path]::GetFullPath($BuildRoot)
if (Test-Path -LiteralPath $BuildRoot) { throw 'Choose a new build directory; existing files are not overwritten.' }
if ((Split-Path -Leaf $PythonExe) -ine 'python.exe') { throw 'Specify the absolute path to python.exe.' }
& $PythonExe -c 'import sys, platform; assert sys.version_info[:3] == (3,14,11) and platform.machine().lower() == "amd64", "CPython 3.14.11 x64 required"'
if ($LASTEXITCODE -ne 0) { throw 'Use the tested CPython 3.14.11 x64 build interpreter.' }
& $PythonExe -m pip --version
if ($LASTEXITCODE -ne 0) { throw 'Build interpreter requires pip.' }
$null = Get-Command cosign.exe -CommandType Application -ErrorAction Stop
$lock = Join-Path $PSScriptRoot 'windows-provider-trial-lock.txt'
$lines = @(Get-Content -LiteralPath $lock)
if ($lines.Count -ne 69 -or @($lines | Where-Object { $_ -notmatch '^[a-z0-9][a-z0-9-]*==[a-zA-Z0-9.]+ --hash=sha256:[a-f0-9]{64}$' }).Count -ne 0) { throw 'Invalid provider lock.' }
$spotApi = 'spotapi==1.2.8 --hash=sha256:5671f8857a51d5d5744a890e418c9ece92484ecad84278ed032509aa6497fbb2'
if (@($lines | Where-Object { $_ -ceq $spotApi }).Count -ne 1) { throw 'Unexpected SpotAPI lock.' }
$null = New-Item -ItemType Directory -Path $BuildRoot
$candidate = (New-Item -ItemType Directory -Path (Join-Path $BuildRoot 'provider-candidate')).FullName
# Read one exact wheel member, not the other files or paths in the downloaded ZIP.
$extract = @'
import hashlib, sys, zipfile
from pathlib import Path
name = 'spotapi-1.2.8-py3-none-any.whl'
with zipfile.ZipFile(sys.argv[1]) as archive:
    members = [x for x in archive.infolist() if x.filename == name]
    if len(members) != 1 or members[0].file_size > 2 * 1024 * 1024:
        raise ValueError('Expected exactly one source-built SpotAPI wheel')
    data = archive.read(members[0])
    if hashlib.sha256(data).hexdigest() != '5671f8857a51d5d5744a890e418c9ece92484ecad84278ed032509aa6497fbb2':
        raise ValueError('SpotAPI candidate digest mismatch')
    (Path(sys.argv[2]) / name).write_bytes(data)
'@
& $PythonExe -c $extract $SpotApiCandidateZip $candidate
if ($LASTEXITCODE -ne 0) { throw 'Source-built SpotAPI wheel validation failed.' }
$downloadLock = Join-Path $BuildRoot 'download-lock.txt'
$lines | Where-Object { $_ -cne $spotApi } | Set-Content -LiteralPath $downloadLock -Encoding ascii
Copy-Item -LiteralPath $lock -Destination (Join-Path $candidate 'runtime-candidate.txt')
& $PythonExe -m pip --isolated --disable-pip-version-check download --only-binary=:all: --no-deps --require-hashes --index-url https://pypi.org/simple -r $downloadLock -d $candidate
if ($LASTEXITCODE -ne 0) { throw 'Locked provider download failed.' }
$oldEnv = @{}
foreach ($name in @('PATH','RUNNER_ARCH','pythonLocation','TTF_PYTHON','TTF_SMOKE_PROFILE','TTF_SMOKE_SCREENSHOT')) {
    $oldEnv[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
try {
    $env:RUNNER_ARCH = 'X64'
    $env:pythonLocation = Split-Path -Parent $PythonExe
    & (Join-Path $PSScriptRoot 'windows-preview.ps1') -BuildRoot (Join-Path $BuildRoot 'preview') -ProviderCandidateRoot $candidate -LocalProviderTrial -CITrialSmoke:$CITrialSmoke
} finally {
    foreach ($name in $oldEnv.Keys) { [Environment]::SetEnvironmentVariable($name, $oldEnv[$name], 'Process') }
}
$exe = Join-Path $BuildRoot 'preview/Track to File/Track to File.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Preview executable missing.' }
Write-Host "Personal development preview (not an installer or public release): $exe"
