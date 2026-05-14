import os
import sqlite3
import logging
import requests
from dotenv import load_dotenv

load_dotenv()

DB_NAME = "bot.db"
LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "import_arayeshi_sahar_to_wordpress.log")

SOURCE_SITE = "arayeshisahar"
IMPORT_LIMIT = 228

TARGET_WP_URL = os.getenv("TARGET_WP_URL", "").rstrip("/")
TARGET_WC_CONSUMER_KEY = os.getenv("TARGET_WC_CONSUMER_KEY")
TARGET_WC_CONSUMER_SECRET = os.getenv("TARGET_WC_CONSUMER_SECRET")

WC_PRODUCTS_URL = f"{TARGET_WP_URL}/wp-json/wc/v3/products"
WC_CATEGORIES_URL = f"{TARGET_WP_URL}/wp-json/wc/v3/products/categories"

DEFAULT_CATEGORY_NAME = "دسته‌بندی نشده"

REPLACEMENT_BRAND = "شکوفه گیلاس "
WORDS_TO_REPLACE = [
    "آرایشی سحر",
    "سحرشاپ",
    "سحر",
]

DEFAULT_FULL_DESCRIPTION = """
شکوفه گیلاس با هدف ارائه محصولات آرایشی و بهداشتی باکیفیت، اصل و مطابق با نیاز روز بانوان و آقایان فعالیت خود را آغاز کرده است. ما تلاش می‌کنیم با فراهم کردن مجموعه‌ای متنوع از برندهای معتبر، تجربه‌ای مطمئن، آسان و لذت‌بخش از خرید آنلاین را برای شما فراهم کنیم. رضایت مشتری، کیفیت محصولات و پشتیبانی صادقانه، مهم‌ترین ارزش‌های ما در شکوفه گیلاس هستند.
"""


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
    if not TARGET_WP_URL:
        raise ValueError("TARGET_WP_URL در فایل .env تنظیم نشده است.")
    if not TARGET_WC_CONSUMER_KEY:
        raise ValueError("TARGET_WC_CONSUMER_KEY در فایل .env تنظیم نشده است.")
    if not TARGET_WC_CONSUMER_SECRET:
        raise ValueError("TARGET_WC_CONSUMER_SECRET در فایل .env تنظیم نشده است.")


def get_connection():
    return sqlite3.connect(DB_NAME, timeout=60)


def replace_brand_words(text):
    if not text:
        return ""

    text = str(text)

    for word in WORDS_TO_REPLACE:
        text = text.replace(word, REPLACEMENT_BRAND)

    return text.strip()


def clean_text_for_html(text):
    if not text:
        return ""

    text = replace_brand_words(text)
    lines = [line.strip() for line in text.split("\n") if line.strip()]

    normal_parts = []
    list_items = []

    for line in lines:
        if line.startswith("•"):
            item = line.replace("•", "", 1).strip()
            item = replace_brand_words(item)
            list_items.append(f"<li>{item}</li>")
        else:
            line = replace_brand_words(line)
            normal_parts.append(f"<p>{line}</p>")

    result_parts = []

    if normal_parts:
        result_parts.append("\n".join(normal_parts))

    if list_items:
        result_parts.append("<ul>\n" + "\n".join(list_items) + "\n</ul>")

    return "\n".join(result_parts).strip()


def wc_get(endpoint_url, params=None):
    response = requests.get(
        endpoint_url,
        auth=(TARGET_WC_CONSUMER_KEY, TARGET_WC_CONSUMER_SECRET),
        params=params or {},
        timeout=60
    )

    logging.info(
        f"GET {endpoint_url} | status={response.status_code} | response={response.text[:500]}"
    )

    response.raise_for_status()
    return response.json()


def wc_post(endpoint_url, payload):
    response = requests.post(
        endpoint_url,
        auth=(TARGET_WC_CONSUMER_KEY, TARGET_WC_CONSUMER_SECRET),
        json=payload,
        timeout=120
    )

    logging.info(
        f"POST {endpoint_url} | status={response.status_code} | response={response.text[:1000]}"
    )

    response.raise_for_status()
    return response.json()


def get_or_create_uncategorized_category():
    categories = wc_get(
        WC_CATEGORIES_URL,
        params={
            "search": DEFAULT_CATEGORY_NAME,
            "per_page": 100
        }
    )

    for category in categories:
        if category.get("name", "").strip() == DEFAULT_CATEGORY_NAME:
            return category["id"]

    created = wc_post(
        WC_CATEGORIES_URL,
        {
            "name": DEFAULT_CATEGORY_NAME
        }
    )

    return created["id"]


def ensure_sku_state_table():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sku_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            last_number INTEGER DEFAULT 0
        )
    """)

    cursor.execute("""
        INSERT OR IGNORE INTO sku_state (id, last_number)
        VALUES (1, 0)
    """)

    conn.commit()
    conn.close()


def generate_next_sku():
    ensure_sku_state_table()

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT last_number
        FROM sku_state
        WHERE id = 1
    """)

    row = cursor.fetchone()
    last_number = row[0] if row else 0

    next_number = last_number + 1
    sku = f"sku-{next_number:05d}"

    cursor.execute("""
        UPDATE sku_state
        SET last_number = ?
        WHERE id = 1
    """, (next_number,))

    conn.commit()
    conn.close()

    return sku


def fetch_products_from_db():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            id,
            source_site,
            source_product_id,
            product_name,
            image_url,
            short_description,
            full_description,
            product_url,
            gallery_image_1,
            gallery_image_2,
            gallery_image_3,
            gallery_image_4,
            gallery_image_5,
            gallery_image_6,
            gallery_image_7,
            gallery_image_8,
            gallery_image_9,
            gallery_image_10,
            gallery_image_11,
            gallery_image_12,
            gallery_image_13,
            gallery_image_14,
            gallery_image_15
        FROM products
        WHERE source_site = ?
          AND product_name IS NOT NULL
          AND product_name != ''
          AND product_url IS NOT NULL
          AND product_url != ''
        ORDER BY id ASC
        LIMIT ?
    """, (SOURCE_SITE, IMPORT_LIMIT))

    rows = cursor.fetchall()
    conn.close()

    products = []

    for row in rows:
        gallery_images = []

        # row[8] تا row[22] عکس‌های گالری هستند
        for image_url in row[8:23]:
            image_url = (image_url or "").strip()
            if image_url and image_url not in gallery_images:
                gallery_images.append(image_url)

        products.append({
            "id": row[0],
            "source_site": row[1] or "",
            "source_product_id": row[2] or "",
            "product_name": replace_brand_words(row[3] or ""),
            "image_url": row[4] or "",
            "short_description": row[5] or "",
            "full_description": row[6] or "",
            "product_url": row[7] or "",
            "gallery_images": gallery_images,
        })

    return products

def build_product_payload(product, category_id):
    sku = generate_next_sku()

    short_description = clean_text_for_html(product["short_description"])

    full_description_raw = product["full_description"]
    if not full_description_raw or not str(full_description_raw).strip():
        full_description_raw = DEFAULT_FULL_DESCRIPTION

    full_description = clean_text_for_html(full_description_raw)

    payload = {
        "name": replace_brand_words(product["product_name"]),
        "type": "simple",
        "status": "draft",
        "sku": sku,
        "short_description": short_description,
        "description": full_description,
        "categories": [
            {
                "id": category_id
            }
        ],
    }

    images_payload = []

    main_image = (product.get("image_url") or "").strip()
    if main_image:
        images_payload.append({
        "src": main_image
        })

    for image_url in product.get("gallery_images", []):
        image_url = (image_url or "").strip()

        if not image_url:
            continue

        # جلوگیری از تکرار عکس اصلی
        if image_url == main_image:
            continue

        already_exists = any(item.get("src") == image_url for item in images_payload)
        if already_exists:
            continue

        images_payload.append({
            "src": image_url
        })

    if images_payload:
        payload["images"] = images_payload

    return payload


def import_product_to_wordpress(product, category_id):
    payload = build_product_payload(product, category_id)

    logging.info(
        f"در حال ساخت محصول جدید | local_id={product['id']} | "
        f"name={product['product_name']} | sku={payload.get('sku')}"
    )

    result = wc_post(WC_PRODUCTS_URL, payload)

    return result, payload.get("sku")


def main():
    setup_logger()
    validate_env()

    logging.info("=== شروع ایمپورت محصول از arayeshisahar به وردپرس ===")

    products = fetch_products_from_db()

    if not products:
        logging.info("هیچ محصولی برای ایمپورت پیدا نشد.")
        print("هیچ محصولی پیدا نشد.")
        return

    category_id = get_or_create_uncategorized_category()

    created_count = 0
    failed_count = 0

    for product in products:
        try:
            result, sku = import_product_to_wordpress(product, category_id)
            created_count += 1

            logging.info(
                f"محصول با موفقیت ساخته شد | local_id={product['id']} | "
                f"target_id={result.get('id')} | sku={sku} | name={product['product_name']}"
            )

            print(
                f"created: {product['product_name']} | "
                f"sku={sku} | target_id={result.get('id')}"
            )

        except Exception as e:
            failed_count += 1

            logging.exception(
                f"خطا در ایمپورت محصول | local_id={product['id']} | "
                f"name={product['product_name']} | error={e}"
            )

            print(f"failed: {product['product_name']} | {e}")

    logging.info(
        f"=== پایان ایمپورت | created={created_count} | failed={failed_count} ==="
    )

    print(f"created={created_count} | failed={failed_count}")


if __name__ == "__main__":
    main()