import os
import threading
from dotenv import load_dotenv

load_dotenv()

# Импорт и запуск ботов
from bots.barbershop import app as barbershop_app
from bots.salon import app as salon_app
from bots.fastfood import app as fastfood_app

def run_barbershop():
    barbershop_app.run(host="0.0.0.0", port=5001, debug=False)

def run_salon():
    salon_app.run(host="0.0.0.0", port=5002, debug=False)

def run_fastfood():
    fastfood_app.run(host="0.0.0.0", port=5003, debug=False)

if __name__ == "__main__":
    # Запуск в отдельных потоках
    threads = []
    threads.append(threading.Thread(target=run_barbershop))
    threads.append(threading.Thread(target=run_salon))
    threads.append(threading.Thread(target=run_fastfood))
    
    for t in threads:
        t.start()
    
    for t in threads:
        t.join()