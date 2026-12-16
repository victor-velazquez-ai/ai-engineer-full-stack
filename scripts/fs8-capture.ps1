[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("inventory", "bronze", "silver", "gold", "incremental", "orchestrate", "challenge")]
    [string]$Scenario,

    [Parameter(Mandatory = $true)]
    [string]$Out
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:PYTHONIOENCODING = "utf-8"

$sourceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$originalLocation = (Get-Location).Path
$outputRoot = if ([IO.Path]::IsPathRooted($Out)) {
    [IO.Path]::GetFullPath($Out)
} else {
    [IO.Path]::GetFullPath((Join-Path $originalLocation $Out))
}
$neutralRoot = "C:\curso-dat\repo"
$captureRoot = "C:\curso-dat\fs8-capture-run"
$started = [DateTimeOffset]::UtcNow
$stopwatch = [Diagnostics.Stopwatch]::StartNew()
$commands = [Collections.Generic.List[string]]::new()
$results = [Collections.Generic.List[object]]::new()
$ramSamples = [Collections.Generic.List[object]]::new()
$peakRam = 0.0
$commit = ""
$failure = ""

function Get-RamPercent {
    $os = Get-CimInstance Win32_OperatingSystem
    return [Math]::Round((1.0 - ($os.FreePhysicalMemory / $os.TotalVisibleMemorySize)) * 100.0, 2)
}

function Add-RamSample {
    $value = Get-RamPercent
    $script:peakRam = [Math]::Max($script:peakRam, $value)
    $script:ramSamples.Add([ordered]@{
        utc = [DateTimeOffset]::UtcNow.ToString("o")
        percent = $value
    })
    return $value
}

function Format-Command([string]$File, [string[]]$Arguments) {
    return (($File) + " " + ($Arguments -join " ")).Trim()
}

function ConvertTo-NativeArgument([string]$Argument) {
    if ($Argument -notmatch '[\s"]') {
        return $Argument
    }
    $escaped = [Regex]::Replace($Argument, '(\\*)"', '$1$1\"')
    $escaped = [Regex]::Replace($escaped, '(\\+)$', '$1$1')
    return '"' + $escaped + '"'
}

function Stop-ProcessTree([int]$ProcessId) {
    Start-Process -FilePath "taskkill.exe" -ArgumentList @("/PID", $ProcessId, "/T", "/F") -Wait -WindowStyle Hidden | Out-Null
}

function Invoke-WatchedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$File,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )

    $display = Format-Command $File $Arguments
    $script:commands.Add($display)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $exitCode = -1
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $File
    $info.Arguments = (($Arguments | ForEach-Object { ConvertTo-NativeArgument $_ }) -join " ")
    $info.WorkingDirectory = $WorkingDirectory
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $info

    try {
        if (-not $process.Start()) {
            throw "No se pudo iniciar: $display"
        }
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        while (-not $process.WaitForExit(1000)) {
            $ram = Add-RamSample
            if ($ram -ge 86.0) {
                Stop-ProcessTree $process.Id
                throw "RAM $ram %: comando abortado ordenadamente al alcanzar 86 %."
            }
        }
        $process.WaitForExit()
        $exitCode = $process.ExitCode
        Add-Content -LiteralPath (Join-Path $outputRoot "stdout.txt") -Value $stdoutTask.Result -Encoding UTF8
        Add-Content -LiteralPath (Join-Path $outputRoot "stderr.txt") -Value $stderrTask.Result -Encoding UTF8
    } finally {
        $timer.Stop()
        $script:results.Add([ordered]@{
            command = $display
            exitCode = $exitCode
            durationSeconds = [Math]::Round($timer.Elapsed.TotalSeconds, 3)
        })
        $process.Dispose()
    }
    if ($exitCode -ne 0) {
        throw "Falló con código ${exitCode}: $display"
    }
}

function Get-NativeText {
    param(
        [Parameter(Mandatory = $true)][string]$File,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )
    $resolved = Get-Command $File -ErrorAction SilentlyContinue
    if (-not $resolved) {
        return [pscustomobject]@{ Output = ""; ExitCode = 127 }
    }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    Push-Location $WorkingDirectory
    try {
        $output = (& $resolved.Source @Arguments 2>&1 | Out-String).Trim()
        $exitCode = $LASTEXITCODE
    } finally {
        Pop-Location
        $ErrorActionPreference = $previous
    }
    return [pscustomobject]@{ Output = $output; ExitCode = $exitCode }
}

function Remove-PrivatePaths([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }
    $content = Get-Content -LiteralPath $Path -Raw
    $content = [Regex]::Replace($content, [Regex]::Escape($sourceRoot), "C:\curso-dat\repo", [Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if ($env:USERNAME) {
        $content = [Regex]::Replace($content, [Regex]::Escape($env:USERNAME), "[USUARIO]", [Text.RegularExpressions.RegexOptions]::IgnoreCase)
    }
    [IO.File]::WriteAllText($Path, $content, [Text.UTF8Encoding]::new($false))
}

$initialRam = Add-RamSample
if ($initialRam -ge 84.0) {
    throw "RAM $initialRam %: no se inicia una captura con 84 % o más."
}

New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null
Set-Content -LiteralPath (Join-Path $outputRoot "command.txt") -Value "" -Encoding UTF8
Set-Content -LiteralPath (Join-Path $outputRoot "stdout.txt") -Value "" -Encoding UTF8
Set-Content -LiteralPath (Join-Path $outputRoot "stderr.txt") -Value "" -Encoding UTF8

try {
    foreach ($path in @($neutralRoot, $captureRoot)) {
        if (Test-Path -LiteralPath $path) {
            $resolved = [IO.Path]::GetFullPath($path)
            if ($resolved -notin @("C:\curso-dat\repo", "C:\curso-dat\fs8-capture-run")) {
                throw "Ruta neutral inesperada: $resolved"
            }
            Remove-Item -LiteralPath $resolved -Recurse -Force
        }
    }
    New-Item -ItemType Directory -Force -Path $captureRoot | Out-Null
    Invoke-WatchedCommand "git" @("clone", "--quiet", "--no-hardlinks", $sourceRoot, $neutralRoot) $originalLocation
    if ($Scenario -eq "challenge") {
        Invoke-WatchedCommand "git" @("checkout", "--quiet", "--detach", "fs8-reto-solucion") $neutralRoot
    }
    $revision = Get-NativeText "git" @("rev-parse", "HEAD") $neutralRoot
    if ($revision.ExitCode -ne 0) {
        throw "No se pudo leer el commit de la copia neutral."
    }
    $commit = $revision.Output
    Invoke-WatchedCommand "docker" @("build", "--file", "docker/fs8-data.Dockerfile", "--tag", "criba-data:fs8", ".") $neutralRoot
    Invoke-WatchedCommand "docker" @(
        "run", "--rm", "--network", "none", "--memory=2g", "--cpus=2",
        "--volume", "${captureRoot}:/tmp/fs8",
        "criba-data:fs8",
        "python", "scripts/fs8_capture.py",
        "--scenario", $Scenario,
        "--root", "/tmp/fs8"
    ) $neutralRoot
} catch {
    $failure = $_.Exception.Message
    throw
} finally {
    $stopwatch.Stop()
    Set-Content -LiteralPath (Join-Path $outputRoot "command.txt") -Value ($commands -join [Environment]::NewLine) -Encoding UTF8
    $ramSamples | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $outputRoot "ram-samples.json") -Encoding UTF8

    $dockerVersion = Get-NativeText "docker" @("version", "--format", "{{json .Client.Version}}") $originalLocation
    [ordered]@{
        docker = if ($dockerVersion.ExitCode -eq 0) { ($dockerVersion.Output | ConvertFrom-Json) } else { "no-disponible" }
        pins = [ordered]@{
            python = "3.12.12"
            uv = "0.13.16"
            duckdb = "2.0.0"
            image = "sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
        }
    } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $outputRoot "versions.json") -Encoding UTF8

    [ordered]@{
        scenario = $Scenario
        label = "DATOS SINTÉTICOS · CASO FICTICIO"
        utc = $started.ToString("o")
        commit = $commit
        durationSeconds = [Math]::Round($stopwatch.Elapsed.TotalSeconds, 3)
        initialRamPercent = $initialRam
        peakRamPercent = $peakRam
        failure = $failure
        exitCodes = $results
        keyValues = [ordered]@{
            neutralRepo = "C:\curso-dat\repo"
            network = "none"
            memory = "2g"
            cpus = 2
        }
    } | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $outputRoot "run.json") -Encoding UTF8

    foreach ($name in @("command.txt", "stdout.txt", "stderr.txt", "versions.json", "run.json", "ram-samples.json")) {
        Remove-PrivatePaths (Join-Path $outputRoot $name)
    }
    $manifest = foreach ($name in @("command.txt", "stdout.txt", "stderr.txt", "versions.json", "run.json", "ram-samples.json")) {
        $path = Join-Path $outputRoot $name
        if (Test-Path -LiteralPath $path) {
            [ordered]@{
                file = $name
                sha256 = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
                bytes = (Get-Item -LiteralPath $path).Length
            }
        }
    }
    $manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $outputRoot "manifest.json") -Encoding UTF8
}
