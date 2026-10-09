# 전수 영상 → Skill Draft 독립 실험

Backend/Frontend와 연결하지 않는다. 네스프레소 촬영 영상 1개에서 사람이 검토할
작업 초안을 얻는 실험이다. 정답 7단계는 코드나 프롬프트에 넣지 않는다.
RAG, DB, 서버, Agent, Tracking, 검출/분할 모델은 사용하지 않는다.

## 준비와 실행

Python 3.10 이상과 `ffmpeg`, `ffprobe`가 PATH에 있어야 한다.
Windows는 FFmpeg를 설치한 뒤 `bin` 디렉터리를 PATH에 추가하고 터미널을 다시 연다.
WSL Ubuntu에서는 `sudo apt update && sudo apt install ffmpeg`로 설치한다.
`ffmpeg -version`, `ffprobe -version`으로 확인할 수 있다.

1. 실제 작업하면서 설명한 영상을 `ai/test/samples/expert_video.mp4`에 넣는다.
2. 프로젝트 최상위에서 실행한다.

```sh
python ai/test/test_skill_draft.py
```

기본은 **mock**이다. Python 추가 패키지/API Key 없이 실제 영상의 메타데이터,
음성 WAV, 2초 간격 프레임을 추출하고 AI 부분만 가상 데이터로 전체 흐름을 검증한다.
첫 프레임은 0초이며 `frame_0000.0.jpg`, `frame_0002.0.jpg`처럼 저장한다.
프레임 시점은 요청한 샘플링 시각이며 정확한 동작 시작/종료 시각은 아니다.

Mock STT는 명시적인 가상 문장 1개, VLM의 행동/대상/상태는 null,
초안은 연결 검증용 Step 1개다. **실제 커피 작업을 분석한 결과가 아니다.**
음성 트랙이 없는 영상은 STT가 빈 배열이 된다. 실제 모드는 프레임만으로 계속 진행한다.
영상이 없거나 손상되면 안내와 실패 요약을 기록하고 종료 코드 1로 종료한다.
네스프레소 실제 영상은 저장소에 포함되지 않는다.

다른 영상/출력 위치도 지정할 수 있다.

```sh
python ai/test/test_skill_draft.py --video "path/to/video.mp4" --output-dir "ai/test/outputs/trial2"
```

## 실제 API 실험

OpenAI adapter가 구현되어 있다. 실제 실행 시 음성과 프레임/전사 자료가 API로 전송되고
STT 1회, 프레임당 VLM 1회, 전체 구조화 LLM 1회를 호출한다.
처음에는 짧은 영상으로 실험한다. 키가 있어도 기본 명령은 계속 mock이며,
명시적으로 `--provider openai`를 지정해야 실제 API를 사용한다.

```sh
python -m pip install -r ai/requirements.txt
```

PowerShell:

```powershell
$env:OPENAI_API_KEY = "your-api-key"
python ai/test/test_skill_draft.py --provider openai
```

WSL:

```sh
export OPENAI_API_KEY="your-api-key"
python ai/test/test_skill_draft.py --provider openai
```

키가 없으면 안내 후 모든 AI 단계를 mock으로 전환한다. `.env` 자동 로딩은 하지 않는다.
키가 있지만 API 호출/응답 검증에 실패하면 실패로 기록한다. 성공한 mock으로 위장하지 않는다.
STT는 timestamp를 위해 `whisper-1`의 `verbose_json`과 segment timestamp를 사용한다.
VLM/LLM 기본 모델은 `gpt-4o-mini`이며 `WHAT_NEXT_VLM_MODEL`, `WHAT_NEXT_LLM_MODEL`
환경변수로 변경할 수 있다. VLM은 이미지 입력과 JSON 모드를 지원하는 모델이어야 한다.
현재는 오디오 분할을 구현하지 않았으므로 WAV가 25 MB 미만인 짧은 영상만 지원한다.

API 형식 참고: [STT 공식 문서](https://developers.openai.com/api/docs/guides/speech-to-text),
[Chat Completions 공식 문서](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create).

## 저장 결과

| 파일 | 역할 |
| --- | --- |
| `outputs/stt_segments.json` | start/end/text 전사 배열. 배열 인덱스가 segment_id |
| `outputs/frame_observations.json` | 행동/대상/관찰 상태, 음성과 화면의 일치 여부, 프레임 경로, 근거 발화 ID |
| `outputs/skill_draft.json` | 요청한 기본 구조 + is_mock, needs_review, status, run_id 및 실제 모드의 Step별 evidence |
| `outputs/eval_summary.json` | 영상 정보, 개수, 경과 시간, 경고, 모드, 실행 성공/실패 |
| `outputs/runs/<run_id>/audio.wav` | 16 kHz mono 추출 음성 |
| `outputs/runs/<run_id>/frames/*.jpg` | 시점별 원본 해상도 프레임 |

JSON은 매 실행의 결과로 덮어쓴다. 실패 시에도 새 실패 상태와 확보한 중간 결과를 저장하여
이전 성공 결과가 최신 결과로 남지 않게 한다. 프레임/음성은 실행별 폴더에 보존하므로
다시 실행할수록 용량이 늘어난다. 출력과 촬영 영상은 Git에서 제외한다.

`status=completed`는 파이프라인 실행 완료이며 정확성 보장이 아니다.
mock 결과로 AI 정확도를 판단하면 안 된다. 실 API는 모든 Step을 `needs_review=true`로 기록한다.
Warning/Tip에는 인용된 발화 근거가 필요하다. 근거 참조와 JSON 형식은 검사하지만
모델의 의미적 환각까지 자동 검증하지는 않는다. 자동 정확도 평가는 하지 않는다.

## 파일과 교체 지점

| 파일 | 역할 / 수정 지점 |
| --- | --- |
| `test_skill_draft.py` | 실행 옵션, 파이프라인 순서, 콘솔 및 JSON 출력 |
| `../src/video/preprocess.py` | inspect_video / extract_audio / extract_keyframes |
| `../src/stt/adapter.py` | transcribe_audio: 다른 STT 연결, nearby_transcript: 프레임 ±1초와 겹치는 발화 선택 |
| `../src/vlm/adapter.py` | analyze_frame: 다른 VLM 연결 및 관찰 프롬프트 |
| `../src/structuring/adapter.py` | generate_skill_draft: 다른 LLM 연결 및 초안 프롬프트, validate_draft: 근거/필드 검사 |
| `../src/providers.py` | 공통 OpenAI 클라이언트, JSON 요청, 키 누락 처리 |
| `../requirements.txt` | 실제 API 모드의 선택 의존성 |
| `../.gitignore`, `samples/.gitkeep`, `outputs/.gitkeep`, `../src/**/__init__.py` | 로컬 결과 제외, 빈 디렉터리 및 Python 패키지 유지 |

## 사람이 평가할 항목과 다음 Visual Target 실험

실제 모드의 각 Step을 영상과 대조한다. 순서/누락/중복, 화면 밖 상태 추측,
Warning/Tip의 실제 발화 근거, STT 오류, 발화와 화면 불일치를 기록한다.
2초 사이의 짧은 동작은 놓칠 수 있고 단일 프레임은 동작 전후 변화를 입증하지 못한다.

다음 단계는 검토한 Step의 `visual_target`과 evidence의 `observation_timestamps`를 이용해
해당 프레임을 열고, 사람이 부품 이름과 위치를 확인하는 작은 실험이다.
레버/캡슐 투입구/추출 버튼/컵 등의 실제 보이는 대상을 먼저 수동 박스로 표시한다.
그다음 별도 실험에서 VLM의 정규화 좌표 박스와 수동 정답을 비교한다.
현재 `visual_check`는 기대 상태 초안일 뿐, 검출/실시간 추적/합격 판정 기능은 아니다.
SAM2, Grounding DINO, Tracking은 이 초기 대상 확인 실험 이후에 검토한다.

## 코드 회귀 확인

실제 API를 호출하지 않고 합성 영상으로 전체 흐름, 무음/짧은 영상,
키 누락 fallback, 실패 결과 갱신, 근거 검증을 확인한다.

```sh
python -m unittest discover -s ai/test -p "test_pipeline.py" -v
```
