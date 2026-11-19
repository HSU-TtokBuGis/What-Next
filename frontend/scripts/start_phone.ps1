# What-Next 모바일 앱 휴대폰 실행기 (Expo Go)
#   AI 서버(실제 모델) + 백엔드 + 백엔드 터널(cloudflared) + Expo 개발 서버(터널)
#   휴대폰: Play 스토어/App Store에서 'Expo Go' 설치 → 이 창에 나오는 QR 코드를 스캔
#
#   powershell -ExecutionPolicy Bypass -File frontend\scripts\start_phone.ps1
#   ... -Lan        같은 Wi-Fi에서 터널 없이 (더 빠름, PC IP로 접속)
#   ... -NoAi       AI 서버를 따로 띄워 둔 경우
param(
    [switch]$Lan,
    [switch]$NoAi,
    [int]$AiPort = 8800,
    [int]$BackendPort = 8900
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
$AI = Join-Path $Root "ai"
$Py = Join-Path $AI ".venv\Scripts\python.exe"
$runs = Join-Path $AI "server\runs"
New-Item -ItemType Directory -Force $runs | Out-Null
$procs = @()

function Start-CfTunnel([int]$Port, [string]$Name) {
    # cloudflared 무료 터널(로그인 필요 없음) → https://….trycloudflare.com
    $log = Join-Path $runs "$Name.log"
    Remove-Item $log -ErrorAction SilentlyContinue
    $p = Start-Process -FilePath $cf -ArgumentList @("tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$Port") -NoNewWindow -PassThru `
        -RedirectStandardError $log -RedirectStandardOutput "$log.out"
    $url = $null
    for ($i = 0; $i -lt 60 -and -not $url; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Path $log) { $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1; if ($m) { $url = $m.Matches[0].Value } }
    }
    return @{ Proc = $p; Url = $url }
}

# 1) AI 서버 (새 창: 모델 로그 확인용, 끝낼 때 그 창에서 Ctrl+C)
if (-not $NoAi) {
    $Store = Join-Path $AI "server\runs\mobile_store"
    & $Py (Join-Path $AI "server\scripts\prepare_mobile_store.py") --store $Store
    $aiArgs = "-NoExit", "-Command", "& '$Py' -u '$(Join-Path $AI 'server\scripts\whatnext_server.py')' --start-models --experiment-log --save-frames --port $AiPort --store '$Store' --host 127.0.0.1"
    Start-Process powershell -ArgumentList $aiArgs | Out-Null
    Write-Host "AI 서버를 새 창에서 시작했어요 (모델 준비에 1~2분, 'skills:' 줄이 나오면 준비 완료)"
}

# 2) 백엔드
$env:PORT = "$BackendPort"; $env:HOST = "0.0.0.0"; $env:AI_URL = "http://127.0.0.1:$AiPort"
$be = Start-Process node -ArgumentList "--disable-warning=ExperimentalWarning", (Join-Path $Root "backend\src\server.js") -NoNewWindow -PassThru `
    -RedirectStandardOutput (Join-Path $runs "backend.log") -RedirectStandardError (Join-Path $runs "backend.err.log")
$procs += $be

# 3) 휴대폰이 백엔드에 닿는 주소
if ($Lan) {
    $ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch "^(127|169\.254)\." -and $_.PrefixOrigin -ne "WellKnown" } | Select-Object -First 1).IPAddress
    $api = "http://${ip}:$BackendPort"
} else {
    $cf = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
    foreach ($p in @("C:\Program Files (x86)\cloudflared\cloudflared.exe", "C:\Program Files\cloudflared\cloudflared.exe")) { if (-not $cf -and (Test-Path $p)) { $cf = $p } }
    if (-not $cf) { Write-Host "cloudflared가 없어요: winget install --id Cloudflare.cloudflared  (또는 -Lan)"; Stop-Process -Id $be.Id -Force; exit 1 }
    $tun = Start-CfTunnel $BackendPort "backend_tunnel"
    $procs += $tun.Proc
    $api = $tun.Url
    if (-not $api) { Write-Host "백엔드 터널 주소를 얻지 못했어요: $(Join-Path $runs backend_tunnel.log)"; $procs | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }; exit 1 }
}
Write-Host ""
Write-Host "  백엔드 주소 (앱 기본값):  $api"
Write-Host "  앱 화면 오른쪽 위 ⚙ 설정에서 바꿀 수 있어요."
Write-Host "  주소를 아는 사람은 누구나 접속할 수 있어요. 끝나면 Ctrl+C."
Write-Host ""

# 4) Expo 개발 서버 (QR 코드). 앱이 처음 켜질 때 이 백엔드 주소를 쓴다
#    Expo 기본 터널(--tunnel)은 Expo 로그인이 필요해서, 앱 코드(Metro 8081)도 cloudflared 터널로 연다
$env:EXPO_PUBLIC_API_URL = $api
#    iPhone Expo Go는 터널 주소로 열 때 Expo 계정 로그인이 필요하다(무료).
#    로그인돼 있으면 Expo 터널, 아니면 cloudflared 터널(Android만 됨)
$expoTunnel = $false
if (-not $Lan) {
    Push-Location (Join-Path $Root "frontend")
    $who = ""; $ok = $false
    try { $who = (cmd /c "npx expo whoami 2>nul" | Out-String).Trim(); $ok = ($LASTEXITCODE -eq 0) } catch { }
    Pop-Location
    if ($ok -and $who -and $who -notmatch "Not logged in") {
        $expoTunnel = $true
        Write-Host "Expo 계정($who)으로 터널을 열어요 — iPhone은 Expo Go에서도 같은 계정으로 로그인하세요."
    } else {
        Write-Host "Expo 로그인이 없어 cloudflared 터널로 열어요 (Android 전용). iPhone은 'cd frontend; npx expo login' 후 다시 실행."
        $mt = Start-CfTunnel 8081 "metro_tunnel"
        if (-not $mt.Url) { Write-Host "앱 코드 터널 주소를 얻지 못했어요 (-Lan 으로 해 보세요)"; $procs | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }; exit 1 }
        $procs += $mt.Proc
        $env:EXPO_PACKAGER_PROXY_URL = $mt.Url
        Write-Host "  앱 코드 주소: $($mt.Url)"
    }
}
Push-Location (Join-Path $Root "frontend")
try {
    if ($expoTunnel) { npx expo start --tunnel --port 8081 --clear } else { npx expo start --lan --port 8081 --clear }
} finally {
    Pop-Location
    $procs | ForEach-Object { if (-not $_.HasExited) { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue } }
}
