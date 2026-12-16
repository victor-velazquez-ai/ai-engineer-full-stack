[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("build-cache", "image", "compose", "reto")]
    [string]$Scenario,

    [Parameter(Mandatory = $true)]
    [string]$Out
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$sourceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$originalLocation = (Get-Location).Path
$outputRoot = [IO.Path]::GetFullPath((Join-Path $originalLocation $Out))
$neutralRoot = "C:\curso-dk\repo"
$mutationRoot = "C:\curso-dk\fs6-build-cache-copy"
$started = [DateTimeOffset]::UtcNow
$stopwatch = [Diagnostics.Stopwatch]::StartNew()
$commands = [Collections.Generic.List[string]]::new()
$results = [Collections.Generic.List[object]]::new()
$ramSamples = [Collections.Generic.List[object]]::new()
$peakRam = 0.0
$cloneReady = $false
$commit = ""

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

function Invoke-WatchedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$File,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )

    $display = Format-Command $File $Arguments
    $script:commands.Add($display)
    $index = $script:commands.Count
    $stdoutTemp = Join-Path $env:TEMP ("fs6-stdout-{0}-{1}.txt" -f $PID, $index)
    $stderrTemp = Join-Path $env:TEMP ("fs6-stderr-{0}-{1}.txt" -f $PID, $index)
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
                & taskkill.exe /PID $process.Id /T /F 2>$null | Out-Null
                throw "RAM $ram %: comando abortado ordenadamente al alcanzar el límite de 86 %."
            }
        }
        $process.WaitForExit()
        $exitCode = $process.ExitCode
        [IO.File]::WriteAllText($stdoutTemp, $stdoutTask.Result, [Text.UTF8Encoding]::new($false))
        [IO.File]::WriteAllText($stderrTemp, $stderrTask.Result, [Text.UTF8Encoding]::new($false))
    } finally {
        $timer.Stop()
        if (Test-Path $stdoutTemp) {
            Add-Content -Path (Join-Path $outputRoot "stdout.txt") -Value (Get-Content $stdoutTemp -Raw) -Encoding UTF8
            Remove-Item -LiteralPath $stdoutTemp -Force
        }
        if (Test-Path $stderrTemp) {
            Add-Content -Path (Join-Path $outputRoot "stderr.txt") -Value (Get-Content $stderrTemp -Raw) -Encoding UTF8
            Remove-Item -LiteralPath $stderrTemp -Force
        }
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

function Initialize-NeutralClone {
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = "git"
    $cloneArguments = @("clone", "--quiet", "--no-hardlinks", $sourceRoot, $neutralRoot)
    $info.Arguments = (($cloneArguments | ForEach-Object { ConvertTo-NativeArgument $_ }) -join " ")
    $info.WorkingDirectory = $originalLocation
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $info
    try {
        if (-not $process.Start()) {
            throw "No se pudo preparar la copia neutral."
        }
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        while (-not $process.WaitForExit(1000)) {
            $ram = Add-RamSample
            if ($ram -ge 86.0) {
                & taskkill.exe /PID $process.Id /T /F 2>$null | Out-Null
                throw "RAM $ram %: copia neutral abortada al alcanzar el límite de 86 %."
            }
        }
        $process.WaitForExit()
        if ($process.ExitCode -ne 0) {
            $null = $stdoutTask.Result
            $null = $stderrTask.Result
            throw "No se pudo preparar la copia neutral."
        }
    } finally {
        $process.Dispose()
    }
}

function Remove-PrivatePaths([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }
    $content = Get-Content -LiteralPath $Path -Raw
    $content = [Regex]::Replace($content, [Regex]::Escape($sourceRoot), "C:\curso-dk\repo", [Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if ($env:USERNAME) {
        $content = [Regex]::Replace($content, [Regex]::Escape($env:USERNAME), "[USUARIO]", [Text.RegularExpressions.RegexOptions]::IgnoreCase)
    }
    [IO.File]::WriteAllText($Path, $content, [Text.UTF8Encoding]::new($false))
}

function Assert-ContainerOwnership([string]$Name) {
    # Windows PowerShell 5.1 quita las comillas internas de los argumentos nativos:
    # se leen las etiquetas como JSON, sin comillas dentro de la plantilla.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $raw = (& docker inspect --format "{{json .Config.Labels}}" $Name 2>$null | Out-String).Trim()
        $found = ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $previous
    }
    if (-not $found) {
        return
    }
    $owner = ""
    if ($raw -and $raw -ne "null") {
        $property = ($raw | ConvertFrom-Json).PSObject.Properties["com.docker.compose.project"]
        if ($property) {
            $owner = [string]$property.Value
        }
    }
    if ($owner -and $owner -ne "criba") {
        throw "El contenedor $Name pertenece al proyecto Compose '$owner'. No se tocó. El lead debe ejecutar: docker compose -p $owner down"
    }
    if (-not $owner) {
        throw "El contenedor $Name no pertenece a un proyecto Compose. No se tocó. El lead debe ejecutar: docker rm $Name"
    }
}

$initialRam = Add-RamSample
if ($initialRam -ge 84.0) {
    throw "RAM $initialRam %: no se inicia una captura con 84 % o más."
}

Assert-ContainerOwnership "criba-pg"
Assert-ContainerOwnership "criba-redis"

New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null
Set-Content -Path (Join-Path $outputRoot "command.txt") -Value "" -Encoding UTF8
Set-Content -Path (Join-Path $outputRoot "stdout.txt") -Value "" -Encoding UTF8
Set-Content -Path (Join-Path $outputRoot "stderr.txt") -Value "" -Encoding UTF8

$env:COMPOSE_PROJECT_NAME = "criba"
$env:PYTHONPATH = "$neutralRoot\src;$neutralRoot;C:\curso-dk\_deps"
$env:PYTEST_ADDOPTS = '-p no:cacheprovider --basetemp=C:\curso-dk\_pytest-capturas'
Remove-Item Env:UV_PYTHON -ErrorAction SilentlyContinue

try {
    if (Test-Path -LiteralPath $neutralRoot) {
        if ([IO.Path]::GetFullPath($neutralRoot) -ne "C:\curso-dk\repo") {
            throw "Ruta neutral inesperada: $neutralRoot"
        }
        Remove-Item -LiteralPath $neutralRoot -Recurse -Force
    }
    Initialize-NeutralClone
    $cloneReady = $true
    $commit = (& git -C $neutralRoot rev-parse HEAD).Trim()

    Invoke-WatchedCommand "python" @("-c", "from pathlib import Path; import secrets; p=Path('.secrets/jwt_active'); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(secrets.token_urlsafe(48), encoding='utf-8') if not p.exists() else None") $neutralRoot

    switch ($Scenario) {
        "build-cache" {
            Invoke-WatchedCommand "docker" @("version") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "version") $neutralRoot
            Invoke-WatchedCommand "docker" @("build", "--progress=plain", "-t", "criba-api:fs6", ".") $neutralRoot
            if (Test-Path -LiteralPath $mutationRoot) {
                if ([IO.Path]::GetFullPath($mutationRoot) -ne "C:\curso-dk\fs6-build-cache-copy") {
                    throw "Ruta de copia inesperada: $mutationRoot"
                }
                Remove-Item -LiteralPath $mutationRoot -Recurse -Force
            }
            Invoke-WatchedCommand "git" @("clone", "--quiet", "--no-hardlinks", $neutralRoot, $mutationRoot) $originalLocation
            Add-Content -Path (Join-Path $mutationRoot "src\criba_intake\api\routes_health.py") -Value "`n# Cambio desechable para demostrar la caché de la fuente."
            Invoke-WatchedCommand "docker" @("build", "--progress=plain", "-t", "criba-api:fs6", ".") $mutationRoot
        }
        "image" {
            Invoke-WatchedCommand "docker" @("compose", "build", "api") $neutralRoot
            Invoke-WatchedCommand "docker" @("image", "inspect", "criba-api:fs6", "--format", "{{json .Config.User}} {{json .Config.Healthcheck}} {{.Size}}") $neutralRoot
            Invoke-WatchedCommand "docker" @("run", "--rm", "--entrypoint", "python", "criba-api:fs6", "-c", "import os; print(os.getuid())") $neutralRoot
        }
        "compose" {
            Invoke-WatchedCommand "docker" @("compose", "config", "-q") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "build", "api") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "up", "-d", "--wait", "--no-build") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "ps") $neutralRoot
            Invoke-WatchedCommand "powershell" @("-NoProfile", "-Command", "Invoke-RestMethod http://127.0.0.1:8000/health | ConvertTo-Json -Compress") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "exec", "-T", "api", "python", "-m", "alembic", "upgrade", "head") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "exec", "-T", "api", "python", "-c", "import asyncio; from criba_intake.persistence.seeds import seed_with_new_session; asyncio.run(seed_with_new_session())") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "exec", "-T", "postgres", "psql", "-U", "criba", "-d", "criba", "-Atc", "select count(*) from applications") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "exec", "-T", "api", "python", "-c", "from criba_intake.jobs.actors import container_probe; container_probe.send('criba:worker:captura')") $neutralRoot
            Invoke-WatchedCommand "powershell" @("-NoProfile", "-Command", "for (`$i = 0; `$i -lt 30; `$i++) { `$v = docker compose exec -T redis redis-cli GET criba:worker:captura; if (`$v) { 'trabajo consumido por el worker'; exit 0 }; Start-Sleep -Milliseconds 500 }; exit 1") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "up", "-d", "--no-deps", "--force-recreate", "--wait", "postgres") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "exec", "-T", "postgres", "psql", "-U", "criba", "-d", "criba", "-Atc", "select count(*) from applications") $neutralRoot
        }
        "reto" {
            Invoke-WatchedCommand "python" @("scripts/check.py", "--solo-reto") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "build", "api") $neutralRoot
            $frontendRam = Add-RamSample
            # Docker Desktop corre con un tope de memoria: el build de Next sólo crece dentro de ese tope.
            # Empezar bajo 82 % deja margen antes del aborto ordenado a 86 %.
            if ($frontendRam -ge 82.0) {
                throw "RAM $frontendRam %: el build real de Next sólo empieza por debajo de 82 %."
            }
            Invoke-WatchedCommand "docker" @("compose", "--profile", "reto", "build", "frontend") $neutralRoot
            Invoke-WatchedCommand "docker" @("compose", "--profile", "reto", "up", "-d", "--wait", "--no-build") $neutralRoot
            Invoke-WatchedCommand "powershell" @("-NoProfile", "-Command", "(Invoke-WebRequest http://127.0.0.1:3000/postulaciones -UseBasicParsing).StatusCode") $neutralRoot
            Invoke-WatchedCommand "python" @("-m", "pytest", "-m", "docker", "-q") $neutralRoot
            Invoke-WatchedCommand "docker" @("image", "tag", "criba-api:fs6", "registry.example.invalid/criba/api:fs6") $neutralRoot
            Invoke-WatchedCommand "docker" @("image", "ls", "registry.example.invalid/criba/api") $neutralRoot
        }
    }
} finally {
    if ($cloneReady) {
        $downOut = Join-Path $outputRoot "down-stdout.tmp"
        $downErr = Join-Path $outputRoot "down-stderr.tmp"
        $down = Start-Process -FilePath "docker" -ArgumentList @("compose", "--profile", "reto", "down") -WorkingDirectory $neutralRoot -Wait -PassThru -NoNewWindow -RedirectStandardOutput $downOut -RedirectStandardError $downErr
        $commands.Add("docker compose --profile reto down")
        $results.Add([ordered]@{ command = "docker compose --profile reto down"; exitCode = $down.ExitCode; durationSeconds = $null })
        if (Test-Path $downOut) { Add-Content (Join-Path $outputRoot "stdout.txt") (Get-Content $downOut -Raw); Remove-Item $downOut -Force }
        if (Test-Path $downErr) { Add-Content (Join-Path $outputRoot "stderr.txt") (Get-Content $downErr -Raw); Remove-Item $downErr -Force }
    }
    $stopwatch.Stop()
    Set-Content -Path (Join-Path $outputRoot "command.txt") -Value ($commands -join [Environment]::NewLine) -Encoding UTF8
    $ramSamples | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outputRoot "ram-samples.json") -Encoding UTF8

    $dockerVersion = if (Get-Command docker -ErrorAction SilentlyContinue) { (& docker version --format '{{.Client.Version}}/{{.Server.Version}}' 2>$null | Out-String).Trim() } else { "no-disponible" }
    $composeVersion = if (Get-Command docker -ErrorAction SilentlyContinue) { (& docker compose version --short 2>$null | Out-String).Trim() } else { "no-disponible" }
    [ordered]@{
        docker = $dockerVersion
        compose = $composeVersion
        python = (& python --version 2>&1 | Out-String).Trim()
        pins = [ordered]@{
            python = "sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
            uv = "sha256:492bbd8e3e2c99944a4c1d7b27710e89394d969552b744997797029223094c09"
            node = "sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8"
        }
    } | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outputRoot "versions.json") -Encoding UTF8

    [ordered]@{
        scenario = $Scenario
        label = if ($Scenario -eq "reto") { "SIMULACIÓN" } else { "EJECUCIÓN LOCAL" }
        simulation = ($Scenario -eq "reto")
        utc = $started.ToString("o")
        commit = $commit
        durationSeconds = [Math]::Round($stopwatch.Elapsed.TotalSeconds, 3)
        initialRamPercent = $initialRam
        peakRamPercent = $peakRam
        exitCodes = $results
        keyValues = [ordered]@{
            composeProject = "criba"
            neutralRepo = "C:\curso-dk\repo"
            registryContacted = $false
            volumesRemoved = $false
        }
    } | ConvertTo-Json -Depth 8 | Set-Content -Path (Join-Path $outputRoot "run.json") -Encoding UTF8

    foreach ($name in @("command.txt", "stdout.txt", "stderr.txt", "versions.json", "run.json", "ram-samples.json")) {
        Remove-PrivatePaths (Join-Path $outputRoot $name)
    }

    $manifest = foreach ($name in @("command.txt", "stdout.txt", "stderr.txt", "versions.json", "run.json", "ram-samples.json")) {
        $path = Join-Path $outputRoot $name
        if (Test-Path $path) {
            [ordered]@{ file = $name; sha256 = (Get-FileHash $path -Algorithm SHA256).Hash.ToLowerInvariant(); bytes = (Get-Item $path).Length }
        }
    }
    $manifest | ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $outputRoot "manifest.json") -Encoding UTF8
}
