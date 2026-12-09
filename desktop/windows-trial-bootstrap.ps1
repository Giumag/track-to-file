# Personal-use development build. Download verified portable build tools, not an installer release.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SpotApiCandidateZip,
    [string]$BuildRoot = (Join-Path $env:LOCALAPPDATA 'TrackToFile-DeveloperTrial'),
    [switch]$CITrialSmoke
)
$ErrorActionPreference = 'Stop'
if ($CITrialSmoke.IsPresent -ne ($env:GITHUB_ACTIONS -eq 'true')) { throw 'CI trial mode is for the internal test only.' }
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Native Windows x64 PowerShell required.' }
$SpotApiCandidateZip = (Resolve-Path -LiteralPath $SpotApiCandidateZip).Path
$BuildRoot = [IO.Path]::GetFullPath($BuildRoot)
if (Test-Path -LiteralPath $BuildRoot) { throw 'Choose a new build directory; existing files are not overwritten.' }
$tools = Join-Path ([IO.Path]::GetTempPath()) ('ttf-trial-tools-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $tools
$oldPath = $env:PATH
$oldProtocol = [Net.ServicePointManager]::SecurityProtocol
$oldProgress = $ProgressPreference
$ProgressPreference = 'SilentlyContinue'
function Fetch-Pinned([string]$Url, [string]$Name, [string]$SHA256) {
    $file = Join-Path $tools $Name
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $file
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $SHA256) { throw "Checksum mismatch: $Name" }
    Write-Host "Verified $Name"
    return $file
}
try {
    [Net.ServicePointManager]::SecurityProtocol = $oldProtocol -bor [Net.SecurityProtocolType]::Tls12
    # Microsoft WinGet manifest pins the exact Sigstore release binary.
    $cosign = Fetch-Pinned 'https://github.com/sigstore/cosign/releases/download/v3.1.6/cosign-windows-amd64.exe' 'cosign.exe' '0a5abb35f16b18266d6f3991cb69f8933c4449c1eafb475ae57bde554b273ddf'
    $pythonUrl = 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip'
    $pythonZip = Fetch-Pinned $pythonUrl 'python.zip' '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
    $bundle = Join-Path $tools 'python.zip.sigstore'
    Invoke-WebRequest -UseBasicParsing -Uri "$pythonUrl.sigstore" -OutFile $bundle
    & $cosign verify-blob --bundle $bundle --certificate-identity 'hugo@python.org' --certificate-oidc-issuer 'https://github.com/login/oauth' $pythonZip
    if ($LASTEXITCODE -ne 0) { throw 'CPython Sigstore verification failed.' }
    $pythonRoot = Join-Path $tools 'python'
    Expand-Archive -LiteralPath $pythonZip -DestinationPath $pythonRoot
    # PyPI's published wheel checksum is pinned independently of the JSON response.
    $pipRelease = Invoke-RestMethod -Uri 'https://pypi.org/pypi/pip/26.3/json' -UseBasicParsing
    $pipFile = @($pipRelease.urls | Where-Object { $_.filename -ceq 'pip-26.3-py3-none-any.whl' })
    $pipHash = 'f3b60b20ffaadd4415ed7957212a38ac63fa4c5fa375bd0f4a797777940fad13'
    if ($pipFile.Count -ne 1 -or $pipFile[0].digests.sha256 -cne $pipHash -or $pipFile[0].yanked -or ([uri]$pipFile[0].url).Scheme -ne 'https' -or ([uri]$pipFile[0].url).Host -ne 'files.pythonhosted.org') { throw 'Unexpected pip release metadata.' }
    $pipZip = Fetch-Pinned $pipFile[0].url 'pip.zip' $pipHash
    Expand-Archive -LiteralPath $pipZip -DestinationPath (Join-Path $pythonRoot 'pip-site')
    Set-Content -LiteralPath (Join-Path $pythonRoot 'python314._pth') -Encoding ascii -Value @('python314.zip', '.', 'pip-site')
    $pythonExe = Join-Path $pythonRoot 'python.exe'
    & $pythonExe -m pip --version
    if ($LASTEXITCODE -ne 0) { throw 'Portable pip failed.' }
    # Use the same PowerShell major version as the existing CI assembly recipe.
    $psZip = Fetch-Pinned 'https://github.com/PowerShell/PowerShell/releases/download/v7.5.13/PowerShell-7.5.13-win-x64.zip' 'powershell.zip' '120b8f0b04f3b3f6e8c351ddbe568bf596cdca15eeb2ecb7e724060051a36d65'
    $psRoot = Join-Path $tools 'powershell'
    Expand-Archive -LiteralPath $psZip -DestinationPath $psRoot
    $env:PATH = "$tools;$oldPath"
    $args = @('-NoLogo', '-NoProfile', '-NonInteractive', '-File', (Join-Path $PSScriptRoot 'windows-local-provider-trial.ps1'), '-SpotApiCandidateZip', $SpotApiCandidateZip, '-PythonExe', $pythonExe, '-BuildRoot', $BuildRoot)
    if ($CITrialSmoke) { $args += '-CITrialSmoke' }
    & (Join-Path $psRoot 'pwsh.exe') @args
    if ($LASTEXITCODE -ne 0) { throw 'Personal trial assembly failed. Keep the build directory for diagnostics.' }
    $exe = Join-Path $BuildRoot 'preview/Track to File/Track to File.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Preview executable missing.' }
    Write-Host "PASS: verified portable prerequisites and personal Windows trial: $exe"
} finally {
    $env:PATH = $oldPath
    [Net.ServicePointManager]::SecurityProtocol = $oldProtocol
    $ProgressPreference = $oldProgress
    # Only remove the unique temporary directory allocated above, never the build or user files.
    Remove-Item -LiteralPath $tools -Recurse -Force -ErrorAction SilentlyContinue
}
