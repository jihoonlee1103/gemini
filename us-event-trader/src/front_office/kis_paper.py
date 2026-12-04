"""한국투자증권(KIS) 해외주식 모의투자 API 클라이언트 뼈대."""

from datetime import datetime, timedelta, timezone
import json
from urllib.request import Request, urlopen

from config.settings import Settings
from src.models import OrderResult

KIS_PAPER_BASE_URL = "https://openapivts.koreainvestment.com:29443"


class KISPaperBroker:
    def __init__(self, settings: Settings) -> None:
        if settings.kis_mode != "paper":
            raise ValueError(
                "안전장치: 현재 코드는 모의투자(KIS_MODE=paper) 전용입니다. "
                "1개월 모의투자 검증 완료 전에는 실전 모드를 열지 마세요."
            )
        self.settings = settings
        self._access_token: str = ""
        self._token_expires_at: datetime = datetime.min.replace(tzinfo=timezone.utc)

    def _ensure_access_token(self) -> str:
        now = datetime.now(timezone.utc)
        if self._access_token and now < self._token_expires_at:
            return self._access_token

        if not self.settings.kis_app_key or not self.settings.kis_app_secret:
            raise RuntimeError("KIS_APP_KEY / KIS_APP_SECRET이 .env에 설정되어 있지 않습니다.")

        url = f"{KIS_PAPER_BASE_URL}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey": self.settings.kis_app_key,
            "appsecret": self.settings.kis_app_secret,
        }
        req = Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        self._access_token = data["access_token"]
        self._token_expires_at = now + timedelta(hours=12)
        return self._access_token

    def get_reference_price_usd(self, ticker: str, exchange: str = "NAS") -> float:
        if self.settings.dry_run:
            return 100.0

        token = self._ensure_access_token()
        url = (
            f"{KIS_PAPER_BASE_URL}/uapi/overseas-price/v1/quotations/price"
            f"?AUTH=&EXCD={exchange}&SYMB={ticker.upper()}"
        )
        req = Request(
            url,
            headers={
                "Content-Type": "application/json",
                "authorization": f"Bearer {token}",
                "appkey": self.settings.kis_app_key,
                "appsecret": self.settings.kis_app_secret,
                "tr_id": "HHDFS00000300",
            },
        )
        with urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        last_price = data.get("output", {}).get("last", "")
        if not last_price:
            raise RuntimeError(f"현재가 조회 실패 ({ticker}): {data}")
        return float(last_price)

    def place_us_order(
        self,
        ticker: str,
        side: str,
        order_usd: float,
        exchange: str = "NASD",
        price_exchange: str = "NAS",
    ) -> OrderResult:
        side_upper = side.upper()
        if side_upper not in {"BUY", "SELL"}:
            raise ValueError(f"지원하지 않는 주문 방향: {side}")

        if self.settings.dry_run:
            ref_price = 100.0
            qty = max(1, int(order_usd // ref_price))
            return OrderResult(
                status="DRY_RUN",
                ticker=ticker.upper(),
                side=side_upper,
                quantity=qty,
                price_usd=ref_price,
                order_no="DRY-RUN-0000",
                message="DRY_RUN 모드: 실제 모의주문 전송 생략 (알림/DB 기록만 수행)",
            )

        if not self.settings.kis_account_no:
            raise RuntimeError("KIS_ACCOUNT_NO가 .env에 설정되어 있지 않습니다.")

        token = self._ensure_access_token()
        ref_price = self.get_reference_price_usd(ticker, exchange=price_exchange)
        qty = max(1, int(order_usd // ref_price))

        tr_id = "VTTS0308U" if side_upper == "BUY" else "VTTS0307U"
        url = f"{KIS_PAPER_BASE_URL}/uapi/overseas-stock/v1/trading/order"
        body = {
            "CANO": self.settings.kis_account_no,
            "ACNT_PRDT_CD": self.settings.kis_account_prdt_cd,
            "OVRS_EXCG_CD": exchange,
            "PDNO": ticker.upper(),
            "ORD_QTY": str(qty),
            "OVRS_ORD_UNPR": f"{ref_price:.2f}",
            "ORD_SVR_DVSN_CD": "0",
            "ORD_DVSN": "00",
        }
        req = Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "authorization": f"Bearer {token}",
                "appkey": self.settings.kis_app_key,
                "appsecret": self.settings.kis_app_secret,
                "tr_id": tr_id,
            },
            method="POST",
        )
        with urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        rt_cd = str(data.get("rt_cd", "1"))
        order_no = str(data.get("output", {}).get("ODNO", ""))
        msg = str(data.get("msg1", ""))
        return OrderResult(
            status="SUBMITTED" if rt_cd == "0" else "FAILED",
            ticker=ticker.upper(),
            side=side_upper,
            quantity=qty,
            price_usd=ref_price,
            order_no=order_no,
            message=msg,
        )
