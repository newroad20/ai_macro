# MacroProof · 한은 통방 기자회견 → 국채선물 반응 예측 데모

> **English summary**
> A small experiment that asks an LLM to read the Bank of Korea governor's press-conference remarks on MPC days and call the direction of 3Y/10Y KTB futures, then scores that call against the actual futures move in the 60 minutes after the press conference starts. The LLM only sees prices up to the start of the press conference, so the call cannot use the outcome.

---

## 왜 만들었나

통방일 오전에 금리 결정은 이미 가격에 반영되고, 그 뒤 총재 기자회견 발언이 시장을 한 번 더 움직입니다.
이 데모는 **"LLM이 발언만 읽고 그 추가 움직임의 방향을 맞힐 수 있는가"** 를 확인하려고 만든 실험입니다.

같은 MacroProof 프로젝트의 일일 10년 국채선물 예측이 "매일의 리포트"를 입력으로 쓴다면,
이 폴더는 **통방이라는 이벤트 하나에 집중한 버전**입니다.

## 흐름

```
transcripts/YYYY-MM-DD.txt      KTB.csv (3년·10년 국채선물 1분봉)
        │                               │
        │        기자회견 시작 전까지의 가격만 ──┐
        ▼                                     ▼
  ① LLM 예측: 매파/중립/비둘기 판단 + 3Y·10Y 선물가격 방향(up/down/flat)·확신도·근거
        │
        ▼
  ② 실제 반응: 기자회견 시작 시점 가격 vs 60분 뒤 가격 → up/down/flat
        │
        ▼
  ③ 비교: 적중 여부 → bok_presser_results.csv, 콘솔에 적중률 출력
```

- **방향 정의**: 선물 **가격** 기준입니다. `up` = 가격 상승 = 금리 하락(강세), `down` = 금리 상승(약세).
- **판단 기준**: 프롬프트는 발언이 시장 컨센서스보다 매파였는지 비둘기였는지(서프라이즈)에 근거해 예측하도록 합니다. 확신이 없으면 `flat`과 낮은 확신도를 쓰게 합니다.
- **룩어헤드 방지**: LLM에 주는 시장 상황은 기자회견 시작 시각까지의 시가·현재가·고저뿐입니다.
- **출력 형식**: Pydantic 스키마(`Prediction`, `AssetCall`)로 구조화된 응답을 받습니다.

## 폴더 구조

```
.
├── bok_presser_demo.py     # 전체 파이프라인 (예측 → 실제 반응 → 비교)
├── requirements.txt
├── transcripts/
│   └── README.md           # 발언 텍스트 넣는 규칙 (실제 발언문은 올리지 않음)
└── .gitignore              # KTB.csv, transcripts/*.txt, 결과 CSV, .env 제외
```

실행하면 `KTB.csv`(직접 준비)와 `bok_presser_results.csv`(결과)가 같은 폴더에 생깁니다. 둘 다 `.gitignore`로 제외됩니다.

## 실행법

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...        # Windows: set ANTHROPIC_API_KEY=...
python bok_presser_demo.py
```

API 키는 코드에 넣지 말고 환경변수로만 주세요.

### 1) 발언 텍스트: `transcripts/YYYY-MM-DD.txt`

- 통방일마다 파일 하나, 파일 이름이 날짜입니다. 예: `transcripts/2026-11-27.txt`
- UTF-8 텍스트. 모두발언과 질의응답, 또는 통화정책방향 결정문.
- 자세한 규칙은 [`transcripts/README.md`](transcripts/README.md)

### 2) 시세 데이터: `KTB.csv`

탭 구분, 앞의 3줄은 헤더로 보고 건너뜁니다.

| 열 | 내용 |
|---|---|
| 1 | 일자 (예: `2026-11-27`) |
| 2 | 3년 국채선물 현재가 |
| 3 | 일자 (읽지 않음) |
| 4 | 10년 국채선물 현재가 |

- 한 행이 1분봉 하나입니다. 시간 컬럼은 없고, 날짜별로 `SESSION_START`부터 1분씩 시각을 붙입니다(아래 **한계** 참고).
- 최신순(역순)으로 내려받은 데이터라면 코드의 `ROWS_ASCENDING = False`로 바꾸세요.
- 시세 데이터는 제공처 라이선스 때문에 저장소에 넣지 않았습니다.

### 주요 설정값 (`bok_presser_demo.py` 상단)

| 상수 | 기본값 | 의미 |
|---|---|---|
| `SESSION_START` | 09:00 | 첫 분봉의 시각으로 가정하는 값 |
| `ROWS_ASCENDING` | `True` | 첫 행이 장 시작이면 True |
| `PRESSER_START` | 11:10 | 기자회견 시작 시각 |
| `WINDOW_MIN` | 60 | 기자회견 시작 후 몇 분 뒤 가격과 비교할지 |
| `FLAT_THRESHOLD` | 0.03 | 선물가격 변화 절대값이 이 이하면 `flat` |
| `MODEL` | 코드 참고 | 예측에 쓰는 Claude 모델 |

## 결과

**아직 이 저장소에 올린 결과는 없습니다.** 통방일별로 돌린 뒤 `bok_presser_results.csv`에서 아래 표로 옮겨 적을 예정입니다.

| 통방일 | 자산 | LLM 톤 | 예측 | 확신도 | 실제 방향 | 실제 변화 | 적중 |
|---|---|---|---|---|---|---|---|
| | KTB3Y_FUT | | | | | | |
| | KTB10Y_FUT | | | | | | |

적중률: – (n = 0)

## 한계

- **분봉 시각 가정**: 시간 컬럼이 없어서 "1분봉이 빠짐없이 시간순으로 들어 있다"고 보고 `SESSION_START`부터 시각을 붙입니다. 체결이 없는 분이 빠져 있거나 데이터의 첫 행이 `SESSION_START`가 아니면 기자회견 구간이 그만큼 어긋납니다. 한국거래소 국채선물 정규장은 현재 08:45에 시작하므로, 데이터의 첫 행이 08:45라면 `SESSION_START`를 맞춰야 합니다.
- **기자회견 시작 시각 고정**: `PRESSER_START`는 한 값으로 고정돼 있습니다. 실제 시작 시각은 날짜마다 확인해야 합니다.
- **같은 flat 기준**: 3년과 10년에 같은 0.03을 씁니다. 10년물은 듀레이션이 길어서 같은 가격 변화가 더 작은 금리 변화에 해당하므로, 10년물은 상대적으로 `flat` 판정이 덜 나옵니다.
- **다른 요인 섞임**: 60분 안에는 발언 말고도 다른 뉴스, 해외 금리, 수급이 함께 반영됩니다.
- **LLM의 사전 지식**: 모델의 학습 시점 이전 통방일은 모델이 이후 시장 반응을 알고 있을 수 있습니다. 공정한 평가는 학습 시점 이후 통방일로 해야 합니다.
- **표본 크기**: 통방은 1년에 8번이라 적중률이 의미 있으려면 여러 해치 데이터가 필요합니다.
- **자산 이름 매칭**: LLM 응답의 `asset` 값이 `KTB3Y_FUT`, `KTB10Y_FUT`와 정확히 같지 않으면 그 행은 적중 여부가 빈칸으로 남습니다.

## 다음 단계 (Roadmap)

- [ ] 시간 컬럼 포함해서 데이터를 다시 내려받아 시각 가정 없애기
- [ ] 환율, KOSPI 같은 다른 자산도 분봉으로 붙이기
- [ ] 발언을 Q&A 단위로 쪼개서 어느 답변 직후에 움직였는지 보기
- [ ] 여러 통방일로 늘려서 적중률 통계 내기
