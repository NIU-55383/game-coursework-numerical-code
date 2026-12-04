param(
    [Parameter(Mandatory=$true)][string]$ZigPath,
    [string]$Python = 'python',
    [string]$BuildDirectory = ''
)
$ErrorActionPreference = 'Stop'
$sourceScriptRoot = $PSScriptRoot
if (-not $BuildDirectory) { $BuildDirectory = Join-Path $sourceScriptRoot '..\generated\native-build' }
$buildRoot = [IO.Path]::GetFullPath($BuildDirectory)
$compilerPath = [IO.Path]::GetFullPath($ZigPath)
if (-not (Test-Path -LiteralPath $compilerPath -PathType Leaf)) { throw 'Zig compiler was not found.' }
New-Item -ItemType Directory -Path $buildRoot -Force | Out-Null
$archive = Join-Path $buildRoot 'dds-v2.9.0.zip'
$expectedSha = '5a31e06ac9170626ac733635734f4fb67cf7aa25bc4d381b5349e4112ac014d7'
if (-not (Test-Path -LiteralPath $archive)) {
    Invoke-WebRequest -Uri 'https://codeload.github.com/dds-bridge/dds/zip/refs/tags/v2.9.0' -OutFile $archive
}
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expectedSha) {
    throw 'DDS source archive checksum mismatch.'
}
Expand-Archive -LiteralPath $archive -DestinationPath $buildRoot -Force
$sourceRoot = Join-Path $buildRoot 'dds-2.9.0\src'
& $Python (Join-Path $sourceScriptRoot 'patch_dds.py') --source $sourceRoot
if ($LASTEXITCODE -ne 0) { throw 'DDS patch failed.' }
$env:ZIG_GLOBAL_CACHE_DIR = Join-Path $buildRoot 'zig-cache'
$env:ZIG_LOCAL_CACHE_DIR = Join-Path $buildRoot 'zig-local-cache'
$nativeSources = Get-ChildItem -LiteralPath $sourceRoot -Filter '*.cpp' -File | ForEach-Object { $_.FullName }
$output = Join-Path $sourceScriptRoot 'vendor\dds_restricted.dll'
$compileArgs = @('c++','-target','x86_64-windows-gnu','-std=c++11','-O3','-DNDEBUG',
                 '-DBUILDING_EXAMPLE_DLL','-DDDS_THREADS_NONE','-DDDS_RESTRICTED',
                 '-shared','-o',$output) + $nativeSources
& $compilerPath @compileArgs
if ($LASTEXITCODE -ne 0) { throw "Native compilation failed: $LASTEXITCODE" }
Get-FileHash -LiteralPath $output -Algorithm SHA256
