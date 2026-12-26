# Creates backend\.env with fresh random secrets (UTF-8, no BOM). Run once from the project root.
$ErrorActionPreference = "Stop"
$envPath = Join-Path $PSScriptRoot "backend\.env"
if (Test-Path $envPath) { Write-Host ".env already exists, not overwriting."; exit 0 }

$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
function New-Hex($bytes) { $b = New-Object byte[] $bytes; $rng.GetBytes($b); ($b | ForEach-Object { $_.ToString("x2") }) -join "" }

$pw = New-Hex 24   # 48 hex chars: safe inside a URL
$sk = New-Hex 32   # 64 hex chars
$rp = New-Hex 24   # Redis password, URL-safe
$content = @"
ENVIRONMENT=development
DEBUG=true
ALLOWED_ORIGINS=http://localhost:8080
DATABASE_URL=postgresql+psycopg://supportflow:$pw@db:5432/supportflow
SECRET_KEY=$sk
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
POSTGRES_USER=supportflow
POSTGRES_PASSWORD=$pw
POSTGRES_DB=supportflow
REDIS_PASSWORD=$rp
REDIS_URL=redis://:$rp@redis:6379/0

"@
[System.IO.File]::WriteAllText($envPath, $content, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Created backend\.env"
