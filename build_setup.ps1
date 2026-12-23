param(
    [switch]$SkipPortable
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not $SkipPortable) {
    Write-Host "=== Step 1/2: Building portable bundle ==="
    & powershell -ExecutionPolicy Bypass -File (Join-Path $Root "build_portable.ps1")
    if ($LASTEXITCODE -ne 0) {
        throw "build_portable.ps1 failed with exit code $LASTEXITCODE"
    }
}

$IsccCandidates = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)
$Iscc = $IsccCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $Iscc) {
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmd) { $Iscc = $cmd.Source }
}
if (-not $Iscc) {
    throw "Inno Setup 6 (ISCC.exe) not found."
}

$AboutPath = Join-Path $Root "assets\about.json"
$About = Get-Content -Raw -Encoding UTF8 $AboutPath | ConvertFrom-Json
$AppName = [string]$About.app_name
$AppVersion = [string]$About.version
$AppPublisher = [string]$About.author
$AppCopyright = [string]$About.copyright
$AppURL = if ($About.website) { [string]$About.website } else { "" }

if ($AppURL -and ($AppURL -notmatch '^https?://')) { $AppURL = "https://$AppURL" }

# Write defines as UTF-8 BOM include so Unicode (Lê Khiêm, ©) survives
$BuildDir = Join-Path $Root "build"
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null
function Q([string]$s) { '"' + ($s -replace '"', '""') + '"' }
$Defines = @(
    "#define AppName $(Q $AppName)",
    "#define AppVersion $(Q $AppVersion)",
    "#define AppPublisher $(Q $AppPublisher)",
    "#define AppCopyright $(Q $AppCopyright)",
    "#define AppURL $(Q $AppURL)"
) -join "`r`n"
[System.IO.File]::WriteAllText((Join-Path $BuildDir "about_defines.iss"), $Defines, [System.Text.UTF8Encoding]::new($true))

Write-Host "=== Step 2/2: Compiling Windows Setup installer ==="
$IssPath = Join-Path $Root "installer.iss"
& $Iscc $IssPath
if ($LASTEXITCODE -ne 0) {
    throw "ISCC failed with exit code $LASTEXITCODE"
}

$SetupExe = Join-Path $Root "dist\installer\LKCueDeck_Setup_$AppVersion.exe"
$SizeMB = [math]::Round(((Get-Item $SetupExe).Length / 1MB), 1)
Write-Host "SETUP DONE: $SetupExe ($SizeMB MB)"
