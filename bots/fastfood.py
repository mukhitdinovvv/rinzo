import os
import json
import time
from datetime import datetime, timedelta
from dotenv import load_dotenv
from flask import Flask, request, jsonify
import requests
import threading
from openai import OpenAI

load_dotenv()

WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "").strip()
WHATSAPP_PHONE_ID = os.getenv("WHATSAPP_PHONE_ID", "").strip()
PERPLEXITY_API_KEY = os.getenv("PERPLEXITY_API_KEY", "").strip()
AIRTABLE_API_KEY = os.getenv("AIRTABLE_API_KEY", "").strip()
AIRTABLE_BASE_ID = os.getenv("AIRTABLE_BASE_ID", "").strip()
PORT = int(os.getenv("PORT", "5000"))

if not all([WHATSAPP_TOKEN, WHATSAPP_PHONE_ID, PERPLEXITY_API_KEY, AIRTABLE_API_KEY, AIRTABLE_BASE_ID]):
    raise RuntimeError("Все переменные окружения должны быть указаны в .env")

client = OpenAI(api_key=PERPLEXITY_API_KEY, base_url="https://api.perplexity.ai")

# Airtable URLs (адаптировать под fastfood)
BARBERS_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/FastfoodBarbers"  # Возможно, не нужно, адаптировать
SERVICES_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/FastfoodServices"
APPOINTMENTS_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/FastfoodAppointments"

headers_airtable = {"Authorization": f"Bearer {AIRTABLE_API_KEY}"}

conversations = {}
processed_message_ids = set()
processed_lock = threading.Lock()

# Загрузка системного промпта
with open("system_prompts/fastfood.txt", "r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()

# Логика для фастфуда, как в исходном коде
# ... (адаптировать из исходного fastfood.py)

app = Flask(__name__)

@app.route("/webhook/fastfood", methods=["GET", "POST"])
def webhook():
    # Аналогично
    pass

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)