from __future__ import annotations

import csv
import json
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib import error, request, robotparser



@dataclass
class HttpResponse:
    status_code: int
    headers: dict[str, str]
    text: str

    def json(self) -> Any:
        return json.loads(self.text)


def json_dumps(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False)


@dataclass
class Product:
    site: str
    sku: str
    brand: str
    name: str
    size: str
    price_regular: str
    price_discount: str
    discount_pct: str
    url: str
    image_url: str
    scraped_at: str


class Scraper(ABC):
    """Base class with polite request handling and CSV export."""

    DOWNLOAD_DELAY_SECONDS = (1.5, 2.0)
    MAX_RETRIES = 3
    USER_AGENT = "Fulldayx01ScraperBot/0.1 (+https://example.com/bot-info; research scraper)"
    CSV_COLUMNS = [
        "site",
        "sku",
        "brand",
        "name",
        "size",
        "price_regular",
        "price_discount",
        "discount_pct",
        "url",
        "image_url",
        "scraped_at",
    ]

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"User-Agent": self.USER_AGENT}
        self.robots = robotparser.RobotFileParser()
        self._robots_loaded = False

    def now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def polite_sleep(self) -> None:
        time.sleep(random.uniform(*self.DOWNLOAD_DELAY_SECONDS))

    def load_robots(self) -> None:
        robots_url = f"{self.base_url}/robots.txt"
        response = self.get(robots_url, apply_delay=False)
        self.robots.parse(response.text.splitlines())
        self._robots_loaded = True

    def allowed(self, url: str) -> bool:
        if not self._robots_loaded:
            self.load_robots()
        return self.robots.can_fetch(self.USER_AGENT, url)

    def get(self, url: str, *, apply_delay: bool = True, **kwargs) -> "HttpResponse":
        return self._request("GET", url, apply_delay=apply_delay, **kwargs)

    def post(self, url: str, *, apply_delay: bool = True, **kwargs) -> "HttpResponse":
        return self._request("POST", url, apply_delay=apply_delay, **kwargs)

    def _request(self, method: str, url: str, *, apply_delay: bool = True, **kwargs) -> "HttpResponse":
        if apply_delay:
            self.polite_sleep()
        last_error: Optional[Exception] = None
        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                data = None
                headers = dict(self.headers)
                if "json" in kwargs:
                    data = json_dumps(kwargs["json"]).encode("utf-8")
                    headers["Content-Type"] = "application/json"
                req = request.Request(url, data=data, headers=headers, method=method)
                with request.urlopen(req, timeout=kwargs.get("timeout", 30)) as response:
                    body = response.read().decode("utf-8", "replace")
                    return HttpResponse(response.status, dict(response.headers), body)
            except (error.URLError, error.HTTPError, TimeoutError) as exc:
                last_error = exc
                if attempt < self.MAX_RETRIES:
                    time.sleep(attempt * 2)
        raise RuntimeError(f"{method} failed after {self.MAX_RETRIES} attempts: {url}") from last_error

    def write_csv(self, products: Iterable[Product], output_path: str | Path) -> None:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=self.CSV_COLUMNS)
            writer.writeheader()
            for product in products:
                writer.writerow(asdict(product))

    @abstractmethod
    def scrape(self, max_pages: Optional[int] = None) -> list[Product]:
        """Return scraped products."""
