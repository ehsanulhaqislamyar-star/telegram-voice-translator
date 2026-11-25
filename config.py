import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
VOICE2VOICE_API = os.getenv("VOICE2VOICE_API")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing!")

if not VOICE2VOICE_API:
    raise ValueError("VOICE2VOICE_API is missing!")

ADMIN_IDS = {
    int(user_id.strip())
    for user_id in os.getenv("ADMIN_IDS", "").split(",")
    if user_id.strip()
}