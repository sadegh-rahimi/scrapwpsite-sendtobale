import html
import re
import requests


class ParisaMakeupImporter:
    def __init__(self, api_url, site_name="Parisa Makeup"):
        self.api_url = api_url
        self.site_name = site_name
        self.session = requests.Session()
        self.session.trust_env = False

        self.headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
        }

    def clean_html_text(self, raw_text):
        if not raw_text:
            return ""

        text = str(raw_text)
        text = text.replace("\r\n", "\n").replace("\r", "\n")

        text = re.sub(r"<\s*(strong|b)\s*>", "**", text, flags=re.IGNORECASE)
        text = re.sub(r"<\s*/\s*(strong|b)\s*>", "**", text, flags=re.IGNORECASE)

        text = re.sub(r"<\s*(em|i)\s*>", "_", text, flags=re.IGNORECASE)
        text = re.sub(r"<\s*/\s*(em|i)\s*>", "_", text, flags=re.IGNORECASE)

        text = re.sub(r"<\s*br\s*/?\s*>", "\n", text, flags=re.IGNORECASE)
        text = re.sub(
            r"<\s*/\s*(p|div|section|article|h1|h2|h3|h4|h5|h6)\s*>",
            "\n\n",
            text,
            flags=re.IGNORECASE
        )

        text = re.sub(r"<\s*li\s*>", "• ", text, flags=re.IGNORECASE)
        text = re.sub(r"<\s*/\s*li\s*>", "\n", text, flags=re.IGNORECASE)
        text = re.sub(r"<\s*/?\s*(ul|ol)\s*>", "\n", text, flags=re.IGNORECASE)

        text = re.sub(r"<\s*a [^>]*>", "", text, flags=re.IGNORECASE)
        text = re.sub(r"<\s*/\s*a\s*>", "", text, flags=re.IGNORECASE)

        text = re.sub(r"<[^>]+>", "", text)

        text = html.unescape(text)
        text = text.replace("\xa0", " ")

        lines = [line.strip() for line in text.split("\n")]
        cleaned_lines = [line for line in lines if line]

        return "\n".join(cleaned_lines).strip()

    # def fetch_products(self):
        all_products = []
        page = 1

        while True:
            response = self.session.get(
                self.api_url,
                headers=self.headers,
                params={"page": page, "per_page": 100},
                timeout=30
            )
            response.raise_for_status()

            data = response.json()

            if not isinstance(data, list):
                raise RuntimeError("خروجی API لیست نیست.")

            if not data:
                break

            all_products.extend(data)
            page += 1

        return all_products


    def fetch_products(self, limit=None):
        all_products = []
        page = 1

        while True:
            per_page = 100

            if limit:
                remaining = limit - len(all_products)
                if remaining <= 0:
                    break
                per_page = min(100, remaining)

            response = self.session.get(
                self.api_url,
                headers=self.headers,
                params={"page": page, "per_page": per_page},
                timeout=30
            )
            response.raise_for_status()

            data = response.json()

            if not isinstance(data, list):
                raise RuntimeError("خروجی API لیست نیست.")

            if not data:
                break

            all_products.extend(data)

            if limit and len(all_products) >= limit:
                break

            page += 1

        return all_products

    def extract_category_names(self, raw_product):
        categories = raw_product.get("categories", [])

        if not isinstance(categories, list):
            return ""

        names = []
        for cat in categories:
            if isinstance(cat, dict):
                name = str(cat.get("name", "")).strip()
                if name:
                    names.append(name)

        return " , ".join(names)

    def extract_image_url(self, raw_product):
        images = raw_product.get("images", [])

        if isinstance(images, list) and images:
            first_image = images[0]
            if isinstance(first_image, dict):
                return str(first_image.get("src", "")).strip()

        return ""

    def extract_gallery_images(self, raw_product):
        images = raw_product.get("images", [])
        gallery = []

        if isinstance(images, list):
            for image in images:
                if isinstance(image, dict):
                    src = str(image.get("src", "")).strip()
                    if src and src not in gallery:
                        gallery.append(src)

        return gallery[:15]

    def extract_stock_status(self, raw_product):
        return str(raw_product.get("stock_status", "")).strip().lower()

    def extract_is_available(self, raw_product):
        stock_status = self.extract_stock_status(raw_product)

        if stock_status == "instock":
            return 1

        if stock_status in ["outofstock", "onbackorder"]:
            return 0

        return 0

    def normalize_product(self, raw_product):
        gallery_images = self.extract_gallery_images(raw_product)

        return {
            "source_site": "parisamakeup",
            "source_type": "woocommerce_store_api",
            "source_product_id": str(raw_product.get("id", "")).strip(),
            "product_name": str(raw_product.get("name", "")).strip(),
            "category_name": self.extract_category_names(raw_product),
            "image_url": self.extract_image_url(raw_product),
            "short_description": self.clean_html_text(raw_product.get("short_description", "")),
            "full_description": self.clean_html_text(raw_product.get("description", "")),
            "site_name": self.site_name,
            "product_url": str(raw_product.get("permalink", "")).strip(),
            "stock_status": self.extract_stock_status(raw_product),
            "is_available": self.extract_is_available(raw_product),
            "gallery_images": gallery_images,
        }