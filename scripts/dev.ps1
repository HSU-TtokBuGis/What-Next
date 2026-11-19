# What-Next 팀 개발 실행기 (Windows PowerShell) — GPU 없어도 된다
#
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1                       # 가짜 AI 서버 + 백엔드
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Expo                 # + 앱(Expo Go, 같은 Wi-Fi 휴대폰)
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Ai https://xxxx.trycloudflare.com -AiKey wn-...   # 팀 공용 진짜 AI
#   ... -Reset        가짜 AI 서버의 질문·요청·새 작업을 지우고 처음 상태로
#   ... -Check pass   가짜 판정 시나리오 (normal | pass | never | error). 실행 중에는 POST http://127.0.0.1:8800/mock/config
#
# 결과: 백엔드 http://127.0.0.1:8900  (앱은 이 주소 하나만 안다)   가짜 AI 서버 http://127.0.0.1:8800
# 설명서: docs/TEAM_DEV.md   AI API: docs/AI_API_GUIDE.md
param(
    [string]$Ai = "mock",
    [string]$AiKey = "",
    [switch]$Expo,
    [switch]$Reset,
    [string]$Check = "",
    [int]$BackendPort = 8900,
    [int]$MockPort = 8800
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot\..").Path
$procs = @()
$logs = Join-Path $Root "scripts\.logs"
New-Item -ItemType Directory -Force $logs | Out-Null

function Find-Python {
    foreach ($c in @(@("py", "-3"), @("python"), @("python3"))) {
        $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $args2 = @($c | Select-Object -Skip 1) + @("-c", "import sys; print('%d.%d' % sys.version_info[:2])")
        try { $v = & $c[0] @args2 2>$null } catch { continue }
        if ($v -and [version]$v -ge [version]"3.11") { return , $c }
    }
    return $null
}

try {
    # ---------- 1) AI 서버 ----------
    if ($Ai -eq "mock") {
        $venv = Join-Path $Root "ai\mock\.venv"
        $vpy = Join-Path $venv "Scripts\python.exe"
        if (-not (Test-Path $vpy)) {
            $py = Find-Python
            if (-not $py) { throw "Python 3.11 이상이 필요해요 (https://www.python.org/downloads/ — 설치 때 'Add to PATH' 체크)" }
            Write-Host "가짜 AI 서버용 Python 환경을 만드는 중 (처음 한 번, 1~2분)..."
            $pargs = @($py | Select-Object -Skip 1) + @("-m", "venv", $venv)
            & $py[0] @pargs
            & $vpy -m pip install -q --disable-pip-version-check -r (Join-Path $Root "ai\mock\requirements.txt")
        }
        $margs = @("-u", (Join-Path $Root "ai\mock\mock_ai_server.py"), "--port", "$MockPort")
        if ($Reset) { $margs += "--reset" }
        if ($Check) { $margs += @("--check", $Check) }
        $mock = Start-Process $vpy -ArgumentList $margs -NoNewWindow -PassThru -RedirectStandardOutput (Join-Path $logs "mock_ai.log") -RedirectStandardError (Join-Path $logs "mock_ai.err.log")
        $procs += $mock
        $aiUrl = "http://127.0.0.1:$MockPort"
        $ok = $false
        for ($i = 0; $i -lt 60 -and -not $ok; $i++) { Start-Sleep -Milliseconds 500; try { $ok = (Invoke-WebRequest "$aiUrl/mock" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { } }
        if (-not $ok) { throw "가짜 AI 서버가 뜨지 않았어요: scripts\.logs\mock_ai.err.log" }
        Write-Host "가짜 AI 서버  $aiUrl   (시나리오 보기·바꾸기: $aiUrl/mock)"
    } else {
        $aiUrl = $Ai.TrimEnd("/")
        if (-not $AiKey) { Write-Host "주의: -AiKey 없이 공용 AI 서버에 접속하면 401(접속 키)로 거절돼요." }
        Write-Host "공용 AI 서버  $aiUrl"
    }

    # ---------- 2) 백엔드 ----------
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "Node.js 22.13 이상이 필요해요 (https://nodejs.org)" }
    $env:PORT = "$BackendPort"; $env:HOST = "0.0.0.0"; $env:AI_URL = $aiUrl; $env:AI_KEY = $AiKey
    $be = Start-Process node -ArgumentList "--disable-warning=ExperimentalWarning", (Join-Path $Root "backend\src\server.js") -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $logs "backend.log") -RedirectStandardError (Join-Path $logs "backend.err.log")
    $procs += $be
    $h = $null
    for ($i = 0; $i -lt 40 -and -not $h; $i++) { Start-Sleep -Milliseconds 500; try { $h = Invoke-RestMethod "http://127.0.0.1:$BackendPort/api/v1/health" -TimeoutSec 15 } catch { } }
    if (-not $h) { throw "백엔드가 뜨지 않았어요: scripts\.logs\backend.err.log" }
    $state = if ($h.ai) { "AI 연결됨" } elseif ($h.ai_error -eq "AI_KEY") { "AI 접속 키가 틀렸어요 (-AiKey 확인)" } else { "AI 서버에 연결하지 못했어요 (주소·서버 켜짐 확인)" }
    Write-Host "백엔드       http://127.0.0.1:$BackendPort   ($state)"

    # ---------- 3) 앱 ----------
    if ($Expo) {
        $ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch "^(127|169\.254)\." -and $_.PrefixOrigin -ne "WellKnown" } | Select-Object -First 1).IPAddress
        $env:EXPO_PUBLIC_API_URL = "http://${ip}:$BackendPort"
        Write-Host "앱 → 백엔드  $($env:EXPO_PUBLIC_API_URL)   (휴대폰과 PC가 같은 Wi-Fi여야 해요. Windows 방화벽이 물으면 '허용')"
        Push-Location (Join-Path $Root "frontend")
        try {
            if (-not (Test-Path "node_modules")) { npm install }
            npx expo start --lan --clear
        } finally { Pop-Location }
    } else {
        Write-Host ""
        Write-Host "앱 실행 (다른 창):  cd frontend; npx expo start --web     → 브라우저에서 http://localhost:8081/?api=http://127.0.0.1:$BackendPort"
        Write-Host "휴대폰으로 보려면:  scripts\dev.ps1 -Expo"
        Write-Host "끝내려면 Ctrl+C"
        while ($true) {
            Start-Sleep -Seconds 2
            foreach ($p in $procs) { if ($p.HasExited) { throw "프로세스가 멈췄어요 (scripts\.logs 확인)" } }
        }
    }
} finally {
    $procs | ForEach-Object { if ($_ -and -not $_.HasExited) { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue } }
}
