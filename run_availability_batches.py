import time
import logging
from datetime import datetime

# این تابع main از فایل اصلی تو
from refresh_availability import main as run_availability

# تنظیمات
BATCH_SIZE = 20
SLEEP_SECONDS = 10


def setup_logger():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s"
    )


def main():
    setup_logger()

    logging.info("=== شروع اجرای batch availability checker ===")

    batch_number = 1

    while True:
        try:
            logging.info(f"🚀 شروع batch شماره {batch_number}")

            # اجرای اسکریپت بررسی موجودی
            run_availability()

            logging.info(f"✅ پایان batch شماره {batch_number}")

            batch_number += 1

            logging.info(f"⏳ صبر به مدت {SLEEP_SECONDS} ثانیه...")
            time.sleep(SLEEP_SECONDS)

        except KeyboardInterrupt:
            logging.info("⛔ اجرای برنامه توسط کاربر متوقف شد")
            break

        except Exception as e:
            logging.exception(f"❌ خطا در اجرای batch: {e}")
            time.sleep(5)


if __name__ == "__main__":
    main()