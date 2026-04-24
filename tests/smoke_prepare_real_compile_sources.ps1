$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$workDir = Join-Path $repoRoot ".test_tmp\prepare_real_compile_sources_smoke"
$sourceDir = Join-Path $workDir "source"
$outDir = Join-Path $workDir "out"
New-Item -ItemType Directory -Force -Path $sourceDir | Out-Null
if (Test-Path $outDir) {
    Remove-Item $outDir -Recurse -Force
}

$samplePath = Join-Path $sourceDir "Q02.structured.cs"
$sampleText = @"
void Demo()
{
    giTalk("$([char]0x4E2D)$([char]0x6587)$([char]0x6D4B)$([char]0x8BD5)", "");
    giTalk("$([char]0x4E2D)$([char]0x6587)$([char]0x6D4B)$([char]0x8BD5)", "");
    giTalk("$([char]0x4E2D)$([char]0x6587)$([char]0x6D4B)$([char]0x8BD5)", "");
}

void CondDemo()
{
    if (!(bool(ucmp(global_mvar, 160400))) || global_mvar < 90100)
    {
        giArenaReady();
    }
}
"@
[System.IO.File]::WriteAllText($samplePath, $sampleText, [System.Text.Encoding]::UTF8)

python .\tools\prepare_real_compile_sources.py --source-dir $sourceDir --out-dir $outDir --pattern *.structured.cs --encoding gbk --talk-helper-threshold 40 --talk-helper-max-bytes 20 --extract-gitalk-threshold 2

$outputPath = Join-Path $outDir "Q02.cs"
if (!(Test-Path $outputPath)) {
    throw "expected renamed output file Q02.cs"
}

$summaryPath = Join-Path $outDir "SUMMARY.json"
if (!(Test-Path $summaryPath)) {
    throw "expected SUMMARY.json"
}
$summary = Get-Content $summaryPath -Raw | ConvertFrom-Json
if ($summary[0].helper_split_functions.Demo.Count -lt 1) {
    throw "expected helper split metadata for Demo"
}
if ($summary[0].rewrite_stats.script_bool_condition_rewrites -lt 1) {
    throw "expected at least one script bool-condition rewrite"
}

$bytes = [System.IO.File]::ReadAllBytes($outputPath)
$gbk = [System.Text.Encoding]::GetEncoding("GBK").GetString($bytes)
$needle = "$([char]0x4E2D)$([char]0x6587)$([char]0x6D4B)$([char]0x8BD5)"
if (-not $gbk.Contains($needle)) {
    throw "expected GBK-decoded output to preserve Chinese text"
}
if ($gbk -notmatch 'void Demo_part1\(\)') {
    throw "expected first per-talk helper function Demo_part1 in output"
}
if ($gbk -notmatch 'void Demo_part2\(\)') {
    throw "expected second per-talk helper function Demo_part2 in output"
}
if ($gbk -notmatch 'giTalk\(".*", ""\);') {
    throw "expected extracted helper to preserve a giTalk call with an empty voice id"
}
if ($gbk -notmatch 'if \(global_mvar == 160400 \|\| global_mvar < 90100\)') {
    throw "expected bool(ucmp(...)) condition to be rewritten into explicit comparison"
}

Write-Output "OK prepare_real_compile_sources smoke passed"
