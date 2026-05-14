import os
import time
import sqlite3
import html
import re
import logging
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

load_dotenv()

WORDPRESS_PRODUCTS_URL = os.getenv("WORDPRESS_PRODUCTS_URL")
SITE_NAME = os.getenv("SITE_NAME", "").strip()

DB_NAME = "bot.db"
LOG_FILE = "bot.log"
CHECK_INTERVAL = 60

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
}

session = requests.Session()
session.trust_env = False


def setup_logger():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler()
        ]
    )


def validate_env():
    if not WORDPRESS_PRODUCTS_URL:
        raise ValueError("مقدار WORDPRESS_PRODUCTS_URL در فایل .env تنظیم نشده است.")


def get_site_name():
    if SITE_NAME:
        return SITE_NAME

    parsed = urlparse(WORDPRESS_PRODUCTS_URL)
    return parsed.netloc or "Unknown Site"


def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            wp_product_id TEXT UNIQUE,
            product_name TEXT,
            category_name TEXT,
            image_url TEXT,
            short_description TEXT,
            full_description TEXT,
            site_name TEXT,
            product_url TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()
    logging.info("دیتابیس آماده شد.")


def clean_html_text(raw_text):
    if not raw_text:
        return ""

    text = str(raw_text)

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # بولد
    text = re.sub(r"<\s*(strong|b)\s*>", "**", text, flags=re.IGNORECASE)
    text = re.sub(r"<\s*/\s*(strong|b)\s*>", "**", text, flags=re.IGNORECASE)

    # italic
    text = re.sub(r"<\s*(em|i)\s*>", "_", text, flags=re.IGNORECASE)
    text = re.sub(r"<\s*/\s*(em|i)\s*>", "_", text, flags=re.IGNORECASE)

    # br
    text = re.sub(r"<\s*br\s*/?\s*>", "\n", text, flags=re.IGNORECASE)

    # پایان پاراگراف
    text = re.sub(r"<\s*/\s*(p|div|section|article|h1|h2|h3|h4|h5|h6)\s*>", "\n\n", text, flags=re.IGNORECASE)

    # لیست - مهم ترین اصلاح اینجاست
    text = re.sub(r"<\s*li\s*>", "• ", text, flags=re.IGNORECASE)
    text = re.sub(r"<\s*/\s*li\s*>", "\n", text, flags=re.IGNORECASE)

    # ul / ol
    text = re.sub(r"<\s*/?\s*(ul|ol)\s*>", "\n", text, flags=re.IGNORECASE)

    # لینک
    text = re.sub(r"<\s*a [^>]*>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<\s*/\s*a\s*>", "", text, flags=re.IGNORECASE)

    # حذف بقیه تگ‌ها
    text = re.sub(r"<[^>]+>", "", text)

    text = html.unescape(text)
    text = text.replace("\xa0", " ")

    # تمیز کردن خطوط
    lines = [line.strip() for line in text.split("\n")]

    cleaned_lines = []
    for line in lines:
        if line:
            cleaned_lines.append(line)

    text = "\n".join(cleaned_lines).strip()

    return text

def fetch_products_page(page=1, per_page=100):
    logging.info(f"در حال خواندن صفحه {page}")

    response = session.get(
        WORDPRESS_PRODUCTS_URL,
        headers=HEADERS,
        params={
            "page": page,
            "per_page": per_page,
        },
        timeout=30
    )
    response.raise_for_status()

    data = response.json()

    if not isinstance(data, list):
        raise RuntimeError(f"خروجی صفحه {page} لیست محصول نیست.")

    logging.info(f"صفحه {page} دریافت شد | تعداد محصولات: {len(data)}")
    return data


def extract_category_names(product):
    categories = product.get("categories", [])

    if not isinstance(categories, list):
        return ""

    names = []
    for cat in categories:
        if isinstance(cat, dict):
            name = str(cat.get("name", "")).strip()
            if name:
                names.append(name)

    return " , ".join(names)


def extract_image_url(product):
    images = product.get("images", [])

    if isinstance(images, list) and images:
        first_image = images[0]
        if isinstance(first_image, dict):
            return str(first_image.get("src", "")).strip()

    return ""


def extract_full_description(product):
    # در Store API معمولاً description وجود دارد
    return clean_html_text(product.get("description", ""))


def extract_short_description(product):
    # در Store API معمولاً short_description وجود دارد
    return clean_html_text(product.get("short_description", ""))


def extract_product_row(product, site_name):
    wp_product_id = str(product.get("id", "")).strip()

    return {
        "wp_product_id": wp_product_id,
        "product_name": str(product.get("name", "")).strip(),
        "category_name": extract_category_names(product),
        "image_url": extract_image_url(product),
        "short_description": extract_short_description(product),
        "full_description": extract_full_description(product),
        "site_name": site_name,
        "product_url": str(product.get("permalink", "")).strip(),
    }


def product_exists(wp_product_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT 1 FROM products WHERE wp_product_id = ?",
        (wp_product_id,)
    )
    row = cursor.fetchone()

    conn.close()
    return row is not None


def insert_product(row_data):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO products (
            wp_product_id,
            product_name,
            category_name,
            image_url,
            short_description,
            full_description,
            site_name,
            product_url
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        row_data["wp_product_id"],
        row_data["product_name"],
        row_data["category_name"],
        row_data["image_url"],
        row_data["short_description"],
        row_data["full_description"],
        row_data["site_name"],
        row_data["product_url"],
    ))

    conn.commit()
    conn.close()


def update_product(row_data):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE products
        SET
            product_name = ?,
            category_name = ?,
            image_url = ?,
            short_description = ?,
            full_description = ?,
            site_name = ?,
            product_url = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE wp_product_id = ?
    """, (
        row_data["product_name"],
        row_data["category_name"],
        row_data["image_url"],
        row_data["short_description"],
        row_data["full_description"],
        row_data["site_name"],
        row_data["product_url"],
        row_data["wp_product_id"],
    ))

    conn.commit()
    conn.close()


def save_product_row(row_data):
    wp_product_id = row_data["wp_product_id"]

    if not wp_product_id:
        logging.warning("محصول بدون wp_product_id رد شد.")
        return "skipped"

    if product_exists(wp_product_id):
        update_product(row_data)
        logging.info(
            f"UPDATED | wp_product_id={wp_product_id} | "
            f"name={row_data['product_name']} | url={row_data['product_url']}"
        )
        return "updated"

    insert_product(row_data)
    logging.info(
        f"INSERTED | wp_product_id={wp_product_id} | "
        f"name={row_data['product_name']} | url={row_data['product_url']}"
    )
    return "inserted"


def sync_products_to_db():
    page = 1
    total_inserted = 0
    total_updated = 0
    total_skipped = 0
    site_name = get_site_name()

    while True:
        products = fetch_products_page(page=page, per_page=100)

        if not products:
            logging.info("صفحه خالی دریافت شد. پایان همگام‌سازی.")
            break

        for product in products:
            row_data = extract_product_row(product, site_name)
            status = save_product_row(row_data)

            if status == "inserted":
                total_inserted += 1
            elif status == "updated":
                total_updated += 1
            else:
                total_skipped += 1

        page += 1

    logging.info(
        f"SYNC DONE | inserted={total_inserted} | "
        f"updated={total_updated} | skipped={total_skipped}"
    )


def main():
    setup_logger()
    logging.info("ربات شروع شد.")

    validate_env()
    init_db()

    while True:
        try:
            sync_products_to_db()
        except Exception as e:
            logging.exception(f"خطا در اجرای همگام‌سازی: {e}")

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()