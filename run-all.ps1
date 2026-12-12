# 시드 → 백엔드(:8000) → 에이전트(:8200) → 프론트(:5173, 실제 연결 모드)를 한 번에 띄우고, -Stop으로 한 번에 끈다.
# 사용법은 README.md "한 번에 실행" 참고.
#
#   .\run-all.ps1              # 시드 다시 만들고 전부 띄움 (가짜 LLM: .env의 LLM_FAKE 그대로)
#   .\run-all.ps1 -NoSeed      # DB를 그대로 두고 띄움
#   .\run-all.ps1 -RealLLM     # 이번 실행만 진짜 LLM(LLM_FAKE=0). .env는 바꾸지 않음. 하루 무료 한도 주의
#   .\run-all.ps1 -Stop        # 이 스크립트가 띄운 프로세스 전부 종료
#   .\run-all.ps1 -SetupOnly   # 처음 설정(.venv, 패키지, .env)만 하고 끝냄
#
# 새 PC에서는 git clone 후 이 스크립트만 실행하면 된다. .venv가 없으면 만들고 패키지를 설치하며,
# .env가 없으면 .env.example을 복사해 SEED_PASSWORD·JWT_SECRET·SERVICE_TOKEN만 무작위로 채운다(가짜 LLM 모드).
# 이미 있는 .env는 건드리지 않는다. 진짜 LLM 키·주소는 직접 .env에 채워야 한다(레포에 없음).
#
# 비밀값은 .env에서 각 서비스가 직접 읽는다. 이 스크립트는 .env를 읽거나 출력하지 않는다.

param(
    [switch]$Stop,
    [switch]$NoSeed,
    [switch]$RealLLM,
    [string]$Models,
    [switch]$SetupOnly
)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$LogDir = Join-Path $Root 'logs'
$PidFile = Join-Path $LogDir 'run-all.pids'
$Py = Join-Path $Root '.venv\Scripts\python.exe'
$Ports = @{ backend = 8000; agent = 8200; frontend = 5173 }

function Stop-All {
    if (-not (Test-Path $PidFile)) { Write-Host '실행 중인 run-all 프로세스 기록이 없습니다.'; return }
    foreach ($line in Get-Content $PidFile) {
        $name, $procId = $line -split '='
        if (Get-Process -Id $procId -ErrorAction SilentlyContinue) {
            # /T: 자식 프로세스(uvicorn 워커, node, MCP 서버)까지 함께 종료
            & taskkill.exe /PID $procId /T /F | Out-Null
            Write-Host "종료: $name (PID $procId)"
        }
    }
    Remove-Item $PidFile -Force
    Write-Host '모두 종료했습니다.'
}

function Test-PortBusy([int]$port) {
    [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Wait-Port([int]$port, [string]$name, [int]$seconds = 60) {
    # 포트가 열리면(Listen) 준비된 것으로 본다. Invoke-WebRequest는 PS 5.1에서 멈추는 경우가 있어 쓰지 않음.
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-PortBusy $port) { Write-Host "  $name 준비됨: 포트 $port"; return }
        Start-Sleep -Milliseconds 500
    }
    throw "$name 이(가) $seconds 초 안에 뜨지 않았습니다. logs\$name.err.log 를 확인하세요."
}

function Start-Svc([string]$name, [string]$file, [string[]]$argList, [string]$dir) {
    $p = Start-Process -FilePath $file -ArgumentList $argList -WorkingDirectory $dir -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $LogDir "$name.log") -RedirectStandardError (Join-Path $LogDir "$name.err.log")
    Add-Content -Path $PidFile -Value "$name=$($p.Id)"
    Write-Host "시작: $name (PID $($p.Id))"
}

if ($Stop) { Stop-All; exit 0 }

# --- 처음 설정(새 PC) ---
function New-RandomHex([int]$bytes) {
    $buf = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buf)
    -join ($buf | ForEach-Object { $_.ToString('x2') })
}
if (-not (Test-Path $Py)) {
    Write-Host '.venv가 없어 새로 만들고 패키지를 설치합니다(몇 분 걸릴 수 있음)...' -ForegroundColor Yellow
    & py -3 -m venv (Join-Path $Root '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Python 3 설치가 필요합니다(py -3 실행 불가).' }
    & $Py -m pip install -q -r (Join-Path $Root 'backend\requirements.txt') -r (Join-Path $Root 'mcp\requirements.txt') -r (Join-Path $Root 'agent\requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw '패키지 설치 실패.' }
}
$EnvFile = Join-Path $Root '.env'
if (-not (Test-Path $EnvFile)) {
    Copy-Item (Join-Path $Root '.env.example') $EnvFile
    $seedPw = New-RandomHex 6
    $lines = Get-Content $EnvFile -Encoding UTF8 | ForEach-Object {
        if ($_ -match '^SEED_PASSWORD=\s*$') { "SEED_PASSWORD=$seedPw" }
        elseif ($_ -match '^JWT_SECRET=\s*$') { "JWT_SECRET=$(New-RandomHex 32)" }
        elseif ($_ -match '^SERVICE_TOKEN=\s*$') { "SERVICE_TOKEN=$(New-RandomHex 24)" }
        else { $_ }
    }
    Set-Content -Path $EnvFile -Value $lines -Encoding UTF8
    Write-Host '.env를 새로 만들었습니다(가짜 LLM 모드). 관리자 로그인 비밀번호(이 PC 전용):' -ForegroundColor Yellow
    Write-Host "  $seedPw" -ForegroundColor Yellow
    Write-Host '  진짜 LLM을 쓰려면 .env에 모델 키·주소를 직접 채우세요(레포에는 없습니다).'
}
if ($SetupOnly) { Write-Host '처음 설정을 마쳤습니다.' -ForegroundColor Green; exit 0 }
if (Test-Path $PidFile) { throw "이미 실행 중인 기록이 있습니다. 먼저 .\run-all.ps1 -Stop 으로 끄세요." }
foreach ($k in $Ports.Keys) {
    if (Test-PortBusy $Ports[$k]) { throw "포트 $($Ports[$k]) ($k) 를 이미 다른 프로그램이 쓰고 있습니다. 그 프로그램을 끄고 다시 실행하세요." }
}
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

# 이번 실행에만 적용되는 환경변수(.env보다 우선. 각 서비스는 load_dotenv(override=False)).
$env:VITE_API_MODE = 'real'
$env:PYTHONUTF8 = '1'
if ($Models) { $env:LLM_MODELS = $Models; Write-Host "모델 고정(이번 실행만): $Models" -ForegroundColor Yellow }
if ($RealLLM) {
    $env:LLM_FAKE = '0'
    Write-Host '진짜 LLM 모드(LLM_FAKE=0)로 띄웁니다. 무료 한도: 하루 50회·분당 20회, 프로젝트 예산 45회.' -ForegroundColor Yellow
}

if (-not $NoSeed) {
    Write-Host '시드: DB를 새로 만듭니다...'
    & $Py (Join-Path $Root 'backend\seed\seed.py')
    if ($LASTEXITCODE -ne 0) { throw '시드 실패. .env의 SEED_PASSWORD를 확인하세요.' }
}

try {
    Start-Svc 'backend' $Py @('-m', 'uvicorn', 'app.main:app', '--port', '8000') (Join-Path $Root 'backend')
    Wait-Port 8000 'backend'

    Start-Svc 'agent' $Py @('-m', 'uvicorn', 'cs_agent.server:app', '--port', '8200') (Join-Path $Root 'agent')
    Wait-Port 8200 'agent'

    $front = Join-Path $Root 'frontend'
    if (-not (Test-Path (Join-Path $front 'node_modules'))) {
        Write-Host '프론트 패키지 설치(npm install)...'
        Push-Location $front; npm install; Pop-Location
    }
    Start-Svc 'frontend' 'npm.cmd' @('run', 'dev') $front
    Wait-Port 5173 'frontend' 90
}
catch {
    Write-Host $_ -ForegroundColor Red
    Write-Host '띄운 것을 정리합니다.'
    Stop-All
    exit 1
}

Write-Host ''
Write-Host '준비 완료' -ForegroundColor Green
Write-Host '  고객센터   http://localhost:5173/        (시나리오 고객을 골라 로그인)'
Write-Host '  관리자     http://localhost:5173/admin   (로그인 비밀번호는 .env의 SEED_PASSWORD)'
Write-Host '로그: logs\*.log   끄기: .\run-all.ps1 -Stop'
