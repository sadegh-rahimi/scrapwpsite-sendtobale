import os
import re
import time
import sqlite3
import logging
import mimetypes
from urllib.parse import urlparse

import requests
import urllib3
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DB_NAME = "bot.db"
LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "publish_to_bale.log")

BALE_BOT_TOKEN = os.getenv("BALE_BOT_TOKEN")
BALE_CHANNEL_USERNAME = os.getenv("BALE_CHANNEL_USERNAME")

BALE_SEND_PHOTO_URL = f"https://tapi.bale.ai/bot{BALE_BOT_TOKEN}/sendPhoto"

FIXED_TEXT = "🤗🛍️برای سفارش این محصول به شماره زیر پیام دهید.👇🏻"
PHONE_NUMBER = "@negin768     | [09137246595](tel:09137246595)" 
PHONE_NUMBER2 = "@aydayousefi | [09122005665](tel:09122005665)"

TARGET_SOURCE_SITE = "arayeshisahar"

TARGET_CATEGORIES = [
    "آرایش صورت",
    "آرایشی",
    "مو",
    "پوست",
    "مراقبت از پوست",
    "عطر و ادکلن",
]

SUCCESS_BATCH_LIMIT = 1
SLEEP_AFTER_SUCCESS_SECONDS = 45 * 60  # 1.5 hours
LOOP_IDLE_SECONDS = 5

SSL_BROKEN_SITES = {"behsimastore"}

HEADERS = {
    "User-Agent": "Mozilla/5.0",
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


def validate_env():
    if not BALE_BOT_TOKEN:
        raise ValueError("مقدار BALE_BOT_TOKEN در فایل .env تنظیم نشده است.")
    if not BALE_CHANNEL_USERNAME:
        raise ValueError("مقدار BALE_CHANNEL_USERNAME در فایل .env تنظیم نشده است.")


def get_connection():
    conn = sqlite3.connect(DB_NAME, timeout=60)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout = 60000;")
    return conn


def ensure_columns_exist():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("PRAGMA table_info(products)")
    columns = cursor.fetchall()
    column_names = [col[1] for col in columns]

    required = ["is_published_bale", "is_available", "stock_last_checked_at"]
    for col in required:
        if col not in column_names:
            conn.close()
            raise RuntimeError(f"ستون {col} در جدول products وجود ندارد.")

    conn.close()


def get_first_n_lines(text, n=6):
    if not text:
        return ""
    lines = [line.strip() for line in text.split("\n")]
    lines = [line for line in lines if line]
    return "\n".join(lines[:n])


def convert_bold_to_single_star(text):
    if not text:
        return ""
    return re.sub(r"\*\*(.*?)\*\*", r"*\1*", text)


def build_caption(product):
    short_desc = get_first_n_lines(product["short_description"], 6)
    short_desc = convert_bold_to_single_star(short_desc)

    parts = []

    if product["product_name"]:
        parts.append(f"*{product['product_name']}*")

    if short_desc:
        parts.append("")
        parts.append(short_desc)

    parts.append("")
    parts.append(FIXED_TEXT)
    parts.append(f"*{PHONE_NUMBER}*")
    parts.append(f"*{PHONE_NUMBER2}*")


    return "\n".join(parts).strip()


def guess_filename_and_mime(image_url):
    parsed = urlparse(image_url)
    filename = os.path.basename(parsed.path) or "product.jpg"
    mime_type, _ = mimetypes.guess_type(filename)
    return filename, mime_type or "image/jpeg"


def download_image(image_url, source_site):
    verify_ssl = source_site not in SSL_BROKEN_SITES

    response = session.get(
        image_url,
        headers=HEADERS,
        timeout=60,
        allow_redirects=True,
        verify=verify_ssl
    )
    response.raise_for_status()

    if len(response.content) == 0:
        raise RuntimeError("فایل عکس خالی دانلود شده است.")

    return response.content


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

    html = response.text
    soup = BeautifulSoup(html, "html.parser")

    # 1) اگر فرم خرید ووکامرس وجود دارد، محصول را موجود حساب کن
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

    # 2) فقط محدوده اصلی محصول را بررسی کن، نه کل صفحه
    product_area = (
        soup.select_one("div.product")
        or soup.select_one("main")
        or soup.select_one("body")
    )

    product_text = product_area.get_text(" ", strip=True) if product_area else ""

    # 3) اگر کلاس یا متن ناموجود در محدوده محصول بود، ناموجود حساب کن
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

    # 4) اگر متن مثبت در محدوده محصول بود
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

def fetch_unpublished_candidates():
    conn = get_connection()
    cursor = conn.cursor()

    query = f"""
        SELECT
            id,
            source_site,
            source_product_id,
            product_name,
            category_name,
            image_url,
            short_description,
            full_description,
            site_name,
            product_url,
            is_published_bale,
            is_available,
            stock_last_checked_at
        FROM products
        WHERE is_published_bale = 0
          AND source_site = ?
          AND (
                {" OR ".join(["category_name LIKE ?"] * len(TARGET_CATEGORIES))}
              )
          AND (
                is_available = 1
                OR stock_last_checked_at IS NULL
                OR datetime(stock_last_checked_at) <= datetime('now', '-72 hours')
              )
        ORDER BY RANDOM()
    """

    params = [TARGET_SOURCE_SITE] + [f"%{cat}%" for cat in TARGET_CATEGORIES]
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()

    products = []
    for row in rows:
        matched_category = None
        category_name = row[4] or ""

        for category in TARGET_CATEGORIES:
            if category in category_name:
                matched_category = category
                break

        if not matched_category:
            continue

        products.append({
            "id": row[0],
            "source_site": row[1] or "",
            "source_product_id": row[2] or "",
            "product_name": row[3] or "",
            "category_name": category_name,
            "image_url": row[5] or "",
            "short_description": row[6] or "",
            "full_description": row[7] or "",
            "site_name": row[8] or "",
            "product_url": row[9] or "",
            "is_published_bale": row[10],
            "is_available": row[11],
            "stock_last_checked_at": row[12],
            "matched_category": matched_category,
        })

    return products


def get_next_product(excluded_ids=None):
    if excluded_ids is None:
        excluded_ids = set()

    products = fetch_unpublished_candidates()

    for product in products:
        if product["id"] not in excluded_ids:
            return product

    return None


def update_availability_in_db(product_id, is_available):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE products
        SET
            is_available = ?,
            stock_last_checked_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (int(is_available), product_id))

    conn.commit()
    conn.close()


def mark_as_published(product_id):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE products
        SET is_published_bale = 1
        WHERE id = ?
    """, (product_id,))

    conn.commit()
    conn.close()


def send_photo_to_bale(image_url, caption, source_site):
    image_bytes = download_image(image_url, source_site)
    filename, mime_type = guess_filename_and_mime(image_url)

    response = session.post(
        BALE_SEND_PHOTO_URL,
        data={
            "chat_id": BALE_CHANNEL_USERNAME,
            "caption": caption,
            "parse_mode": "Markdown"
        },
        files={"photo": (filename, image_bytes, mime_type)},
        timeout=120
    )

    response.raise_for_status()
    result = response.json()

    logging.info(f"پاسخ بله از sendPhoto: {result}")

    if not result.get("ok"):
        raise RuntimeError(f"خطا از بله: {result}")


def publish_product(product):
    caption = build_caption(product)

    if not product["product_name"]:
        raise RuntimeError("عنوان محصول خالی است.")

    if not product["image_url"]:
        raise RuntimeError("عکس محصول خالی است.")

    if not caption:
        raise RuntimeError("کپشن خالی است.")

    send_photo_to_bale(
        product["image_url"],
        caption,
        product["source_site"]
    )


def main():
    setup_logger()
    validate_env()
    ensure_columns_exist()

    logging.info("=== شروع سرویس انتشار پیوسته بله ===")
    logging.info(f"سایت هدف: {TARGET_SOURCE_SITE}")
    logging.info(f"دسته‌های هدف: {TARGET_CATEGORIES}")

    success_count = 0
    failed_count = 0

    while True:
        product = get_next_product()

        if not product:
            logging.info("هیچ محصولی برای انتشار پیدا نشد. 5 ثانیه صبر...")
            print(
                f"موفق: {success_count} | ناموفق: {failed_count} | "
                f"محصولی پیدا نشد، 5 ثانیه صبر..."
            )
            time.sleep(LOOP_IDLE_SECONDS)
            continue

        try:
            logging.info(
                f"شروع بررسی قبل از انتشار | id={product['id']} | "
                f"name={product['product_name']} | category={product['matched_category']}"
            )

            is_available, reason = detect_availability_from_html(
                product["product_url"],
                product["source_site"]
            )

            update_availability_in_db(product["id"], is_available)

            logging.info(
                f"نتیجه بررسی موجود بودن | id={product['id']} | "
                f"is_available={is_available} | reason={reason}"
            )

            if is_available != 1:
                failed_count += 1
                logging.info(
                    f"محصول منتشر نشد چون موجود نیست | id={product['id']} | "
                    f"name={product['product_name']}"
                )
                print(
                    f"موفق: {success_count} | ناموفق: {failed_count} | "
                    f"ناموجود: {product['product_name']}"
                )
                time.sleep(1)
                continue

            publish_product(product)
            mark_as_published(product["id"])

            success_count += 1
            logging.info(
                f"محصول منتشر شد | id={product['id']} | "
                f"name={product['product_name']} | category={product['matched_category']}"
            )
            print(
                f"موفق: {success_count} | ناموفق: {failed_count} | "
                f"منتشر شد: {product['product_name']}"
            )

            if success_count >= SUCCESS_BATCH_LIMIT:
                logging.info(
                    f"تعداد موفق‌ها به {SUCCESS_BATCH_LIMIT} رسید. "
                    f"{SLEEP_AFTER_SUCCESS_SECONDS} ثانیه مکث می‌کنم."
                )
                print("1 انتشار موفق انجام شد. 45 دقیقه صبر می‌کنم...")
                time.sleep(SLEEP_AFTER_SUCCESS_SECONDS)
                success_count = 0
                failed_count = 0
                logging.info("شمارنده‌ها ریست شدند و دور جدید شروع می‌شود.")

        except Exception as e:
            failed_count += 1
            logging.exception(
                f"خطا در انتشار محصول | id={product['id']} | "
                f"name={product['product_name']} | error={e}"
            )
            print(
                f"موفق: {success_count} | ناموفق: {failed_count} | "
                f"خطا در انتشار: {product['product_name']}"
            )
            time.sleep(1)


if __name__ == "__main__":
    main()