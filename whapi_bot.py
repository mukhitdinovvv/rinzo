import os
import json
import time
from datetime import datetime
from dotenv import load_dotenv
from flask import Flask, request, jsonify
import requests
from openai import OpenAI
import threading

load_dotenv()

WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "").strip()
WHATSAPP_PHONE_ID = os.getenv("WHATSAPP_PHONE_ID", "").strip()
PERPLEXITY_API_KEY = os.getenv("PERPLEXITY_API_KEY", "").strip()
PORT = int(os.getenv("PORT", "5000"))

if not WHATSAPP_TOKEN or not WHATSAPP_PHONE_ID or not PERPLEXITY_API_KEY:
    raise RuntimeError("WHATSAPP_TOKEN, WHATSAPP_PHONE_ID и PERPLEXITY_API_KEY должны быть указаны в .env")

client = OpenAI(api_key=PERPLEXITY_API_KEY, base_url="https://api.perplexity.ai")
app = Flask(__name__)

conversations = {}
processed_message_ids = set()
processed_lock = threading.Lock()

SYSTEM_PROMPT = (
    "Сен " +
    "Turan Fast food" +
    " фастфуд мейрамханасының кәсіби менеджері AIdos. "
    "Негізгі мақсат - тапсырысты рәсімдеу және клиентті жылы қабылдау. "
    "Жауап қысқа, түсінікті және бір тілде (орыс/қазақ) болсын."
)

MENU = """
1) Классикалық Бургер 1500₸\n2) Пепперони (30см) 2500₸\n3) Картоп Фри кіші 500₸\n4) Кола 0.5л 450₸\n5) Комбо #1 2000₸
"""

COMBOS = """
КОМБО #1: Классикалық Бургер + Картоп Фри кіші + Кола 0.5л (2000₸, үнемдеу 450₸)
КОМБО #2: Қос Бургер + Картоп Фри үлкен + Сүтті коктейль (3200₸, үнемдеу 800₸)
"""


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
            "order_info": {},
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
        if r.status_code not in (200, 201):
            print(f"[ERROR] send_message status {r.status_code} - {r.text}")
        return r.status_code in (200, 201)
    except Exception as e:
        print("[ERROR] send_message", e)
        return False


def send_image(to, image_path, caption=""):
    url = "https://gate.whapi.cloud/messages/image"
    headers = {"accept": "application/json"}
    params = {"token": WHATSAPP_TOKEN}
    try:
        with open(image_path, "rb") as f:
            files = {"media": f}
            data = {"to": to, "caption": caption}
            r = requests.post(url, params=params, headers=headers, data=data, files=files, timeout=30)
        if r.status_code not in (200, 201):
            print(f"[ERROR] send_image status {r.status_code} - {r.text}")
        return r.status_code in (200, 201)
    except Exception as e:
        print("[ERROR] send_image", e)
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


def should_send_menu(text):
    text_lower = text.lower()
    menu_keywords = ["меню", "мәзір", "не бар", "покажи", "нельзя", "не знаю", "что заказать", "атасыңыз"]
    return any(k in text_lower for k in menu_keywords)


def extract_order_items(text):
    known_items = [
        "классикалық бургер", "қос бургер", "тауық бургер", "вегетариандық", "маргарита", "пепперони",
        "4 ірімшік", "әтті", "картоп фри кіші", "картоп фри үлкен", "наггетс", "пияз сақиналары",
        "ірімшік таяқшалар", "цезарь тауықпен", "грек салаты", "көкөніс микс", "кола", "шырын",
        "су", "сүтті коктейль", "лимонад", "чизкейк", "балмұздақ", "пончиктер", "алма пирогы"
    ]
    text_lower = text.lower()
    found = [item for item in known_items if item in text_lower]
    return found


def is_confirmation(text):
    text_lower = text.lower()
    confirmation_words = ["подтверд", "оплат", "готов", "растай", "жөнелт", "қабылдай", "тапсыр"]
    return any(word in text_lower for word in confirmation_words)


def get_order_json(user_phone, conv):
    order = conv.get("order_info", {})
    return json.dumps({
        "order_confirmed": True,
        "phone": user_phone,
        "items": order.get("items", []),
        "total": order.get("total", 0),
        "address": order.get("address", ""),
        "payment_method": order.get("payment_method", "cash")
    }, ensure_ascii=False, indent=2)


def get_ai_response(user_phone, user_message, menu_sent_status=False):
    conv = remember_user_message(user_phone, user_message)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + conv["messages"]

    if menu_sent_status is True:
        messages.append({"role": "system", "content": "SYSTEM: Мәзір суреті жіберілді, клиентті таңдауға шақырыңыз."})
    elif menu_sent_status is False and should_send_menu(user_message):
        messages.append({"role": "system", "content": "SYSTEM: Мәзір суретін жіберу сәтсіз болды, қайтадан сұраңыз."})

    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=messages,
            temperature=0.7,
            max_tokens=420,
        )
        ai_text = resp.choices[0].message["content"].strip()
    except Exception as e:
        print("[ERROR] Perplexity API", e)
        ai_text = "Кешіріңіз, техникалық себептермен жауап бере алмаймын. Тағы бір рет сұраңыз."

    return ai_text


def handle_incoming_message(user_phone, user_message, message_id):
    if not mark_message_processed(message_id):
        return "duplicate"

    conv = ensure_conversation(user_phone)

    menu_sent = False
    if should_send_menu(user_message):
        menu_text = "📋 Мәзіріміз:\n" + MENU + "\n\n" + COMBOS + "\n\nВыберите блюдо и способ оплаты."
        send_message(user_phone, menu_text)
        menu_sent = True

    found_items = extract_order_items(user_message)
    if found_items:
        order = conv.setdefault("order_info", {})
        chosen = order.get("items", [])
        for item in found_items:
            if item not in chosen:
                chosen.append(item)
        order["items"] = chosen

        # примитивная сумма (по ключевым словам)
        item_prices = {
            "классикалық бургер": 1500,
            "қос бургер": 2200,
            "тауық бургер": 1400,
            "вегетариандық": 1200,
            "маргарита": 2000,
            "пепперони": 2500,
            "4 ірімшік": 2700,
            "әтті": 3200,
            "картоп фри кіші": 500,
            "картоп фри үлкен": 800,
            "наггетс": 900,
            "пияз сақиналары": 650,
            "ірімшік таяқшалар": 950,
            "цезарь тауықпен": 1400,
            "грек салаты": 1200,
            "көкөніс микс": 900,
            "кола": 450,
            "шырын": 350,
            "су": 200,
            "сүтті коктейль": 800,
            "лимонад": 500,
            "чизкейк": 950,
            "балмұздақ": 450,
            "пончиктер": 650,
            "алма пирогы": 550,
        }
        order_total = sum(item_prices.get(item, 0) for item in chosen)
        order["total"] = order_total

        send_message(user_phone, f"✅ Добавлено: {', '.join(found_items)}. Сумма: {order_total}₸. Укажите адрес и способ оплаты.")
        return "ok"

    if "адрес" in user_message.lower() or "мекенжай" in user_message.lower():
        conv.setdefault("order_info", {})["address"] = user_message.strip()
        send_message(user_phone, "Адрес сохранен. Укажите способ оплаты: курьер, kaspi, карта.")
        return "ok"

    if any(x in user_message.lower() for x in ["курьер", "каспи", "kaspi", "карта", "қолма-қол"]):
        conv.setdefault("order_info", {})["payment_method"] = user_message.strip()
        send_message(user_phone, "Оплата сохранена. Напишите 'подтвердить', когда готовы оформить заказ.")
        return "ok"

    if is_confirmation(user_message) and conv.get("order_info", {}).get("items"):
        if not conv["order_info"].get("address"):
            send_message(user_phone, "Пожалуйста, укажите адрес доставки перед подтверждением заказа.")
            return "ok"

        if not conv["order_info"].get("payment_method"):
            send_message(user_phone, "Пожалуйста, укажите способ оплаты (каспи/курьер/карта) перед подтверждением заказа.")
            return "ok"

        final_json = get_order_json(user_phone, conv)
        send_message(user_phone, "Заказ подтвержден. Вот данные (JSON):\n" + final_json)

        # сбросим для новой сделки
        conversations[user_phone] = {
            "messages": [],
            "stage": "greeting",
            "order_info": {},
        }
        return "ok"

    send_typing(user_phone)
    ai_response = get_ai_response(user_phone, user_message, menu_sent_status=menu_sent)

    if ai_response:
        send_message(user_phone, ai_response)

    return "ok"


@app.route("/webhook", methods=["GET", "POST"])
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
