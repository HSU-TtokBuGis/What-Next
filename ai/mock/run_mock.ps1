# 가짜 AI 서버 실행기 (Windows PowerShell) — GPU 없어도 된다
#
#   powershell -ExecutionPolicy Bypass -File ai\mock\run_mock.ps1                    # http://127.0.0.1:8800
#   powershell -ExecutionPolicy Bypass -File ai\mock\run_mock.ps1 --reset            # 질문·요청·새 작업을 지우고 처음 상태로
#   powershell -ExecutionPolicy Bypass -File ai\mock\run_mock.ps1 --port 8801 --check pass --latency-ms 2000
#   powershell -ExecutionPolicy Bypass -File ai\mock\run_mock.ps1 --host 0.0.0.0     # 다른 기기(휴대폰·다른 PC)에서도 접속
#
# 처음 한 번은 ai\mock\.venv에 패키지 3개(numpy, pillow, opencv-python-headless)를 설치한다.
# 뒤에 붙인 옵션은 그대로 mock_ai_server.py에 넘긴다 (전체 옵션: --help). 끄기: Ctrl+C
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$venv = Join-Path $here ".venv"
$vpy = Join-Path $venv "Scripts\python.exe"

function Find-Python {
    foreach ($c in @(@("py", "-3"), @("python"), @("python3"))) {
        $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $a = @($c | Select-Object -Skip 1) + @("-c", "import sys; print('%d.%d' % sys.version_info[:2])")
        try { $v = & $c[0] @a 2>$null } catch { continue }
        if ($v -and [version]$v -ge [version]"3.11") { return , $c }
    }
    return $null
}

if (-not (Test-Path $vpy)) {
    $py = Find-Python
    if (-not $py) { throw "Python 3.11 이상이 필요해요 (https://www.python.org/downloads/ — 설치할 때 'Add to PATH' 체크)" }
    Write-Host "가짜 AI 서버용 Python 환경을 만드는 중 (처음 한 번, 1~2분)..."
    $pargs = @($py | Select-Object -Skip 1) + @("-m", "venv", $venv)
    & $py[0] @pargs
    & $vpy -m pip install -q --disable-pip-version-check -r (Join-Path $here "requirements.txt")
    if ($LASTEXITCODE -ne 0) { Remove-Item -Recurse -Force $venv; throw "패키지 설치에 실패했어요. 인터넷 연결을 확인하고 다시 실행해 주세요." }
}
$env:PYTHONIOENCODING = "utf-8"
& $vpy -u (Join-Path $here "mock_ai_server.py") @args
