# US Event-Driven Trading AI (증권사 3부서 체계 · RTX 5070 로컬 AI)

미국 주식의 공식 공시(SEC EDGAR 8-K) 및 공식 뉴스(Finnhub)를 기반으로,
증권사처럼 **프론트오피스(봇) · 백오피스(자체 AI/리스크) · 관리자(나)** 3부서로 분리해 운영하는
한국투자증권(KIS) 해외주식 모의투자 시스템 뼈대입니다.

> 집 PC(RTX 5070 + 500GB SSD) 초기 설치와 자체 AI 학습 순서는 **[HOME_TRAINING_GUIDE.md](HOME_TRAINING_GUIDE.md)**를 참고하세요.

## 폴더 구조

```text
us-event-trader/
├── README.md
├── PLAN.md                             # 3부서 설계서 & 1~4단계 로드맵
├── HOME_TRAINING_GUIDE.md              # 집 PC RTX 5070 세팅 & 자체 AI 학습 가이드
├── .env.example                        # API 키 및 리스크 설정 템플릿
├── config/settings.py                  # 전체 설정 로더
├── src/
│   ├── main.py                         # 프론트오피스 실행 진입점
│   ├── models.py                       # 공통 데이터 모델
│   ├── front_office/                   # [1부서: 프론트오피스 (봇)]
│   │   ├── collectors/
│   │   │   ├── sec_edgar.py            # SEC 8-K 공시 수집
│   │   │   └── finnhub_news.py         # Finnhub 뉴스 수집
│   │   ├── kis_paper.py                # 한국투자증권 해외주식 모의투자 API
│   │   ├── telegram_bot.py             # 텔레그램 알림
│   │   └── runner.py                   # 실시간 수집·심사 요청·체결 루프
│   ├── back_office/                    # [2부서: 백오피스 (자체 AI · 리스크 · 학습)]
│   │   ├── analyzer/
│   │   │   ├── router.py               # AI 백엔드 라우터 (ollama/hybrid/finbert)
│   │   │   ├── local_ollama.py         # RTX 5070 로컬 Ollama LLM (무료)
│   │   │   ├── finbert_scorer.py       # FinBERT 초고속 금융 감성 필터
│   │   │   └── gemini_scorer.py        # (선택) Gemini API / 규칙 폴백
│   │   ├── risk_manager.py             # 이벤트별 쿨다운 · 종목 상한 · 악재 즉시 청산
│   │   ├── db.py                       # SQLite 원장 (이벤트·주문·결재함·긴급정지)
│   │   └── ml/
│   │       ├── outcome_tracker.py      # 이벤트 이후 +5분/+1시간/+1일 수익률 자동 기록
│   │       └── train_model.py          # 1개월 누적 데이터 자체 LightGBM 학습
│   └── admin/                          # [3부서: 관리자 (나)]
│       └── console.py                  # 현황 조회 · 결재 승인/반려 · 긴급정지 콘솔
└── tests/test_smoke.py                 # 3부서 통합 자동 테스트
```

## 빠른 실행 명령어

### 1. 프론트오피스 봇 실행
```powershell
python -m src.main --demo   # API 키 없이 오프라인 데모
python -m src.main --once   # 공식 API로 1회 수집·심사 테스트
python -m src.main          # 실시간 모니터링 시작 (기본 60초 간격)
```

### 2. 관리자(나) 통제 콘솔
```powershell
python -m src.admin.console status          # 데스크 전체 현황
python -m src.admin.console pending         # 승인 대기 결재함 조회
python -m src.admin.console approve 1       # 1번 제안 승인 -> 프론트오피스 모의주문 실행
python -m src.admin.console reject 1 사유   # 1번 제안 반려
python -m src.admin.console halt            # 긴급 매수 정지 (킬 스위치 ON)
python -m src.admin.console resume          # 매수 재개 (킬 스위치 OFF)
```

### 3. 백오피스 수익률 기록 & 자체 AI 학습
```powershell
python -m src.back_office.ml.outcome_tracker   # 주가 반응(+5분/+1시간/+1일) DB 기록
python -m src.back_office.ml.train_model       # 누적 데이터로 자체 LightGBM 학습
```
