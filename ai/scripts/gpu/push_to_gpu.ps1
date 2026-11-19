# AI 담당 PC → GPU 서버로 모델 파일 보내기 (SSH, Windows 11에 들어 있는 scp 사용)
#
#   powershell -ExecutionPolicy Bypass -File ai\scripts\gpu\push_to_gpu.ps1 -Target root@123.45.67.89 -Port 22 -Mode analysis
#   ... -Mode full              AI 서버 통째로 돌릴 모델 전부 (약 11 GB)
#   ... -Mode full -WithStore   + 실제 시연 레슨(사진·영상 포함, server/data/store) — 공개 저장소에는 없는 것
#   ... -RemoteDir /workspace/What-Next   GPU 서버에서 저장소를 받은 위치 (기본 ~/What-Next)
#
# analysis = qwen3-vl-8b (약 5.4 GB) · full = d1-2b, qwen3.5-2b, qwen3-vl-8b, grounding-dino-tiny, dinov2-base·small, mediapipe
# RunPod·Vast.ai는 인스턴스 화면에 'SSH over exposed TCP' 주소(예: root@1.2.3.4 -p 40022)가 나온다.
param(
    [Parameter(Mandatory = $true)][string]$Target,
    [int]$Port = 22,
    [ValidateSet("analysis", "full")][string]$Mode = "analysis",
    [string]$RemoteDir = "~/What-Next",
    [switch]$WithStore,
    [switch]$WithOptional
)
$ErrorActionPreference = "Stop"
$AI = (Resolve-Path "$PSScriptRoot\..\..").Path
$models = if ($Mode -eq "analysis") { @("qwen3-vl-8b") } else {
    @("d1-2b", "qwen3.5-2b", "qwen3-vl-8b", "grounding-dino-tiny", "dinov2-base", "dinov2-small", "mediapipe-hand-landmarker") }
if ($WithOptional) { $models += @("lfm3-vl-2b", "multilingual-e5-small") }
foreach ($m in $models) { if (-not (Test-Path (Join-Path $AI "models\$m"))) { throw "이 PC에 모델이 없어요: ai\models\$m" } }
$gb = [math]::Round((($models | ForEach-Object { (Get-ChildItem (Join-Path $AI "models\$_") -Recurse -File | Measure-Object Length -Sum).Sum }) | Measure-Object -Sum).Sum / 1GB, 1)
Write-Host "보낼 모델: $($models -join ', ')  (약 $gb GB) → ${Target}:$RemoteDir/ai/models"
& ssh -p $Port $Target "mkdir -p $RemoteDir/ai/models"
if ($LASTEXITCODE -ne 0) { throw "SSH 접속 실패: 주소·포트·키를 확인해 주세요 (ssh -p $Port $Target)" }
foreach ($m in $models) {
    Write-Host "  $m 보내는 중…"
    & scp -P $Port -r -q (Join-Path $AI "models\$m") "${Target}:$RemoteDir/ai/models/"
    if ($LASTEXITCODE -ne 0) { throw "보내기 실패: $m" }
}
if ($WithStore) {
    Write-Host "  실제 시연 레슨(server/data/store/skills) 보내는 중…"
    & ssh -p $Port $Target "mkdir -p $RemoteDir/ai/server/data/store"
    & scp -P $Port -r -q (Join-Path $AI "server\data\store\skills") "${Target}:$RemoteDir/ai/server/data/store/"
    if ($LASTEXITCODE -ne 0) { throw "보내기 실패: store" }
}
Write-Host "끝. GPU 서버에서:  bash ai/scripts/gpu/start_gpu.sh $(if ($Mode -eq 'analysis') { 'analysis' } else { 'full' })"
