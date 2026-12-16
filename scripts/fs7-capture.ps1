[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("workflow", "eval", "publish", "rollback")]
    [string]$Scenario,

    [Parameter(Mandatory = $true)]
    [string]$Out,

    [ValidateSet("A", "B")]
    [string]$Route = "B"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($Route -eq "A") {
    throw "La ruta A necesita la aprobación del dueño; no se tocó GitHub. Usa -Route B."
}

$sourceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$originalLocation = (Get-Location).Path
$outputRoot = if ([IO.Path]::IsPathRooted($Out)) {
    [IO.Path]::GetFullPath($Out)
} else {
    [IO.Path]::GetFullPath((Join-Path $originalLocation $Out))
}
$neutralRoot = "C:\curso-ci\repo"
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
    $parts = foreach ($argument in $Arguments) {
        if ($argument -match '[\s"]') {
            '"' + ($argument -replace '"', '\"') + '"'
        } else {
            $argument
        }
    }
    return (($File) + " " + ($parts -join " ")).Trim()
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
        [Parameter(Mandatory = $true)][string]$WorkingDirectory,
        [int[]]$AllowedExitCodes = @(0)
    )

    $display = Format-Command $File $Arguments
    $script:commands.Add($display)
    $index = $script:commands.Count
    $stdoutTemp = Join-Path $env:TEMP ("fs7-stdout-{0}-{1}.txt" -f $PID, $index)
    $stderrTemp = Join-Path $env:TEMP ("fs7-stderr-{0}-{1}.txt" -f $PID, $index)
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
                throw "RAM $ram %: comando abortado ordenadamente al alcanzar el límite de 86 %."
            }
        }
        $process.WaitForExit()
        $exitCode = $process.ExitCode
        [IO.File]::WriteAllText($stdoutTemp, $stdoutTask.Result, [Text.UTF8Encoding]::new($false))
        [IO.File]::WriteAllText($stderrTemp, $stderrTask.Result, [Text.UTF8Encoding]::new($false))
    } finally {
        $timer.Stop()
        if (Test-Path -LiteralPath $stdoutTemp) {
            Add-Content -LiteralPath (Join-Path $outputRoot "stdout.txt") -Value (Get-Content -LiteralPath $stdoutTemp -Raw) -Encoding UTF8
            Remove-Item -LiteralPath $stdoutTemp -Force
        }
        if (Test-Path -LiteralPath $stderrTemp) {
            Add-Content -LiteralPath (Join-Path $outputRoot "stderr.txt") -Value (Get-Content -LiteralPath $stderrTemp -Raw) -Encoding UTF8
            Remove-Item -LiteralPath $stderrTemp -Force
        }
        $script:results.Add([ordered]@{
            command = $display
            exitCode = $exitCode
            durationSeconds = [Math]::Round($timer.Elapsed.TotalSeconds, 3)
        })
        $process.Dispose()
    }
    if ($AllowedExitCodes -notcontains $exitCode) {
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
    $content = [Regex]::Replace($content, [Regex]::Escape($sourceRoot), "C:\curso-ci\repo", [Text.RegularExpressions.RegexOptions]::IgnoreCase)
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

$env:PYTHONPATH = "$neutralRoot\src;$neutralRoot;C:\curso-ci\_deps"
$env:PYTEST_ADDOPTS = '-p no:cacheprovider --basetemp=C:\curso-ci\_pytest-capturas'
Remove-Item Env:UV_PYTHON -ErrorAction SilentlyContinue

try {
    if (Test-Path -LiteralPath $neutralRoot) {
        if ([IO.Path]::GetFullPath($neutralRoot) -ne "C:\curso-ci\repo") {
            throw "Ruta neutral inesperada: $neutralRoot"
        }
        Remove-Item -LiteralPath $neutralRoot -Recurse -Force
    }
    Invoke-WatchedCommand "git" @("clone", "--quiet", "--no-hardlinks", $sourceRoot, $neutralRoot) $originalLocation
    $revision = Get-NativeText "git" @("rev-parse", "HEAD") $neutralRoot
    if ($revision.ExitCode -ne 0) {
        throw "No se pudo leer el commit de la copia neutral."
    }
    $commit = $revision.Output

    switch ($Scenario) {
        "workflow" {
            Invoke-WatchedCommand "python" @("scripts/ci_local.py", "quality") $neutralRoot
        }
        "eval" {
            Invoke-WatchedCommand "python" @("scripts/eval_fs7.py", "--gold", "data/fs7/gold.json", "--prompt", "prompts/extract-profile.txt", "--min-field", "0.95", "--min-overall", "0.98", "--out", "reports/fs7-eval.json") $neutralRoot
            Invoke-WatchedCommand "python" @("scripts/eval_fs7.py", "--gold", "data/fs7/gold.json", "--prompt", "prompts/regresivo.txt", "--min-field", "0.95", "--min-overall", "0.98", "--out", "reports/fs7-eval-regresivo.json") $neutralRoot @(1)
        }
        "publish" {
            Invoke-WatchedCommand "python" @("scripts/ci_local.py", "delivery", "--no-push") $neutralRoot
        }
        "rollback" {
            # La plantilla no contiene comillas internas: 5.1 conserva el argumento.
            $inspect = Get-NativeText "docker" @("image", "inspect", "criba-api:fs7-local", "--format", "{{json .Id}}") $neutralRoot
            if ($inspect.ExitCode -ne 0) {
                throw "No existe la imagen local de publish. Ejecuta primero el escenario publish."
            }
            $digest = $inspect.Output | ConvertFrom-Json
            if ($digest -notmatch '^sha256:[0-9a-f]{64}$') {
                throw "Docker no devolvió un digest local válido."
            }
            Invoke-WatchedCommand "python" @("scripts/ci_local.py", "rollback", "--digest", $digest) $neutralRoot
        }
    }
} catch {
    $failure = $_.Exception.Message
    throw
} finally {
    $stopwatch.Stop()
    Set-Content -LiteralPath (Join-Path $outputRoot "command.txt") -Value ($commands -join [Environment]::NewLine) -Encoding UTF8
    $ramSamples | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $outputRoot "ram-samples.json") -Encoding UTF8

    $pythonVersion = Get-NativeText "python" @("--version") $originalLocation
    $dockerVersion = Get-NativeText "docker" @("version", "--format", "{{json .Client.Version}}") $originalLocation
    [ordered]@{
        python = if ($pythonVersion.ExitCode -eq 0) { $pythonVersion.Output } else { "no-disponible" }
        docker = if ($dockerVersion.ExitCode -eq 0) { ($dockerVersion.Output | ConvertFrom-Json) } else { "no-disponible" }
        route = "B"
        pins = [ordered]@{
            python = "3.12.12"
            uv = "0.13.16"
            checkout = "7.0.1"
            setupPython = "7.1.0"
            cache = "6.1.0"
            loginAction = "4.8.0"
            setupBuildx = "4.4.1"
            buildPush = "7.4.0"
        }
    } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $outputRoot "versions.json") -Encoding UTF8

    [ordered]@{
        scenario = $Scenario
        route = "B"
        label = "SIMULACIÓN"
        simulation = $true
        utc = $started.ToString("o")
        commit = $commit
        durationSeconds = [Math]::Round($stopwatch.Elapsed.TotalSeconds, 3)
        initialRamPercent = $initialRam
        peakRamPercent = $peakRam
        failure = $failure
        exitCodes = $results
        externalRun = $null
        keyValues = [ordered]@{
            neutralRepo = "C:\curso-ci\repo"
            registryContacted = $false
            githubContacted = $false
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
