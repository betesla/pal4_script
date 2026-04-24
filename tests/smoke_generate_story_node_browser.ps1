$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot ".test_tmp\story_node_browser_smoke"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$outFile = Join-Path $outDir "pal4_story_node_browser.html"

$toolOutput = & python .\tools\generate_story_node_browser.py --out $outFile 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "generate_story_node_browser.py failed: $($toolOutput | Out-String)"
}

if (!(Test-Path $outFile)) {
    throw "story node browser output missing: $outFile"
}

$content = Get-Content -Raw -LiteralPath $outFile
if (-not $content.Contains("PAL4 Story Flow")) {
    throw "story node browser should include the PAL4 Story Flow marker"
}
if (-not $content.Contains("story-data")) {
    throw "story node browser should embed JSON data"
}
if (-not $content.Contains("M01")) {
    throw "story node browser should embed at least one assignment source module"
}
if (-not $content.Contains("10300")) {
    throw "story node browser should include known global_mvar assignments"
}
if (-not $content.Contains("condition_refs")) {
    throw "story node browser should include condition reference data"
}
if (-not $content.Contains('"edges"')) {
    throw "story node browser should embed graph edge data"
}
if (-not $content.Contains('id="node-graph"')) {
    throw "story node browser should include the node graph container"
}
if ($content.Contains("&quot;generated_at&quot;")) {
    throw "story node browser should not HTML-escape the embedded JSON payload"
}

$jsonCheck = @'
import json
import re
from pathlib import Path

html = Path(r"__OUTFILE__").read_text(encoding="utf-8")
match = re.search(r'<script id="story-data" type="application/json">(.*?)</script>', html, re.S)
if match is None:
    raise SystemExit("embedded JSON script tag missing")
payload = json.loads(match.group(1))
assert payload["file_count"] > 0
assert payload["assignment_count"] > 0
assert payload["condition_ref_count"] > 0
assert len(payload["edges"]) > 0
'@
$jsonCheck = $jsonCheck.Replace("__OUTFILE__", $outFile.Replace("\", "\\"))
$jsonOutput = $jsonCheck | python -
if ($LASTEXITCODE -ne 0) {
    throw "story node browser embedded JSON should parse successfully"
}

Write-Host "Story node browser smoke passed."
Write-Host "Output: $outFile"
