import os
import requests
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("BALE_BOT_TOKEN")
CHAT_ID = os.getenv("BALE_CHANNEL_USERNAME")

endpoints = [
    "sendPhoto",
    "sendphoto",
    "send_photo",
]

for method in endpoints:
    url = f"https://tapi.bale.ai/bot{TOKEN}/{method}"

    print("=" * 50)
    print("Testing:", url)

    response = requests.post(
        url,
        data={
            "chat_id": CHAT_ID,
            "caption": "تست endpoint عکس"
        },
        files={
            "photo": ("test.jpg", b"test", "image/jpeg")
        },
        timeout=30
    )

    print("status:", response.status_code)
    print("text:", response.text)