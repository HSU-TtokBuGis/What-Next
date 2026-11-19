# What-Next 팀 공용 AI 서버 (AI 담당 PC에서 실행)
#   진짜 AI 서버(GPU 모델) + 접속 키 + cloudflared 무료 터널 → 팀원 백엔드가 인터넷으로 접속
#
#   powershell -ExecutionPolicy Bypass -File ai\scripts\start_shared_ai.ps1
#   ... -NewKey      접속 키를 새로 만든다 (키가 새어 나갔을 때. 팀원에게 새 키를 다시 알려야 한다)
#   ... -Store <폴더> 다른 store를 쓴다 (기본: ai/server/runs/team_store, Skill 4개 승인 상태로 자동 준비)
#   ... -RemoteGpu https://xxxx -RemoteKey <키>   전수자 영상 분석을 원격 GPU 서버(ai/scripts/gpu/start_gpu.sh analysis)로 →
#                                               이 PC GPU는 실시간 판정만 하므로 분석 중에도 판정이 멈추지 않는다
#
# 팀원에게 알려 줄 것: 마지막에 나오는 AI_URL, AI_KEY 두 줄 (터널 주소는 켤 때마다 바뀐다)
param(
    [switch]$NewKey,
    [string]$Store = "",
    [int]$Port = 8800,
    [string]$RemoteGpu = "",
    [string]$RemoteKey = "",
    [string]$RemoteModels = "analysis"
)
$ErrorActionPreference = "Stop"
$AI = (Resolve-Path "$PSScriptRoot\..").Path
$Py = Join-Path $AI ".venv\Scripts\python.exe"
$runs = Join-Path $AI "server\runs"
New-Item -ItemType Directory -Force $runs | Out-Null
if (-not $Store) { $Store = Join-Path $runs "team_store" }

# 1) 접속 키 (ai/.shared_ai_key, git 제외). 없거나 -NewKey면 새로 만든다
$keyFile = Join-Path $AI ".shared_ai_key"
if ($NewKey -or -not (Test-Path $keyFile)) {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $key = "wn-" + ([Convert]::ToBase64String($bytes) -replace '[+/=]', '').Substring(0, 28)
    Set-Content -Path $keyFile -Value $key -Encoding ascii -NoNewline
    Write-Host "새 접속 키를 만들었어요 ($keyFile)"
}
$key = (Get-Content $keyFile -Raw).Trim()

# 2) cloudflared
$cf = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
foreach ($p in @("C:\Program Files (x86)\cloudflared\cloudflared.exe", "C:\Program Files\cloudflared\cloudflared.exe")) { if (-not $cf -and (Test-Path $p)) { $cf = $p } }
if (-not $cf) { Write-Host "cloudflared가 없어요: winget install --id Cloudflare.cloudflared"; exit 1 }

# 3) store 준비 + 진짜 AI 서버 (새 창: 모델 로그 확인용. 끝낼 때 그 창에서 Ctrl+C)
& $Py (Join-Path $AI "server\scripts\prepare_mobile_store.py") --store $Store
$env:WHATNEXT_ACCESS_KEY = $key
$remoteArgs = if ($RemoteGpu) { " --remote-gpu '$RemoteGpu' --remote-key '$RemoteKey' --remote-models $RemoteModels" } else { "" }
$aiArgs = "-NoExit", "-Command", "`$env:WHATNEXT_ACCESS_KEY='$key'; & '$Py' -u '$(Join-Path $AI 'server\scripts\whatnext_server.py')' --start-models --experiment-log --save-frames --port $Port --store '$Store' --host 127.0.0.1$remoteArgs"
$aiWin = Start-Process powershell -ArgumentList $aiArgs -PassThru
Write-Host "AI 서버를 새 창에서 시작했어요 (모델 준비 1~2분, 'skills:' 줄이 나오면 준비 완료)"

# 4) 터널
$log = Join-Path $runs "shared_ai_tunnel.log"
Remove-Item $log -ErrorAction SilentlyContinue
$tun = Start-Process -FilePath $cf -ArgumentList @("tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$Port") -NoNewWindow -PassThru `
    -RedirectStandardError $log -RedirectStandardOutput "$log.out"
$url = $null
for ($i = 0; $i -lt 60 -and -not $url; $i++) {
    Start-Sleep -Seconds 1
    if (Test-Path $log) { $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1; if ($m) { $url = $m.Matches[0].Value } }
}
if (-not $url) { Write-Host "터널 주소를 얻지 못했어요: $log"; Stop-Process -Id $tun.Id -Force -ErrorAction SilentlyContinue; exit 1 }

# 5) 모델 준비를 기다렸다가 키로 접속 확인
Write-Host "모델 준비를 기다리는 중..."
$ready = $false
for ($i = 0; $i -lt 180 -and -not $ready; $i++) {
    Start-Sleep -Seconds 2
    try { $r = Invoke-WebRequest "http://127.0.0.1:$Port/api/skills" -Headers @{ "X-Access-Key" = $key } -UseBasicParsing -TimeoutSec 5; $ready = $r.StatusCode -eq 200 } catch { }
}
# 새 터널 주소는 인터넷에서 닿기까지 몇 초~수십 초 걸린다 → 터널을 거쳐 접속되는지 확인한 뒤 알린다
$viaTunnel = $false
for ($i = 0; $i -lt 30 -and $ready -and -not $viaTunnel; $i++) {
    try { $viaTunnel = (Invoke-WebRequest "$url/api/skills" -Headers @{ "X-Access-Key" = $key } -UseBasicParsing -TimeoutSec 10).StatusCode -eq 200 } catch { Start-Sleep -Seconds 2 }
}
Write-Host ""
Write-Host "==================== 팀원에게 보낼 내용 ===================="
Write-Host "  AI_URL=$url"
Write-Host "  AI_KEY=$key"
Write-Host "  (팀원: 백엔드의 AI 서버 주소를 AI_URL로 바꾸고, AI 서버로 가는 모든 요청에 헤더 X-Access-Key: <AI_KEY>를 붙인다. 자세한 것은 ai/README.md)"
Write-Host "==========================================================="
if (-not $ready) { Write-Host "아직 AI 서버가 응답하지 않아요. AI 서버 창의 로그를 확인하세요." }
elseif (-not $viaTunnel) { Write-Host "AI 서버는 켜졌지만 터널 주소로는 아직 접속되지 않아요. 1분쯤 뒤에 팀원이 다시 시도하면 돼요." }
else { Write-Host "터널을 거쳐 접속 확인 완료 (접속 키 사용)." }
Write-Host "주의: 터널 주소는 이 창을 다시 켤 때마다 바뀌어요. 키는 그대로예요 (바꾸려면 -NewKey)."
Write-Host "      GPU가 하나라 여러 명이 동시에 레슨하면 서로 느려져요. 통합 테스트·시연 때만 켜 두세요."
Write-Host "끝내려면 Ctrl+C (터널이 닫혀요). AI 서버 창도 Ctrl+C로 닫으세요."
try {
    while (-not $tun.HasExited) { Start-Sleep -Seconds 2 }
} finally {
    if (-not $tun.HasExited) { Stop-Process -Id $tun.Id -Force -ErrorAction SilentlyContinue }
}
