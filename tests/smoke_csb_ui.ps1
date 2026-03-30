param(
    [int]$Port = 8766
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$server = Join-Path $repoRoot "tools\csb_ui_server.py"

if (-not (Test-Path -LiteralPath $server)) {
    throw "viewer server not found: $server"
}

$proc = Start-Process -FilePath python `
    -ArgumentList @($server, "--host", "127.0.0.1", "--port", $Port) `
    -WorkingDirectory $repoRoot `
    -PassThru

try {
    $status = $null
    for ($i = 0; $i -lt 30; ++$i) {
        try {
            $status = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/status" -TimeoutSec 2
            break
        } catch {
            Start-Sleep -Milliseconds 300
        }
    }

    if (-not $status) {
        throw "viewer server did not become ready"
    }

    $files = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/files" -TimeoutSec 5
    if (-not $files.files -or $files.files.Count -eq 0) {
        throw "viewer returned no files"
    }

    $index = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -UseBasicParsing -TimeoutSec 5
    if ($index.Content -notmatch "Structure Lens") {
        throw "viewer index page returned unexpected content"
    }

    $probe = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/probe?file=script.csb" -TimeoutSec 10
    if (-not $probe.layout_probe.ok) {
        throw "probe endpoint failed for script.csb"
    }

    $functions = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/functions?file=script.csb" -TimeoutSec 10
    if (-not $functions.functions -or $functions.functions.Count -lt 1) {
        throw "functions endpoint returned no functions"
    }

    $disasm = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/disasm?file=script.csb&function=NewGame&max_instructions=8" -TimeoutSec 10
    if (-not $disasm.text -or $disasm.text -notmatch "NewGame") {
        throw "disasm endpoint returned unexpected content"
    }

    Write-Host "CSB viewer smoke test passed."
    Write-Host "Files: $($files.files.Count)"
} finally {
    if ($proc -and -not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force
    }
}
