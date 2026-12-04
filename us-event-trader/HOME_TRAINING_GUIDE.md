# 집 PC (RTX 5070 + 500GB SSD) 자체 AI 학습 & 모의투자 세팅 가이드

이 문서는 회사 PC에서 설계한 `us-event-trader` 프로젝트를 **집 PC(RTX 5070 12GB VRAM + 500GB 전용 SSD)**로 옮겨서
**API 비용 0원 로컬 AI 구축 → 1개월 모의투자 데이터 축적 → 자체 매매 AI 학습**까지 진행하기 위한 체크리스트입니다.

---

## 1. 집 PC 작업 폴더 준비 (500GB SSD 권장)

1. 500GB SSD(`D:`)에 전용 폴더 생성 후 GitHub에서 클론:
   ```powershell
   mkdir D:\ai-work
   cd D:\ai-work
   git clone https://github.com/jihoonlee1103/gemini.git
   cd gemini\us-event-trader
   ```

---

## 2. 필수 프로그램 & 패키지 설치 (API 비용 0원 로컬 AI)

### ① Ollama 설치 (로컬 LLM 두뇌)
- 설치: https://ollama.com 에서 Windows용 설치
- RTX 5070(12GB VRAM) 최적 추천 모델 다운로드:
  ```powershell
  ollama pull qwen2.5:14b
  ```
  *(더 빠른 초고속 응답이 필요하면 `ollama pull qwen2.5:7b` 추가)*

### ② Python 가상환경 + 기본 패키지
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### ③ 자체 AI 학습 & FinBERT(1차 초고속 필터)용 GPU 패키지 (RTX 5070 CUDA)
```powershell
# RTX 5070 (Blackwell) 지원 최신 CUDA PyTorch 설치 (https://pytorch.org/get-started/locally 참고)
pip install torch --index-url https://download.pytorch.org/whl/cu128

# 금융 감성 AI(FinBERT) + 자체 매매 모델(LightGBM)
pip install transformers lightgbm scikit-learn
```

---

## 3. 환경 변수(`.env`) 설정

`.env.example`을 복사해 `.env` 파일을 만든 뒤 아래 항목을 채웁니다. (`.env`는 절대 GitHub에 올리지 마세요.)

```env
# 1단계: 알림 + 관리자 결재 모드 (가장 안전)
DRY_RUN=true
APPROVAL_MODE=manual

# RTX 5070 로컬 AI (API 비용 0원)
AI_BACKEND=ollama          # FinBERT 설치 후 hybrid 로 바꾸면 초고속 2단 필터 동작
OLLAMA_MODEL=qwen2.5:14b

# 무료 공식 데이터 & 알림
SEC_USER_AGENT=MyName myemail@example.com
FINNHUB_API_KEY=<Finnhub 무료 키 (기업 뉴스 + S&P Global PMI 경제 캘린더)>
FRED_API_KEY=<미국 연준 FRED 무료 키 (https://fred.stlouisfed.org - 금리/실업급여/CPI/PCE/주택판매)>
TELEGRAM_BOT_TOKEN=<텔레그램 봇 토큰>
TELEGRAM_CHAT_ID=<내 텔레그램 Chat ID>

# 한국투자증권 해외주식 모의투자 (반드시 모의투자 앱키!)
KIS_MODE=paper
KIS_APP_KEY=<KIS 모의투자 App Key>
KIS_APP_SECRET=<KIS 모의투자 App Secret>
KIS_ACCOUNT_NO=<KIS 모의계좌 앞 8자리>
KIS_ACCOUNT_PRDT_CD=01
```

---

## 4. 운영 & 학습 루틴 (1개월 모의투자 플로우)

### Step A. 3부서 동작 검증 (설치 직후)
```powershell
python -m unittest discover -s tests -v
python -m src.main --demo
python -m src.admin.console pending
python -m src.admin.console status
```

### Step B. 프론트오피스(봇) 실시간 모니터링 실행
```powershell
# 1회 테스트
python -m src.main --once

# 상시 실행 (미국장 시간대에 켜두기)
python -m src.main
```

### Step C. 관리자(나) 결재 & 통제
```powershell
python -m src.admin.console pending          # 결재함 확인
python -m src.admin.console approve 1        # 1번 제안 승인 -> KIS 모의주문 실행
python -m src.admin.console reject 1 사유    # 반려
python -m src.admin.console halt             # 긴급 매수 정지 (킬 스위치 ON)
python -m src.admin.console resume           # 재개
```

### Step D. 백오피스 데이터 축적 & 자체 AI 학습 (핵심!)
1. **장 마감 후 (또는 1시간마다)** 실제 주가 변동률 자동 기록:
   ```powershell
   python -m src.back_office.ml.outcome_tracker
   ```
   → 이벤트 시점 대비 `+5분 / +1시간 / +1일` 수익률과 상승 라벨(`label_up`)이 `data/events.db`의 `event_outcomes` 테이블에 자동 저장됩니다.
2. **데이터 50건 이상(권장 1개월, 100~300건+) 누적 후 자체 모델 학습**:
   ```powershell
   python -m src.back_office.ml.train_model
   ```
   → `models/event_win_classifier.pkl`에 **내 실제 미국장 이벤트 데이터로 학습된 자체 LightGBM 모델**이 생성됩니다.

---

## 5. 집 PC에서 Antigravity에게 바로 이어서 시킬 프롬프트 (복붙용)

집 PC에서 `D:\ai-work\gemini\us-event-trader` 폴더로 Antigravity를 켠 뒤 아래 문장을 그대로 붙여넣으면 바로 이어서 작업할 수 있습니다:

> `PLAN.md`와 `HOME_TRAINING_GUIDE.md`를 먼저 읽어줘.
> 내 집 PC는 RTX 5070 + 500GB SSD 환경이야.
> 1) Ollama(`qwen2.5:14b`) 연결 상태와 RTX 5070 CUDA 환경을 점검해 주고,
> 2) SEC 8-K + Finnhub + FRED 미국 거시지표 실제 수집 1회 테스트(`--once`)를 진행한 뒤,
> 3) `outcome_tracker.py`가 주기적으로 자동 실행되고 학습된 `event_win_classifier.pkl` 모델 점수를 `risk_manager.py` 심사에 반영하도록 다음 단계 개발을 이어가자.
