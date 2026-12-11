# Install or update EG Bar on Windows from the latest GitHub release. Needs `gh` signed in (private repo).
#   powershell -ExecutionPolicy Bypass -File scripts\install.ps1 [v2.0.0]
param([string]$Tag = "")
$ErrorActionPreference = "Stop"
$Repo = "RANDOM-RESOURCES-LABS/eg-bar"
$Asset = "EG-Bar-windows-x64-setup.exe"
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw "Install the GitHub CLI (gh) and sign in first." }
$Work = Join-Path $env:TEMP ("egbar-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $Work | Out-Null
try {
    $ghArgs = @("release", "download")
    if ($Tag) { $ghArgs += $Tag }
    $ghArgs += @("--repo", $Repo, "--pattern", $Asset, "--pattern", "SHA256SUMS", "--dir", $Work)
    & gh @ghArgs
    if ($LASTEXITCODE -ne 0) { throw "Download failed." }
    $want = (Get-Content (Join-Path $Work "SHA256SUMS") | Where-Object { $_ -match " $([regex]::Escape($Asset))$" }) -split " " | Select-Object -First 1
    $have = (Get-FileHash (Join-Path $Work $Asset) -Algorithm SHA256).Hash.ToLower()
    if (-not $want -or $have -ne $want.ToLower()) { throw "Checksum does not match; nothing changed." }
    Get-Process egbar -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Process -FilePath (Join-Path $Work $Asset) -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait
    Write-Output "EG Bar installed and running."
} finally {
    Remove-Item -Recurse -Force $Work -ErrorAction SilentlyContinue
}
