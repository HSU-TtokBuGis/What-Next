# What-Next 휴대폰 테스트 실행기
#   lan    (기본) 같은 네트워크 휴대폰 → https://<PC IP>:8800  (자체 서명 인증서, 첫 접속 때 경고를 '계속')
#   tunnel cloudflared Quick Tunnel → https://xxxx.trycloudflare.com (LTE에서도 접속, cloudflared 설치 필요)
# 공통: 실제 모델(--start-models) + 판정 기록(--experiment-log → server/runs/sessions_*)
#
#   cd ai
#   powershell -ExecutionPolicy Bypass -File server/scripts/mobile_test.ps1            # lan
#   powershell -ExecutionPolicy Bypass -File server/scripts/mobile_test.ps1 -Mode tunnel
#   ... -Extra "--preset","gpu8"                                                          # 서버 옵션 추가
param(
    [ValidateSet("lan", "tunnel")] [string]$Mode = "lan",
    [int]$Port = 8800,
    [string[]]$Extra = @()
)
$ErrorActionPreference = "Stop"
$AI = (Resolve-Path "$PSScriptRoot\..\..").Path
$Py = Join-Path $AI ".venv\Scripts\python.exe"
$Server = Join-Path $AI "server\scripts\whatnext_server.py"
$Store = Join-Path $AI "server\runs\mobile_store"
& $Py (Join-Path $AI "server\scripts\prepare_mobile_store.py") --store $Store     # 승인된 Skill 4개 (없을 때만 생성)
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$Common = @("-u", $Server, "--start-models", "--experiment-log", "--save-frames", "--port", "$Port", "--store", $Store) + $Extra

if ($Mode -eq "lan") {
    & $Py @Common --host 0.0.0.0 --https
    exit $LASTEXITCODE
}

# ---- tunnel ----
$cf = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
foreach ($p in @("C:\Program Files (x86)\cloudflared\cloudflared.exe",          # winget(MSI) 설치 위치 — 같은 창에서는 PATH가 아직 안 바뀜
                  "C:\Program Files\cloudflared\cloudflared.exe",
                  (Join-Path $AI "runtime\cloudflared\cloudflared.exe"),
                  (Join-Path $env:USERPROFILE "Downloads\cloudflared-windows-amd64.exe"),
                  (Join-Path $env:USERPROFILE "Downloads\cloudflared.exe"))) {
    if (-not $cf -and (Test-Path $p)) { $cf = $p }
}
if (-not $cf) {
    Write-Host "cloudflared가 없습니다. 둘 중 하나로 설치한 뒤 다시 실행하세요 (무료, 계정 불필요):"
    Write-Host "  winget install --id Cloudflare.cloudflared"
    Write-Host "  또는 https://github.com/cloudflare/cloudflared/releases 의 cloudflared-windows-amd64.exe 를"
    Write-Host "     $AI\runtime\cloudflared\cloudflared.exe 로 저장"
    exit 1
}
$runs = Join-Path $AI "server\runs"
New-Item -ItemType Directory -Force $runs | Out-Null
$cfLog = Join-Path $runs "mobile_tunnel.log"
Remove-Item $cfLog -ErrorAction SilentlyContinue
$tun = Start-Process -FilePath $cf -ArgumentList @("tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$Port") -NoNewWindow -PassThru `
    -RedirectStandardError $cfLog -RedirectStandardOutput "$cfLog.out"
$url = $null
for ($i = 0; $i -lt 60 -and -not $url; $i++) {
    Start-Sleep -Seconds 1
    if (Test-Path $cfLog) {
        $m = Select-String -Path $cfLog -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
        if ($m) { $url = $m.Matches[0].Value }
    }
}
if (-not $url) { Write-Host "터널 주소를 얻지 못했습니다. $cfLog 확인"; Stop-Process -Id $tun.Id -Force; exit 1 }
Write-Host ""
Write-Host "  수행자 (휴대폰):  $url/        (서버에 'skills:' 줄이 나온 뒤 접속)"
Write-Host "  기존 화면:        $url/demo"
Write-Host "  전수자 (PC):      http://127.0.0.1:$Port/expert"
Write-Host "  주소를 아는 사람은 누구나 접속할 수 있습니다. 테스트가 끝나면 Ctrl+C로 종료하세요."
Write-Host ""
try { & $Py @Common --host 127.0.0.1 }        # 앞에서 실행 → Ctrl+C 때 서버가 모델 프로세스까지 정리
finally { if (-not $tun.HasExited) { Stop-Process -Id $tun.Id -Force } }
