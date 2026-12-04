# 미국 주식 Event-Driven 자체 AI 매매 시스템 설계서 (증권사 3부서 체계)

## 1. 프로젝트 개요
- **대상 시장**: 미국 주식 (NASDAQ / NYSE / AMEX)
- **운영 구조**: 증권사처럼 **프론트오피스(봇) · 백오피스(자체 AI/리스크) · 관리자(나)** 3개 부서로 책임을 명확히 분리
- **실행 환경**: 집 PC (**RTX 5070 12GB VRAM** + **500GB 전용 SSD**)
- **핵심 원칙**:
  1. **AI API 비용 0원**: 집 PC의 RTX 5070에서 돌아가는 **자체 로컬 AI (Ollama + FinBERT + 자체 학습 LightGBM)** 사용
  2. **공식 데이터 소스만 사용**: SEC EDGAR(8-K), Finnhub, 미국 연준 FRED 공식 API 연동
  3. **1개월 모의투자 선행 검증**: 한국투자증권(KIS) **해외주식 모의투자 서버(`KIS_MODE=paper`)**로 최소 1개월 검증

---

## 2. 증권사 3부서 아키텍처

```text
┌──────────────────────────────────────────────────────────────────────┐
│ 1. 프론트오피스 (src/front_office/) — 수집 · 알림 · 체결 봇           │
│   - 기업 이벤트: SEC EDGAR(8-K) + Finnhub 미국주식 속보 실시간 수집  │
│   - 미국 거시지표: FRED 공식 API(연준금리·실업급여·CPI/PCE·주택판매) │
│     + Finnhub 경제 캘린더(S&P Global PMI·ISM·FOMC·비농업고용)        │
│   - 승인된 주문을 한국투자증권(KIS) 해외주식 모의투자 API로 체결     │
│   - 텔레그램으로 속보 · 심사 결과 · 결재 요청 실시간 전송            │
└──────────────────────────────────┬───────────────────────────────────┘
                                   │ 원천 이벤트 전달
                                   ▼
┌──────────────────────────────────────────────────────────────────────┐
│ 2. 백오피스 (src/back_office/) — 자체제작 AI 분석 · 리스크 · 학습    │
│   [AI 리서치팀] RTX 5070 로컬 Ollama(qwen2.5:14b) + FinBERT (무료)   │
│     • 1개 뉴스에서 수혜주·피해주 다중 종목 동시 추출 (impacts 배열)  │
│     • 비상장 기업(SpaceX·OpenAI 등) 자동 식별 및 주문 제외 필터링    │
│   [거시경제·리스크심사팀]                                             │
│     • 미국 거시지표 기반 RISK_ON / NEUTRAL / RISK_OFF 국면 자동 판별 │
│     • RISK_OFF(물가쇼크·실업급여 급증·PMI 위축) 시 기준 +1 & 금액 50%│
│     • 같은 종목 + 같은 이벤트 유형만 3시간 쿨다운 (재탕 기사 차단)    │
│     • 다른 유형의 새 호재는 종목 최대 한도($1,000) 내 추가 매수 허용  │
│     • 보유 종목에 대형 악재 발생 시 쿨다운 무시 즉시 청산(SELL) 권고  │
│     • 일일 손실 한도 킬 스위치(-$200) / 일일 최대 주문 5회            │
│   [데이터·학습팀] SQLite 원장 기록 + 1개월 데이터로 LightGBM 학습    │
└──────────────────────────────────┬───────────────────────────────────┘
                                   │ 매매 제안서 상정 (APPROVAL_MODE=manual)
                                   ▼
┌──────────────────────────────────────────────────────────────────────┐
│ 3. 관리자 (src/admin/) — 나 (최종 결재 · 감독 · 긴급정지 데스크)     │
│   - 결재함 확인(pending) -> 승인(approve) 또는 반려(reject)          │
│   - 긴급 킬 스위치(halt / resume)로 신규 매수 즉시 중단/재개         │
│   - 전체 현황(status): 매크로 국면, 보유 노출, 오늘 주문 수 점검     │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 3. 부서별 파일 구성

| 부서 | 파일 | 역할 |
| --- | --- | --- |
| **프론트오피스** | `src/front_office/collectors/sec_edgar.py` | SEC EDGAR Form 8-K 실시간 공시 수집 (무료) |
| **프론트오피스** | `src/front_office/collectors/finnhub_news.py` | Finnhub 미국주식 속보 뉴스 수집 (무료 티어) |
| **프론트오피스** | `src/front_office/collectors/macro_indicators.py` | 미국 연준 FRED(금리·실업급여·CPI/PCE·주택판매) + S&P Global PMI 수집 |
| **프론트오피스** | `src/front_office/kis_paper.py` | 한국투자증권 해외주식 **모의투자 전용** 주문 클라이언트 |
| **프론트오피스** | `src/front_office/telegram_bot.py` | 텔레그램 실시간 알림 및 결재 요청 발송 |
| **프론트오피스** | `src/front_office/runner.py` | 수집 -> 백오피스 심사 -> 결재/체결 메인 실행 루프 |
| **백오피스** | `src/back_office/analyzer/local_ollama.py` | RTX 5070 로컬 Ollama(`qwen2.5:14b`) 다중종목·비상장·매크로 JSON 분석 |
| **백오피스** | `src/back_office/analyzer/finbert_scorer.py` | `ProsusAI/finbert` 초고속 1차 금융 감성 필터 |
| **백오피스** | `src/back_office/analyzer/router.py` | `ollama` / `hybrid` / `finbert` / `gemini` / `rule` 전환 |
| **백오피스** | `src/back_office/macro_regime.py` | 미국 거시지표 종합 평가 (`RISK_ON` / `NEUTRAL` / `RISK_OFF`) |
| **백오피스** | `src/back_office/risk_manager.py` | 비상장 제외, 매크로 방어, 이벤트별 쿨다운, 종목 상한, 악재 즉시 청산 |
| **백오피스** | `src/back_office/db.py` | SQLite 원장 (이벤트·분석·주문·결재함·긴급정지·매크로·수익률) |
| **백오피스** | `src/back_office/ml/outcome_tracker.py` | 이벤트 이후 `+5분/+1시간/+1일` 주가 수익률 자동 기록 |
| **백오피스** | `src/back_office/ml/train_model.py` | 누적 데이터(`event_outcomes`)로 자체 LightGBM 모델 학습 |
| **관리자 (나)** | `src/admin/console.py` | `status` / `pending` / `approve` / `reject` / `halt` / `resume` |

---

## 4. 업그레이드된 핵심 리스크 규칙 (백오피스 심사 기준)

| 항목 | 기본값 | 동작 방식 |
| --- | --- | --- |
| `APPROVAL_MODE` | `manual` | `manual`(관리자 승인 후 체결) ↔ `auto`(심사 통과 시 자동 체결) |
| 비상장 필터링 | 자동 활성화 | `is_listed=false` (SpaceX, OpenAI 등) 자동 주문 제외 |
| 매크로 `RISK_OFF` 방어 | `+1점 / 50%` | 미국 물가쇼크·실업급여 급증·S&P Global PMI 위축 시 기준 강화 & 금액 50% 축소 |
| `TICKER_COOLDOWN_MINUTES` | `180` | **같은 종목 + 같은 이벤트 유형**만 3시간 쿨다운 (재탕 기사 차단) |
| `MAX_ORDER_USD` | `500` | 1회 진입 금액 `$500` |
| `MAX_TICKER_EXPOSURE_USD` | `1000` | **다른 유형의 새 호재**가 이어 나오면 종목당 최대 `$1,000`까지 추가 진입 허용 |
| `SELL_BAD_NEWS_*` | `8점 / -0.6` | 보유 중인 종목에 대형 악재가 터지면 **쿨다운·HALT 무시하고 즉시 청산(`SELL`)** 권고 |
| `MAX_DAILY_ORDERS` | `5` | 1일 최대 주문 횟수 제한 |
| `DAILY_LOSS_LIMIT_USD` | `200` | 일일 손실 `-$200` 도달 시 당일 신규 매수 자동 중단 |
| `KIS_MODE` | `paper` | 한국투자증권 모의투자 서버 고정 (실전 오주문 원천 차단) |

---

## 5. 4단계 개발 로드맵
1. **Phase 1 (1주차 — 알림 & 결재 검증)**: RTX 5070 Ollama + Finnhub + SEC 8-K + FRED 거시지표 + 텔레그램 연결 후 `APPROVAL_MODE=manual`, `DRY_RUN=true`로 품질 확인
2. **Phase 2 (2주차 — 수익률 추적 DB)**: `outcome_tracker.py`로 이벤트 발생 후 `+5분 / +1시간 / +1일` 주가 반응 자동 기록 및 유형별 승률 집계
3. **Phase 3 (3~6주차 — 1개월 모의투자)**: `DRY_RUN=false` 전환 후 한국투자증권 모의투자 계좌에서 1개월 모니터링 (초반 `manual` 결재 → 익숙해지면 `auto`)
4. **Phase 4 (1개월 이후 — 자체 AI 학습)**: 누적된 `event_outcomes`로 `python -m src.back_office.ml.train_model` 실행해 나만의 LightGBM 승률 예측 모델 학습

---

## 6. 선반영(Priced-in) 판별 & 향후 고도화 원칙 (집 PC 반영 예정)
단순 헤드라인("금리 인상=악재, 호재=매수") 함정을 피하기 위해 Phase 2~4에서 아래 4가지를 추가 반영합니다.
1. **발표 직전 주가 추세 (`pre_event_return_5d`)**: 발표 전 이미 과도하게 급등(+15%↑)했으면 호재 직후 차익실현(Sell the News) 경계, 반대로 미리 급락(-7%↓)했으면 예상 범위 내 악재 시 불확실성 해소 반등 가능성 고려
2. **예상치 대비 서프라이즈 (`actual - estimate`)**: 절대 수치보다 시장 컨센서스를 얼마나 깼는지를 핵심 특성으로 학습
3. **발표 직후 5~15분 시장 반응 확인 (`post_5m_reaction`)**: 헤드라인 직후 맹목적 추격 매수 대신, 실제 주가·거래량 방향을 확인한 뒤 진입/차단 결정
4. **보조 시장 맥락 지표 추가**: 미국 10년물·2년물 국채금리, 달러 인덱스(DXY), VIX(공포지수), WTI 유가 (FRED·`yfinance` 무료 수집) + 최신 데이터 가중치 및 월간 재학습(Rolling Retraining)
