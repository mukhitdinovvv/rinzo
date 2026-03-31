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

# Airtable URLs (адаптировать под salon)
BARBERS_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/SalonBarbers"
SERVICES_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/SalonServices"
APPOINTMENTS_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/SalonAppointments"

headers_airtable = {"Authorization": f"Bearer {AIRTABLE_API_KEY}"}

conversations = {}
processed_message_ids = set()
processed_lock = threading.Lock()

# Загрузка системного промпта
with open("system_prompts/salon.txt", "r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()

# Аналогичные функции как в barbershop.py, но для салона
# ... (копировать и адаптировать логику для салона)

app = Flask(__name__)

@app.route("/webhook/salon", methods=["GET", "POST"])
def webhook():
    # Аналогично barbershop
    pass

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)