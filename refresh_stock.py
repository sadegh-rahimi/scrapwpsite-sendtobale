import os
import sqlite3
import logging
from datetime import datetime

from importers.parisamakeup import ParisaMakeupImporter
from importers.lilium_gallery import LiliumGalleryImporter
from importers.behsimastore import BehsimaStoreImporter
from importers.arayeshi_sahar import ArayeshiSaharImporter

DB_NAME = "bot.db"
LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "refresh_stock.log")


IMPORTER_CONFIGS = [
    {
        "enabled": False,
        "key": "parisamakeup",
        "importer_class": ParisaMakeupImporter,
        "api_url": "https://YOUR_PARISA_DOMAIN/wp-json/wc/store/v1/products",
        "site_name": "Parisa Makeup",
    },
    {
        "enabled": False,
        "key": "lilium-gallery",
        "importer_class": LiliumGalleryImporter,
        "api_url": "https://lilium-gallery.ir/wp-json/wc/store/v1/products",
        "site_name": "Lilium Gallery",
    },
    {
        "enabled": True,
        "key": "behsimastore",
        "importer_class": BehsimaStoreImporter,
        "api_url": "https://behsimastore.com/wp-json/wc/store/v1/products",
        "site_name": "Behsima Store",
    },
    {
        "enabled": True,
        "key": "arayeshisahar",
        "importer_class": ArayeshiSaharImporter,
        "api_url": "https://arayeshisahar.com/wp-json/wc/store/v1/products",
        "site_name": "Arayeshi Sahar",
    },
]


def setup_logger():
    os.makedirs(LOG_DIR, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler()
        ]
    )


def get_connection():
    return sqlite3.connect(DB_NAME)


def update_stock(source_site, source_product_id, stock_status, is_available):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE products
        SET
            stock_status = ?,
            is_available = ?,
            stock_last_checked_at = CURRENT_TIMESTAMP,
            updated_at = CURRENT_TIMESTAMP
        WHERE source_site = ?
          AND source_product_id = ?
    """, (
        stock_status,
        int(is_available),
        source_site,
        str(source_product_id)
    ))

    conn.commit()
    conn.close()


def refresh_site_stock(importer, source_key):
    logging.info(f"شروع refresh موجودی | site={source_key}")

    raw_products = importer.fetch_products()
    updated_count = 0

    for raw_product in raw_products:
        normalized = importer.normalize_product(raw_product)

        stock_status = normalized.get("stock_status", "").strip().lower()
        is_available = 1 if stock_status == "instock" else 0

        update_stock(
            source_site=normalized["source_site"],
            source_product_id=normalized["source_product_id"],
            stock_status=stock_status,
            is_available=is_available
        )

        updated_count += 1

    logging.info(f"پایان refresh موجودی | site={source_key} | updated={updated_count}")


def main():
    setup_logger()

    for config in IMPORTER_CONFIGS:
        if not config["enabled"]:
            logging.info(f"رد شد | site={config['key']} | reason=disabled")
            continue

        importer = config["importer_class"](
            api_url=config["api_url"],
            site_name=config["site_name"]
        )

        refresh_site_stock(importer, config["key"])


if __name__ == "__main__":
    main()