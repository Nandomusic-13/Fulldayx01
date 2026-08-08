# Fulldayx01 Scrapers

Scrapers de e-commerce estructurados con una clase base reutilizable y scrapers específicos por sitio.

## Cuidafarma suplementos

El scraper de Cuidafarma prioriza la API GraphQL de Saleor cuando `https://cuidafarma.pe/graphql/` responde a una query simple y no está bloqueada por `robots.txt`. Si la API no está disponible o está desautorizada, usa Playwright para renderizar la categoría de suplementos.

URL de categoría identificada: `https://cuidafarma.pe/categoria/nutricion-y-vitaminas/suplementos`.

### Instalación

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
```

### Uso

```bash
python -m scrapers.cuidafarma --output cuidafarma_suplementos.csv
```

Opciones útiles:

```bash
python -m scrapers.cuidafarma --max-pages 2 --output sample.csv
python -m scrapers.cuidafarma --force-playwright
```
