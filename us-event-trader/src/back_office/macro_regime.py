"""백오피스 거시경제 레짐 평가기 (연준·물가·실업급여·주택·S&P Global PMI 종합 판단)."""

from src.models import MacroIndicator


def evaluate_macro_regime(indicators: list[MacroIndicator]) -> tuple[str, str]:
    if not indicators:
        return "NEUTRAL", "수집된 최신 미국 거시지표 없음 (기본 중립 적용)"

    risk_score = 0
    notes: list[str] = []

    for ind in indicators:
        cat = ind.category.lower()
        name = ind.name_ko

        if cat == "pmi":
            if ind.value < 48.0:
                risk_score -= 2
                notes.append(f"{name} 위축 경고({ind.value:.1f} < 48)")
            elif ind.value < 50.0:
                risk_score -= 1
                notes.append(f"{name} 경기위축 구간({ind.value:.1f})")
            elif ind.value >= 52.0:
                risk_score += 1
                notes.append(f"{name} 경기확장({ind.value:.1f})")

        elif ind.series_id == "ICSA" or "jobless" in name.lower() or "실업급여" in name:
            if ind.estimate is not None and ind.value > ind.estimate * 1.05:
                risk_score -= 2
                notes.append(f"{name} 예상 상회 급증({ind.value:.0f} > 예상 {ind.estimate:.0f})")
            elif ind.prev_value and ind.value > ind.prev_value * 1.08:
                risk_score -= 1
                notes.append(f"{name} 직전 대비 급증({ind.value:.0f})")
            elif ind.estimate is not None and ind.value < ind.estimate * 0.95:
                risk_score += 1
                notes.append(f"{name} 고용 견조({ind.value:.0f})")

        elif cat == "inflation":
            if ind.estimate is not None and ind.value >= ind.estimate + 0.2:
                risk_score -= 2
                notes.append(f"{name} 예상 상회 물가 쇼크({ind.value} > 예상 {ind.estimate})")
            elif ind.estimate is not None and ind.value <= ind.estimate - 0.1:
                risk_score += 2
                notes.append(f"{name} 물가 둔화 호재({ind.value} < 예상 {ind.estimate})")
            elif ind.prev_value and ((ind.value - ind.prev_value) / abs(ind.prev_value)) >= 0.006:
                risk_score -= 1
                notes.append(f"{name} 전월 대비 급등({ind.value})")

        elif cat == "fed":
            if ind.prev_value is not None:
                if ind.value < ind.prev_value:
                    risk_score += 2
                    notes.append(f"{name} 금리 인하({ind.prev_value}%->{ind.value}%)")
                elif ind.value > ind.prev_value:
                    risk_score -= 2
                    notes.append(f"{name} 금리 인상({ind.prev_value}%->{ind.value}%)")

        elif cat == "housing":
            if ind.estimate is not None and ind.value < ind.estimate * 0.92:
                risk_score -= 1
                notes.append(f"{name} 예상 하회({ind.value} < 예상 {ind.estimate})")
            elif ind.estimate is not None and ind.value > ind.estimate * 1.05:
                risk_score += 1
                notes.append(f"{name} 예상 상회({ind.value})")

    if risk_score <= -2:
        regime = "RISK_OFF"
    elif risk_score >= 2:
        regime = "RISK_ON"
    else:
        regime = "NEUTRAL"

    summary = ", ".join(notes[:4]) if notes else "주요 미국 거시지표 안정 범위"
    return regime, f"매크로 점수={risk_score:+d} ({summary})"
