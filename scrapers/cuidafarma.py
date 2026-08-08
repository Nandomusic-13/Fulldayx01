from __future__ import annotations

import argparse
import json
import re
from typing import Any, Optional
from urllib.parse import urljoin

from .base import Product, Scraper


class CuidafarmaScraper(Scraper):
    site = "cuidafarma.pe"
    category_url = "https://cuidafarma.pe/categoria/nutricion-y-vitaminas/suplementos"
    graphql_url = "https://cuidafarma.pe/graphql/"

    SIMPLE_GRAPHQL_QUERY = {"query": "query { shop { name } }"}
    PRODUCTS_QUERY = """
    query CategoryProducts($slug: String!, $first: Int!, $after: String) {
      category(slug: $slug) {
        products(first: $first, after: $after) {
          pageInfo { hasNextPage endCursor }
          edges {
            node {
              id name slug seoTitle
              thumbnail { url }
              pricing { priceRange { start { gross { amount currency } } undiscounted { gross { amount currency } } } }
              variants { sku name pricing { price { gross { amount currency } } } }
              attributes { attribute { slug name } values { name slug } }
              productType { name }
            }
          }
        }
      }
    }
    """

    def __init__(self, force_playwright: bool = False) -> None:
        super().__init__("https://cuidafarma.pe")
        self.force_playwright = force_playwright

    def graphql_available(self) -> bool:
        if not self.allowed(self.graphql_url):
            return False
        try:
            response = self.post(self.graphql_url, json=self.SIMPLE_GRAPHQL_QUERY)
            payload = response.json()
            return "data" in payload and "errors" not in payload
        except (RuntimeError, ValueError):
            return False

    def scrape(self, max_pages: Optional[int] = None) -> list[Product]:
        if not self.allowed(self.category_url):
            raise RuntimeError(f"robots.txt does not allow category URL: {self.category_url}")
        if not self.force_playwright and self.graphql_available():
            products = self.scrape_graphql(max_pages=max_pages)
            if products:
                return products
        return self.scrape_playwright(max_pages=max_pages)

    def scrape_graphql(self, max_pages: Optional[int] = None) -> list[Product]:
        products: list[Product] = []
        after = None
        page = 0
        while True:
            page += 1
            variables = {"slug": "suplementos", "first": 50, "after": after}
            response = self.post(self.graphql_url, json={"query": self.PRODUCTS_QUERY, "variables": variables})
            data = response.json().get("data", {})
            connection = ((data.get("category") or {}).get("products") or {})
            for edge in connection.get("edges", []):
                products.append(self._product_from_graphql(edge.get("node", {})))
            page_info = connection.get("pageInfo") or {}
            if not page_info.get("hasNextPage") or (max_pages and page >= max_pages):
                break
            after = page_info.get("endCursor")
        return products

    def scrape_playwright(self, max_pages: Optional[int] = None) -> list[Product]:
        products: list[Product] = []
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(user_agent=self.USER_AGENT)
            page = context.new_page()
            next_url: Optional[str] = self.category_url
            page_count = 0
            seen_urls: set[str] = set()
            while next_url:
                if not self.allowed(next_url):
                    break
                page_count += 1
                self.polite_sleep()
                page.goto(next_url, wait_until="networkidle", timeout=60000)
                products.extend(self._extract_products_from_page(page))
                if max_pages and page_count >= max_pages:
                    break
                next_url = self._find_next_page_url(page, seen_urls)
                if next_url in seen_urls:
                    break
                if next_url:
                    seen_urls.add(next_url)
            context.close()
            browser.close()
        return self._dedupe(products)

    def _extract_products_from_page(self, page) -> list[Product]:
        script_json = page.locator('script#__NEXT_DATA__').text_content(timeout=5000)
        products = self._extract_products_from_json(json.loads(script_json or "{}"))
        if products:
            return products
        cards = page.locator('a[href*="/producto/"]')
        scraped_at = self.now_iso()
        rows: list[Product] = []
        for i in range(cards.count()):
            card = cards.nth(i)
            href = card.get_attribute("href") or ""
            text = re.sub(r"\s+", " ", card.inner_text(timeout=5000)).strip()
            img = card.locator("img").first
            image_url = ""
            try:
                image_url = img.get_attribute("src") or img.get_attribute("data-src") or ""
            except PlaywrightTimeoutError:
                pass
            rows.append(Product(self.site, "", "", text, "", "", "", "", urljoin(self.base_url, href), image_url, scraped_at))
        return rows

    def _extract_products_from_json(self, payload: Any) -> list[Product]:
        found: list[Product] = []
        def walk(node: Any) -> None:
            if isinstance(node, dict):
                if self._looks_like_product(node):
                    found.append(self._product_from_any(node))
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)
        walk(payload)
        return self._dedupe(found)

    def _looks_like_product(self, node: dict[str, Any]) -> bool:
        keys = set(node)
        return bool(({"name", "slug"} <= keys or {"name", "url"} <= keys) and ("price" in keys or "pricing" in keys or "variants" in keys))

    def _product_from_graphql(self, node: dict[str, Any]) -> Product:
        attrs = self._attributes(node)
        variant = (node.get("variants") or [{}])[0] or {}
        pricing = node.get("pricing") or {}
        start = (((pricing.get("priceRange") or {}).get("start") or {}).get("gross") or {})
        regular = ((((pricing.get("priceRange") or {}).get("undiscounted") or {}).get("gross") or {}).get("amount"))
        discount = start.get("amount")
        return Product(
            self.site,
            variant.get("sku") or node.get("sku") or "",
            attrs.get("marca") or attrs.get("brand") or "",
            node.get("name") or "",
            attrs.get("presentacion") or attrs.get("tamaño") or variant.get("name") or "",
            self._money(regular),
            self._money(discount),
            self._discount_pct(regular, discount),
            urljoin(self.base_url, f"/producto/{node.get('slug', '')}"),
            ((node.get("thumbnail") or {}).get("url") or ""),
            self.now_iso(),
        )

    def _product_from_any(self, node: dict[str, Any]) -> Product:
        attrs = self._attributes(node)
        price_regular = node.get("price_regular") or node.get("regularPrice") or node.get("oldPrice") or ""
        price_discount = node.get("price_discount") or node.get("salePrice") or node.get("price") or ""
        slug_or_url = node.get("url") or f"/producto/{node.get('slug', '')}"
        image = node.get("image") or node.get("image_url") or node.get("thumbnail") or ""
        if isinstance(image, dict):
            image = image.get("url", "")
        return Product(self.site, node.get("sku", ""), attrs.get("marca") or node.get("brand", ""), node.get("name", ""), attrs.get("presentacion") or node.get("size", ""), self._money(price_regular), self._money(price_discount), self._discount_pct(price_regular, price_discount), urljoin(self.base_url, slug_or_url), image, self.now_iso())

    def _attributes(self, node: dict[str, Any]) -> dict[str, str]:
        attrs: dict[str, str] = {}
        for item in node.get("attributes") or []:
            attr = item.get("attribute") or {}
            values = item.get("values") or []
            key = (attr.get("slug") or attr.get("name") or "").lower()
            attrs[key] = ", ".join(v.get("name", "") for v in values if isinstance(v, dict))
        return attrs

    def _find_next_page_url(self, page, seen_urls: set[str]) -> Optional[str]:
        for selector in ['a[rel="next"]', 'a:has-text("Siguiente")', 'button:has-text("Siguiente")']:
            locator = page.locator(selector).first
            if locator.count():
                href = locator.get_attribute("href")
                if href:
                    return urljoin(self.base_url, href)
                if selector.startswith("button"):
                    locator.click()
                    return page.url
        return None

    def _money(self, value: Any) -> str:
        if value in (None, ""):
            return ""
        if isinstance(value, (int, float)):
            return f"{value:.2f}"
        match = re.search(r"\d+(?:[.,]\d+)?", str(value))
        return match.group(0).replace(",", ".") if match else ""

    def _discount_pct(self, regular: Any, discount: Any) -> str:
        try:
            r = float(self._money(regular))
            d = float(self._money(discount))
            if r > d > 0:
                return f"{round((r - d) / r * 100)}%"
        except ValueError:
            return ""
        return ""

    def _dedupe(self, products: list[Product]) -> list[Product]:
        seen: set[str] = set()
        unique: list[Product] = []
        for product in products:
            key = product.sku or product.url or product.name
            if key and key not in seen:
                unique.append(product)
                seen.add(key)
        return unique


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape Cuidafarma suplementos to CSV")
    parser.add_argument("--output", default="cuidafarma_suplementos.csv")
    parser.add_argument("--max-pages", type=int, default=None)
    parser.add_argument("--force-playwright", action="store_true")
    args = parser.parse_args()
    scraper = CuidafarmaScraper(force_playwright=args.force_playwright)
    products = scraper.scrape(max_pages=args.max_pages)
    scraper.write_csv(products, args.output)
    print(f"Wrote {len(products)} products to {args.output}")


if __name__ == "__main__":
    main()
