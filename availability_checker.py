import requests
from bs4 import BeautifulSoup


def is_product_available(url):
    try:
        response = requests.get(url, timeout=20, verify=False)
        html = response.text

        soup = BeautifulSoup(html, "html.parser")
        text = soup.get_text(" ", strip=True)

        # ❌ اول بررسی ناموجود
        if any(x in text for x in [
            "ناموجود",
            "اتمام موجودی",
            "در انبار موجود نمی باشد"
        ]):
            return 0

        # ✅ بعد بررسی موجود
        if any(x in text for x in [
            "افزودن به سبد خرید",
            "خرید"
        ]):
            return 1

        # پیشفرض
        return 0

    except Exception as e:
        print("error:", e)
        return 0