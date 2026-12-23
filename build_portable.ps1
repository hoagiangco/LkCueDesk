$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    throw "Virtual environment not found at $Py"
}

$AboutPath = Join-Path $Root "assets\about.json"
$About = $null
if (Test-Path $AboutPath) {
    $About = Get-Content -Raw -Encoding UTF8 $AboutPath | ConvertFrom-Json
}
$AppName = if ($About -and $About.app_name) { [string]$About.app_name } else { "LK CueDeck" }
$AppVersion = if ($About -and $About.version) { [string]$About.version } else { "1.0.0" }
$AppAuthor = if ($About -and $About.author) { [string]$About.author } else { "LK Studio" }
$AppCopyright = if ($About -and $About.copyright) { [string]$About.copyright } else { "© 2026 LK Studio" }
$AppDesc = if ($About -and $About.description) { [string]$About.description } else { "Live event audio player" }

$VerParts = $AppVersion -split "\."
$Maj = if ($VerParts.Count -ge 1) { [int]$VerParts[0] } else { 1 }
$Min = if ($VerParts.Count -ge 2) { [int]$VerParts[1] } else { 0 }
$Pat = if ($VerParts.Count -ge 3) { [int]$VerParts[2] } else { 0 }
$Bld = if ($VerParts.Count -ge 4) { [int]$VerParts[3] } else { 0 }

$BuildDir = Join-Path $Root "build"
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null
$VerFile = Join-Path $BuildDir "version_info.txt"
$VerContent = @"
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=($Maj, $Min, $Pat, $Bld),
    prodvers=($Maj, $Min, $Pat, $Bld),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', '$($AppAuthor -replace "'", "\'")'),
          StringStruct('FileDescription', '$($AppDesc -replace "'", "\'")'),
          StringStruct('FileVersion', '$AppVersion'),
          StringStruct('InternalName', 'LKCueDeck'),
          StringStruct('LegalCopyright', '$($AppCopyright -replace "'", "\'")'),
          StringStruct('OriginalFilename', 'LKCueDeck.exe'),
          StringStruct('ProductName', '$($AppName -replace "'", "\'")'),
          StringStruct('ProductVersion', '$AppVersion')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@
[System.IO.File]::WriteAllText($VerFile, $VerContent, [System.Text.UTF8Encoding]::new($false))

$Excludes = @(
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtCharts",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtPositioning",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtWebSockets",
    "PySide6.QtWebChannel"
)

$ArgsList = @(
    "-m", "PyInstaller",
    "--onedir",
    "--windowed",
    "--noconfirm",
    "--clean",
    "--name", "LKCueDeck",
    "--paths", "src",
    "--collect-submodules", "mpv",
    "--version-file", $VerFile
)
foreach ($mod in $Excludes) {
    $ArgsList += "--exclude-module"
    $ArgsList += $mod
}
$IconPath = Join-Path $Root "assets\lk_cuedeck.ico"
if (Test-Path $IconPath) {
    $ArgsList += "--icon"
    $ArgsList += $IconPath
}
$ArgsList += "src/main.py"

& $Py (Join-Path $Root "tools\embed_about.py")
if ($LASTEXITCODE -ne 0) { throw "embed_about.py failed" }

Write-Host "Building portable $AppName v$AppVersion..."
& $Py @ArgsList
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$OutDir = Join-Path $Root "dist\LKCueDeck"
$OutBin = Join-Path $OutDir "bin"
$OutAssets = Join-Path $OutDir "assets"
New-Item -ItemType Directory -Force -Path $OutBin | Out-Null
New-Item -ItemType Directory -Force -Path $OutAssets | Out-Null

foreach ($name in @("libmpv-2.dll", "mpv-2.dll", "ffmpeg.exe")) {
    $src = Join-Path $Root "bin\$name"
    if (Test-Path $src) {
        Copy-Item -Force $src (Join-Path $OutBin $name)
        Write-Host "Copied bin\$name"
    }
}

$PlainAbout = Join-Path $OutAssets "about.json"
if (Test-Path $PlainAbout) { Remove-Item -Force $PlainAbout }
foreach ($asset in @("lk_cuedeck.ico")) {
    $src = Join-Path $Root "assets\$asset"
    if (Test-Path $src) {
        Copy-Item -Force $src (Join-Path $OutAssets $asset)
        Write-Host "Copied assets\$asset"
    }
}

# Marks this directory build as portable (keeps data/ beside LKCueDeck.exe)
Set-Content -Path (Join-Path $OutDir "portable.flag") -Value "portable" -Encoding UTF8

foreach ($sub in @("playlists", "workspaces", "cache")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $OutDir "data\$sub") | Out-Null
}

$ExePath = Join-Path $OutDir "LKCueDeck.exe"
$TotalMB = [math]::Round(((Get-ChildItem -Recurse -File $OutDir | Measure-Object -Property Length -Sum).Sum / 1MB), 1)
Write-Host "DONE: $ExePath ($TotalMB MB)"
