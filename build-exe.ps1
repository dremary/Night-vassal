param(
    [string]$Me3Version = 'latest',
    [switch]$SkipMe3Fetch
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot
$env:CRYPTOGRAPHY_OPENSSL_NO_LEGACY = '1'
$pythonExe = (Get-Command python.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$publishDir = Join-Path $projectRoot 'dist\Nightvassal'
$preserveDir = Join-Path $projectRoot ("build\preserved-publish-data-" + [guid]::NewGuid().ToString('N'))
$preserveItems = @('runtime', 'merchant_container\state', 'merchant_container\logs')
$hasPreservedData = $false

# PyInstaller replaces the complete onedir output. Fail early when the
# existing local build still has files locked.
$publishRoot = [System.IO.Path]::GetFullPath($publishDir).TrimEnd('\') + '\'
$runningLocalBuild = Get-Process -Name 'Nightvassal' -ErrorAction SilentlyContinue | Where-Object {
    try {
        $processPath = [System.IO.Path]::GetFullPath($_.Path)
        $processPath.StartsWith($publishRoot, [System.StringComparison]::OrdinalIgnoreCase)
    }
    catch {
        $false
    }
} | Select-Object -First 1
if ($runningLocalBuild) {
    throw "Local build is still running (PID $($runningLocalBuild.Id)). Close dist\Nightvassal\Nightvassal.exe before rebuilding."
}

# PyInstaller replaces the complete onedir output. Preserve user settings,
# backups, launch records and logs across an in-place rebuild.
foreach ($relativePath in $preserveItems) {
    $source = Join-Path $publishDir $relativePath
    if (Test-Path -LiteralPath $source) {
        $target = Join-Path $preserveDir $relativePath
        New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
        Copy-Item -LiteralPath $source -Destination $target -Recurse -Force
        $hasPreservedData = $true
    }
}

# CI and local builds share the verified official release downloader.
if ($SkipMe3Fetch) {
    & $pythonExe (Join-Path $projectRoot 'scripts\fetch_me3.py') --verify
}
else {
    & $pythonExe (Join-Path $projectRoot 'scripts\fetch_me3.py') --version $Me3Version
}
if ($LASTEXITCODE -ne 0) { throw 'me3 preparation failed; local distribution was not replaced.' }

& $pythonExe -m PyInstaller --noconfirm --clean Nightvassal.spec
$pyInstallerExitCode = $LASTEXITCODE
if ($pyInstallerExitCode -ne 0) { throw "PyInstaller failed with exit code $pyInstallerExitCode; preserved publish data remains at $preserveDir" }

$exe = Join-Path $projectRoot 'dist\Nightvassal\Nightvassal.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw "Build finished but EXE was not found: $exe; preserved publish data remains at $preserveDir" }
$contentsDir = Join-Path (Split-Path $exe) '_internal'
& $pythonExe (Join-Path $projectRoot 'scripts\collect_runtime_licenses.py') --output (Join-Path $contentsDir 'third_party\licenses')
if ($LASTEXITCODE -ne 0) { throw 'Unable to collect packaged runtime versions and license originals' }

# OpenSSL 3 uses x64-suffixed names in some Python distributions and plain
# names in others (including the current Python 3.14 runtime). Require a
# complete matching pair in the distributable instead of assuming one ABI
# naming convention or relying on developer-machine PATH/System32 copies.
$cryptoRuntimeSets = @(
    [pscustomobject]@{ Files = @('libcrypto-3-x64.dll', 'libssl-3-x64.dll') },
    [pscustomobject]@{ Files = @('libcrypto-3.dll', 'libssl-3.dll') }
)
$cryptoRuntimeSet = $cryptoRuntimeSets | Where-Object {
    $candidateSet = $_.Files
    -not ($candidateSet | Where-Object {
        -not (Test-Path -LiteralPath (Join-Path $contentsDir $_) -PathType Leaf)
    })
} | Select-Object -First 1
if (-not $cryptoRuntimeSet) {
    $expectedSets = ($cryptoRuntimeSets | ForEach-Object {
        '[' + ($_.Files -join ', ') + ']'
    }) -join ' or '
    throw "Cryptography runtime dependencies are missing from the build; expected a complete set: $expectedSets"
}

# PyInstaller may place Anaconda's older MSVC runtime in _internal. Windows
# searches that directory before PySide6's directory, which makes Qt6Core fail
# with WinError 127. Keep the newest, Qt-compatible copies there.
$pysideDir = & $pythonExe -c "import pathlib, PySide6; print(pathlib.Path(PySide6.__file__).resolve().parent)"
if ($LASTEXITCODE -ne 0) { throw 'Unable to locate the PySide6 runtime directory' }
foreach ($runtimeDll in @('MSVCP140.dll', 'MSVCP140_1.dll', 'MSVCP140_2.dll', 'MSVCP140_CODECvt_IDS.dll', 'VCRUNTIME140.dll', 'VCRUNTIME140_1.dll')) {
    $source = Join-Path $pysideDir $runtimeDll
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination $contentsDir -Force
    }
}

# Qt 6 on Windows imports the system ICU API from System32. Quarantine any
# foreign Poppler ICU reversibly; its suffixed exports make Qt6Core fail.
$quarantine = Join-Path $projectRoot 'build\foreign-runtime-quarantine'
foreach ($foreignIcu in @('icuuc.dll', 'icudt78.dll')) {
    $foreignPath = Join-Path $contentsDir $foreignIcu
    if (Test-Path -LiteralPath $foreignPath) {
        New-Item -ItemType Directory -Path $quarantine -Force | Out-Null
        Move-Item -LiteralPath $foreignPath -Destination (Join-Path $quarantine $foreignIcu) -Force
    }
}

if ($hasPreservedData) {
    foreach ($relativePath in $preserveItems) {
        $source = Join-Path $preserveDir $relativePath
        if (Test-Path -LiteralPath $source) {
            $target = Join-Path $publishDir $relativePath
            New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
            Copy-Item -LiteralPath $source -Destination $target -Recurse -Force
        }
    }
}
if ($hasPreservedData) {
    Write-Host "Recoverable pre-build data backup: $preserveDir"
}
Write-Host "Build complete: $exe"
