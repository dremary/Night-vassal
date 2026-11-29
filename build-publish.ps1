param(
    [string]$Me3Version = 'latest',
    [switch]$SkipMe3Fetch
)

$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$distDir = Join-Path $projectRoot 'dist\Nightvassal'
$publishRoot = Join-Path $projectRoot 'Publish'
$publishDir = Join-Path $publishRoot 'Nightvassal'
$stageDir = Join-Path $projectRoot ("build\publish-stage-" + [guid]::NewGuid().ToString('N'))

function Assert-ProjectChild {
    param([Parameter(Mandatory)][string]$Path)

    $root = [System.IO.Path]::GetFullPath($projectRoot).TrimEnd('\') + '\'
    $candidate = [System.IO.Path]::GetFullPath($Path).TrimEnd('\') + '\'
    if (-not $candidate.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to modify a path outside the project: $Path"
    }
}

Assert-ProjectChild -Path $publishRoot
Assert-ProjectChild -Path $stageDir

Set-Location -LiteralPath $projectRoot
& (Join-Path $projectRoot 'build-exe.ps1') -Me3Version $Me3Version -SkipMe3Fetch:$SkipMe3Fetch
if ($LASTEXITCODE -ne 0) {
    throw "Application build failed with exit code $LASTEXITCODE"
}
if (-not (Test-Path -LiteralPath $distDir -PathType Container)) {
    throw "Build output was not found: $distDir"
}

try {
    New-Item -ItemType Directory -Path $stageDir -Force | Out-Null
    Copy-Item -LiteralPath $distDir -Destination $stageDir -Recurse -Force
    $stagedApp = Join-Path $stageDir 'Nightvassal'

    # User data and launch state must never enter a distributable build.
    foreach ($relativePath in @(
        'runtime',
        'merchant_container\generated',
        'merchant_container\logs',
        'merchant_container\profiles',
        'merchant_container\state'
    )) {
        $path = Join-Path $stagedApp $relativePath
        if (Test-Path -LiteralPath $path) {
            Remove-Item -LiteralPath $path -Recurse -Force
        }
    }

    # Release packages intentionally contain no Markdown files.
    Get-ChildItem -LiteralPath $stagedApp -Recurse -File -Filter '*.md' |
        Remove-Item -Force

    $requiredFiles = @(
        'Nightvassal.exe',
        '_internal\merchant_container\me3\bin\me3.exe'
    )
    foreach ($relativePath in $requiredFiles) {
        $path = Join-Path $stagedApp $relativePath
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            throw "Required release file is missing: $relativePath"
        }
    }

    $markdownFiles = @(Get-ChildItem -LiteralPath $stagedApp -Recurse -File -Filter '*.md')
    if ($markdownFiles.Count -ne 0) {
        throw "Release still contains Markdown files: $($markdownFiles.FullName -join ', ')"
    }

    if (Test-Path -LiteralPath $publishRoot) {
        Remove-Item -LiteralPath $publishRoot -Recurse -Force
    }
    New-Item -ItemType Directory -Path $publishRoot -Force | Out-Null
    Move-Item -LiteralPath $stagedApp -Destination $publishDir

    $releaseFiles = @(Get-ChildItem -LiteralPath $publishDir -Recurse -File)
    $releaseBytes = ($releaseFiles | Measure-Object -Property Length -Sum).Sum
    Write-Host ("Publish complete: {0} files, {1:N1} MiB" -f $releaseFiles.Count, ($releaseBytes / 1MB))
    Write-Host "Release directory: $publishDir"
}
finally {
    if (Test-Path -LiteralPath $stageDir) {
        Remove-Item -LiteralPath $stageDir -Recurse -Force
    }
}
