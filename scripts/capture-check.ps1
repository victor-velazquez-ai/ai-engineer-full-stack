param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("fs3-final", "fs3-reto-solucion")]
    [string]$State,
    [Parameter(Mandatory = $true)]
    [string]$Out
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$outDir = [System.IO.Path]::GetFullPath($Out)
New-Item -ItemType Directory -Path $outDir -Force | Out-Null
$python = "C:\Users\rotci\AppData\Roaming\uv\python\cpython-3.12.12-windows-x86_64-none\python.exe"
$suffix = if ($State -eq "fs3-final") { "" } else { "-solucion" }
$ansiPath = Join-Path $outDir "stdout$suffix.ansi"
$plainPath = Join-Path $outDir "stdout$suffix.txt"
$stderrPath = Join-Path $outDir "stderr$suffix.txt"
$started = [DateTimeOffset]::UtcNow
$timer = [System.Diagnostics.Stopwatch]::StartNew()

$env:FORCE_COLOR = "1"
$env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = "1"
$env:CRIBA_MODEL_MODE = "fake"
$env:CRIBA_DATABASE_URL = "postgresql+psycopg://criba:criba@127.0.0.1:55432/criba"
$env:CRIBA_CORS_ORIGINS = "http://127.0.0.1:3000,http://localhost:3000,http://127.0.0.1:3100"
$env:CRIBA_CHECK_FRONTEND_PORT = "3100"
$env:UV_PYTHON = "C:\Users\rotci\AppData\Roaming\uv\python\cpython-3.12.12-windows-x86_64-none\python.exe"
$env:UV_PYTHON_DOWNLOADS = "never"
$env:UV_CACHE_DIR = Join-Path $repoRoot ".cache\uv"
$env:PYTHONPATH = "$(Join-Path $repoRoot '.venv\Lib\site-packages');$(Join-Path $repoRoot 'src')"

$startInfo = [System.Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = $python
$startInfo.Arguments = "scripts/check.py"
$startInfo.WorkingDirectory = $repoRoot
$startInfo.UseShellExecute = $false
$startInfo.CreateNoWindow = $true
$startInfo.RedirectStandardOutput = $true
$startInfo.RedirectStandardError = $true
$startInfo.StandardOutputEncoding = [System.Text.UTF8Encoding]::new($false)
$startInfo.StandardErrorEncoding = [System.Text.UTF8Encoding]::new($false)
$process = [System.Diagnostics.Process]::new()
$process.StartInfo = $startInfo
$null = $process.Start()
$stdoutTask = $process.StandardOutput.ReadToEndAsync()
$stderrTask = $process.StandardError.ReadToEndAsync()
$process.WaitForExit()
$exitCode = $process.ExitCode
$ansi = $stdoutTask.Result
$stderr = $stderrTask.Result
$timer.Stop()

$plain = $ansi -replace "`e\[[0-?]*[ -/]*[@-~]", ""
$utf8 = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText($ansiPath, $ansi, $utf8)
[System.IO.File]::WriteAllText($plainPath, $plain, $utf8)
[System.IO.File]::WriteAllText($stderrPath, $stderr, $utf8)

$command = "python scripts/check.py`n"
if ($State -eq "fs3-final") {
    [System.IO.File]::WriteAllText((Join-Path $outDir "command.txt"), $command, [System.Text.UTF8Encoding]::new($false))
} else {
    [System.IO.File]::WriteAllText((Join-Path $outDir "command-solucion.txt"), $command, [System.Text.UTF8Encoding]::new($false))
}

$package = Get-Content -Raw -LiteralPath (Join-Path $repoRoot "frontend\package.json") | ConvertFrom-Json
$postgres = (& $python -c "import os, psycopg; url=os.environ['CRIBA_DATABASE_URL'].replace('postgresql+psycopg://','postgresql://',1); print(psycopg.connect(url).execute('SHOW server_version').fetchone()[0])").Trim()
$commit = (git -C $repoRoot rev-parse HEAD).Trim()
$run = [ordered]@{
    captured_at_utc = $started.ToString("o")
    label = "caso ficticio $([char]0x00B7) CV sint$([char]0x00E9)tico"
    state = $State
    repo_commit = $commit
    duration_seconds = [Math]::Round($timer.Elapsed.TotalSeconds, 2)
    exit_code = $exitCode
    versions = [ordered]@{
        node = (node --version).Trim()
        next = $package.dependencies.next
        react = $package.dependencies.react
        typescript = $package.devDependencies.typescript
        playwright = $package.devDependencies.'@playwright/test'
        postgres = $postgres
    }
    expected = if ($State -eq "fs3-final") { "rojo solo en correct-field.spec.ts" } else { "verde" }
    external_calls = 0
    files = if ($State -eq "fs3-final") {
        @("command.txt", "stdout.txt", "stdout.ansi", "stderr.txt", "run.json")
    } else {
        @("command-solucion.txt", "stdout-solucion.txt", "stdout-solucion.ansi", "stderr-solucion.txt", "run-solucion.json")
    }
    key_values = if ($State -eq "fs3-final") {
        [ordered]@{ expected_failures = 1; failing_test = "correct-field.spec.ts" }
    } else {
        [ordered]@{ expected_failures = 0; check = "FS3 CHECK: VERDE" }
    }
}
$runName = if ($State -eq "fs3-final") { "run.json" } else { "run-solucion.json" }
$runJson = $run | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText((Join-Path $outDir $runName), $runJson, $utf8)

if ($State -eq "fs3-final") {
    if ($exitCode -eq 0 -or $plain -notmatch "correct-field.spec.ts" -or $plain -notmatch "1 failed") {
        throw "fs3-final no fallo exclusivamente como reto esperado. Exit: $exitCode"
    }
} elseif ($exitCode -ne 0) {
    throw "La solucion FS3 no quedo verde. Exit: $exitCode"
}

$indexPath = Join-Path (Split-Path -Parent $outDir) "INDEX.md"
if (Test-Path -LiteralPath $indexPath) {
    $index = Get-Content -Raw -Encoding utf8 -LiteralPath $indexPath
    $date = $started.ToString("yyyy-MM-dd")
    $files = if ($State -eq "fs3-final") {
        "stdout.txt, stdout.ansi, stderr.txt, run.json"
    } else {
        "stdout.txt, stdout-solucion.txt, run.json, run-solucion.json"
    }
    $result = if ($State -eq "fs3-final") {
        "reto esperado: 1 failed"
    } else {
        "fs3-final: 1 failed; solucion: verde"
    }
    $row = "| ``fe-2-4`` | [command.txt](fe-2-4/command.txt) | $date | $files | $result |"
    $index = $index -replace "(?m)^\| ``fe-2-4`` \|.*$", $row
    [System.IO.File]::WriteAllText($indexPath, $index, [System.Text.UTF8Encoding]::new($false))
}

Write-Host "$State capturado en $([Math]::Round($timer.Elapsed.TotalSeconds, 2))s (exit real $exitCode)."
