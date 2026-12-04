"""미국 SEC EDGAR 공식 Form 8-K 실시간 공시 수집기 (무료 공식 피드)."""

from datetime import datetime, timezone
import re
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from src.models import EventItem

SEC_8K_ATOM_URL = (
    "https://www.sec.gov/cgi-bin/browse-edgar"
    "?action=getcurrent&type=8-K&company=&dateb=&owner=include&start=0&count=20&output=atom"
)
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def fetch_recent_8k_filings(user_agent: str, limit: int = 15) -> list[EventItem]:
    req = Request(
        SEC_8K_ATOM_URL,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/atom+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    with urlopen(req, timeout=15) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    events: list[EventItem] = []

    for entry in root.findall("atom:entry", ATOM_NS)[:limit]:
        entry_id = (entry.findtext("atom:id", default="", namespaces=ATOM_NS) or "").strip()
        title = (entry.findtext("atom:title", default="", namespaces=ATOM_NS) or "").strip()
        summary = (entry.findtext("atom:summary", default="", namespaces=ATOM_NS) or "").strip()
        summary_clean = re.sub(r"<[^>]+>", " ", summary)
        summary_clean = re.sub(r"\s+", " ", summary_clean).strip()

        updated = (
            entry.findtext("atom:updated", default="", namespaces=ATOM_NS)
            or datetime.now(timezone.utc).isoformat()
        ).strip()
        link_el = entry.find("atom:link", ATOM_NS)
        url = link_el.attrib.get("href", "") if link_el is not None else ""

        events.append(
            EventItem(
                source="sec_edgar",
                external_id=entry_id or title,
                ticker="",
                headline=title,
                summary=summary_clean[:600],
                url=url,
                published_at=updated,
            )
        )

    return events
