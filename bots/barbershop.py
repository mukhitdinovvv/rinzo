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

# Airtable URLs
BARBERS_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/Barbers"
SERVICES_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/Services"
APPOINTMENTS_URL = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/Appointments"

headers_airtable = {"Authorization": f"Bearer {AIRTABLE_API_KEY}"}

conversations = {}
processed_message_ids = set()
processed_lock = threading.Lock()

# Загрузка системного промпта
with open("system_prompts/barbershop.txt", "r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()

def mark_message_processed(message_id):
    if not message_id:
        return False
    with processed_lock:
        if message_id in processed_message_ids:
            return False
        processed_message_ids.add(message_id)
        if len(processed_message_ids) > 2000:
            processed_message_ids.clear()
    return True

def ensure_conversation(user_phone):
    if user_phone not in conversations:
        conversations[user_phone] = {
            "messages": [],
            "stage": "greeting",
            "appointment_data": {}
        }
    return conversations[user_phone]

def remember_user_message(user_phone, text):
    conv = ensure_conversation(user_phone)
    conv["messages"].append({"role": "user", "content": text})
    if len(conv["messages"]) > 20:
        conv["messages"] = conv["messages"][-20:]
    return conv

def send_message(to, text):
    url = "https://gate.whapi.cloud/messages/text"
    headers = {"accept": "application/json", "content-type": "application/json"}
    params = {"token": WHATSAPP_TOKEN}
    data = {"to": to, "body": text}
    try:
        r = requests.post(url, params=params, headers=headers, json=data, timeout=10)
        return r.status_code in (200, 201)
    except Exception as e:
        print("[ERROR] send_message", e)
        return False

def send_typing(to):
    url = "https://gate.whapi.cloud/messages/typing"
    headers = {"accept": "application/json", "content-type": "application/json"}
    params = {"token": WHATSAPP_TOKEN}
    data = {"to": to, "duration": 2}
    try:
        requests.post(url, params=params, headers=headers, json=data, timeout=5)
    except Exception:
        pass

def get_barbers():
    try:
        r = requests.get(BARBERS_URL, headers=headers_airtable)
        if r.status_code == 200:
            return r.json().get("records", [])
        return []
    except Exception as e:
        print("[ERROR] get_barbers", e)
        return []

def get_services():
    try:
        r = requests.get(SERVICES_URL, headers=headers_airtable)
        if r.status_code == 200:
            return r.json().get("records", [])
        return []
    except Exception as e:
        print("[ERROR] get_services", e)
        return []

def get_appointments_for_barber_date(barber_id, date_str):
    try:
        filter_formula = f"AND({{Barber}}='{barber_id}', DATESTR({{Start Time}})='{date_str}')"
        params = {"filterByFormula": filter_formula}
        r = requests.get(APPOINTMENTS_URL, headers=headers_airtable, params=params)
        if r.status_code == 200:
            return r.json().get("records", [])
        return []
    except Exception as e:
        print("[ERROR] get_appointments_for_barber_date", e)
        return []

def generate_slots(barber_id, service_id, date_str):
    barbers = get_barbers()
    services = get_services()
    
    barber = next((b for b in barbers if b["id"] == barber_id), None)
    service = next((s for s in services if s["id"] == service_id), None)
    
    if not barber or not service:
        return []
    
    working_hours = barber["fields"].get("Working Hours", "10:00–18:00")
    breaks = barber["fields"].get("Breaks", "")
    duration = service["fields"].get("Duration", 30)
    
    start_time_str, end_time_str = working_hours.split("–")
    start_time = datetime.strptime(f"{date_str} {start_time_str}", "%Y-%m-%d %H:%M")
    end_time = datetime.strptime(f"{date_str} {end_time_str}", "%Y-%m-%d %H:%M")
    
    slots = []
    current = start_time
    while current + timedelta(minutes=duration) <= end_time:
        slots.append(current)
        current += timedelta(minutes=duration)
    
    # Убрать перерывы
    if breaks:
        break_start, break_end = breaks.split("–")
        break_start_dt = datetime.strptime(f"{date_str} {break_start}", "%Y-%m-%d %H:%M")
        break_end_dt = datetime.strptime(f"{date_str} {break_end}", "%Y-%m-%d %H:%M")
        slots = [s for s in slots if not (break_start_dt <= s < break_end_dt)]
    
    # Убрать занятые
    appointments = get_appointments_for_barber_date(barber_id, date_str)
    free_slots = []
    for slot in slots:
        slot_end = slot + timedelta(minutes=duration)
        is_free = True
        for app in appointments:
            app_start = datetime.fromisoformat(app["fields"]["Start Time"].replace("Z", "+00:00"))
            app_end = app_start + timedelta(minutes=app["fields"].get("Duration (lookup)", duration))
            if slot < app_end and slot_end > app_start:
                is_free = False
                break
        if is_free:
            free_slots.append(slot)
    
    return [s.strftime("%H:%M") for s in free_slots]

def create_appointment(client_name, client_chat_id, barber_id, service_id, start_time_str):
    data = {
        "records": [{
            "fields": {
                "Client Name": client_name,
                "Client Chat ID": client_chat_id,
                "Barber": [barber_id],
                "Service": [service_id],
                "Start Time": start_time_str,
                "Status": "Booked"
            }
        }]
    }
    try:
        r = requests.post(APPOINTMENTS_URL, headers=headers_airtable, json=data)
        return r.status_code == 200
    except Exception as e:
        print("[ERROR] create_appointment", e)
        return False

def cancel_appointment(client_chat_id):
    try:
        filter_formula = f"{{Client Chat ID}}='{client_chat_id}'"
        params = {"filterByFormula": filter_formula}
        r = requests.get(APPOINTMENTS_URL, headers=headers_airtable, params=params)
        if r.status_code == 200:
            records = r.json().get("records", [])
            for rec in records:
                if rec["fields"].get("Status") == "Booked":
                    update_data = {"records": [{"id": rec["id"], "fields": {"Status": "Cancelled"}}]}
                    requests.patch(APPOINTMENTS_URL, headers=headers_airtable, json=update_data)
                    return True
        return False
    except Exception as e:
        print("[ERROR] cancel_appointment", e)
        return False

def get_ai_response(user_phone, user_message):
    conv = remember_user_message(user_phone, user_message)
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + conv["messages"]
    
    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=messages,
            temperature=0.7,
            max_tokens=400,
        )
        ai_text = resp.choices[0].message["content"].strip()
    except Exception as e:
        print("[ERROR] Perplexity API", e)
        ai_text = "Извините, произошла ошибка. Попробуйте ещё раз."
    return ai_text

def handle_incoming_message(user_phone, user_message, message_id):
    if not mark_message_processed(message_id):
        return "duplicate"
    
    conv = ensure_conversation(user_phone)
    
    # Простая логика для записи
    if "запис" in user_message.lower() or "стрижк" in user_message.lower():
        barbers = get_barbers()
        barber_names = [b["fields"]["Name"] for b in barbers if b["fields"].get("Status") == "Active"]
        send_message(user_phone, f"Выберите барбера: {', '.join(barber_names)}")
        conv["stage"] = "choose_barber"
        return "ok"
    
    if conv["stage"] == "choose_barber":
        barbers = get_barbers()
        barber = next((b for b in barbers if b["fields"]["Name"].lower() in user_message.lower()), None)
        if barber:
            conv["appointment_data"]["barber_id"] = barber["id"]
            services = get_services()
            service_names = [s["fields"]["Name"] for s in services]
            send_message(user_phone, f"Выберите услугу: {', '.join(service_names)}")
            conv["stage"] = "choose_service"
        else:
            send_message(user_phone, "Барбер не найден. Попробуйте ещё раз.")
        return "ok"
    
    if conv["stage"] == "choose_service":
        services = get_services()
        service = next((s for s in services if s["fields"]["Name"].lower() in user_message.lower()), None)
        if service:
            conv["appointment_data"]["service_id"] = service["id"]
            send_message(user_phone, "Укажите дату в формате YYYY-MM-DD (например, 2026-04-01)")
            conv["stage"] = "choose_date"
        else:
            send_message(user_phone, "Услуга не найдена. Попробуйте ещё раз.")
        return "ok"
    
    if conv["stage"] == "choose_date":
        try:
            date_obj = datetime.strptime(user_message.strip(), "%Y-%m-%d")
            date_str = date_obj.strftime("%Y-%m-%d")
            barber_id = conv["appointment_data"]["barber_id"]
            service_id = conv["appointment_data"]["service_id"]
            slots = generate_slots(barber_id, service_id, date_str)
            if slots:
                send_message(user_phone, f"Свободные слоты: {', '.join(slots)}. Выберите время (HH:MM)")
                conv["appointment_data"]["date"] = date_str
                conv["stage"] = "choose_time"
            else:
                send_message(user_phone, "Нет свободных слотов на эту дату.")
        except ValueError:
            send_message(user_phone, "Неверный формат даты. Используйте YYYY-MM-DD.")
        return "ok"
    
    if conv["stage"] == "choose_time":
        try:
            time_obj = datetime.strptime(user_message.strip(), "%H:%M")
            time_str = time_obj.strftime("%H:%M")
            date_str = conv["appointment_data"]["date"]
            start_time_str = f"{date_str} {time_str}"
            barber_id = conv["appointment_data"]["barber_id"]
            service_id = conv["appointment_data"]["service_id"]
            if create_appointment("Клиент", user_phone, barber_id, service_id, start_time_str):
                send_message(user_phone, f"Запись создана на {start_time_str}. Спасибо!")
                conv["stage"] = "greeting"
                conv["appointment_data"] = {}
            else:
                send_message(user_phone, "Ошибка создания записи.")
        except ValueError:
            send_message(user_phone, "Неверный формат времени. Используйте HH:MM.")
        return "ok"
    
    if "отмен" in user_message.lower():
        if cancel_appointment(user_phone):
            send_message(user_phone, "Запись отменена.")
        else:
            send_message(user_phone, "Запись не найдена.")
        return "ok"
    
    send_typing(user_phone)
    ai_response = get_ai_response(user_phone, user_message)
    send_message(user_phone, ai_response)
    return "ok"

app = Flask(__name__)

@app.route("/webhook/barbershop", methods=["GET", "POST"])
def webhook():
    if request.method == "GET":
        return jsonify({"status": "ok", "time": datetime.utcnow().isoformat()})
    
    payload = request.get_json(silent=True) or {}
    entry_list = payload.get("entry", [])
    
    for entry in entry_list:
        changes = entry.get("changes", [])
        for change in changes:
            value = change.get("value", {})
            if not value:
                continue
            messages = value.get("messages", [])
            for msg in messages:
                message_id = msg.get("id")
                from_phone = msg.get("from")
                text = None
                
                if isinstance(msg.get("text"), dict):
                    text = msg["text"].get("body")
                elif msg.get("type") == "button":
                    text = msg.get("button", {}).get("text")
                elif "caption" in msg:
                    text = msg.get("caption")
                
                if not text or not from_phone or not message_id:
                    continue
                
                handle_incoming_message(from_phone, text, message_id)
    
    return jsonify({"status": "received"}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)