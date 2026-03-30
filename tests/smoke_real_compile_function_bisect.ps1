$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$workDir = Join-Path $repoRoot ".test_tmp\\real_compile_bisect_smoke"
New-Item -ItemType Directory -Force -Path $workDir | Out-Null

$sourcePath = Join-Path $workDir "sample.cs"
@'
void Alpha()
{
    giAlpha();
    return;
}

void Beta()
{
    giBeta();
    return;
}

void Gamma()
{
    giGamma();
    return;
}

void Delta()
{
    giDelta();
    return;
}
'@ | Set-Content -Path $sourcePath -Encoding UTF8

$outDir = Join-Path $workDir "out"
if (Test-Path $outDir) {
    Remove-Item $outDir -Recurse -Force
}

python .\tools\real_compile_function_bisect.py --source-file $sourcePath --out-dir $outDir --skip-verify

$metadataPath = Join-Path $outDir "metadata.json"
if (!(Test-Path $metadataPath)) {
    throw "metadata.json not found"
}

$metadata = Get-Content $metadataPath -Raw | ConvertFrom-Json
if ($metadata.function_count -ne 4) {
    throw "expected 4 functions in metadata"
}
if ($metadata.active_function_count -ne 4) {
    throw "expected 4 active functions in metadata"
}

$firstPath = Join-Path $outDir "source\\sample_first_half.cs"
$secondPath = Join-Path $outDir "source\\sample_second_half.cs"
if (!(Test-Path $firstPath) -or !(Test-Path $secondPath)) {
    throw "expected first_half and second_half source files"
}

$firstText = Get-Content $firstPath -Raw
$secondText = Get-Content $secondPath -Raw
if ($firstText -notmatch "void Alpha\(\)") {
    throw "expected Alpha in first_half"
}
if ($firstText -notmatch "void Gamma\(\)\s*\{\s*return;") {
    throw "expected Gamma stub in first_half"
}
if ($secondText -notmatch "void Gamma\(\)") {
    throw "expected Gamma in second_half"
}
if ($secondText -notmatch "void Alpha\(\)\s*\{\s*return;") {
    throw "expected Alpha stub in second_half"
}

$keepOutDir = Join-Path $workDir "out_keep"
if (Test-Path $keepOutDir) {
    Remove-Item $keepOutDir -Recurse -Force
}

python .\tools\real_compile_function_bisect.py --source-file $sourcePath --out-dir $keepOutDir --skip-verify --keep-function Alpha --keep-function Gamma

$keepMetadataPath = Join-Path $keepOutDir "metadata.json"
if (!(Test-Path $keepMetadataPath)) {
    throw "keep-mode metadata.json not found"
}
$keepMetadata = Get-Content $keepMetadataPath -Raw | ConvertFrom-Json
if ($keepMetadata.selected_keep_functions.Count -ne 2) {
    throw "expected 2 selected keep functions in keep-mode metadata"
}
$keepPath = Join-Path $keepOutDir "source\\sample_keep_selected.cs"
if (!(Test-Path $keepPath)) {
    throw "expected keep-mode source file"
}
$keepText = Get-Content $keepPath -Raw
if ($keepText -notmatch "void Alpha\(\)") {
    throw "expected Alpha in keep-mode output"
}
if ($keepText -notmatch "void Beta\(\)\s*\{\s*return;") {
    throw "expected Beta stub in keep-mode output"
}
if ($keepText -notmatch "void Gamma\(\)") {
    throw "expected Gamma in keep-mode output"
}
if ($keepText -notmatch "void Delta\(\)\s*\{\s*return;") {
    throw "expected Delta stub in keep-mode output"
}

Write-Output "OK real compile function bisect smoke passed"
