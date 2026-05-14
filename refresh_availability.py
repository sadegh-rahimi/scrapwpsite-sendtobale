import os
import sqlite3
import logging
import requests
import urllib3
from bs4 import BeautifulSoup

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DB_NAME = "bot.db"
LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "refresh_availability.log")

TARGET_SOURCE_SITE = "arayeshisahar"
LIMIT_PRODUCTS = 200

SSL_BROKEN_SITES = {"behsimastore"}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
}

session = requests.Session()
session.trust_env = False


def setup_logger():
    os.makedirs(LOG_DIR, exist_ok=True)

    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    if logger.handlers:
        logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)


def get_connection():
    db_path = os.path.abspath(DB_NAME)
    logging.info(f"در حال اتصال به دیتابیس: {db_path}")

    conn = sqlite3.connect(DB_NAME, timeout=60)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout = 60000;")

    logging.info("اتصال به دیتابیس با موفقیت انجام شد")
    return conn


def fetch_products_for_refresh():
    conn = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        logging.info(
            f"در حال خواندن محصولات سایت {TARGET_SOURCE_SITE} که یا ناموجودند "
            f"یا از آخرین بررسی آن‌ها بیش از 72 ساعت گذشته است"
        )

        cursor.execute("""
            SELECT
                id,
                source_site,
                product_name,
                product_url,
                is_available,
                stock_last_checked_at
            FROM products
            WHERE product_url IS NOT NULL
              AND product_url != ''
              AND source_site = ?
              AND is_published_bale = 0
              AND (
                    is_available = 0
                    OR stock_last_checked_at IS NULL
                    OR datetime(stock_last_checked_at) <= datetime('now', '-1 hours')
                  )
            ORDER BY
                CASE
                    WHEN is_available = 0 THEN 0
                    WHEN stock_last_checked_at IS NULL THEN 1
                    ELSE 2
                END,
                stock_last_checked_at ASC
            LIMIT ?
        """, (TARGET_SOURCE_SITE, LIMIT_PRODUCTS))

        rows = cursor.fetchall()

        logging.info(f"تعداد محصولات انتخاب‌شده از دیتابیس: {len(rows)}")
        return rows

    finally:
        if conn is not None:
            conn.close()
            logging.info("connection خواندن دیتابیس بسته شد")


def detect_availability_from_html(product_url, source_site):
    verify_ssl = source_site not in SSL_BROKEN_SITES

    logging.info(f"شروع بررسی موجود بودن | url={product_url} | site={source_site}")

    try:
        response = session.get(
            product_url,
            timeout=(5, 15),
            verify=verify_ssl,
            allow_redirects=True,
            headers=HEADERS
        )
        response.raise_for_status()
    except Exception as e:
        logging.warning(f"خطا در دریافت صفحه محصول | url={product_url} | error={e}")
        return 0, f"request_error:{e}"

    soup = BeautifulSoup(response.text, "html.parser")

    cart_form = soup.select_one("form.cart")
    add_to_cart_button = soup.select_one(
        "button.single_add_to_cart_button, "
        "button[name='add-to-cart'], "
        "a.add_to_cart_button"
    )

    if cart_form or add_to_cart_button:
        button_text = ""
        if add_to_cart_button:
            button_text = add_to_cart_button.get_text(" ", strip=True)

        logging.info(
            f"محصول موجود تشخیص داده شد از روی فرم/دکمه خرید | button_text={button_text}"
        )
        return 1, "woocommerce:add_to_cart_button"

    product_area = (
        soup.select_one("div.product")
        or soup.select_one("main")
        or soup.select_one("body")
    )

    product_text = product_area.get_text(" ", strip=True) if product_area else ""

    out_of_stock_element = soup.select_one(
        ".stock.out-of-stock, "
        ".out-of-stock, "
        ".availability.out-of-stock"
    )

    if out_of_stock_element:
        reason_text = out_of_stock_element.get_text(" ", strip=True)
        logging.info(f"محصول ناموجود تشخیص داده شد از روی کلاس ووکامرس | {reason_text}")
        return 0, "woocommerce:out_of_stock_class"

    negative_keywords = [
        "ناموجود",
        "اتمام موجودی",
        "در انبار موجود نمی باشد",
        "در انبار موجود نمی‌باشد",
        "ناموجود شد",
    ]

    for keyword in negative_keywords:
        if keyword in product_text:
            logging.info(f"محصول ناموجود تشخیص داده شد | reason={keyword}")
            return 0, f"negative:{keyword}"

    positive_keywords = [
        "افزودن به سبد خرید",
        "افزودن به سبد",
        "خرید محصول",
        "ثبت سفارش",
    ]

    for keyword in positive_keywords:
        if keyword in product_text:
            logging.info(f"محصول موجود تشخیص داده شد | reason={keyword}")
            return 1, f"positive:{keyword}"

    logging.warning("وضعیت محصول مشخص نشد؛ پیش‌فرض ناموجود")
    return 0, "unknown:no_match"


def main():
    setup_logger()
    logging.info(f"=== شروع اجرای refresh_availability فقط برای {TARGET_SOURCE_SITE} ===")

    conn = None

    try:
        products = fetch_products_for_refresh()

        if not products:
            logging.warning(f"هیچ محصولی برای سایت {TARGET_SOURCE_SITE} با شرایط موردنظر پیدا نشد")
            print("هیچ محصولی برای بررسی پیدا نشد.")
            return

        conn = get_connection()
        cursor = conn.cursor()

        logging.info("connection دیتابیس برای update باز شد")
        print(f"تعداد محصولات برای بررسی: {len(products)}")

        updated_count = 0

        for row in products:
            (
                product_id,
                source_site,
                product_name,
                product_url,
                old_is_available,
                old_last_checked_at
            ) = row

            logging.info(
                f"شروع بررسی محصول | id={product_id} | site={source_site} | "
                f"name={product_name} | old_is_available={old_is_available} | "
                f"old_last_checked_at={old_last_checked_at}"
            )

            print(f"در حال بررسی: {product_id} | {product_name}")

            is_available, reason = detect_availability_from_html(
                product_url,
                source_site
            )

            logging.info(
                f"نتیجه تشخیص | id={product_id} | name={product_name} | "
                f"is_available={is_available} | reason={reason}"
            )

            print(f"نتیجه: {product_id} -> {is_available} | {reason}")

            cursor.execute("""
                UPDATE products
                SET
                    is_available = ?,
                    stock_last_checked_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (int(is_available), product_id))

            updated_count += 1

        conn.commit()

        logging.info(f"تمام آپدیت‌ها commit شد | updated_count={updated_count}")
        print(f"تعداد آپدیت‌شده: {updated_count}")

        logging.info(f"=== پایان اجرای refresh_availability برای {TARGET_SOURCE_SITE} ===")
        print("پایان اجرا")

    except Exception as e:
        logging.exception(f"خطای کلی در اجرای refresh_availability | error={e}")
        print("خطا:", e)

    finally:
        if conn is not None:
            conn.close()
            logging.info("connection دیتابیس بسته شد")


if __name__ == "__main__":
    main()