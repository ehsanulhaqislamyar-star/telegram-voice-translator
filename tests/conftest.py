import os

# config.py validates these at import time, so set safe defaults first.
os.environ.setdefault("BOT_TOKEN", "123456:test-token")
os.environ.setdefault("VOICE2VOICE_API", "http://localhost:8000")
