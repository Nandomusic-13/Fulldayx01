from scrapers.base import Scraper
from scrapers.cuidafarma import CuidafarmaScraper


def test_discount_pct():
    scraper = CuidafarmaScraper()
    assert scraper._discount_pct("100", "75") == "25%"
    assert scraper._discount_pct("100", "100") == ""


def test_csv_columns_stable():
    assert Scraper.CSV_COLUMNS == [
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
