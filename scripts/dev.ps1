$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$uv = "C:\Users\rotci\.local\bin\uv.exe"
$env:UV_PYTHON = "C:\Users\rotci\AppData\Roaming\uv\python\cpython-3.12.12-windows-x86_64-none\python.exe"
$env:UV_PYTHON_DOWNLOADS = "never"
$env:UV_CACHE_DIR = Join-Path $repoRoot ".cache\uv"
$env:CRIBA_MODEL_MODE = "fake"
$env:CRIBA_DATABASE_URL = "postgresql+psycopg://criba:criba@127.0.0.1:55432/criba"
$env:CRIBA_CORS_ORIGINS = "http://127.0.0.1:3000,http://localhost:3000"
$env:NEXT_PUBLIC_CRIBA_API_URL = "http://127.0.0.1:8000"

Set-Location $repoRoot
$running = docker inspect --format "{{.State.Running}}" criba-pg 2>$null
if ($running -ne "true") {
    $known = docker ps -a --filter "name=^/criba-pg$" --format "{{.Names}}"
    if ($known -eq "criba-pg") {
        docker start criba-pg | Out-Null
    } else {
        docker compose up -d postgres
    }
}

for ($attempt = 0; $attempt -lt 30; $attempt++) {
    $health = docker inspect --format "{{.State.Health.Status}}" criba-pg 2>$null
    if ($health -eq "healthy") { break }
    Start-Sleep -Seconds 2
}
if ($health -ne "healthy") { throw "Postgres no alcanzó estado healthy." }

& $uv run --frozen python -m alembic upgrade head
& $uv run --frozen python -m criba_intake.seed

$api = $null
$frontend = $null
try {
    $api = Start-Process -FilePath $uv -ArgumentList @(
        "run", "--frozen", "python", "-m", "criba_intake.server"
    ) -WorkingDirectory $repoRoot -WindowStyle Hidden -PassThru
    $frontend = Start-Process -FilePath "node.exe" -ArgumentList @(
        (Join-Path $repoRoot "frontend\node_modules\next\dist\bin\next"),
        "dev", "--hostname", "127.0.0.1"
    ) -WorkingDirectory (Join-Path $repoRoot "frontend") -WindowStyle Hidden -PassThru
    Write-Host "Criba Intake listo: http://127.0.0.1:3000/postulaciones"
    Write-Host "Presiona Ctrl+C para detener API y Next. Postgres permanecerá arriba."
    while (-not $api.HasExited -and -not $frontend.HasExited) { Start-Sleep -Seconds 1 }
} finally {
    if ($api -and -not $api.HasExited) { Stop-Process -Id $api.Id -Force }
    if ($frontend -and -not $frontend.HasExited) { Stop-Process -Id $frontend.Id -Force }
}
