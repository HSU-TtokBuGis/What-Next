# GPU 서버 연결 · 업로드/분석 측정

큰 전수자 영상이 들어와도 **업로드 → 분석 → 수행자 실시간 판정**이 한 번에 이어지게 하는 방법이다.
지금은 AI 담당 PC 한 대가 전부 하지만, 필요할 때 아래 스크립트로 GPU 서버를 바로 붙일 수 있다.
앱·백엔드 쪽은 **아무것도 바뀌지 않는다** (주소·API 그대로). AI 담당용 문서이고, 아래 PC 쪽 명령은 모두 `ai/` 폴더에서 실행한다.

## 1. 먼저 재 보기 — 진짜 문제가 업로드인지 분석인지

GPU 서버를 빌리기 전에 실제 휴대폰으로 재 본다. 서버를 켠 상태(mock이든 진짜든)에서 휴대폰 브라우저로:

```
http://<AI 서버 주소>/measure                 # 같은 Wi-Fi
https://xxxx.trycloudflare.com/measure?key=<키>   # 팀 공용 서버 (start_shared_ai.ps1이 보여 준 주소·키)
```

1. 영상을 고르고 **측정 시작**을 누른다. 큰 영상은 50 MB 조각으로 나눠 올리고, 끊기면 그 조각만 3번까지 다시 보낸다.
2. 화면에 업로드 속도(MB/s · Mbps), 걸린 시간, 분석 단계별 시간이 나온다.
3. 맨 아래 **결과 JSON**을 복사해 AI 담당에게 보낸다. 같은 영상을 Wi-Fi·LTE/5G로 한 번씩 재 보면 좋다.

> 측정할 때마다 `measure_…` 초안 레슨이 하나 생긴다 (전수자 '내 작업'에 보임, 승인 전이라 수행자 목록에는 안 나옴).
> 지우는 API는 없으니, 정리할 때는 서버를 끄고 store의 `skills/measure_*` 폴더를 지운다.

서버 쪽에서 모아 보기 (서버가 본문을 받은 기준이라, 휴대폰 결과와 비교하면 어디가 느린지 나뉜다):

```powershell
.\.venv\Scripts\python server\scripts\measure_report.py --store server\runs\team_store   # 팀 공용 서버
.\.venv\Scripts\python server\scripts\measure_report.py                                  # 기본 store
.\.venv\Scripts\python server\scripts\measure_report.py --json measure.json              # JSON으로 저장
```

| 값 | 어디에 | 뜻 |
|---|---|---|
| `payload.upload` | `GET /api/expert/jobs/{id}` | 업로드 크기·초·MB/s·조각 수 (`mode`: `single` 한 번에 / `split` 조각) |
| `timing.queue_seconds` | 같은 job | 분석을 시작하기까지 걸린 시간 = 앞 분석 기다리기(stage `queued`) + PC GPU 모델 교체(실시간 모델 내리고 8B 올리기, 약 10초). 원격 GPU를 쓰면 교체가 없어 줄어든다 |
| `timing.analysis_seconds` · `stages` | 같은 job | 분석 전체와 단계별 시간 (`structure`가 보통 가장 길다 = Qwen3-VL-8B) |
| `timing.analysis_per_video_second` | 같은 job | 분석 시간 ÷ 영상 길이. 3.0이면 2분 영상에 6분 |

예: AI 담당 PC(8 GB GPU)에서 9.8초 클립 → 대기 11.8초(모델 교체) + 분석 44.2초 = 배수 4.5, 가장 긴 단계 `structure` 21.5초.
실제 휴대폰 영상(1~3분)으로 재면 이 배수가 그대로 늘어나는지 확인한다.

**읽는 법**
- 업로드가 느리다 → 휴대폰 망 문제. 앱에서 720p/1080p로 줄여 찍기, Wi-Fi 안내. GPU 서버는 도움이 안 된다.
- 분석이 너무 길거나, 분석 중에 수행자 판정이 끊긴다 → 아래 2번(GPU 서버 붙이기)이 답이다.
- 업로드 한도: 조각 업로드는 최대 2 GB. 한 번에 올리기(`POST /api/expert/videos`)는 cloudflared 무료 터널에서 약 500 MB에서 막히므로 큰 영상은 조각 업로드를 쓴다.

## 2. GPU 서버 붙이기

### 두 가지 모드

| 모드 | GPU 서버가 하는 일 | AI 담당 PC가 하는 일 | 언제 |
|---|---|---|---|
| `analysis` (권장) | 전수자 영상 분석 모델(Qwen3-VL-8B)만 | AI 서버, 실시간 판정 모델, 저장소 | 분석하는 동안 PC GPU가 모델을 바꿔 끼우지 않아 **판정이 안 멈춘다**. 보낼 모델 약 5.4 GB |
| `full` | AI 서버 통째로 (모델·저장소 전부) | 없음 (꺼도 됨) | PC를 계속 켜 둘 수 없을 때. 모델 약 11 GB. 판정 요청도 GPU 서버까지 가므로 왕복 시간이 늘 수 있다 |

(`all` = 모델 전부를 GPU 서버에 두고 AI 서버만 PC에서. 보통 쓸 일이 없다.)

### 어떤 GPU를 쓰나 (무료부터)

| 후보 | 비용 | 메모 |
|---|---|---|
| 학교·연구실 GPU 서버 | 무료 | 가장 좋다. SSH만 되면 아래 그대로. 외부 주소가 없으면 cloudflared 터널이 대신 만들어 준다 |
| Kaggle Notebook (GPU T4) | 무료, 주당 사용 시간 제한 | 노트북 셀에서 `!bash ai/scripts/gpu/setup_linux.sh` 형태로. 세션이 끝나면 꺼진다 → 시연 당일용 |
| Google Colab 무료 (T4) | 무료, 세션 시간 제한·끊김 | Kaggle과 같은 방식. 끊길 수 있어 시연 직전 확인용 |
| RunPod · Vast.ai | 유료 (시간당) | 무료가 안 될 때만. 쓰고 나면 인스턴스를 꼭 멈춘다 |

VRAM 8 GB 이상이면 두 모드 모두 된다 (T4 16 GB OK).
무료 서비스의 시간 제한·정책은 바뀔 수 있으니 쓰기 전에 각 사이트에서 확인한다.

### 순서

**① GPU 서버에서 (처음 한 번, 15~30분)**

```bash
git clone -b feature/ai-server https://github.com/HSU-TtokBuGis/What-Next.git && cd What-Next
bash ai/scripts/gpu/setup_linux.sh
```
시스템 패키지(ffmpeg), Python 환경(`ai/.venv`), llama.cpp(b11960, CUDA 빌드), cloudflared를 설치한다.
환경 변수: `LLAMA_TAG`, `TORCH_INDEX`, `SKIP_TORCH=1` (torch가 이미 있는 이미지).

> 이 스크립트는 아직 실제 Linux GPU 서버에서 돌려 보지 않았다 (게이트웨이·원격 연결은 이 PC에서 터널까지 거쳐 확인함). 처음 쓸 때는 시간을 넉넉히 잡는다.

**② AI 담당 PC → GPU 서버로 모델 보내기** (모델은 git에 없다)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\gpu\push_to_gpu.ps1 -Target root@1.2.3.4 -Port 22 -Mode analysis
#   -Mode full -WithStore   AI 서버 통째로 + 실제 시연 레슨까지
#   -RemoteDir /workspace/What-Next   저장소를 받은 위치가 다를 때
```
Kaggle·Colab처럼 SSH가 없으면 모델 폴더를 데이터셋/드라이브로 올려 `ai/models/` 아래에 두면 된다.

**③ GPU 서버 켜기**

```bash
bash ai/scripts/gpu/start_gpu.sh analysis     # 또는 full,  주소가 이미 있으면 뒤에 --no-tunnel
```
끝에 연결 정보가 나온다 (메신저로만 공유, git에 올리지 않기). 키는 `ai/.gpu_key`에 저장된다.
```
REMOTE_GPU=https://xxxx.trycloudflare.com
REMOTE_KEY=wn-gpu-...
```

**④ AI 담당 PC에서 GPU 서버를 붙여 켜기** (`analysis`일 때)

```powershell
# 팀 공용 서버로 열 때
powershell -ExecutionPolicy Bypass -File scripts\start_shared_ai.ps1 -RemoteGpu https://xxxx.trycloudflare.com -RemoteKey wn-gpu-...
# 이 PC에서만
.\.venv\Scripts\python server\scripts\whatnext_server.py --start-models --remote-gpu https://xxxx.trycloudflare.com --remote-key wn-gpu-... --remote-models analysis
```
`full`이면 ④ 대신 GPU 서버가 보여 준 `AI_URL`·`AI_KEY`를 팀 백엔드에 그대로 알려 주면 된다 (헤더 `X-Access-Key`).

### 연결 확인 · 문제가 생기면

- (`analysis`) `https://xxxx.trycloudflare.com/health` → 키 없이도 `{"ok": true}`. 모델 상태까지 보려면 `X-Access-Key` 헤더를 붙인다.
- (`full`) `curl -H "X-Access-Key: <키>" https://xxxx.trycloudflare.com/api/skills`에서 레슨 목록이 나오면 된다.
- 분석을 시작했는데 "원격 GPU 서버의 qwen3-vl-8b에 연결할 수 없어요"가 뜬다 → GPU 서버가 꺼졌거나 터널 주소가 바뀐 것. ③을 다시 켜고 새 주소로 ④를 다시 한다 (무료 터널은 켤 때마다 주소가 바뀐다).
- 401 → 키가 다르다 (`ai/.gpu_key` 내용 확인).
- 로그: GPU 서버 `ai/server/runs/gateway.log` · `gpu_tunnel.log` · `ai_server.log`.

## 3. 구조 (참고)

```
휴대폰 ─▶ 팀 백엔드 ─▶ AI 서버 (AI 담당 PC) ──실시간 판정──▶ PC GPU (D1-2B · Qwen3.5-2B …)
                            │
                            └──전수자 영상 분석──▶ 모델 게이트웨이 (GPU 서버, Bearer 키) ─▶ Qwen3-VL-8B
```

- `server/whatnext/remote.py`: 어떤 모델을 원격으로 보낼지 정하고, 원격 요청에만 키를 붙인다.
- `server/scripts/model_gateway.py`: GPU 서버에서 `/{모델이름}/...`를 그 모델의 llama 서버로 넘긴다. 키가 없거나 틀리면 401, 없는 모델은 404.
- 테스트: `server/tests/test_remote_gpu.py` (주소 전환, 게이트웨이 통과, 키 검사).
