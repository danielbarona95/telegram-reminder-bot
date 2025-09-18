# main.py
# Bot simple de recordatorios para Telegram (usa SQLite para persistencia local).
# Uso: /recordar AAAA-MM-DD HH:MM Mensaje
# Comandos: /start /help /recordar /lista /borrar <id>

import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta

import telebot

# TOKEN: se leerá desde la variable de entorno BOT_TOKEN (configurada en Render)
TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    print("ERROR: configura la variable de entorno BOT_TOKEN con el token de BotFather.")
    raise SystemExit(1)

bot = telebot.TeleBot(TOKEN)

DB_PATH = "reminders.db"
DB_LOCK = threading.Lock()  # para operaciones seguras en hilos

def init_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id TEXT PRIMARY KEY,
            chat_id INTEGER,
            message TEXT,
            event_time TEXT,
            remind_time TEXT,
            sent INTEGER DEFAULT 0,
            created_at TEXT
        )
    """)
    conn.commit()
    return conn

conn = init_db()

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M")

def background_checker():
    """Hilo que revisa la DB cada 30s y envía recordatorios pendientes."""
    while True:
        try:
            with DB_LOCK:
                cur = conn.cursor()
                cur.execute("SELECT id, chat_id, message, event_time FROM reminders WHERE sent=0 AND remind_time<=?", (now_str(),))
                rows = cur.fetchall()

            for id_, chat_id, message, event_time in rows:
                try:
                    text = f"⏰ Recordatorio:\n{message}\nHora del evento: {event_time}"
                    bot.send_message(chat_id, text)
                    with DB_LOCK:
                        conn.execute("UPDATE reminders SET sent=1 WHERE id=?", (id_,))
                        conn.commit()
                except Exception as e:
                    print("Error al enviar recordatorio:", e)
        except Exception as e:
            print("Error en checker:", e)

        time.sleep(30)  # espera 30 segundos entre chequeos

# Iniciar hilo de background
checker_thread = threading.Thread(target=background_checker, daemon=True)
checker_thread.start()

# Handlers de comandos
@bot.message_handler(commands=['start','help'])
def handle_start(message):
    texto = (
        "👋 Hola! Soy tu asistente de recordatorios.\n\n"
        "Comandos:\n"
        "/recordar AAAA-MM-DD HH:MM Mensaje  -> programa un recordatorio (aviso 10 min antes por defecto)\n"
        "/lista  -> muestra tus recordatorios pendientes\n"
        "/borrar <ID>  -> elimina un recordatorio por su ID\n\n"
        "Ejemplo:\n"
        "/recordar 2025-09-20 15:00 Entregar pedido en Calle 10"
    )
    bot.reply_to(message, texto)

@bot.message_handler(commands=['recordar'])
def handle_recordar(message):
    try:
        parts = message.text.split()
        if len(parts) < 4:
            raise ValueError("Formato incorrecto")
        date_str = parts[1]
        time_str = parts[2]
        content = " ".join(parts[3:])
        event_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        # recordatorio 10 minutos antes por defecto
        remind_dt = event_dt - timedelta(minutes=10)
        if remind_dt < datetime.now():
            # si ya pasó el tiempo, avisa en breve (10s)
            remind_dt = datetime.now() + timedelta(seconds=10)

        id_ = uuid.uuid4().hex[:8]
        with DB_LOCK:
            conn.execute(
                "INSERT INTO reminders (id, chat_id, message, event_time, remind_time, created_at) VALUES (?,?,?,?,?,?)",
                (id_, message.chat.id, content, event_dt.strftime("%Y-%m-%d %H:%M"), remind_dt.strftime("%Y-%m-%d %H:%M"), now_str())
            )
            conn.commit()

        bot.reply_to(message, f"✅ Recordatorio creado (ID: {id_}). Te avisaré el {remind_dt.strftime('%Y-%m-%d %H:%M')}")
    except Exception:
        bot.reply_to(message, "⚠️ Uso: /recordar AAAA-MM-DD HH:MM Mensaje\nEjemplo: /recordar 2025-09-20 15:00 Entregar pedido")

@bot.message_handler(commands=['lista'])
def handle_lista(message):
    with DB_LOCK:
        cur = conn.cursor()
        cur.execute("SELECT id, message, event_time, remind_time, sent FROM reminders WHERE chat_id=? ORDER BY remind_time", (message.chat.id,))
        rows = cur.fetchall()
    if not rows:
        bot.reply_to(message, "No tienes recordatorios programados.")
        return
    lines = []
    for r in rows:
        id_, msg, ev, rem, sent = r
        estado = "✅ Enviado" if sent else "⏳ Pendiente"
        lines.append(f"{id_} | {ev} | {rem} | {estado}\n{msg}")
    bot.send_message(message.chat.id, "\n\n".join(lines))

@bot.message_handler(commands=['borrar'])
def handle_borrar(message):
    parts = message.text.split()
    if len(parts) != 2:
        bot.reply_to(message, "Uso: /borrar <ID>")
        return
    id_ = parts[1]
    with DB_LOCK:
        cur = conn.cursor()
        cur.execute("DELETE FROM reminders WHERE id=? AND chat_id=?", (id_, message.chat.id))
        deleted = cur.rowcount
        conn.commit()
    if deleted:
        bot.reply_to(message, f"🗑️ Recordatorio {id_} eliminado.")
    else:
        bot.reply_to(message, "No encontré un recordatorio con ese ID.")

# Mensajes por defecto (eco opcional)
@bot.message_handler(func=lambda m: True)
def echo_all(message):
    # No respondemos a texto libre para evitar spam; opcionalmente mostramos ayuda.
    bot.reply_to(message, "Escribe /help para ver los comandos disponibles.")

if __name__ == "__main__":
    print("Bot corriendo... (esperando mensajes)")
    bot.infinity_polling()
