import json
import logging
import time
import sqlite3
import threading
import re
import copy
import sys
from datetime import datetime, timedelta, timezone, date
from typing import Dict, Any, Optional, List, Tuple

# Безопасный импорт внешних модулей
try:
    import schedule
except ImportError:
    print("⚠️ Warning: schedule не установлен. Напоминания не будут работать.")
    schedule = None

try:
    import pytz
except ImportError:
    print("⚠️ Warning: pytz не установлен. Часовые пояса могут работать неправильно.")
    pytz = None

try:
    from dateutil import parser as date_parser
except ImportError:
    print("⚠️ Warning: dateutil не установлен. Парсинг дат может работать неправильно.")
    date_parser = None

try:
    import requests
except ImportError:
    print("❌ Error: requests не установлен. Бот не может работать без этого модуля!")
    raise ImportError("Установите requests: pip install requests")

try:
    import telebot
except ImportError:
    print("❌ Error: telebot не установлен. Бот не может работать без этого модуля!")
    raise ImportError("Установите telebot: pip install pyTelegramBotAPI")

try:
    from anthropic import Anthropic
except ImportError:
    print("❌ Error: anthropic не установлен. ИИ функции не будут работать!")
    raise ImportError("Установите anthropic: pip install anthropic")

# ============================================
# 💾 БАЗА ДАНИХ
# ============================================

def init_db():
    """Ініціалізація бази даних SQLite"""
    try:
        conn = sqlite3.connect('tasker_bot.db')
        cursor = conn.cursor()
        
        # Таблиця для пам'яті чатів
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS chat_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                timestamp TEXT NOT NULL,
                message_text TEXT,
                context_summary TEXT,
                task_created TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Таблиця для нагадувань
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                remind_at TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_sent INTEGER DEFAULT 0
            )
        ''')
        
        # Індекси для покращення продуктивності
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_chat_memory_chat_id ON chat_memory(chat_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_chat_memory_user_id ON chat_memory(user_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_reminders_remind_at ON reminders(remind_at)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_reminders_is_sent ON reminders(is_sent)')
        
        conn.commit()
        conn.close()
        
        logger.info("Database initialized successfully")
        
    except Exception as e:
        logger.error(f"Error initializing database: {e}")
        raise

# ============================================
# 🔧 НАЛАШТУВАННЯ – ЗАПОВНИ СВОЇ ДАНІ
# ============================================

TELEGRAM_TOKEN = "8397542464:AAE2MxSpFMlXO9l6gpazXaxcucjJ1aTEEoY"
ANTHROPIC_API_KEY = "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"
AIRTABLE_API_KEY = "patvV4IvJwFqFksgo.849105b0f4d18a5a59357e09ab1e2a0b5747334c5b153025e5b735f40ec141e0"
AIRTABLE_BASE_ID = "appyAMage90ksYczy"
ASSEMBLYAI_API_KEY = "6519ec22cc804320b98d37c12a8c297f"

# Модель Claude
CLAUDE_MODEL = "claude-sonnet-4-20250514"

# Часовий пояс (налаштуй під свій регіон)
# Часовий пояс
if pytz is not None:
    TIMEZONE = pytz.timezone('Europe/Kiev')  # Київський час
else:
    TIMEZONE = None
    print("⚠️ Warning: pytz не установлен. Будет использоваться локальное время.")

# ID таблиць
TABLE_TYPE_OF_TASK = "Type of Task"
TABLE_PRODUCTION_TASKS = "Production Tasks"
TABLE_PROJECT_TASKS = "Project Tasks"
TABLE_PEOPLE = "People"

VALID_TABLES = {
    TABLE_TYPE_OF_TASK,
    TABLE_PRODUCTION_TASKS,
    TABLE_PROJECT_TASKS,
    TABLE_PEOPLE,
}

# Ролі
ROLE_ADMIN = "admin"
ROLE_MANAGER = "manager"
ROLE_PERFORMER = "performer"
ROLE_VIEWER = "viewer"

# Адміністратори за замовчуванням
DEFAULT_ADMINS = {549136163, 7592785317}

# ============================================
# ЛОГІНГ
# ============================================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("tasker_userbot_v8_enhanced")

# ============================================
# КЛІЄНТИ
# ============================================

bot = telebot.TeleBot(TELEGRAM_TOKEN)
claude = Anthropic(api_key=ANTHROPIC_API_KEY)

# ============================================
# БАЗА ДАНИХ ДЛЯ ПАМ'ЯТІ ЧАТІВ ТА НАГАДУВАНЬ
# ============================================

# Ініціалізація бази даних
def init_database():
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    # Таблиця для пам'яті чатів
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chat_memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER,
            user_id INTEGER,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            message_text TEXT,
            context_summary TEXT,
            task_created TEXT
        )
    ''')
    
    # Створюємо індекс для швидкого пошуку
    try:
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_chat_memory_chat_timestamp ON chat_memory(chat_id, timestamp DESC)')
    except:
        pass
    
    # Таблиця для нагадувань
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER,
            user_id INTEGER,
            remind_at DATETIME,
            message TEXT,
            is_sent BOOLEAN DEFAULT FALSE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблиця для дублікатів задач
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS task_duplicates (
            task_name TEXT,
            table_name TEXT,
            chat_id INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            airtable_id TEXT,
            created_by_user_id INTEGER DEFAULT 0
        )
    ''')
    
    # Додаємо колонку якщо її немає
    try:
        cursor.execute('ALTER TABLE task_duplicates ADD COLUMN created_by_user_id INTEGER DEFAULT 0')
    except:
        pass  # Колонка вже існує
    
    conn.commit()
    conn.close()

init_database()

# ============================================
# ПРОСТА "БАЗА РОЛЕЙ" В ПАМʼЯТІ
# ============================================

USER_ROLES: Dict[int, str] = {}
DEFAULT_ADMINS = {
    7592785317,
    549136163
    # приклад: 123456789: ROLE_ADMIN
}

# ============================================
# ПОКРАЩЕНІ ХЕЛПЕРИ ДАТ / ЧАСУ
# ============================================

def get_current_time() -> datetime:
    """Отримати поточний час в заданому часовому поясі"""
    if TIMEZONE is not None:
        return datetime.now(TIMEZONE)
    else:
        return datetime.now()

def parse_human_date_enhanced(text: str, default_time: Tuple[int, int] = (18, 0)) -> Optional[str]:
    """
    Покращена обробка дат з урахуванням поточної дати і часового поясу
    """
    if not text:
        return None
        
    text_l = text.lower().strip()
    now = get_current_time()
    
    # Видаляємо зайві слова
    text_l = text_l.replace("до ", "").replace("на ", "").replace("о ", "").strip()
    
    try:
        # Ключові слова для дат
        if "сьогодні" in text_l or "сегодня" in text_l:
            target_date = now.date()
        elif "завтра" in text_l:
            target_date = now.date() + timedelta(days=1)
        elif "післязавтра" in text_l or "послезавтра" in text_l:
            target_date = now.date() + timedelta(days=2)
        elif "через 1 день" in text_l or "через день" in text_l:
            target_date = now.date() + timedelta(days=1)
        elif "через 2 дні" in text_l or "через 2 дня" in text_l:
            target_date = now.date() + timedelta(days=2)
        elif "через 3 дні" in text_l or "через 3 дня" in text_l:
            target_date = now.date() + timedelta(days=3)
        elif "через тиждень" in text_l or "через неделю" in text_l:
            target_date = now.date() + timedelta(days=7)
        elif "понеділок" in text_l or "пн" in text_l:
            target_date = get_next_weekday(now.date(), 0)  # 0 = понеділок
        elif "вівторок" in text_l or "вт" in text_l:
            target_date = get_next_weekday(now.date(), 1)
        elif "середа" in text_l or "ср" in text_l:
            target_date = get_next_weekday(now.date(), 2)
        elif "четвер" in text_l or "чт" in text_l:
            target_date = get_next_weekday(now.date(), 3)
        elif "п'ятниця" in text_l or "пт" in text_l or "пятница" in text_l:
            target_date = get_next_weekday(now.date(), 4)
        elif "субота" in text_l or "сб" in text_l:
            target_date = get_next_weekday(now.date(), 5)
        elif "неділя" in text_l or "нд" in text_l:
            target_date = get_next_weekday(now.date(), 6)
        else:
            # Спробуємо розпарсити дату
            if date_parser is not None:
                parsed_date = date_parser.parse(text, fuzzy=True, default=now)
                target_date = parsed_date.date()
                if parsed_date.time() != datetime.min.time():
                    default_time = (parsed_date.hour, parsed_date.minute)
            else:
                # Простой парсинг без dateutil
                # Ищем дату в формате DD.MM или DD/MM
                date_match = re.search(r'(\d{1,2})[./](\d{1,2})', text)
                if date_match:
                    day, month = int(date_match.group(1)), int(date_match.group(2))
                    current_year = now.year
                    target_date = date(current_year, month, day)
                    # Если дата в прошлом, берем следующий год
                    if target_date < now.date():
                        target_date = date(current_year + 1, month, day)
                else:
                    # fallback: завтра
                    target_date = now.date() + timedelta(days=1)
        
    except Exception as e:
        logger.error(f"Error parsing date '{text}': {e}")
        # fallback: завтра
        target_date = now.date() + timedelta(days=1)
    
    # Пошук часу в тексті
    if "ранку" in text_l or "утра" in text_l:
        hour, minute = 9, 0
    elif "обід" in text_l or "обед" in text_l:
        hour, minute = 12, 0
    elif "вечора" in text_l or "вечером" in text_l:
        hour, minute = 18, 0
    elif "ночі" in text_l or "ночью" in text_l:
        hour, minute = 22, 0
    else:
        hour, minute = default_time
    
    # Пошук конкретного часу (наприклад "14:30", "15:00")
    import re
    time_match = re.search(r'(\d{1,2}):(\d{2})', text)
    if time_match:
        hour = int(time_match.group(1))
        minute = int(time_match.group(2))
    else:
        time_match = re.search(r'(\d{1,2})\s*(год|часа|часов)', text_l)
        if time_match:
            hour = int(time_match.group(1))
            minute = 0
    
    
    # Создаем финальную дату и время
    try:
        if pytz is not None:
            dt = TIMEZONE.localize(datetime(
                year=target_date.year,
                month=target_date.month,
                day=target_date.day,
                hour=hour,
                minute=minute,
                second=0
            ))
        else:
            # Простое создание datetime без временного пояса
            dt = datetime(
                year=target_date.year,
                month=target_date.month,
                day=target_date.day,
                hour=hour,
                minute=minute,
                second=0
            )
        
        return dt.isoformat()
        
    except Exception as e:
        logger.error(f"Error creating datetime: {e}")
        # Fallback на завтра 18:00
        tomorrow = now.date() + timedelta(days=1)
        return datetime(tomorrow.year, tomorrow.month, tomorrow.day, 18, 0).isoformat()

def get_next_weekday(current_date: date, weekday: int) -> date:
    """Отримати наступну дату для заданого дня тижня (0=понеділок, 6=неділя)"""
    days_ahead = weekday - current_date.weekday()
    if days_ahead <= 0:  # Якщо день уже пройшов цього тижня
        days_ahead += 7
    return current_date + timedelta(days_ahead)

def parse_reminder_time(text: str) -> Optional[datetime]:
    """Парсинг часу для нагадувань"""
    text_l = text.lower().strip()
    now = get_current_time()
    
    # Через X хвилин/годин/днів
    import re
    
    # Через X хвилин
    match = re.search(r'через\s*(\d+)\s*(хв|хвилин|минут)', text_l)
    if match:
        minutes = int(match.group(1))
        return now + timedelta(minutes=minutes)
    
    # Через X годин
    match = re.search(r'через\s*(\d+)\s*(год|година|годин|часа|час)', text_l)
    if match:
        hours = int(match.group(1))
        return now + timedelta(hours=hours)
    
    # Через X днів
    match = re.search(r'через\s*(\d+)\s*(день|дня|дні|день)', text_l)
    if match:
        days = int(match.group(1))
        return now + timedelta(days=days)
    
    # Завтра, післязавтра
    if "завтра" in text_l:
        tomorrow = now + timedelta(days=1)
        return tomorrow.replace(hour=9, minute=0, second=0, microsecond=0)
    elif "післязавтра" in text_l:
        day_after = now + timedelta(days=2)
        return day_after.replace(hour=9, minute=0, second=0, microsecond=0)
    
    # Конкретний час
    time_match = re.search(r'(\d{1,2}):(\d{2})', text)
    if time_match:
        hour = int(time_match.group(1))
        minute = int(time_match.group(2))
        
        remind_time = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if remind_time <= now:
            remind_time += timedelta(days=1)
        return remind_time
    
    return None

# ============================================
# AIRTABLE ХЕЛПЕРИ (СТАРА ЛОГІКА БЕЗ ПОМИЛОК)
# ============================================

def airtable_headers(json_mode: bool = True) -> Dict[str, str]:
    h = {
        "Authorization": f"Bearer {AIRTABLE_API_KEY}",
    }
    if json_mode:
        h["Content-Type"] = "application/json"
    return h

def airtable_list(table_name: str, max_records: int = 100, fields: Optional[List[str]] = None) -> Dict[str, Any]:
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table_name)}"
    params: Dict[str, Any] = {"maxRecords": max_records, "view": "Grid view"}
    if fields:
        params["fields[]"] = fields
    resp = requests.get(url, headers=airtable_headers(json_mode=False), params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()

def airtable_query(table_name: str, max_records: int = 20, filter_formula: Optional[str] = None) -> Dict[str, Any]:
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table_name)}"
    params: Dict[str, Any] = {"maxRecords": max_records}
    if filter_formula:
        params["filterByFormula"] = filter_formula
    resp = requests.get(url, headers=airtable_headers(json_mode=False), params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()

def airtable_create(table_name: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table_name)}"
    payload = {"fields": fields}
    resp = requests.post(url, headers=airtable_headers(), json=payload, timeout=30)
    if resp.status_code not in (200, 201):
        logger.error("Airtable create error %s: %s", resp.status_code, resp.text)
    resp.raise_for_status()
    return resp.json()

def airtable_update_record(table_name: str, record_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    """Оновлення запису в Airtable"""
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{table_name}/{record_id}"
    headers = {
        "Authorization": f"Bearer {AIRTABLE_API_KEY}",
        "Content-Type": "application/json"
    }
    
    data = {"fields": fields}
    
    try:
        response = requests.patch(url, headers=headers, json=data, timeout=30)
        response.raise_for_status()
        return response.json()
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error updating Airtable record {record_id}: {e}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error updating record {record_id}: {e}")
        raise

def airtable_delete_record(table_name: str, record_id: str) -> bool:
    """Видалення запису з Airtable"""
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{table_name}/{record_id}"
    headers = {
        "Authorization": f"Bearer {AIRTABLE_API_KEY}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.delete(url, headers=headers, timeout=30)
        response.raise_for_status()
        return True
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error deleting Airtable record {record_id}: {e}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error deleting record {record_id}: {e}")
        raise

def airtable_update(table_name: str, record_id: str, fields: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table_name)}/{record_id}"
    payload = {"fields": fields}
    resp = requests.patch(url, headers=airtable_headers(), json=payload)
    try:
        return resp.status_code, resp.json()
    except Exception:
        return resp.status_code, {"raw": resp.text}

def airtable_delete(table_name: str, record_id: str) -> Tuple[int, Dict[str, Any]]:
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table_name)}/{record_id}"
    resp = requests.delete(url, headers=airtable_headers(json_mode=False))
    try:
        return resp.status_code, resp.json()
    except Exception:
        return resp.status_code, {"raw": resp.text}

# ============================================
# ПАМ'ЯТЬ ЧАТІВ
# ============================================

def save_chat_memory(chat_id: int, user_id: int, message_text: str, context_summary: str = "", task_created: str = ""):
    """Зберігаємо пам'ять чату з правильним управлінням з'єднаннями"""
    try:
        conn = sqlite3.connect('tasker_bot.db', timeout=10.0)
        cursor = conn.cursor()
        
        # Використовуємо точний timestamp з мікросекундами
        import time
        current_timestamp = get_current_time().isoformat()
        
        cursor.execute('''
            INSERT INTO chat_memory (chat_id, user_id, timestamp, message_text, context_summary, task_created)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (chat_id, user_id, current_timestamp, message_text, context_summary, task_created))
        
        conn.commit()
        conn.close()
    except sqlite3.OperationalError as e:
        if "locked" in str(e).lower():
            logger.warning(f"Database locked, retrying save_chat_memory: {e}")
            time.sleep(0.1)
            try:
                conn = sqlite3.connect('tasker_bot.db', timeout=10.0)
                cursor = conn.cursor()
                current_timestamp = get_current_time().isoformat()
                cursor.execute('''
                    INSERT INTO chat_memory (chat_id, user_id, timestamp, message_text, context_summary, task_created)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (chat_id, user_id, current_timestamp, message_text, context_summary, task_created))
                conn.commit()
                conn.close()
            except Exception as e2:
                logger.error(f"Failed to save chat memory after retry: {e2}")
        else:
            logger.error(f"Error saving chat memory: {e}")
    except Exception as e:
        logger.error(f"Unexpected error saving chat memory: {e}")

def get_chat_memory(chat_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    """Отримуємо останню пам'ять чату з правильним управлінням з'єднаннями"""
    try:
        conn = sqlite3.connect('tasker_bot.db', timeout=10.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT message_text, context_summary, task_created, timestamp
            FROM chat_memory 
            WHERE chat_id = ?
            ORDER BY timestamp DESC
            LIMIT ?
        ''', (chat_id, limit))
        
        results = cursor.fetchall()
        conn.close()
        
        memory = []
        for row in results:
            memory.append({
                "message": row[0] or "",
                "context": row[1] or "",
                "task": row[2] or "",
                "timestamp": row[3] or ""
            })
        
        return list(reversed(memory))  # Повертаємо в хронологічному порядку
    except sqlite3.OperationalError as e:
        if "locked" in str(e).lower():
            logger.warning(f"Database locked in get_chat_memory, retrying: {e}")
            time.sleep(0.1)
            try:
                conn = sqlite3.connect('tasker_bot.db', timeout=10.0)
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT message_text, context_summary, task_created, timestamp
                    FROM chat_memory 
                    WHERE chat_id = ?
                    ORDER BY timestamp DESC
                    LIMIT ?
                ''', (chat_id, limit))
                results = cursor.fetchall()
                conn.close()
                memory = []
                for row in results:
                    memory.append({
                        "message": row[0] or "",
                        "context": row[1] or "",
                        "task": row[2] or "",
                        "timestamp": row[3] or ""
                    })
                return list(reversed(memory))
            except:
                return []
        else:
            logger.error(f"Error getting chat memory: {e}")
            return []
    except Exception as e:
        logger.error(f"Unexpected error getting chat memory: {e}")
        return []

# ============================================
# СИСТЕМА НАГАДУВАНЬ
# ============================================

def save_reminder(chat_id: int, user_id: int, remind_at: datetime, message: str):
    """Зберігаємо нагадування"""
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO reminders (chat_id, user_id, remind_at, message)
        VALUES (?, ?, ?, ?)
    ''', (chat_id, user_id, remind_at.isoformat(), message))
    
    conn.commit()
    conn.close()

def check_reminders():
    """Перевіряємо і відправляємо нагадування"""
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    now = get_current_time()
    cursor.execute('''
        SELECT id, chat_id, user_id, message
        FROM reminders 
        WHERE remind_at <= ? AND is_sent = FALSE
    ''', (now.isoformat(),))
    
    results = cursor.fetchall()
    
    for row in results:
        reminder_id, chat_id, user_id, message = row
        
        try:
            bot.send_message(
                chat_id,
                f"⏰ *Нагадування*\n\n{message}",
                parse_mode="Markdown"
            )
            
            # Позначаємо як відправлене
            cursor.execute('''
                UPDATE reminders SET is_sent = TRUE WHERE id = ?
            ''', (reminder_id,))
            
        except Exception as e:
            logger.error(f"Помилка відправки нагадування: {e}")
    
    conn.commit()
    conn.close()

def start_reminder_scheduler():
    """Запускаємо планувальник нагадувань"""
    if schedule is None:
        logger.warning("Schedule module not available. Reminders disabled.")
        return
        
    try:
        schedule.every(1).minutes.do(check_reminders)
        
        # Ранкове повідомлення о 10:00 Київського часу
        schedule.every().day.at("10:00").do(send_morning_tasks)
        
        # Вечірнє нагадування о 18:00
        schedule.every().day.at("18:00").do(send_evening_reminder)
        
        def run_scheduler():
            while True:
                try:
                    schedule.run_pending()
                    time.sleep(30)
                except Exception as e:
                    logger.error(f"Scheduler error: {e}")
                    time.sleep(60)  # Пауза при ошибке
        
        scheduler_thread = threading.Thread(target=run_scheduler, daemon=True)
        scheduler_thread.start()
        logger.info("Reminder scheduler started successfully")
    except Exception as e:
        logger.error(f"Failed to start reminder scheduler: {e}")

def send_morning_tasks():
    """Ранкове повідомлення з персональним списком задач"""
    try:
        conn = sqlite3.connect('tasker_bot.db')
        cursor = conn.cursor()
        
        # Отримуємо всіх активних користувачів
        cursor.execute('SELECT DISTINCT user_id FROM chat_memory WHERE timestamp > ?', 
                      [(get_current_time() - timedelta(days=7)).isoformat()])
        
        users = cursor.fetchall()
        conn.close()
        
        for (user_id,) in users:
            user_role = get_user_role(user_id)
            
            if user_role == ROLE_PERFORMER:
                # Для виконавців - тільки їх задачі
                me = find_person_by_telegram_id(user_id)
                if me:
                    my_name = me.get("fields", {}).get("Name", "")
                    if my_name:
                        filter_formula = f'AND({{Status}} != "Done", FIND("{my_name}", {{Performer}}) > 0)'
                        send_personal_task_list(user_id, filter_formula, "⚡ Ваші задачі на сьогодні")
            
            elif user_role in (ROLE_ADMIN, ROLE_MANAGER):
                # Для менеджерів - всі активні задачі
                filter_formula = 'AND({Status} != "Done", {Status} != "Rejected")'
                send_personal_task_list(user_id, filter_formula, "🎯 Активні задачі команди")
        
        logger.info("Morning tasks sent to all users")
        
    except Exception as e:
        logger.error(f"Error sending morning tasks: {e}")

def send_evening_reminder():
    """Вечірнє нагадування про оновлення статусів"""
    try:
        conn = sqlite3.connect('tasker_bot.db')
        cursor = conn.cursor()
        
        cursor.execute('SELECT DISTINCT user_id FROM chat_memory WHERE timestamp > ?', 
                      [(get_current_time() - timedelta(days=1)).isoformat()])
        
        users = cursor.fetchall()
        conn.close()
        
        for (user_id,) in users:
            user_role = get_user_role(user_id)
            
            if user_role == ROLE_PERFORMER:
                evening_text = (
                    "🌅 Добрий вечір!\n\n"
                    "Час оновити статуси ваших задач за сьогодні.\n"
                    "Напишіть коротко що зроблено або змініть статус активних задач."
                )
                
                try:
                    bot.send_message(user_id, evening_text)
                except:
                    pass
        
        logger.info("Evening reminders sent")
        
    except Exception as e:
        logger.error(f"Error sending evening reminders: {e}")

def send_personal_task_list(user_id: int, filter_formula: str, title: str):
    """Відправляє персональний список задач користувачу"""
    try:
        # Перевіряємо обидві таблиці задач
        all_tasks = []
        
        for table in [TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS]:
            try:
                data = airtable_query(table, max_records=20, filter_formula=filter_formula)
                for record in data.get("records", []):
                    fields = record.get("fields", {})
                    task_info = {
                        "table": table,
                        "task": fields.get("Task", "Без назви"),
                        "status": fields.get("Status", ""),
                        "deadline": fields.get("Dead Line", fields.get("End Date", "")),
                        "priority": fields.get("Priority", ""),
                        "performer": fields.get("Performer", "")
                    }
                    all_tasks.append(task_info)
            except Exception as e:
                logger.error(f"Error getting tasks from {table}: {e}")
                continue
        
        if not all_tasks:
            bot.send_message(user_id, f"🎉 {title}\n\nНемає активних задач!")
            return
        
        # Сортуємо по пріоритету і дедлайну
        priority_order = {"Urgent": 0, "High": 1, "Medium": 2, "Low": 3}
        all_tasks.sort(key=lambda x: (
            priority_order.get(x["priority"], 4),
            x["deadline"] if x["deadline"] else "9999-12-31"
        ))
        
        lines = [f"📋 {title}\n"]
        
        for i, task in enumerate(all_tasks[:10], 1):  # Максимум 10 задач
            status_emoji = {
                "To Do": "🔴",
                "In Progress": "🟡", 
                "Review": "🔵",
                "Done": "✅",
                "Paused": "⏸️"
            }.get(task["status"], "⚪")
            
            priority_emoji = {
                "Urgent": "🔥",
                "High": "🔺", 
                "Medium": "🔶",
                "Low": "🔻"
            }.get(task["priority"], "")
            
            deadline_str = ""
            if task["deadline"]:
                try:
                    deadline = datetime.fromisoformat(task["deadline"].replace('Z', '+00:00'))
                    deadline_str = f" (до {deadline.strftime('%d.%m')})"
                except:
                    deadline_str = f" (до {task['deadline'][:10]})"
            
            lines.append(f"{status_emoji} {priority_emoji} {task['task']}{deadline_str}")
        
        if len(all_tasks) > 10:
            lines.append(f"\n... і ще {len(all_tasks) - 10} задач")
        
        lines.append("\n💡 Для перегляду деталей напишіть: \"покажи мої задачі\"")
        
        bot.send_message(user_id, "\n".join(lines))
        
    except Exception as e:
        logger.error(f"Error sending task list to {user_id}: {e}")

# ============================================
# ЗАХИСТ ВІД ДУБЛІКАТІВ З УРАХУВАННЯМ РОЛЕЙ
# ============================================

def check_task_duplicate_by_role(task_name: str, table_name: str, user_id: int) -> bool:
    """Перевіряємо дублікати з урахуванням ролі користувача"""
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    user_role = get_user_role(user_id)
    yesterday = get_current_time() - timedelta(days=1)
    
    # Для всіх ролей - перевіряємо дублікати за останні 24 години
    cursor.execute('''
        SELECT COUNT(*) FROM task_duplicates
        WHERE task_name LIKE ? AND table_name = ?
        AND created_at > ?
    ''', (f"%{task_name}%", table_name, yesterday.isoformat()))
    
    count = cursor.fetchone()[0]
    conn.close()
    
    return count > 0

def save_task_record_with_user(task_name: str, table_name: str, chat_id: int, airtable_id: str, user_id: int):
    """Зберігаємо запис про створену задачу з інформацією про користувача"""
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO task_duplicates (task_name, table_name, chat_id, airtable_id, created_by_user_id)
        VALUES (?, ?, ?, ?, ?)
    ''', (task_name, table_name, chat_id, airtable_id, user_id))
    
    conn.commit()
    conn.close()

# Alias для зворотної сумісності
def check_task_duplicate(task_name: str, table_name: str, chat_id: int, user_id: int = 0) -> bool:
    return check_task_duplicate_by_role(task_name, table_name, user_id)

def save_task_record(task_name: str, table_name: str, chat_id: int, airtable_id: str, user_id: int = 0):
    save_task_record_with_user(task_name, table_name, chat_id, airtable_id, user_id)

# ============================================
# ПОКРАЩЕНІ ФУНКЦІЇ (СТАРА ЛОГІКА + НОВІ МОЖЛИВОСТІ)
# ============================================

# Допустимі значення
ALLOWED_TYPE_OF_EXPENSES = [
    "Management", "Additional", "Accounts", "Salary", "Subcription", "SEO",
    "Specification", "Scripting", "Web Article", "Video Edit", "Generation",
    "Filming", "Development", "Design",
]

ALLOWED_SPENDING_DIRECTION = ["Video Creation", "Web SEO", "Distribution"]
ALLOWED_TYPE_OF_TASK = ["Project Task", "Personal Task"]
ALLOWED_STATUS = ["Done", "Paused", "Rejected", "To Do", "In Progress", "Waiting (Third Party)"]

ALLOWED_PART_OF_MILESTONE = [
    "Чек-ліст заявок на фінансування", "Аудит процесів", "Стандартизація продакшну",
    "Аудит та розвиток команди", "Ідеї нових каналів", "Маркетинг і трафік",
    "Архітектура автоматизації", "Флоу реєстрації та витрати", "Оптимізація вебсайту",
    "SEO-план та оптимізація", "Бюджети та кастинги", "Документація (Confluence)",
    "Автопостинг контенту на YouTube", "NDA та оплати фрілансерам", "Канбан-дошка (Airtable)",
    "Трекінг завдань (Airtable)", "Roadmap розвитку команди", "Бюджет команди",
    "Інфографіка в Airtable", "Покращення інтерфейсів Airtable", "Автоматизація збору статистики",
]

def choose_best_option(value: str, allowed: List[str]) -> Optional[str]:
    if not value:
        return None
    v = value.strip().lower()
    for opt in allowed:
        if opt.lower() == v:
            return opt
    for opt in allowed:
        if v in opt.lower() or opt.lower() in v:
            return opt
    return None

def sanitize_fields_enhanced(table: str, fields: Dict[str, Any], performer: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Покращена санітизація полів з linked records для Performer"""
    f = dict(fields)
    
    # Видаляємо пусті значення
    clean_f = {}
    for k, v in f.items():
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue
        clean_f[k] = v
    f = clean_f
    
    # PERFORMER як LINKED RECORD (не текст!)
    if performer and table in (TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS):
        # Використовуємо linked record формат
        f["Performer"] = [{"id": performer["id"]}]
    elif "performer_name" in f:
        # Шукаємо по імені і конвертуємо в linked record
        person = find_person_by_name(f["performer_name"])
        if person:
            f["Performer"] = [{"id": person["id"]}]
        f.pop("performer_name", None)
    elif "performer_id" in f:
        # Прямий ID
        f["Performer"] = [{"id": f["performer_id"]}]
        f.pop("performer_id", None)
    
    # Type of Task - також як linked record якщо потрібно
    if "Type of Task" in f and isinstance(f["Type of Task"], str):
        type_task_value = f["Type of Task"]
        
        # Шукаємо точний збіг в Type of Task таблиці
        try:
            types_data = airtable_query(TABLE_TYPE_OF_TASK, max_records=50)
            for record in types_data.get("records", []):
                existing_type = record.get("fields", {}).get("Type of Task", "")
                if existing_type.lower() == type_task_value.lower():
                    f["Type of Task"] = [{"id": record["id"]}]
                    break
            else:
                # Якщо не знайшли точний збіг, залишаємо як текст
                f["Type of Task"] = type_task_value
        except:
            # У разі помилки залишаємо як текст
            f["Type of Task"] = type_task_value
    
    # Обробка селектів з перевіркою існуючих значень
    if "Status" in f and isinstance(f["Status"], str):
        st = f["Status"].strip()
        valid_statuses = ["To Do", "In Progress", "Review", "Done", "Paused", "Rejected", "Waiting (Third Party)", "Blocked"]
        if st not in valid_statuses:
            f.pop("Status", None)
    
    if "Priority" in f and isinstance(f["Priority"], str):
        pr = f["Priority"].strip()
        valid_priorities = ["Low", "Medium", "High", "Urgent"]
        if pr not in valid_priorities:
            f.pop("Priority", None)
    
    # Content Production для Production Tasks
    if table == TABLE_PRODUCTION_TASKS and "Content Production" in f:
        cp = f["Content Production"]
        if isinstance(cp, str):
            # Тут можна додати валідацію для Content Production
            pass
    
    return f

def prepare_fields_before_airtable(table: str, fields: Dict[str, Any], performer: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Підготовка полів з перевіркою всіх обов'язкових полів"""
    
    # Спочатку санітизуємо
    clean_fields = sanitize_fields_enhanced(table, fields, performer)
    
    # ОБОВ'ЯЗКОВІ ПОЛЯ - перевіряємо і додаємо значення за замовчуванням
    if table in (TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS):
        
        # 1. Task (назва) - ОБОВ'ЯЗКОВО
        if not clean_fields.get("Task"):
            raise ValueError("Відсутня назва задачі (Task)")
        
        # 2. Description - ОБОВ'ЯЗКОВО
        if not clean_fields.get("Description"):
            raise ValueError("Відсутній опис задачі (Description)")
        
        # 3. Type of Task - ОБОВ'ЯЗКОВО
        if not clean_fields.get("Type of Task"):
            raise ValueError("Відсутній тип задачі (Type of Task)")
        
        # 4. Performer - ОБОВ'ЯЗКОВО (вже оброблено в sanitize_fields_enhanced)
        if not clean_fields.get("Performer"):
            raise ValueError("Відсутній виконавець (Performer)")
        
        # 5. Dead Line - ОБОВ'ЯЗКОВО
        if not clean_fields.get("Dead Line"):
            raise ValueError("Відсутній дедлайн (Dead Line)")
        
        # 6. Status - завжди To Do для нових
        if "Status" not in clean_fields:
            clean_fields["Status"] = "To Do"
        
        # Специфічні поля для PRODUCTION TASKS
        if table == TABLE_PRODUCTION_TASKS:
            
            # 7. Channel/Direction - ОБОВ'ЯЗКОВО для Production
            if not clean_fields.get("Channel") and not clean_fields.get("Direction"):
                # Намагаємося автовизначити
                task_lower = clean_fields.get("Task", "").lower()
                if "video" in task_lower or "відео" in task_lower:
                    clean_fields["Channel"] = "Video"
                elif "web" in task_lower or "сайт" in task_lower:
                    clean_fields["Channel"] = "Web"
                elif "design" in task_lower or "дизайн" in task_lower:
                    clean_fields["Channel"] = "Design"
                else:
                    raise ValueError("Відсутній канал/напрямок (Channel) для Production задачі")
            
            # Content Production - автовизначення
            if "Content Production" not in clean_fields:
                task_name = clean_fields.get("Task", "").lower()
                if any(word in task_name for word in ["video", "відео", "монтаж", "edit"]):
                    clean_fields["Content Production"] = "Video"
                elif any(word in task_name for word in ["design", "дизайн", "graphics"]):
                    clean_fields["Content Production"] = "Graphics" 
                elif any(word in task_name for word in ["article", "стаття", "text"]):
                    clean_fields["Content Production"] = "Article"
        
        # Специфічні поля для PROJECT TASKS
        elif table == TABLE_PROJECT_TASKS:
            
            # 8. Priority - ОБОВ'ЯЗКОВО для Project
            if not clean_fields.get("Priority"):
                clean_fields["Priority"] = "Medium"  # За замовчуванням
    
    # 9. Reference - опціонально (вже є якщо передали)
    
    # 10. Actual Cost - за замовчуванням 0
    if "Actual Cost" not in clean_fields:
        clean_fields["Actual Cost"] = 0
    
    return clean_fields

def validate_required_fields_for_table(table: str, fields: Dict[str, Any]) -> List[str]:
    """Перевірка обов'язкових полів та повернення списку відсутніх"""
    missing = []
    
    # Загальні обов'язкові поля
    if not fields.get("Task"):
        missing.append("Назва задачі (Task)")
    if not fields.get("Description"):
        missing.append("Опис (Description)")
    if not fields.get("Type of Task"):
        missing.append("Тип задачі (Type of Task)")
    if not (fields.get("performer_name") or fields.get("performer_id") or fields.get("Performer")):
        missing.append("Виконавець (Performer)")
    if not fields.get("Dead Line"):
        missing.append("Дедлайн (Dead Line)")
    
    # Специфічні для Production
    if table == TABLE_PRODUCTION_TASKS:
        if not fields.get("Channel") and not fields.get("Direction"):
            missing.append("Канал/Напрямок (Channel)")
    
    # Специфічні для Project  
    elif table == TABLE_PROJECT_TASKS:
        if not fields.get("Priority"):
            missing.append("Пріоритет (Priority)")
    
    return missing
    
    # Обробка селектів
    if "Type of Expenses" in f:
        best = choose_best_option(str(f["Type of Expenses"]), ALLOWED_TYPE_OF_EXPENSES)
        if best:
            f["Type of Expenses"] = best
        else:
            f.pop("Type of Expenses", None)
    
    if "Spending Direction" in f:
        best = choose_best_option(str(f["Spending Direction"]), ALLOWED_SPENDING_DIRECTION)
        if best:
            f["Spending Direction"] = best
        else:
            f.pop("Spending Direction", None)
    
    if "Type of Task" in f:
        best = choose_best_option(str(f["Type of Task"]), ALLOWED_TYPE_OF_TASK)
        if best:
            f["Type of Task"] = best
        else:
            f.pop("Type of Task", None)
    
    if "Status" in f:
        best = choose_best_option(str(f["Status"]), ALLOWED_STATUS)
        if best:
            f["Status"] = best
        else:
            f.pop("Status", None)
    
    if "Part of Milestone" in f:
        best = choose_best_option(str(f["Part of Milestone"]), ALLOWED_PART_OF_MILESTONE)
        if best:
            f["Part of Milestone"] = best
        else:
            f.pop("Part of Milestone", None)
    
    return f

def build_filter_formula(filters: Dict[str, Any]) -> Optional[str]:
    """Claude може повернути прості ключі, перетворюємо в формулу"""
    ff = filters.get("filter_formula")
    if ff:
        return ff
    
    parts = []
    task_contains = filters.get("task_contains")
    if task_contains:
        safe = str(task_contains).replace('"', '\\"')
        parts.append(f'FIND("{safe}", {{Task}})')
    
    status = filters.get("status")
    if status:
        safe = str(status).replace('"', '\\"')
        parts.append(f'{{Status}}="{safe}"')
    
    performer = filters.get("performer_name")
    if performer:
        safe = str(performer).replace('"', '\\"')
        parts.append(f'FIND("{safe}", {{Performer}})')
    
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    return "AND(" + ",".join(parts) + ")"

def create_task_in_airtable_enhanced(table: str, fields: Dict[str, Any], performer: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Покращена функція створення задач з валідацією і linked records"""
    
    # Готуємо поля з покращеною логікою
    clean_fields = prepare_fields_before_airtable(table, fields, performer)
    
    # Логуємо для дебагу
    logger.info(f"Creating task in {table} with fields: {json.dumps(clean_fields, ensure_ascii=False)}")
    
    return airtable_create(table, clean_fields)

# Замінюємо стару функцію
def create_task_in_airtable(table: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    """Стара функція для зворотної сумісності"""
    return create_task_in_airtable_enhanced(table, fields)

def query_from_airtable(table: str, filters: Dict[str, Any]) -> Dict[str, Any]:
    max_records = int(filters.get("max_records") or 10)
    ff = build_filter_formula(filters)
    return airtable_query(table, max_records=max_records, filter_formula=ff)

# ============================================
# КЕШ PEOPLE 
# ============================================

PEOPLE_CACHE: Dict[str, Any] = {}

# ============================================
# ДОПОМІЖНІ ФУНКЦІЇ НОРМАЛІЗАЦІЇ ІМЕН
# ============================================

CHAR_NORMALIZATION_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "ґ": "g", "д": "d",
    "е": "e", "є": "e", "ж": "zh", "з": "z", "и": "y", "і": "i",
    "ї": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ь": "", "ю": "u", "я": "ya", "ё": "e",
    "ъ": "", "э": "e",
    "'": "", "'": "", "`": "",
}

def normalize_for_match(value: str) -> str:
    if not value:
        return ""
    value = value.lower().strip()
    normalized_chars: List[str] = []
    for ch in value:
        normalized_chars.append(CHAR_NORMALIZATION_MAP.get(ch, ch))
    normalized = "".join(normalized_chars)
    normalized = re.sub(r"[^a-z0-9@]+", " ", normalized)
    return " ".join(normalized.split())

def normalize_name(name: str) -> str:
    return normalize_for_match(name)

def load_people(force: bool = False) -> List[Dict[str, Any]]:
    global PEOPLE_CACHE
    now = time.time()
    
    if not force and PEOPLE_CACHE and "loaded_at" in PEOPLE_CACHE and now - PEOPLE_CACHE["loaded_at"] < 60:
        return PEOPLE_CACHE.get("records", [])
    
    try:
        data = airtable_list(
            TABLE_PEOPLE,
            max_records=200,
            fields=["Name", "Position", "Team", "Status", "Type of Cooperation", "Telegram", "Telegram ID"],
        )
        recs = data.get("records", [])
        active = []
        for r in recs:
            f = r.get("fields", {})
            status = (f.get("Status") or "").strip()
            if status.lower() == "inactive":
                continue
            active.append({
                "id": r.get("id"),
                "Name": f.get("Name", ""),
                "Position": f.get("Position", ""),
                "Team": f.get("Team", ""),
                "Status": status,
                "Type of Cooperation": f.get("Type of Cooperation", ""),
                "Telegram": f.get("Telegram", ""),
                "Telegram ID": str(f.get("Telegram ID", "") or "").strip(),
            })
        PEOPLE_CACHE = {"records": active, "loaded_at": now}
        return active
    except Exception as e:
        logger.exception("Помилка завантаження People: %s", e)
        return PEOPLE_CACHE.get("records", [])

def find_person_by_name(name: str) -> Optional[Dict[str, Any]]:
    if not name:
        return None
    
    people = load_people()
    name_norm = normalize_name(name)
    
    for person in people:
        person_name = person.get("Name", "")
        if normalize_name(person_name) == name_norm:
            return person
    
    for person in people:
        person_name = person.get("Name", "")
        person_norm = normalize_name(person_name)
        if name_norm in person_norm or person_norm in name_norm:
            return person
    
    return None

def find_person_by_telegram_id(tg_id: int) -> Optional[Dict[str, Any]]:
    try:
        data = airtable_query(
            TABLE_PEOPLE,
            max_records=5,
            filter_formula=f"{{Telegram ID}} = '{tg_id}'",
        )
        records = data.get("records", [])
        if not records:
            return None
        return records[0]
    except Exception as e:
        logger.error(f"find_person_by_telegram_id error: {e}")
        return None

# ============================================
# ПОШУК ВИКОНАВЦІВ (СТАРА ЛОГІКА)
# ============================================

def normalize_token(s: str) -> str:
    s = s.lower().strip()
    repl = {"і": "i", "ї": "i", "є": "e", "ґ": "г", "ё": "е", "ъ": "", "ь": ""}
    for k, v in repl.items():
        s = s.replace(k, v)
    return s

def root_for_match(word: str) -> str:
    w = normalize_token(word)
    if len(w) <= 4:
        return w
    for suf in ["у", "ю", "а", "я", "е", "і", "о", "ем", "ом", "ою", "ої", "ой"]:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[:-len(suf)]
    return w

def find_performer_candidates(hint: str, people: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not hint:
        return []
    text_norm = normalize_for_match(hint)
    if not text_norm:
        return []
    
    tokens = text_norm.split()
    username = hint.replace("@", "").lower().strip()
    
    candidates: List[Tuple[int, Dict[str, Any]]] = []
    for p in people:
        name = p.get("Name", "") or ""
        name_norm = normalize_for_match(name)
        tg_field = (p.get("Telegram", "") or "").lstrip("@").lower()
        telegram_id = str(p.get("Telegram ID", "") or "").strip()
        
        score = 0
        
        if username and tg_field and username == tg_field:
            score += 6
        if username and telegram_id and username == telegram_id:
            score += 6
        
        if text_norm == name_norm:
            score += 6
        elif name_norm.startswith(text_norm) or text_norm.startswith(name_norm):
            score += 4
        
        for token in tokens:
            if token and token in name_norm:
                score += 2
        
        if score > 0:
            candidates.append((score, p))
    
    candidates.sort(key=lambda x: -x[0])
    return [p for _, p in candidates]

def resolve_performer_from_hint(performer_hint: str, people: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    if not performer_hint:
        return None
    if people is None:
        people = load_people()
    person = find_person_by_name(performer_hint)
    if person:
        return person
    candidates = find_performer_candidates(performer_hint, people)
    if candidates:
        return candidates[0]
    return None

# ============================================
# ФОРМАТУВАННЯ ВИВОДУ
# ============================================

def format_records_short(table_name: str, data: Dict[str, Any], limit: int = 10) -> str:
    recs = data.get("records", [])[:limit]
    if not recs:
        return f"У таблиці «{table_name}» записів не знайдено."
    
    lines = [f"Перші {len(recs)} запис(и) з «{table_name}»:"]
    
    for i, r in enumerate(recs, start=1):
        f = r.get("fields", {})
        if not f:
            continue
        priority = ["Task", "Description", "Performer", "Status", "Type of Task", "Name", "Position"]
        parts = []
        used = set()
        for k in priority:
            if k in f:
                parts.append(f"{k}: {f[k]}")
                used.add(k)
        for k, v in f.items():
            if k in used:
                continue
            parts.append(f"{k}: {v}")
            if len(parts) >= 6:
                break
        lines.append(f"{i}) " + "; ".join(parts))
    
    return "\n".join(lines)

def get_existing_field_examples() -> str:
    """Отримуємо приклади з існуючих записів для кращого розуміння Claude"""
    examples = []
    
    try:
        # Приклади з Production Tasks
        prod_data = airtable_query(TABLE_PRODUCTION_TASKS, max_records=5)
        for record in prod_data.get("records", []):
            fields = record.get("fields", {})
            if fields.get("Task") and fields.get("Type of Task"):
                examples.append(f"Production: '{fields['Task']}' -> Type: '{fields['Type of Task']}'")
        
        # Приклади з Project Tasks
        proj_data = airtable_query(TABLE_PROJECT_TASKS, max_records=5)
        for record in proj_data.get("records", []):
            fields = record.get("fields", {})
            if fields.get("Task") and fields.get("Type of Task"):
                examples.append(f"Project: '{fields['Task']}' -> Type: '{fields['Type of Task']}'")
        
        # Приклади Type of Task
        types_data = airtable_query(TABLE_TYPE_OF_TASK, max_records=10)
        type_examples = []
        for record in types_data.get("records", []):
            fields = record.get("fields", {})
            if fields.get("Type of Task"):
                type_examples.append(f"'{fields['Type of Task']}'")
        
        if type_examples:
            examples.append(f"Доступні типи: {', '.join(type_examples[:8])}")
        
    except Exception as e:
        logger.error(f"Error getting examples: {e}")
        return "Приклади недоступні"
    
    return "\n".join(examples[:10]) if examples else "Приклади недоступні"

def get_naming_pattern_examples() -> str:
    """Отримуємо приклади шаблонів назв для Production Tasks"""
    try:
        prod_data = airtable_query(TABLE_PRODUCTION_TASKS, max_records=20)
        naming_patterns = []
        
        for record in prod_data.get("records", []):
            fields = record.get("fields", {})
            task_name = fields.get("Task", "")
            if task_name:
                naming_patterns.append(f"'{task_name}'")
        
        if naming_patterns:
            return "ПРИКЛАДИ ІСНУЮЧИХ НАЗВ:\n" + "\n".join(naming_patterns[:10])
        else:
            return "РЕКОМЕНДОВАНІ ШАБЛОНИ:\n'Video For [Topic]'\n'Design For [Project]'\n'Article About [Subject]'"
            
    except Exception as e:
        logger.error(f"Error getting naming patterns: {e}")
        return "РЕКОМЕНДОВАНІ ШАБЛОНИ:\n'Video For [Topic]'\n'Design For [Project]'\n'Article About [Subject]'"

def ai_understand_query_enhanced(user_text: str, telegram_id: int, chat_id: int, people: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Покращена версія з урахуванням пам'яті та контексту"""
    
    # Отримуємо пам'ять чату
    chat_memory = get_chat_memory(chat_id, limit=5)
    
    # Поточна дата і час
    current_datetime = get_current_time().strftime("%Y-%m-%d %H:%M (%A)")
    
    people_short = [{
        "name": p.get("Name", ""),
        "position": p.get("Position", ""),
        "team": p.get("Team", ""),
        "telegram": p.get("Telegram", ""),
        "telegram_id": p.get("Telegram ID", "")
    } for p in people]
    
    # Формуємо контекст з пам'яті
    memory_context = ""
    if chat_memory:
        memory_context = "\n\nКонтекст попередніх повідомлень:\n"
        for mem in chat_memory:
            if mem["task"]:
                memory_context += f"- Створювалася задача: {mem['task']}\n"
            elif mem["context"]:
                memory_context += f"- {mem['context']}\n"
    
    system_prompt = f"""
Ти — розумний помічник таскера з ПОКРАЩЕНИМ КОНТЕКСТНИМ АНАЛІЗОМ. Працюй УКРАЇНСЬКОЮ мовою.
Поточна дата і час: {current_datetime}

📚 КОНТЕКСТ І ПАМ'ЯТЬ:
У тебе є пам'ять про попередні повідомлення: {memory_context}

АНАЛІЗУЙ КОНТЕКСТ ГЛИБОКО:
- Якщо користувач раніше говорив про відео/дизайн — схиляйся до Production Tasks
- Якщо раніше згадувався код/сайт/автоматизація — схиляйся до Project Tasks  
- Якщо користувач каже "ту задачу" або "цю задачу" — шукай в пам'яті про що йдеться
- Якщо каже просто "покажи" без деталей — використовуй контекст з попередніх повідомлень

🗂️ ТАБЛИЦІ:

1) "Production Tasks" - КОНТЕНТ (відео, дизайн, статті, монтаж, зйомка, графіка, thumbnail)
   Поля: Task, Description, Type of Task, Channel, Performer, Dead Line, Reference

2) "Project Tasks" - РОЗРОБКА (код, сайти, автоматизація, системи, планування, аналітика)  
   Поля: Task, Description, Type of Task, Priority, Performer, Dead Line, Reference

3) "People" - ТОЧНІ ІМЕНА: {json.dumps(people_short, ensure_ascii=False)}

⚡ РОЗУМНІ ДІЇ:
- "create" — створити задачу (АВТОЗАПОВНЮЙ максимум полів!)
- "query" — показати записи (ЗАВЖДИ визначай таблицю з контексту!)
- "update" — оновити існуючу задачу
- "close" — закрити/завершити задачу
- "reminder" — створити нагадування
- "help" — показати довідку

🎯 КОНТЕКСТНЕ ВИЗНАЧЕННЯ ТАБЛИЦЬ:
КЛЮЧОВІ СЛОВА для Production Tasks: відео, video, монтаж, edit, дизайн, design, графіка, thumbnail, контент, content, стаття, article, зйомка, filming, канал, channel, слот, casino

КЛЮЧОВІ СЛОВА для Project Tasks: розробка, development, код, code, сайт, website, автоматизація, automation, система, system, планування, planning, аналітика, analytics, таскер, tasker, airtable, база, database

🤖 РОЗУМНЕ АВТОЗАПОВНЕННЯ:
- Аналізуй ВСІ деталі з повідомлення користувача
- Визначай дедлайни з природної мови ("до завтра", "на наступний тиждень")  
- Знаходь виконавців за прізвиськами: "вадим" → "Вадим Кожан", "назар" → "Назар Ушаков"
- Автоматично визначай тип задачі і канал для Production
- Автоматично визначай пріоритет для Project

📅 ДАТИ (ОБОВ'ЯЗКОВО):
- Поточна дата: {current_datetime}
- "завтра" = {(get_current_time() + timedelta(days=1)).strftime('%Y-%m-%d')}
- "післязавтра" = {(get_current_time() + timedelta(days=2)).strftime('%Y-%m-%d')}
- "наступний тиждень" = {(get_current_time() + timedelta(days=7)).strftime('%Y-%m-%d')}
- Формат дат: ТІЛЬКИ YYYY-MM-DD

🎪 ПРИКЛАДИ РОЗУМНОГО АНАЛІЗУ:

Користувач: "зроби відео по слотах вадиму"
→ {{"action": "create", "table": "Production Tasks", "performer_hint": "вадим", "fields": {{"Task": "Slot Review Video", "Type of Task": "Video", "Channel": "SlotCity", "Description": "створити відео огляд слотів"}}}}

Користувач: "покажи мої задачі"  
→ (з контексту: якщо раніше говорили про відео) {{"action": "query", "table": "Production Tasks", "filters": {{"performer_name": "current_user"}}}}

Користувач: "додай в таскер функцію"
→ {{"action": "create", "table": "Project Tasks", "fields": {{"Task": "Add Tasker Feature", "Description": "додати нову функцію в систему таскера", "Priority": "Normal"}}}}

ВІДПОВІДАЙ ТІЛЬКИ JSON без зайвого тексту:
{{
  "action": "create|query|update|close|reminder|help",
  "table": "Production Tasks|Project Tasks|null",
  "performer_hint": "точна назва для пошуку або null",
  "fields": {{
    "Task": "зрозуміла назва задачі",
    "Description": "детальний опис", 
    "Type of Task": "автовизначений тип",
    "Dead Line": "YYYY-MM-DD або null",
    "Channel": "для Production Tasks",
    "Priority": "Urgent|Hight|Normal для Project",
    "Reference": "посилання якщо є"
  }},
  "filters": {{
    "performer_name": "для пошуку по виконавцю",
    "status": "для пошуку по статусу",
    "max_records": "кількість записів"
  }},
  "context_summary": "що робить користувач з ДЕТАЛЯМИ"
}}
"""
    
    # Формируем расширенный контекст для Claude
    context_messages = []
    
    # Добавляем историю чата если есть
    chat_memory = get_chat_memory(chat_id, limit=3)
    for mem in chat_memory[-2:]:  # Последние 2 сообщения для контекста
        if mem.get("message_text") and len(mem["message_text"]) < 200:
            context_messages.append({
                "role": "user", 
                "content": f"(Предыдущее сообщение: {mem['message_text']})"
            })
            if mem.get("context"):
                context_messages.append({
                    "role": "assistant",
                    "content": f"(Выполнено: {mem['context']})"
                })
    
    # Добавляем текущее сообщение
    context_messages.append({"role": "user", "content": user_text})
    
    msg = claude.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1200,
        system=system_prompt,
        messages=context_messages
    )
    
    text_parts: List[str] = []
    for block in msg.content:
        if block.type == "text":
            text_parts.append(block.text)
    content = "".join(text_parts).strip()
    
    # ПОКРАЩЕНИЙ ПАРСИНГ JSON з обробкою помилок
    try:
        # Видаляємо markdown блоки
        if "```json" in content:
            start = content.find("```json") + 7
            end = content.find("```", start)
            if end > start:
                content = content[start:end].strip()
        elif "```" in content:
            start = content.find("```") + 3
            end = content.find("```", start)
            if end > start:
                content = content[start:end].strip()
        
        # Шукаємо JSON об'єкт в тексті
        import re
        json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', content, re.DOTALL)
        if json_match:
            content = json_match.group(0).strip()
        
        # Парсимо JSON
        plan = json.loads(content)
        
        # Зберігаємо в пам'ять перед поверненням
        try:
            context_summary = plan.get("context_summary", "")
            if context_summary:
                save_chat_memory(chat_id, telegram_id, "", context_summary)
        except:
            pass
        
        return plan
        
    except json.JSONDecodeError as je:
        logger.error(f"JSON parsing error: {je}, content: {content[:500]}")
        # Спробуємо витягти тільки перший JSON об'єкт
        try:
            import re
            json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', content, re.DOTALL)
            if json_match:
                plan = json.loads(json_match.group(0))
                return plan
        except:
            pass
        
        # Якщо все не вдалося - повертаємо базовий план
        logger.warning("Failed to parse JSON, using fallback")
        return {
            "action": "query",
            "table": None,
            "performer_hint": None,
            "fields": {},
            "context_summary": "Помилка парсингу запиту"
        }

# ============================================
# СИСТЕМА РОЛЕЙ З ПРАВАМИ ДОСТУПУ
# ============================================

def get_user_role(user_id: int) -> str:
    if user_id in USER_ROLES:
        return USER_ROLES[user_id]
    if user_id in DEFAULT_ADMINS:
        return ROLE_ADMIN
    return ROLE_PERFORMER

def set_user_role(user_id: int, role: str) -> None:
    if role not in (ROLE_ADMIN, ROLE_MANAGER, ROLE_PERFORMER, ROLE_VIEWER):
        raise ValueError("Unknown role")
    USER_ROLES[user_id] = role

def is_admin(user_id: int) -> bool:
    return get_user_role(user_id) == ROLE_ADMIN

def is_manager(user_id: int) -> bool:
    return get_user_role(user_id) in (ROLE_ADMIN, ROLE_MANAGER)

def is_performer(user_id: int) -> bool:
    return get_user_role(user_id) == ROLE_PERFORMER

def can_create_tasks_for_others(user_id: int) -> bool:
    """Чи може створювати задачі для інших"""
    return get_user_role(user_id) in (ROLE_ADMIN, ROLE_MANAGER)

def can_manage_system(user_id: int) -> bool:
    """Чи має доступ до адмін функцій"""
    return get_user_role(user_id) == ROLE_ADMIN

def can_view_all_tasks(user_id: int) -> bool:
    """Чи може переглядати всі задачі"""
    return get_user_role(user_id) in (ROLE_ADMIN, ROLE_MANAGER)

def check_task_creation_permission(user_id: int, performer_hint: str) -> Tuple[bool, str]:
    """Перевірити дозвіл на створення задачі"""
    user_role = get_user_role(user_id)
    
    # Адмін і менеджер можуть створювати будь-які задачі
    if user_role in (ROLE_ADMIN, ROLE_MANAGER):
        return True, ""
    
    # Виконавець може створювати задачі тільки собі
    if user_role == ROLE_PERFORMER:
        if not performer_hint:
            return True, ""  # Задача собі
        
        # Перевіряємо чи не намагається призначити іншому
        people = load_people()
        candidates = find_performer_candidates(performer_hint, people)
        
        if candidates:
            # Якщо знайшов виконавця - перевіряємо чи це він сам
            performer = candidates[0]
            performer_tg_id = performer.get("Telegram ID")
            if performer_tg_id:
                try:
                    if int(performer_tg_id) == user_id:
                        return True, ""
                    else:
                        return False, "⛔ Виконавець може створювати задачі тільки для себе!"
                except ValueError:
                    pass
        
        return False, "⛔ Виконавець може створювати задачі тільки для себе!"
    
    return False, "⛔ Недостатньо прав для створення задач!"

# ============================================
# ЛОГІКА ЗАДАЧ
# ============================================

def find_tasks_by_name(table_name: str, task_name: str, max_records: int = 10) -> List[Dict[str, Any]]:
    if not task_name:
        return []
    
    try:
        safe_task_name = task_name.replace("'", "\\'").replace('"', '\\"')
        formula = f'SEARCH("{safe_task_name}", {{Task}}) > 0'
        data = airtable_query(table_name, max_records=max_records, filter_formula=formula)
        return data.get("records", [])
    except Exception as e:
        logger.error(f"Error finding tasks by name: {e}")
        return []

def handle_close_action_enhanced(plan: Dict[str, Any], chat_id: int, user_id: int, user_text: str) -> None:
    """ИСПРАВЛЕННАЯ обработка закрытия задач с запросом final_link и cost"""
    
    search_params = plan.get("search_params", {})
    performer_hint = plan.get("performer_hint")
    
    # Дополняем параметры поиска
    if performer_hint:
        search_params["performer_name"] = performer_hint
    
    # Исключаем уже закрытые задачи
    search_params["status_not"] = ["Done", "Completed", "Closed"]
    
    # Ищем задачи в ОБЕИХ таблицах
    search_results = search_tasks_in_both_tables_enhanced(search_params)
    
    # Собираем все задачи для закрытия
    tasks_to_close = []
    
    for table, records in search_results.items():
        for record in records:
            fields = record.get("fields", {})
            
            # Получаем имена исполнителей
            performer_names = get_performer_names_from_record_enhanced(record, table)
            
            task_info = {
                "record_id": record["id"],
                "table": table,
                "task_name": fields.get("Task", "Без назви"),
                "status": fields.get("Status", "Unknown"),
                "performer_name": performer_names,
                "deadline": fields.get("Dead Line", "")
            }
            tasks_to_close.append(task_info)
    
    if not tasks_to_close:
        # Сохраняем неудачный поиск в память
        save_chat_memory(
            chat_id, user_id, user_text,
            "Поиск задач для закрытия не дал результатов",
            "",
            "close_search_failed",
            "",
            performer_hint or "",
            " ".join(search_params.get("task_contains", "").split())
        )
        
        bot.send_message(chat_id, f"""
❌ **ЗАДАЧІ ДЛЯ ЗАКРИТТЯ НЕ ЗНАЙДЕНІ**

🔍 **Параметри пошуку:**
👤 Виконавець: {performer_hint or 'будь-який'}
📝 Ключові слова: {search_params.get('task_contains', 'відсутні')}

💡 **Спробуйте:**
• Вказати конкретне ім'я виконавця
• Додати ключові слова із назви задачі
• Перевірити активні задачі: "покажи мої задачі"
""", parse_mode="Markdown")
        return
    
    # Подготавливаем операцию закрытия с запросом final_link
    operation_data = {
        "tasks_to_close": tasks_to_close,
        "search_params": search_params,
        "needs_final_data": True  # НОВОЕ: флаг для запроса дополнительных данных
    }
    
    # Сохраняем в память что нашли задачи
    save_chat_memory(
        chat_id, user_id, user_text,
        f"Найдено {len(tasks_to_close)} задач для закрытия",
        "",
        "close_search_success",
        "both_tables",
        performer_hint or "",
        " ".join([task["task_name"] for task in tasks_to_close[:3]])
    )
    
    # Отправляем на подтверждение
    prepare_table_operation_enhanced("close", user_id, chat_id, operation_data, user_text)

def search_tasks_in_both_tables_enhanced(search_params: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """УЛУЧШЕННАЯ функция: поиск задач сразу в обеих таблицах с правильными фильтрами"""
    results = {
        "Production Tasks": [],
        "Project Tasks": []
    }
    
    tables = ["Production Tasks", "Project Tasks"]
    
    for table in tables:
        try:
            filter_parts = []
            
            # Поиск по исполнителю с улучшенной логикой
            if "performer_name" in search_params:
                performer_name = search_params["performer_name"]
                people = load_people()
                
                # Находим ID исполнителя в People с учетом вариантов имен
                performer_id = None
                for person in people:
                    person_name = person.get("Name", "").lower()
                    performer_lower = performer_name.lower()
                    
                    # Точное совпадение
                    if person_name == performer_lower:
                        performer_id = person.get("id")
                        break
                    # Частичное совпадение
                    elif (performer_lower in person_name or 
                          any(part in person_name for part in performer_lower.split() if len(part) > 2)):
                        performer_id = person.get("id")
                        break
                
                if performer_id:
                    filter_parts.append(f'FIND("{performer_id}", ARRAYJOIN({{Performer}}))')
                    logger.info(f"Search by performer ID {performer_id} in {table}")
            
            # Поиск по тексту задачи
            if "task_contains" in search_params:
                text = search_params["task_contains"].replace('"', '\\"')
                filter_parts.append(f'SEARCH("{text}", {{Task}})')
            
            # Поиск по статусу
            if "status" in search_params:
                status = search_params["status"]
                filter_parts.append(f'{{Status}} = "{status}"')
            
            # НОВОЕ: исключение статусов
            if "status_not" in search_params:
                status_not_list = search_params["status_not"]
                for status in status_not_list:
                    filter_parts.append(f'{{Status}} != "{status}"')
            
            # Формируем фильтр
            filter_formula = None
            if filter_parts:
                if len(filter_parts) == 1:
                    filter_formula = filter_parts[0]
                else:
                    filter_formula = f"AND({', '.join(filter_parts)})"
            
            # Выполняем поиск
            data = airtable_query(table, max_records=100, filter_formula=filter_formula)
            results[table] = data.get("records", [])
            
            logger.info(f"Found {len(results[table])} tasks in {table}")
            
        except Exception as e:
            logger.error(f"Error searching in {table}: {e}")
            results[table] = []
    
    return results

def get_performer_names_from_record_enhanced(record: Dict[str, Any], table: str) -> str:
    """УЛУЧШЕННАЯ функция получения имен исполнителей из записи"""
    try:
        fields = record.get("fields", {})
        performer_ids = fields.get("Performer", [])
        
        if not performer_ids or not isinstance(performer_ids, list):
            return "Не назначен"
        
        # Получаем данные о людях
        people = load_people()
        performer_names = []
        
        for performer_id in performer_ids:
            for person in people:
                if person.get("id") == performer_id:
                    performer_names.append(person.get("Name", "Неизвестен"))
                    break
        
        return ", ".join(performer_names) if performer_names else "Не найден"
        
    except Exception as e:
        logger.error(f"Error getting performer names from {table}: {e}")
        return "Ошибка"
    """УМНОЕ ЗАКРЫТИЕ ЗАДАЧ с поиском по контексту и подтверждением"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    try:
        # Извлекаем исполнителя из текста
        performer_name = extract_performer_from_text(user_text)
        task_keywords = extract_task_keywords(user_text)
        
        # Ищем задачи для закрытия в ОБЕИХ таблицах
        tasks_to_close = []
        
        # Поиск в Production Tasks
        prod_params = {}
        if performer_name:
            prod_params["performer_name"] = performer_name
        if task_keywords:
            prod_params["task_contains"] = " ".join(task_keywords)
            
        prod_tasks = query_from_airtable_smart("Production Tasks", prod_params, user_text)
        for record in prod_tasks.get("records", []):
            fields = record.get("fields", {})
            if fields.get("Status") not in ["Done", "Completed"]:
                tasks_to_close.append({
                    "id": record["id"],
                    "table": "Production Tasks",
                    "task": fields.get("Task", "Без назви"),
                    "status": fields.get("Status", "Unknown"),
                    "performer": get_performer_names_from_record(record, "Production Tasks")
                })
        
        # Поиск в Project Tasks
        proj_params = {}
        if performer_name:
            proj_params["performer_name"] = performer_name
        if task_keywords:
            proj_params["task_contains"] = " ".join(task_keywords)
            
        proj_tasks = query_from_airtable_smart("Project Tasks", proj_params, user_text)
        for record in proj_tasks.get("records", []):
            fields = record.get("fields", {})
            if fields.get("Status") not in ["Done", "Completed"]:
                tasks_to_close.append({
                    "id": record["id"],
                    "table": "Project Tasks", 
                    "task": fields.get("Task", "Без назви"),
                    "status": fields.get("Status", "Unknown"),
                    "performer": get_performer_names_from_record(record, "Project Tasks")
                })
        
        if not tasks_to_close:
            bot.send_message(chat_id, f"""
❌ **ЗАДАЧ ДЛЯ ЗАКРЫТИЯ НЕ НАЙДЕНО**

🔍 **Искал по:**
👤 Исполнитель: {performer_name or 'любой'}
🏷️ Ключевые слова: {', '.join(task_keywords) if task_keywords else 'любые'}

💡 **Попробуйте:**
• Указать конкретное имя: "закрой задачу Вадима"
• Добавить ключевые слова: "закрой видео-задачу"
• Проверить есть ли активные задачи: /mystatus
""", parse_mode="Markdown")
            return
        
        # Показываем найденные задачи для подтверждения
        confirmation_text = f"""
✅ **ПОДТВЕРЖДЕНИЕ ЗАКРЫТИЯ ЗАДАЧ**

🔍 **Найдено {len(tasks_to_close)} задач для закрытия:**

"""
        
        for i, task in enumerate(tasks_to_close[:10], 1):
            table_emoji = "📹" if task["table"] == "Production Tasks" else "📋"
            confirmation_text += f"""**{i}.** {table_emoji} {task['task'][:50]}
   👤 {task['performer']} | 📊 {task['status']}
   
"""
        
        if len(tasks_to_close) > 10:
            confirmation_text += f"... и еще {len(tasks_to_close) - 10} задач\n\n"
        
        confirmation_text += f"""
⚠️ **ВНИМАНИЕ:** Будет закрыто {len(tasks_to_close)} задач!

❓ **Подтвердить закрытие?**
✅ `так` - закрыть все задачи
❌ `ні` - отменить операцию
"""
        
        bot.send_message(chat_id, confirmation_text, parse_mode="Markdown")
        
        # Сохраняем для подтверждения
        PENDING_TABLE_ACTION[user_id] = {
            "action": "close",
            "tasks": tasks_to_close,
            "original_query": user_text
        }
        
    except Exception as e:
        logger.error(f"Error in smart_close_tasks: {e}")
        bot.send_message(chat_id, f"❌ Ошибка при поиске задач: {e}")

def prepare_table_operation_enhanced(operation_type: str, user_id: int, chat_id: int, 
                                    operation_data: Dict[str, Any], user_text: str) -> bool:
    """УЛУЧШЕННАЯ функция: подготовка любой операции с таблицей для подтверждения"""
    
    try:
        # Генерируем описание операции для пользователя
        if operation_type == "create":
            description = format_create_operation_description_enhanced(operation_data)
        elif operation_type == "close":
            description = format_close_operation_description_enhanced(operation_data)
        elif operation_type == "delete":
            description = format_delete_operation_description_enhanced(operation_data)
        elif operation_type == "update":
            description = format_update_operation_description_enhanced(operation_data)
        else:
            description = "Невизначена операція з таблицею"
        
        # Показываем пользователю что будет сделано
        confirmation_text = f"""
🔍 **ПІДТВЕРДЖЕННЯ ОПЕРАЦІЇ З ТАБЛИЦЕЮ**

{description}

❓ **Підтвердити виконання?**
✅ `так` / `yes` - виконати операцію
❌ `ні` / `no` - скасувати

⚠️ Операція буде виконана тільки після підтвердження!
"""

        bot.send_message(chat_id, confirmation_text, parse_mode="Markdown")
        
        # Сохраняем операцию для подтверждения
        with state_lock:
            PENDING_TABLE_ACTION[user_id] = {
                "operation_type": operation_type,
                "operation_data": operation_data,
                "original_request": user_text,
                "timestamp": get_current_time().isoformat()
            }
        
        logger.info(f"Table operation prepared for confirmation: {operation_type} by user {user_id}")
        return True
        
    except Exception as e:
        logger.error(f"Error preparing table operation: {e}")
        bot.send_message(chat_id, f"❌ Помилка підготовки операції: {e}")
        return False

def format_create_operation_description_enhanced(operation_data: Dict[str, Any]) -> str:
    """УЛУЧШЕННОЕ форматирование описания операции создания"""
    fields = operation_data.get("fields", {})
    table = operation_data.get("table", "")
    
    table_emoji = "📹" if table == "Production Tasks" else "📋"
    
    description = f"""
📝 **СТВОРЕННЯ ЗАДАЧІ**

{table_emoji} **Таблиця:** {table}
📋 **Назва:** {fields.get('Task', 'Не вказано')}
📝 **Опис:** {fields.get('Description', 'Не вказано')}
👤 **Виконавець:** {operation_data.get('performer_name', 'Не призначено')}
⏰ **Дедлайн:** {fields.get('Dead Line', 'Не встановлено')}
"""
    
    if table == "Project Tasks" and fields.get("Priority"):
        description += f"🔥 **Пріоритет:** {fields['Priority']}\n"
    
    if table == "Production Tasks" and fields.get("Channel"):
        description += f"📺 **Канал:** {fields['Channel']}\n"
        
    return description

def format_close_operation_description_enhanced(operation_data: Dict[str, Any]) -> str:
    """УЛУЧШЕННОЕ форматирование описания операции закрытия"""
    tasks_to_close = operation_data.get("tasks_to_close", [])
    
    if not tasks_to_close:
        return "❌ **Задачі для закриття не знайдені**"
    
    description = f"""
✅ **ЗАКРИТТЯ ЗАДАЧ**

🔢 **Кількість задач:** {len(tasks_to_close)}

"""
    
    for i, task in enumerate(tasks_to_close[:5], 1):
        table_emoji = "📹" if task["table"] == "Production Tasks" else "📋"
        description += f"""**{i}.** {table_emoji} {task['task_name'][:50]}
   👤 {task['performer_name']} | 📊 {task['status']}

"""
    
    if len(tasks_to_close) > 5:
        description += f"... і ще {len(tasks_to_close) - 5} задач\n"
    
    # НОВОЕ: предупреждение о запросе дополнительных данных
    if operation_data.get("needs_final_data", False):
        description += "\n⚠️ **УВАГА:** Після підтвердження буде запит на Final File Link та Actual Cost!"
    
    return description

def format_delete_operation_description_enhanced(operation_data: Dict[str, Any]) -> str:
    """Форматирование описания операции удаления"""
    tasks_to_delete = operation_data.get("tasks_to_delete", [])
    
    description = f"""
❌ **ВИДАЛЕННЯ ЗАДАЧ**

🔢 **Кількість задач:** {len(tasks_to_delete)}

⚠️ **УВАГА:** Дані будуть видалені НАЗАВЖДИ!

"""
    
    for i, task in enumerate(tasks_to_delete[:5], 1):
        table_emoji = "📹" if task["table"] == "Production Tasks" else "📋"
        description += f"**{i}.** {table_emoji} {task['task_name'][:50]}\n"
    
    if len(tasks_to_delete) > 5:
        description += f"... і ще {len(tasks_to_delete) - 5} задач\n"
    
    return description

def format_update_operation_description_enhanced(operation_data: Dict[str, Any]) -> str:
    """Форматирование описания операции обновления"""
    return "🔄 **ОНОВЛЕННЯ ЗАДАЧ**\n\nБудуть внесені зміни в існуючі записи."

def execute_confirmed_table_operation_enhanced(user_id: int, chat_id: int) -> None:
    """УЛУЧШЕННАЯ функция: выполнение подтвержденной операции с таблицей"""
    
    if user_id not in PENDING_TABLE_ACTION:
        bot.send_message(chat_id, "❌ Немає операції для виконання")
        return
    
    operation_info = PENDING_TABLE_ACTION.pop(user_id)
    operation_type = operation_info["operation_type"]
    operation_data = operation_info["operation_data"]
    
    try:
        if operation_type == "create":
            execute_create_operation_enhanced(operation_data, chat_id)
        elif operation_type == "close":
            execute_close_operation_enhanced(operation_data, chat_id, user_id)
        elif operation_type == "delete":
            execute_delete_operation_enhanced(operation_data, chat_id)
        elif operation_type == "update":
            execute_update_operation_enhanced(operation_data, chat_id)
        
        # УЛУЧШЕНО: Сохраняем в память что операция выполнена с деталями
        save_chat_memory(
            chat_id, user_id, operation_info["original_request"],
            f"Выполнена операция {operation_type}",
            "",
            operation_type,
            operation_data.get("table", ""),
            operation_data.get("performer_name", ""),
            ""
        )
        
    except Exception as e:
        logger.error(f"Error executing table operation: {e}")
        bot.send_message(chat_id, f"❌ Помилка виконання операції: {e}")
    """УМНОЕ извлечение имени исполнителя из текста с AI помощью"""
    try:
        # Простой маппинг коротких имен
        name_mapping = {
            "назар": "Назар Ушаков",
            "вадим": "Вадим Кожан",
            "славик": "Славік Зверянський", 
            "славік": "Славік Зверянський",
            "виталий": "Віталій Югов",
            "виталій": "Віталій Югов",
            "артур": "Артур Овчаров",
            "саша": "Сашко Правдивий",
            "сашко": "Сашко Правдивий",
            "алина": "Аліна Гомонова",
            "аліна": "Аліна Гомонова",
            "андрей": "Андрій Бугайов",
            "андрій": "Андрій Бугайов",
            "ян": "Ян Борисов"
        }
        
        text_lower = text.lower()
        
        # Ищем прямые упоминания
        for short_name, full_name in name_mapping.items():
            if short_name in text_lower:
                return full_name
        
        # Пробуем через AI анализ
        claude = Anthropic(api_key=ANTHROPIC_API_KEY)
        response = claude.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=100,
            messages=[{
                "role": "user",
                "content": f"""
Извлеки имя исполнителя из текста: "{text}"

Возможные имена: {', '.join(name_mapping.values())}

Если имя найдено - верни ТОЧНОЕ имя из списка.
Если не найдено - верни "НЕТ".

Ответ:"""
            }]
        )
        
        ai_result = response.content[0].text.strip()
        if ai_result != "НЕТ" and ai_result in name_mapping.values():
            return ai_result
            
        return None
        
    except Exception as e:
        logger.error(f"Error extracting performer: {e}")
        return None

def save_chat_memory_enhanced(chat_id: int, user_id: int, message_text: str, context_summary: str, 
                            task_created: str, action_performed: str = "", table_affected: str = "",
                            performer_mentioned: str = "", task_keywords: str = ""):
    """УЛУЧШЕННОЕ сохранение пам'яті чату с расширенным контекстом"""
    try:
        conn = sqlite3.connect('tasker_bot.db')
        cursor = conn.cursor()
        
        # Проверяем наличие новых колонок и добавляем если нужно
        cursor.execute("PRAGMA table_info(chat_memory)")
        columns = [column[1] for column in cursor.fetchall()]
        
        if 'action_performed' not in columns:
            cursor.execute('ALTER TABLE chat_memory ADD COLUMN action_performed TEXT DEFAULT ""')
        if 'table_affected' not in columns:
            cursor.execute('ALTER TABLE chat_memory ADD COLUMN table_affected TEXT DEFAULT ""')
        if 'performer_mentioned' not in columns:
            cursor.execute('ALTER TABLE chat_memory ADD COLUMN performer_mentioned TEXT DEFAULT ""')
        if 'task_keywords' not in columns:
            cursor.execute('ALTER TABLE chat_memory ADD COLUMN task_keywords TEXT DEFAULT ""')
        
        current_time = get_current_time().isoformat()
        
        cursor.execute('''
            INSERT INTO chat_memory 
            (chat_id, user_id, timestamp, message_text, context_summary, task_created,
             action_performed, table_affected, performer_mentioned, task_keywords)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (chat_id, user_id, current_time, message_text, context_summary, task_created,
              action_performed, table_affected, performer_mentioned, task_keywords))
        
        conn.commit()
        conn.close()
        
        logger.info(f"Enhanced chat memory saved: action={action_performed}, table={table_affected}, performer={performer_mentioned}")
        
        # Очищаем старые записи (оставляем только последние 50)
        cleanup_old_chat_memory(chat_id)
        
    except Exception as e:
        logger.error(f"Error saving enhanced chat memory: {e}")

def get_chat_memory_enhanced(chat_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    """УЛУЧШЕННОЕ получение памяти чата с расширенным контекстом"""
    try:
        conn = sqlite3.connect('tasker_bot.db')
        cursor = conn.cursor()
        
        # Сначала проверяем какие колонки есть
        cursor.execute("PRAGMA table_info(chat_memory)")
        columns = [column[1] for column in cursor.fetchall()]
        
        # Строим запрос в зависимости от доступных колонок
        base_columns = ['message_text', 'context_summary', 'task_created', 'timestamp']
        extra_columns = []
        
        if 'action_performed' in columns:
            extra_columns.append('action_performed')
        if 'table_affected' in columns:
            extra_columns.append('table_affected')
        if 'performer_mentioned' in columns:
            extra_columns.append('performer_mentioned')
        if 'task_keywords' in columns:
            extra_columns.append('task_keywords')
        
        all_columns = base_columns + extra_columns
        columns_str = ', '.join(all_columns)
        
        cursor.execute(f'''
            SELECT {columns_str}
            FROM chat_memory 
            WHERE chat_id = ? 
            ORDER BY timestamp DESC 
            LIMIT ?
        ''', (chat_id, limit))
        
        rows = cursor.fetchall()
        conn.close()
        
        memory = []
        for row in rows:
            mem_dict = {
                "message_text": row[0] or "",
                "context": row[1] or "",
                "task": row[2] or "",
                "timestamp": row[3] or ""
            }
            
            # Добавляем дополнительные поля если они есть
            idx = 4
            if 'action_performed' in columns and idx < len(row):
                mem_dict["action"] = row[idx] or ""
                idx += 1
            if 'table_affected' in columns and idx < len(row):
                mem_dict["table"] = row[idx] or ""
                idx += 1
            if 'performer_mentioned' in columns and idx < len(row):
                mem_dict["performer"] = row[idx] or ""
                idx += 1
            if 'task_keywords' in columns and idx < len(row):
                mem_dict["keywords"] = row[idx] or ""
                idx += 1
            
            memory.append(mem_dict)
        
        return list(reversed(memory))  # От старых к новым
        
    except Exception as e:
        logger.error(f"Error getting enhanced chat memory: {e}")
        # Fallback к старой функции
        return get_chat_memory(chat_id, limit)

def cleanup_old_chat_memory(chat_id: int, keep_last: int = 50):
    """Очистка старых записей памяти чата"""
    try:
        conn = sqlite3.connect('tasker_bot.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            DELETE FROM chat_memory 
            WHERE chat_id = ? AND id NOT IN (
                SELECT id FROM chat_memory 
                WHERE chat_id = ? 
                ORDER BY timestamp DESC 
                LIMIT ?
            )
        ''', (chat_id, chat_id, keep_last))
        
        deleted_count = cursor.rowcount
        conn.commit()
        conn.close()
        
        if deleted_count > 0:
            logger.info(f"Cleaned up {deleted_count} old chat memory records for chat {chat_id}")
            
    except Exception as e:
        logger.error(f"Error cleaning up chat memory: {e}")

# Переопределяем старую функцию для совместимости
def save_chat_memory(chat_id: int, user_id: int, message_text: str, context_summary: str, 
                    task_created: str, action_performed: str = "", table_affected: str = "",
                    performer_mentioned: str = "", task_keywords: str = ""):
    """Обертка для обратной совместимости"""
    save_chat_memory_enhanced(chat_id, user_id, message_text, context_summary, task_created,
                             action_performed, table_affected, performer_mentioned, task_keywords)

def get_chat_memory(chat_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    """Обертка для обратной совместимости"""
    return get_chat_memory_enhanced(chat_id, limit)
    """Извлекает ключевые слова для поиска задач"""
    keywords = []
    text_lower = text.lower()
    
    # Ключевые слова для типов задач
    if any(word in text_lower for word in ["видео", "video"]):
        keywords.append("видео")
    if any(word in text_lower for word in ["таскер", "tasker", "бот", "bot"]):
        keywords.append("таскер")
    if any(word in text_lower for word in ["сайт", "website", "веб"]):
        keywords.append("сайт")
    if any(word in text_lower for word in ["дизайн", "design"]):
        keywords.append("дизайн")
    if any(word in text_lower for word in ["код", "code", "розробка", "development"]):
        keywords.append("код")
    
    return keywords

def get_performer_names_from_record(record: Dict[str, Any], table: str) -> str:
    """Получает имена исполнителей из записи"""
    try:
        fields = record.get("fields", {})
        performer_ids = fields.get("Performer", [])
        
        if not performer_ids:
            return "Не назначен"
        
        # И для Production, и для Project Tasks - это multipleRecordLinks
        people = load_people()
        performer_names = []
        
        for performer_id in performer_ids:
            for person in people:
                if person.get("id") == performer_id:
                    performer_names.append(person.get("Name", "Неизвестен"))
                    break
        
        return ", ".join(performer_names) if performer_names else "Не найден"
        
    except Exception as e:
        logger.error(f"Error getting performer names: {e}")
        return "Ошибка"
    """ВИПРАВЛЕНА функція закриття/видалення задач з покращеною обробкою помилок"""
    try:
        # Будуємо правильний фільтр
        if isinstance(filters, dict):
            filter_formula = filters.get("filter_formula")
            if not filter_formula:
                # Спробуємо побудувати з інших полів
                task_contains = filters.get("task_contains")
                if task_contains:
                    safe = str(task_contains).replace('"', '\\"')
                    filter_formula = f'FIND("{safe}", {{Task}}) > 0'
        else:
            filter_formula = None
        
        data = airtable_query(table, max_records=10, filter_formula=filter_formula)
        recs = data.get("records", [])
        if not recs:
            return "❌ Не знайшов жодної задачі за такими фільтрами.", None
        
        rec = recs[0]
        rec_id = rec["id"]
        current_status = rec.get("fields", {}).get("Status", "")
        task_name = rec.get("fields", {}).get("Task", "Невідома задача")
        
        if action == "close":
            # Просто закриваємо задачу статусом "Done" який точно існує
            url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table)}/{rec_id}"
            payload = {"fields": {"Status": "Done"}}
            resp = requests.patch(url, headers=airtable_headers(), json=payload, timeout=30)
            if resp.status_code not in (200, 201):
                error_text = resp.text
                logger.error(f"Close task error {resp.status_code}: {error_text}")
                return f"❌ Помилка при закритті задачі ({resp.status_code}): {error_text[:200]}", None
            
            return f"✅ Задача «{task_name}» позначена як виконана.", resp.json()
        
        if action == "delete":
            url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table)}/{rec_id}"
            resp = requests.delete(url, headers=airtable_headers(json_mode=False), timeout=30)
            if resp.status_code not in (200, 204):
                error_text = resp.text
                logger.error(f"Delete task error {resp.status_code}: {error_text}")
                return f"❌ Помилка при видаленні ({resp.status_code}): {error_text[:200]}", None
            return f"🗑 Задача «{task_name}» видалена.", None
            
        if action == "review":
            # Використовуємо "In Progress" замість неіснуючого "Review"
            url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table)}/{rec_id}"
            payload = {"fields": {"Status": "In Progress"}}
            resp = requests.patch(url, headers=airtable_headers(), json=payload, timeout=30)
            if resp.status_code not in (200, 201):
                logger.error(f"Review task error: {resp.text}")
                return f"❌ Помилка при відправці на перевірку: {resp.text}", None
            
            return f"📝 Задача «{task_name}» відправлена на перевірку (змінено статус на In Progress).", resp.json()
            
    except Exception as e:
        logger.error(f"Error in close_or_delete_task: {e}")
        return f"❌ Помилка: {str(e)}", None
    
    return "❌ Невідома дія.", None

def notify_managers_review(task_fields: Dict[str, Any]):
    """Сповіщення менеджерів про готовність до перевірки"""
    try:
        task_name = task_fields.get("Task", "Задача")
        performer = task_fields.get("Performer", "Невідомий")
        
        conn = sqlite3.connect('tasker_bot.db')
        cursor = conn.cursor()
        cursor.execute('SELECT DISTINCT user_id FROM chat_memory')
        all_users = cursor.fetchall()
        conn.close()
        
        message = (
            f"🔍 *Задача готова до перевірки!*\n\n"
            f"📋 {task_name}\n"
            f"👤 Виконавець: {performer}\n\n"
            f"Для підтвердження: \"підтвердити {task_name}\""
        )
        
        for (user_id,) in all_users:
            if get_user_role(user_id) in (ROLE_ADMIN, ROLE_MANAGER):
                try:
                    bot.send_message(user_id, message, parse_mode="Markdown")
                except:
                    pass
                    
    except Exception as e:
        logger.error(f"Error notifying managers: {e}")

def process_task_closure_with_required_fields(message: telebot.types.Message, task_name: str):
    """Обробка закриття задачі з обов'язковими полями"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    # Знаходимо задачу
    task_found = None
    source_table = ""
    
    for table in [TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS]:
        try:
            tasks = find_tasks_by_name(table, task_name, max_records=1)
            if tasks:
                task_found = tasks[0]
                source_table = table
                break
        except:
            continue
    
    if not task_found:
        bot.send_message(chat_id, f"❌ Не знайшов задачу: {task_name}")
        return
    
    # Перевіряємо статус
    current_status = task_found.get("fields", {}).get("Status", "")
    
    if current_status == "Done":
        bot.send_message(chat_id, "✅ Задача вже закрита!")
        return
    
    # Якщо Review статус - підтверджуємо (для менеджерів)
    if current_status == "Review":
        user_role = get_user_role(user_id)
        if user_role not in (ROLE_ADMIN, ROLE_MANAGER):
            bot.send_message(chat_id, "⛔ Тільки менеджери можуть підтверджувати закриття!")
            return
        
        # Просто підтверджуємо закриття
        try:
            filters = {"filter_formula": f'{{Task}} = "{task_name}"'}
            message, _ = close_or_delete_task("close", source_table, filters)
            bot.send_message(chat_id, message)
        except Exception as e:
            bot.send_message(chat_id, f"❌ Помилка: {e}")
        return
    
    # Для виконавців - запитуємо обов'язкові поля
    bot.send_message(
        chat_id,
        f"📝 Закриваю задачу: *{task_name}*\n\n"
        f"Для закриття потрібно надати:\n"
        f"• **Final File Link** (посилання на готовий результат)\n"
        f"• **Cost** (вартість роботи, 0 для штатних)\n\n"
        f"Формат: `final_link: https://... cost: 150`\n"
        f"Або: `final_link: https://... cost: 0`",
        parse_mode="Markdown"
    )
    
    # Зберігаємо стан очікування
    PENDING_TASK_CLOSURE[user_id] = {
        "task_name": task_name,
        "table": source_table,
        "task_data": task_found
    }

def handle_duplicate_choice(message: telebot.types.Message, text: str) -> bool:
    """Обробка вибору при дублікаті задачі"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_DUPLICATE_HANDLING:
        return False
    
    duplicate_data = PENDING_DUPLICATE_HANDLING.get(user_id)
    if not duplicate_data:
        return False
    
    plan = duplicate_data["plan"]
    performer = duplicate_data["performer"]
    table = duplicate_data["table"]
    original_task_name = duplicate_data["original_task_name"]
    fields = plan.get("fields", {})
    
    response = text.lower().strip()
    
    # Якщо очікуємо нову назву
    if duplicate_data.get("waiting_for_new_name"):
        new_name = text.strip()
        if new_name:
            fields["Task"] = new_name
            plan["fields"] = fields
            # Перевіряємо чи нова назва теж не дублікат
            if check_task_duplicate(table, new_name):
                bot.send_message(
                    chat_id,
                    f"⚠️ Задача з назвою '{new_name}' теж існує!\n\n"
                    f"Спробуй іншу назву або напиши `створити` щоб створити з тією ж назвою."
                )
                PENDING_DUPLICATE_HANDLING[user_id] = {
                    **duplicate_data,
                    "waiting_for_new_name": False,
                    "original_task_name": new_name
                }
                return True
            else:
                # Створюємо з новою назвою
                PENDING_DUPLICATE_HANDLING.pop(user_id)
                try:
                    create_task_without_duplicate_check(message, plan, performer, table)
                except Exception as e:
                    logger.error(f"Error creating task with new name: {e}")
                    bot.send_message(chat_id, f"❌ Помилка створення: {str(e)}")
                return True
        else:
            bot.send_message(chat_id, "❌ Назва не може бути порожньою. Спробуй ще раз.")
            return True
    
    # Обробка вибору
    if response in ["1", "перейменувати", "rename", "інша назва"]:
        # Питаємо нову назву
        bot.send_message(
            chat_id,
            f"📝 **Введи нову назву для задачі:**\n\n"
            f"Поточна: `{original_task_name}`",
            parse_mode="Markdown"
        )
        PENDING_DUPLICATE_HANDLING[user_id] = {
            **duplicate_data,
            "waiting_for_new_name": True
        }
        return True
    
    elif response in ["2", "створити", "create", "так", "yes", "да"]:
        # Створюємо з тією ж назвою (пропускаємо перевірку дублікатів)
        PENDING_DUPLICATE_HANDLING.pop(user_id)
        fields["Task"] = original_task_name
        plan["fields"] = fields
        # Викликаємо створення без перевірки дублікатів
        try:
            create_task_without_duplicate_check(message, plan, performer, table)
        except Exception as e:
            logger.error(f"Error creating duplicate task: {e}")
            bot.send_message(chat_id, f"❌ Помилка створення: {str(e)}")
        return True
    
    elif response in ["3", "скасувати", "cancel", "ні", "no", "нет"]:
        PENDING_DUPLICATE_HANDLING.pop(user_id)
        bot.send_message(chat_id, "❌ Створення задачі скасовано.")
        return True
    
    # Неправильна відповідь
    bot.send_message(
        chat_id,
        "❓ Відповідь:\n"
        "• `1` або `перейменувати` - створити з іншою назвою\n"
        "• `2` або `створити` - створити з тією ж назвою\n"
        "• `3` або `скасувати` - не створювати"
    )
    return True

def create_task_without_duplicate_check(message: telebot.types.Message, plan: Dict[str, Any], performer: Optional[Dict[str, Any]], table: str):
    """Створює задачу без перевірки дублікатів"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    fields = plan.get("fields", {})
    
    bot.send_message(chat_id, f"📝 Створюю задачу в *{table}*...", parse_mode="Markdown")
    
    # Використовуємо ту ж логіку що і в create_confirmed_task_old_way, але без перевірки дублікатів
    clean_fields = {}
    
    # Task
    if fields.get("Task"):
        task_name = str(fields["Task"])
        analyzed_task = analyze_task_from_templates(task_name)
        clean_fields["Task"] = analyzed_task.get("enhanced_name", task_name)
    else:
        clean_fields["Task"] = "Нова задача"
    
    # Description
    if fields.get("Description"):
        clean_fields["Description"] = str(fields["Description"])
    
    # Обробка по таблицях (така ж як в create_confirmed_task_old_way)
    if table == "Production Tasks":
        clean_fields["Status"] = "To Do"
        if performer and performer.get("id"):
            clean_fields["Performer"] = [performer["id"]]
        task_type_id = determine_production_task_type(clean_fields["Task"])
        if task_type_id and isinstance(task_type_id, str) and task_type_id.startswith("rec"):
            clean_fields["Type of Task"] = [task_type_id]
        channel = determine_production_channel(clean_fields["Task"])
        if channel:
            clean_fields["Channel"] = channel
        if fields.get("Dead Line"):
            clean_fields["Dead Line"] = convert_date_to_us_format(fields["Dead Line"])
    elif table == "Project Tasks":
        clean_fields["Status"] = "To Do"
        # Performer - отримуємо з Airtable
        if performer:
            performer_name = performer.get("Name", "")
            try:
                sample_data = airtable_query(table, max_records=10)
                existing_performers = set()
                for record in sample_data.get("records", []):
                    perf_field = record.get("fields", {}).get("Performer", [])
                    if isinstance(perf_field, list):
                        for p in perf_field:
                            if isinstance(p, str):
                                existing_performers.add(p)
                
                if existing_performers:
                    name_lower = performer_name.lower()
                    matched = None
                    for existing_name in existing_performers:
                        if name_lower in existing_name.lower() or existing_name.lower() in name_lower:
                            matched = existing_name
                            break
                    if matched:
                        clean_fields["Performer"] = [matched]
            except:
                pass
        
        priority = fields.get("Priority", "Normal")
        if priority == "High":
            clean_fields["Priority"] = "Hight"
        elif priority in ["Urgent", "Hight", "Normal"]:
            clean_fields["Priority"] = priority
        else:
            clean_fields["Priority"] = "Normal"
        
        task_type = fields.get("Type of Task", "Project Task")
        if task_type in ["Project Task", "Personal Task"]:
            clean_fields["Type of Task"] = task_type
        else:
            clean_fields["Type of Task"] = "Project Task"
        
        milestone = determine_milestone_from_task(clean_fields["Task"])
        if milestone:
            clean_fields["Part of Milestone"] = milestone
    
    # Створюємо задачу
    created = airtable_create(table, clean_fields)
    record_id = created.get("id")
    
    # Зберігаємо в історію
    if clean_fields.get("Task") and record_id:
        save_task_record_with_user(clean_fields["Task"], table, chat_id, record_id, user_id)
        save_chat_memory(chat_id, user_id, "", "", f"Створена задача: {clean_fields['Task']}")
    
    # Показуємо успіх
    table_emoji = "📹" if table == "Production Tasks" else "📋"
    created_fields = created.get("fields", {})
    
    summary_lines = [
        f"✅ **ЗАДАЧА УСПІШНО СТВОРЕНА!** {table_emoji}",
        "",
        f"📋 **{created_fields.get('Task', clean_fields.get('Task', 'Задача'))}**"
    ]
    
    if clean_fields.get("Description"):
        desc = clean_fields["Description"][:50] + "..." if len(clean_fields["Description"]) > 50 else clean_fields["Description"]
        summary_lines.append(f"📝 {desc}")
    
    summary_lines.append(f"👤 **Виконавець:** {performer['Name'] if performer else 'Не призначено'}")
    summary_lines.append(f"📊 **Статус:** To Do")
    
    if clean_fields.get("Dead Line"):
        summary_lines.append(f"⏰ **Дедлайн:** {clean_fields['Dead Line']}")
    
    bot.send_message(chat_id, "\n".join(summary_lines), parse_mode="Markdown")
    
    # Сповіщення виконавцю
    if performer:
        user = message.from_user
        creator_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or f"@{user.username}" or "менеджера"
        send_task_notification_to_performer(performer, creator_name, table, fields)

def format_table_action_preview(table: str, filters: Dict[str, Any]) -> str:
    preview_filters = dict(filters or {})
    if "max_records" not in preview_filters:
        preview_filters["max_records"] = 1
    data = query_from_airtable(table, preview_filters)
    return format_records_short(table, data, limit=1)

def request_table_action_confirmation(message: telebot.types.Message, action: str, table: str, filters: Dict[str, Any]):
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if not table:
        bot.send_message(chat_id, "❌ Не вдалося визначити таблицю для цієї дії.")
        return
    
    filters_copy = copy.deepcopy(filters) if isinstance(filters, dict) else {}
    
    preview_text = ""
    try:
        preview_text = format_table_action_preview(table, filters_copy)
    except Exception as e:
        logger.error(f"Error previewing table action: {e}")
        preview_text = "Не вдалося отримати попередній перегляд запису."
    
    PENDING_TABLE_ACTION[user_id] = {
        "chat_id": chat_id,
        "action": action,
        "table": table,
        "filters": filters_copy
    }
    
    action_label = {"close": "закриття", "delete": "видалення"}.get(action, "дії")
    message_lines = [
        f"⚠️ **Підтверди {action_label} задачі**",
        "",
        preview_text,
        "",
        "✅ Напиши `так` щоб підтвердити",
        "❌ Напиши `ні` щоб скасувати"
    ]
    bot.send_message(chat_id, "\n".join(message_lines), parse_mode="Markdown")

def handle_table_action_confirmation(message: telebot.types.Message, text: str) -> bool:
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TABLE_ACTION:
        return False
    
    state = PENDING_TABLE_ACTION[user_id]
    response = text.lower().strip()
    
    if response in ["так", "yes", "да", "y", "ok", "підтверджую"]:
        PENDING_TABLE_ACTION.pop(user_id, None)
        action = state["action"]
        table = state["table"]
        filters = state["filters"]
        try:
            if action in ("close", "delete"):
                msg, _ = close_or_delete_task(action, table, filters)
                bot.send_message(chat_id, msg)
            else:
                bot.send_message(chat_id, "❌ Невідома дія для підтвердження.")
        except Exception as e:
            logger.error(f"Error executing table action: {e}")
            bot.send_message(chat_id, f"❌ Помилка виконання: {e}")
        return True
    
    if response in ["ні", "no", "нет", "n", "скасувати", "cancel"]:
        PENDING_TABLE_ACTION.pop(user_id, None)
        bot.send_message(chat_id, "ℹ️ Дію скасовано.")
        return True
    
    bot.send_message(chat_id, "❓ Напиши `так` щоб підтвердити або `ні` щоб скасувати.")
    return True

def handle_task_closure_input(message: telebot.types.Message, text: str):
    """Обробка введення даних для закриття"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TASK_CLOSURE:
        return False
    
    closure_data = PENDING_TASK_CLOSURE.pop(user_id)
    task_name = closure_data["task_name"]
    table = closure_data["table"]
    
    # Парсимо введені дані
    final_link = ""
    cost = ""
    
    lines = text.split("\n")
    for line in lines:
        line = line.strip()
        if line.startswith("final_link:"):
            final_link = line.replace("final_link:", "").strip()
        elif line.startswith("cost:"):
            cost = line.replace("cost:", "").strip()
    
    # Валідація
    if not final_link or not cost.isdigit():
        bot.send_message(
            chat_id,
            "❌ Невірний формат!\n\n"
            "Правильний формат:\n"
            "`final_link: https://drive.google.com/...`\n"
            "`cost: 150`",
            parse_mode="Markdown"
        )
        # Повертаємо стан
        PENDING_TASK_CLOSURE[user_id] = closure_data
        return True
    
    # Оновлюємо задачу з новими полями
    try:
        update_fields = {
            "Status": "Review",
            "Final File Link": final_link,
            "Actual Cost": int(cost)
        }
        
        # Знаходимо та оновлюємо запис
        tasks = find_tasks_by_name(table, task_name, max_records=1)
        if tasks:
            task_id = tasks[0]["id"]
            url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table)}/{task_id}"
            resp = requests.patch(url, headers=airtable_headers(), json={"fields": update_fields}, timeout=30)
            
            if resp.status_code in (200, 201):
                bot.send_message(
                    chat_id,
                    f"✅ Задачу *{task_name}* відправлено на перевірку!\n\n"
                    f"📎 Файл: {final_link}\n"
                    f"💰 Вартість: {cost} грн\n\n"
                    f"Очікуй підтвердження від менеджера.",
                    parse_mode="Markdown"
                )
                
                # Сповіщаємо менеджерів
                notify_managers_review_with_details(tasks[0].get("fields", {}), final_link, cost)
            else:
                bot.send_message(chat_id, f"❌ Помилка оновлення: {resp.text}")
        else:
            bot.send_message(chat_id, "❌ Не вдалося знайти задачу")
            
    except Exception as e:
        logger.error(f"Error closing task: {e}")
        bot.send_message(chat_id, f"❌ Помилка: {e}")
    
    return True

def notify_managers_review_with_details(task_fields: Dict[str, Any], final_link: str, cost: str):
    """Сповіщення менеджерів з деталями"""
    try:
        task_name = task_fields.get("Task", "Задача")
        performer = task_fields.get("Performer", "Невідомий")
        
        conn = sqlite3.connect('tasker_bot.db')
        cursor = conn.cursor()
        cursor.execute('SELECT DISTINCT user_id FROM chat_memory')
        all_users = cursor.fetchall()
        conn.close()
        
        message = (
            f"🔍 **Задача готова до перевірки!**\n\n"
            f"📋 {task_name}\n"
            f"👤 Виконавець: {performer}\n"
            f"📎 Файл: {final_link}\n"
            f"💰 Вартість: {cost} грн\n\n"
            f"Для підтвердження: `підтвердити {task_name}`"
        )
        
        for (user_id,) in all_users:
            if get_user_role(user_id) in (ROLE_ADMIN, ROLE_MANAGER):
                try:
                    bot.send_message(user_id, message, parse_mode="Markdown")
                except:
                    pass
                    
    except Exception as e:
        logger.error(f"Error notifying managers: {e}")

# ============================================
# СПОВІЩЕННЯ ВИКОНАВЦЮ
# ============================================

def send_task_notification_to_performer(performer: Dict[str, Any], creator_mention: str, table: str, fields: Dict[str, Any]) -> None:
    tg_id_str = performer.get("Telegram ID") or ""
    if not tg_id_str:
        return
    try:
        tg_id = int(tg_id_str)
    except ValueError:
        logger.warning("Невалідний Telegram ID у People: %s", tg_id_str)
        return
    
    task = fields.get("Task") or "Без назви"
    desc = fields.get("Description") or ""
    deadline = fields.get("Dead Line") or fields.get("End Date") or ""
    
    summary_lines = [
        f"🆕 Нова задача для тебе від {creator_mention}",
        f"📋 *{task}*",
    ]
    if desc:
        summary_lines.append(f"📝 Опис: {desc}")
    if deadline:
        summary_lines.append(f"⏰ Дедлайн: {deadline}")
    summary_lines.append("")
    summary_lines.append("Якщо щось не ок або незrozуміло — напиши менеджеру.")
    
    try:
        bot.send_message(tg_id, "\n".join(summary_lines), parse_mode="Markdown")
    except Exception as e:
        logger.exception("Не вдалося надіслати сповіщення виконавцю: %s", e)

# ============================================
# TELEGRAM ОБРОБНИКИ
# ============================================

@bot.message_handler(commands=["start"])
def handle_start(message: telebot.types.Message):
    user_id = message.from_user.id
    user_role = get_user_role(user_id)
    
    role_info = {
        ROLE_ADMIN: ("👑", "Адміністратор", "повний доступ"),
        ROLE_MANAGER: ("🎯", "Менеджер", "управління задачами"),
        ROLE_PERFORMER: ("⚡", "Виконавець", "створення задач собі"),
        ROLE_VIEWER: ("👀", "Спостерігач", "перегляд задач")
    }
    
    emoji, role_name, role_desc = role_info.get(user_role, ("❓", "Невизначена", "обмежений доступ"))
    
    base_text = [
        f"🤖 Таскер бот готовий!",
        "",
        f"{emoji} *Роль*: {role_name}",
        f"📝 {role_desc}",
        "",
        "📋 *Приклади*:",
    ]
    
    if user_role in (ROLE_ADMIN, ROLE_MANAGER):
        base_text.extend([
            "• «Створи задачу виконавцю до завтра»",
            "• «Покажи задачі в роботі»",
            "• «Нагадай завтра о 14:00»",
        ])
        
        if user_role == ROLE_ADMIN:
            base_text.extend([
                "",
                "👑 *Адмін*:",
                "• /admin - панель",
                "• /users - користувачі",
                "• /stats - статистика",
            ])
    
    elif user_role == ROLE_PERFORMER:
        base_text.extend([
            "• «Створи мені задачу»",
            "• «Покажи мої задачі»",
            "• «Нагадай через годину»",
        ])
    
    base_text.extend([
        "",
        f"📅 {get_current_time().strftime('%Y-%m-%d %H:%M')}"
    ])
    
    bot.send_message(message.chat.id, "\n".join(base_text), parse_mode="Markdown")

@bot.message_handler(commands=["memory"])
def handle_memory(message: telebot.types.Message):
    """Показати пам'ять чату"""
    chat_id = message.chat.id
    memory = get_chat_memory(chat_id, limit=10)
    
    if not memory:
        bot.send_message(chat_id, "🧠 Пам'ять чату порожня.")
        return
    
    lines = ["🧠 *Пам'ять чату* (останні 10 записів):\n"]
    for i, mem in enumerate(memory, 1):
        if mem["task"]:
            lines.append(f"{i}. 📋 Задача: {mem['task']}")
        elif mem["context"]:
            lines.append(f"{i}. 💭 {mem['context']}")
        else:
            lines.append(f"{i}. 💬 {mem['message'][:50]}...")
    
    bot.send_message(chat_id, "\n".join(lines), parse_mode="Markdown")

@bot.message_handler(commands=["reminders"])
def handle_reminders(message: telebot.types.Message):
    """Показати активні нагадування"""
    chat_id = message.chat.id
    
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT remind_at, message FROM reminders 
        WHERE chat_id = ? AND is_sent = FALSE
        ORDER BY remind_at
    ''', (chat_id,))
    
    results = cursor.fetchall()
    conn.close()
    
    if not results:
        bot.send_message(chat_id, "⏰ Активних нагадувань немає.")
        return
    
    lines = ["⏰ *Активні нагадування*:\n"]
    for remind_at, msg in results:
        remind_time = datetime.fromisoformat(remind_at).strftime('%Y-%m-%d %H:%M')
        lines.append(f"• {remind_time}: {msg}")
    
    bot.send_message(chat_id, "\n".join(lines), parse_mode="Markdown")

# ============================================
# КОМАНДЫ УПРАВЛЕНИЯ (УЛУЧШЕНЫ)
# ============================================

@bot.message_handler(commands=["close3"])
def handle_close3_hard_reset(message: telebot.types.Message):
    """НОВАЯ КОМАНДА: Жесткий сброс ВСЕХ состояний"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    cleared_count = 0
    cleared_types = []
    
    # Очищаем ВСЕ глобальные состояния пользователя
    if user_id in PENDING_TASK_CONFIRMATION:
        PENDING_TASK_CONFIRMATION.pop(user_id)
        cleared_count += 1
        cleared_types.append("подтверждение задачи")
        
    if user_id in PENDING_TASK_EDIT:
        PENDING_TASK_EDIT.pop(user_id)
        cleared_count += 1
        cleared_types.append("редактирование задачи")
        
    if user_id in PENDING_TABLE_ACTION:
        PENDING_TABLE_ACTION.pop(user_id)
        cleared_count += 1
        cleared_types.append("операция с таблицей")
        
    if user_id in PENDING_DUPLICATE_HANDLING:
        PENDING_DUPLICATE_HANDLING.pop(user_id)
        cleared_count += 1
        cleared_types.append("обработка дубликатов")
        
    if user_id in PENDING_PERFORMER:
        PENDING_PERFORMER.pop(user_id)
        cleared_count += 1
        cleared_types.append("выбор исполнителя")
        
    if user_id in PENDING_TASK_CLOSURE:
        PENDING_TASK_CLOSURE.pop(user_id)
        cleared_count += 1
        cleared_types.append("закрытие задачи")
        
    if user_id in PENDING_NAME_CHOICE:
        PENDING_NAME_CHOICE.pop(user_id)
        cleared_count += 1
        cleared_types.append("выбор имени")
        
    if user_id in PENDING_TASK_CREATION:
        PENDING_TASK_CREATION.pop(user_id)
        cleared_count += 1
        cleared_types.append("создание задачи")

    if cleared_count > 0:
        types_text = ", ".join(cleared_types)
        bot.send_message(chat_id, f"""
🛑 **ЖЕСТКИЙ СБРОС ВЫПОЛНЕН**

🔥 **Очищено {cleared_count} состояний:**
{types_text}

✅ **ВСЕ процессы принудительно завершены**
💬 **Готов к работе с чистого листа!**

Теперь можете начать любую новую операцию.
""", parse_mode="Markdown")
    else:
        bot.send_message(chat_id, """
ℹ️ **НЕТ АКТИВНЫХ СОСТОЯНИЙ**

🔄 Все процессы уже завершены
💬 Готов к новым командам!
""", parse_mode="Markdown")
    
    logger.info(f"Hard reset /close3 executed for user {user_id}: cleared {cleared_count} states")

@bot.message_handler(commands=["close"])
def handle_close_command(message: telebot.types.Message):
    """Скинути всі активні стани користувача"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if clear_user_state(user_id):
        bot.send_message(chat_id, "✅ Поточний процес зупинено. Можна почати новий запит.")
        logger.info(f"User {user_id} cancelled active state via /close")
    else:
        bot.send_message(chat_id, "ℹ️ Немає активних процесів для скасування.")

# ============================================
# ПОКРАЩЕНА АДМІН ПАНЕЛЬ
# ============================================

@bot.message_handler(commands=["admin"])
def handle_admin_panel(message: telebot.types.Message):
    """Головна адмін панель"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено. Тільки для адміністраторів.")
        return
    
    admin_menu = [
        "🔧 АДМІН ПАНЕЛЬ",
        "",
        "👥 Управління користувачами:",
        "/users - список всіх користувачів",
        "/roles - поточні ролі", 
        "/set_role <id> <role> - встановити роль",
        "/user_info <id> - інформація про користувача",
        "/ban_user <id> - заблокувати користувача",
        "/unban_user <id> - розблокувати",
        "/reset_user <id> - скинути дані користувача",
        "/promote <id> - підвищити до менеджера",
        "/demote <id> - знизити до виконавця",
        "",
        "📊 Аналітика:",
        "/stats - статистика бота",
        "/tasks_stats - статистика задач",
        "/active_users - активні користувачі",
        "",
        "🗄️ База даних:",
        "/cleanup_db - очистити старі записи",
        "/backup_db - резервна копія",
        "/memory_usage - використання пам'яті",
        "",
        "⚙️ Система:",
        "/bot_status - статус системи",
        "/reload_cache - оновити кеш",
        "/broadcast <текст> - розсилка всім",
        "/emergency_stop - екстрене зупинення",
    ]
    
    bot.send_message(message.chat.id, "\n".join(admin_menu), parse_mode="Markdown")

@bot.message_handler(commands=["users"])
def handle_users_list(message: telebot.types.Message):
    """Список всіх користувачів"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено.")
        return
    
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    # Отримуємо статистику користувачів
    cursor.execute('''
        SELECT user_id, COUNT(*) as message_count, MAX(timestamp) as last_seen
        FROM chat_memory 
        GROUP BY user_id
        ORDER BY message_count DESC
    ''')
    
    users_data = cursor.fetchall()
    conn.close()
    
    lines = ["👥 *КОРИСТУВАЧІ БОТА*:\n"]
    
    for user_id_db, msg_count, last_seen in users_data:
        role = get_user_role(user_id_db)
        role_emoji = {
            ROLE_ADMIN: "👑",
            ROLE_MANAGER: "🎯", 
            ROLE_PERFORMER: "⚡",
            ROLE_VIEWER: "👀"
        }
        
        lines.append(f"{role_emoji.get(role, '❓')} ID: `{user_id_db}` | {role}")
        lines.append(f"   📊 Повідомлень: {msg_count} | 🕐 Востаннє: {last_seen[:10]}")
        lines.append("")
    
    if len(lines) == 1:
        lines.append("Користувачів ще немає.")
    
    # Розбиваємо на частини якщо довго
    text = "\n".join(lines)
    if len(text) > 4000:
        for i in range(0, len(text), 4000):
            bot.send_message(message.chat.id, text[i:i+4000], parse_mode="Markdown")
    else:
        bot.send_message(message.chat.id, text, parse_mode="Markdown")

@bot.message_handler(commands=["stats"])
def handle_bot_stats(message: telebot.types.Message):
    """Статистика бота"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено.")
        return
    
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    # Статистика пам'яті чатів
    cursor.execute('SELECT COUNT(*) FROM chat_memory')
    total_messages = cursor.fetchone()[0]
    
    # Статистика нагадувань
    cursor.execute('SELECT COUNT(*) FROM reminders WHERE is_sent = FALSE')
    active_reminders = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM reminders WHERE is_sent = TRUE')
    sent_reminders = cursor.fetchone()[0]
    
    # Статистика задач
    cursor.execute('SELECT COUNT(*) FROM task_duplicates')
    total_tasks = cursor.fetchone()[0]
    
    # Унікальні користувачі
    cursor.execute('SELECT COUNT(DISTINCT user_id) FROM chat_memory')
    unique_users = cursor.fetchone()[0]
    
    conn.close()
    
    # Статистика People
    people = load_people()
    active_people = len(people)
    
    stats = [
        "📊 *СТАТИСТИКА БОТА*",
        "",
        f"👥 Унікальних користувачів: **{unique_users}**",
        f"💬 Всього повідомлень: **{total_messages}**",
        f"📋 Створено задач: **{total_tasks}**",
        "",
        f"⏰ Активних нагадувань: **{active_reminders}**", 
        f"✅ Відправлених нагадувань: **{sent_reminders}**",
        "",
        f"👨‍💼 Активних людей в People: **{active_people}**",
        "",
        f"🕐 Час роботи: {get_current_time().strftime('%Y-%m-%d %H:%M:%S')}",
        f"🌍 Часовий пояс: Europe/Kiev",
        "",
        "🔧 Версія: Enhanced v8"
    ]
    
    bot.send_message(message.chat.id, "\n".join(stats), parse_mode="Markdown")

@bot.message_handler(commands=["cleanup_db"])
def handle_cleanup_db(message: telebot.types.Message):
    """Очищення старих записів"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено.")
        return
    
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    # Видаляємо записи старше 30 днів
    month_ago = (get_current_time() - timedelta(days=30)).isoformat()
    
    cursor.execute('DELETE FROM chat_memory WHERE timestamp < ?', (month_ago,))
    deleted_memory = cursor.rowcount
    
    cursor.execute('DELETE FROM reminders WHERE created_at < ? AND is_sent = TRUE', (month_ago,))
    deleted_reminders = cursor.rowcount
    
    cursor.execute('DELETE FROM task_duplicates WHERE created_at < ?', (month_ago,))
    deleted_tasks = cursor.rowcount
    
    # Очищення sqlite
    cursor.execute('VACUUM')
    
    conn.commit()
    conn.close()
    
    bot.send_message(
        message.chat.id,
        f"🧹 *ОЧИЩЕННЯ ЗАВЕРШЕНО*\n\n"
        f"Видалено записів:\n"
        f"• Пам'ять чатів: {deleted_memory}\n"
        f"• Нагадування: {deleted_reminders}\n"
        f"• Дублікати задач: {deleted_tasks}\n\n"
        f"База даних оптимізована.",
        parse_mode="Markdown"
    )

@bot.message_handler(commands=["broadcast"])
def handle_broadcast(message: telebot.types.Message):
    """Розсилка повідомлення всім користувачам"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено.")
        return
    
    # Отримуємо текст після команди
    text = message.text.replace("/broadcast", "").strip()
    if not text:
        bot.send_message(
            message.chat.id, 
            "Формат: /broadcast <текст повідомлення>\n\nПриклад:\n/broadcast Бот буде недоступний через оновлення о 15:00"
        )
        return
    
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT DISTINCT user_id FROM chat_memory')
    users = cursor.fetchall()
    conn.close()
    
    broadcast_text = f"📢 *ПОВІДОМЛЕННЯ ВІД АДМІНІСТРАЦІЇ*\n\n{text}"
    
    sent_count = 0
    failed_count = 0
    
    for (user_id_target,) in users:
        try:
            bot.send_message(user_id_target, broadcast_text, parse_mode="Markdown")
            sent_count += 1
            time.sleep(0.1)  # Щоб не спамити
        except Exception as e:
            failed_count += 1
            logger.error(f"Failed to send broadcast to {user_id_target}: {e}")
    
@bot.message_handler(commands=["user_info"])
def handle_user_info(message: telebot.types.Message):
    """Детальна інформація про користувача"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено.")
        return
    
    parts = message.text.split()
    if len(parts) != 2:
        bot.send_message(message.chat.id, "Формат: /user_info <telegram_id>")
        return
    
    try:
        target_id = int(parts[1])
    except ValueError:
        bot.send_message(message.chat.id, "❌ ID має бути числом.")
        return
    
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    # Статистика користувача
    cursor.execute('''
        SELECT COUNT(*) as messages, MIN(timestamp) as first_seen, MAX(timestamp) as last_seen
        FROM chat_memory WHERE user_id = ?
    ''', (target_id,))
    
    user_stats = cursor.fetchone()
    
    cursor.execute('''
        SELECT COUNT(*) FROM task_duplicates WHERE created_by_user_id = ?
    ''', (target_id,))
    
    tasks_created = cursor.fetchone()[0]
    
    cursor.execute('''
        SELECT COUNT(*) FROM reminders WHERE user_id = ? AND is_sent = FALSE
    ''', (target_id,))
    
    active_reminders = cursor.fetchone()[0]
    
    conn.close()
    
    role = get_user_role(target_id)
    role_emoji = {"admin": "👑", "manager": "🎯", "performer": "⚡", "viewer": "👀"}.get(role, "❓")
    
    info = [
        f"👤 *ІНФОРМАЦІЯ ПРО КОРИСТУВАЧА*",
        "",
        f"🆔 Telegram ID: `{target_id}`",
        f"{role_emoji} Роль: **{role}**",
        "",
        f"📊 *Статистика:*",
        f"💬 Повідомлень: {user_stats[0] or 0}",
        f"📋 Створено задач: {tasks_created}",
        f"⏰ Активних нагадувань: {active_reminders}",
        "",
        f"🕐 Перше відвідування: {user_stats[1][:10] if user_stats[1] else 'Невідомо'}",
        f"🕐 Останнє відвідування: {user_stats[2][:10] if user_stats[2] else 'Невідомо'}",
    ]
    
    bot.send_message(message.chat.id, "\n".join(info), parse_mode="Markdown")

@bot.message_handler(commands=["promote"])
def handle_promote(message: telebot.types.Message):
    """Підвищити користувача до менеджера"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено.")
        return
    
    parts = message.text.split()
    if len(parts) != 2:
        bot.send_message(message.chat.id, "Формат: /promote <telegram_id>")
        return
    
    try:
        target_id = int(parts[1])
    except ValueError:
        bot.send_message(message.chat.id, "❌ ID має бути числом.")
        return
    
    current_role = get_user_role(target_id)
    
    if current_role == ROLE_ADMIN:
        bot.send_message(message.chat.id, "❌ Не можна підвищити адміністратора.")
        return
    
    if current_role == ROLE_MANAGER:
        bot.send_message(message.chat.id, "❌ Користувач вже менеджер.")
        return
    
    set_user_role(target_id, ROLE_MANAGER)
    
    bot.send_message(message.chat.id, f"✅ Користувач `{target_id}` підвищений до менеджера! 🎯", parse_mode="Markdown")
    
    try:
        bot.send_message(target_id, "🎉 Вас підвищено до ролі менеджера!\nТепер ви можете управляти задачами команди.")
    except:
        pass

@bot.message_handler(commands=["demote"])
def handle_demote(message: telebot.types.Message):
    """Знизити користувача до виконавця"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено.")
        return
    
    parts = message.text.split()
    if len(parts) != 2:
        bot.send_message(message.chat.id, "Формат: /demote <telegram_id>")
        return
    
    try:
        target_id = int(parts[1])
    except ValueError:
        bot.send_message(message.chat.id, "❌ ID має бути числом.")
        return
    
    current_role = get_user_role(target_id)
    
    if current_role == ROLE_ADMIN:
        bot.send_message(message.chat.id, "❌ Не можна знизити адміністратора.")
        return
    
    if current_role == ROLE_PERFORMER:
        bot.send_message(message.chat.id, "❌ Користувач вже виконавець.")
        return
    
    set_user_role(target_id, ROLE_PERFORMER)
    
    bot.send_message(message.chat.id, f"✅ Користувач `{target_id}` знижений до виконавця. ⚡", parse_mode="Markdown")
    
    try:
        bot.send_message(target_id, "📉 Вашу роль змінено на виконавця.\nТепер ви можете створювати задачі тільки собі.")
    except:
        pass

@bot.message_handler(commands=["reset_user"])
def handle_reset_user(message: telebot.types.Message):
    """Скинути всі дані користувача"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Доступ заборонено.")
        return
    
    parts = message.text.split()
    if len(parts) != 2:
        bot.send_message(message.chat.id, "Формат: /reset_user <telegram_id>")
        return
    
    try:
        target_id = int(parts[1])
    except ValueError:
        bot.send_message(message.chat.id, "❌ ID має бути числом.")
        return
    
    conn = sqlite3.connect('tasker_bot.db')
    cursor = conn.cursor()
    
    # Видаляємо всі дані користувача
    cursor.execute('DELETE FROM chat_memory WHERE user_id = ?', (target_id,))
    memory_deleted = cursor.rowcount
    
    cursor.execute('DELETE FROM reminders WHERE user_id = ?', (target_id,))
    reminders_deleted = cursor.rowcount
    
    cursor.execute('DELETE FROM task_duplicates WHERE created_by_user_id = ?', (target_id,))
    tasks_deleted = cursor.rowcount
    
    conn.commit()
    conn.close()
    
    # Скидаємо роль
    if target_id in USER_ROLES:
        del USER_ROLES[target_id]
    
    bot.send_message(
        message.chat.id,
        f"🗑️ *ДАНІ СКИНУТО*\n\n"
        f"Користувач: `{target_id}`\n"
        f"Видалено:\n"
        f"• Пам'ять чатів: {memory_deleted}\n"
        f"• Нагадування: {reminders_deleted}\n"
        f"• Записи задач: {tasks_deleted}\n"
        f"• Роль скинута до performer",
        parse_mode="Markdown"
    )
    
@bot.message_handler(commands=["duplicate_task"])
def handle_duplicate_task(message: telebot.types.Message):
    """Дублювання задачі з позначкою переробки"""
    user_id = message.from_user.id
    if not can_create_tasks_for_others(user_id):
        bot.send_message(message.chat.id, "⛔ Недостатньо прав для дублювання задач.")
        return
    
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        bot.send_message(
            message.chat.id,
            "Формат: /duplicate_task <назва задачі>\n\nПриклад:\n/duplicate_task Змонтувати відео про продукт"
        )
        return
    
    task_name = parts[1].strip()
    
    # Шукаємо задачу в обох таблицях
    found_task = None
    source_table = ""
    
    for table in [TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS]:
        try:
            tasks = find_tasks_by_name(table, task_name, max_records=1)
            if tasks:
                found_task = tasks[0]
                source_table = table
                break
        except:
            continue
    
    if not found_task:
        bot.send_message(message.chat.id, f"❌ Не знайшов задачу з назвою: {task_name}")
        return
    
    # Створюємо копію задачі
    original_fields = found_task.get("fields", {})
    new_fields = dict(original_fields)
    
    # Змінюємо назву і додаємо позначку переробки
    original_title = new_fields.get("Task", "")
    new_fields["Task"] = f"{original_title} (Переробка)"
    new_fields["Status"] = "To Do"
    new_fields["Description"] = f"Переробка задачі: {original_title}\n\n{new_fields.get('Description', '')}"
    
    # Очищаємо дати виконання
    for date_field in ["Start Date", "End Date", "Actual Duration"]:
        if date_field in new_fields:
            new_fields.pop(date_field)
    
    try:
        created = create_task_in_airtable(source_table, new_fields)
        record_id = created.get("id")
        
        # Зберігаємо як переробку
        save_task_record_with_user(new_fields["Task"], source_table, message.chat.id, record_id, user_id)
        
        bot.send_message(
            message.chat.id,
            f"✅ Задачу продубльовано як переробка!\n\n"
            f"📋 Нова назва: {new_fields['Task']}\n"
            f"📊 Таблиця: {source_table}\n"
            f"🔄 Статус: To Do"
        )
        
    except Exception as e:
        logger.error(f"Error duplicating task: {e}")
        bot.send_message(message.chat.id, f"❌ Помилка при дублюванні: {str(e)}")

# Додаємо команду в промпт для Claude
def update_claude_prompt_with_duplicate():
    """Оновлюємо промпт Claude щоб він розумів команди дублювання"""
    pass  # Claude автоматично розпізнаватиме фрази типу "продублювати задачу"

@bot.message_handler(commands=["set_role"])
def handle_set_role(message: telebot.types.Message):
    """Встановити роль користувача (тільки для адмінів)"""
    user_id = message.from_user.id
    if not can_manage_system(user_id):
        bot.send_message(message.chat.id, "⛔ Ця команда тільки для адміністраторів.")
        return
    
    parts = message.text.split()
    if len(parts) != 3:
        bot.send_message(
            message.chat.id, 
            "📝 Формат: /set_role <telegram_id> <role>\n\n"
            "Ролі:\n• admin - повний доступ\n• manager - управління задачами\n• performer - створення задач собі\n• viewer - тільки перегляд\n\n"
            "Приклад: /set_role 123456789 manager"
        )
        return
    
    try:
        target_id = int(parts[1])
    except ValueError:
        bot.send_message(message.chat.id, "❌ Telegram ID має бути числом.")
        return
    
    role = parts[2].strip().lower()
    if role not in (ROLE_ADMIN, ROLE_MANAGER, ROLE_PERFORMER, ROLE_VIEWER):
        bot.send_message(
            message.chat.id,
            "❌ Невідома роль. Доступні: admin, manager, performer, viewer."
        )
        return
    
    # Перевіряємо чи не намагається змінити роль іншого адміна
    if target_id in DEFAULT_ADMINS and role != ROLE_ADMIN:
        bot.send_message(
            message.chat.id,
            "⚠️ Не можна змінити роль адміністратора за замовчуванням."
        )
        return
    
    set_user_role(target_id, role)
    
    role_emoji = {
        ROLE_ADMIN: "👑",
        ROLE_MANAGER: "🎯", 
        ROLE_PERFORMER: "⚡",
        ROLE_VIEWER: "👀"
    }
    
    bot.send_message(
        message.chat.id, 
        f"✅ Роль встановлено!\n\n{role_emoji.get(role, '❓')} Користувач `{target_id}` тепер має роль: **{role}**",
        parse_mode="Markdown"
    )
    
    # Сповіщаємо користувача про зміну ролі
    try:
        bot.send_message(
            target_id,
            f"🔄 Ваша роль в системі змінена на: **{role}**\n\n"
            f"Нові можливості доступні через команду /start",
            parse_mode="Markdown"
        )
    except Exception as e:
        logger.warning(f"Не вдалося сповістити користувача {target_id}: {e}")

@bot.message_handler(content_types=["text"])
def handle_text(message: telebot.types.Message):
    process_user_text(message, message.text)

def analyze_user_intent_with_context(user_text: str, chat_id: int, user_id: int) -> Dict[str, Any]:
    """
    СУПЕР-УМНЫЙ ИИ АНАЛИЗАТОР для понимания намерений пользователя
    """
    try:
        # Получаем контекст: последние задачи пользователя из обеих таблиц
        user_tasks_context = get_user_recent_tasks(chat_id, user_id)
        
        # Получаем память чата
        chat_memory = get_chat_memory(chat_id, limit=5)
        memory_text = ""
        for mem in chat_memory:
            if mem.get("message_text"):
                memory_text += f"- {mem['message_text']}\n"
            if mem.get("task"):
                memory_text += f"  (Создана задача: {mem['task']})\n"
        
        # Создаем сверх-детальный промпт для анализа намерений
        analysis_prompt = f"""
🧠 ТИ СУПЕР-УМНЫЙ ИИ АНАЛИЗАТОР НАМЕРЕНИЙ ПОЛЬЗОВАТЕЛЯ

📋 КОНТЕКСТ ЧАТА:
{memory_text}

🎯 НЕДАВНИЕ ЗАДАЧИ ПОЛЬЗОВАТЕЛЯ:
{user_tasks_context}

💬 ТЕКУЩЕЕ СООБЩЕНИЕ: "{user_text}"

🎪 ТВОЯ ЗАДАЧА: Проанализировать ЧТО ИМЕННО хочет пользователь сделать.

ТИПЫ ОПЕРАЦИЙ:
1. **СОЗДАТЬ** - "создай", "добавь", "сделай задачу", "нужна задача"
2. **НАЙТИ/ПОКАЗАТЬ** - "покажи", "найди", "какие задачи", "мои задачи", "список"  
3. **ЗАКРЫТЬ/ЗАВЕРШИТЬ** - "закрой", "завершить", "готово", "сделано", "выполнено"
4. **УДАЛИТЬ** - "удали", "убери", "не нужна", "отмени"
5. **ИЗМЕНИТЬ** - "измени", "обнови", "поправь", "отредактируй"

🔍 КОНТЕКСТНЫЙ АНАЛИЗ:
- Если пользователь ссылается на "эту задачу", "ту задачу" - найди в контексте о чем речь
- Если говорит просто "закрой" или "удали" - определи какую задачу из контекста
- Если создает задачу - определи тип по ключевым словам
- Обращай внимание на имена людей для назначения исполнителей

ОТВЕТЬ JSON:
{{
    "action": "create|query|close|delete|update",
    "confidence": 0.0-1.0,
    "table": "Production Tasks|Project Tasks|auto",
    "target_task_hint": "описание какую задачу ищем для операции",
    "performer_hint": "имя исполнителя если есть",
    "task_details": {{
        "Task": "название если создается",
        "Description": "описание если создается",
        "filters": {{
            "task_contains": "ключевые слова для поиска",
            "performer_name": "имя для фильтра",
            "status": "статус если нужен"
        }}
    }},
    "context_analysis": "что понял из контекста",
    "reasoning": "почему принял это решение"
}}

АНАЛИЗИРУЙ ГЛУБОКО И УМНО!
"""
        
        claude = Anthropic(api_key=ANTHROPIC_API_KEY)
        analysis_response = claude.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=800,
            system=analysis_prompt,
            messages=[{"role": "user", "content": f"Проанализируй: {user_text}"}]
        )
        
        analysis_text = "".join([block.text for block in analysis_response.content if block.type == "text"])
        
        # Парсим JSON ответ
        try:
            if "```json" in analysis_text:
                start = analysis_text.find("```json") + 7
                end = analysis_text.find("```", start)
                analysis_text = analysis_text[start:end].strip()
            
            analysis_result = json.loads(analysis_text)
            logger.info(f"AI Intent Analysis: {json.dumps(analysis_result, ensure_ascii=False)}")
            return analysis_result
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse intent analysis: {e}")
            return {"action": "query", "confidence": 0.3, "table": "auto"}
            
    except Exception as e:
        logger.error(f"Error in intent analysis: {e}")
        return {"action": "query", "confidence": 0.2, "table": "auto"}

def get_user_recent_tasks(chat_id: int, user_id: int, limit: int = 10) -> str:
    """Получает недавние задачи пользователя из обеих таблиц для контекста"""
    try:
        # Получаем информацию о пользователе
        people = load_people()
        user_person = None
        for person in people:
            tg_id = person.get("Telegram ID", "").strip()
            if tg_id == str(user_id):
                user_person = person
                break
        
        if not user_person:
            return "Пользователь не найден в системе."
        
        user_name = user_person.get("Name", "")
        tasks_info = []
        
        # Ищем задачи в Production Tasks
        try:
            prod_data = airtable_query("Production Tasks", max_records=limit)
            for record in prod_data.get("records", []):
                fields = record.get("fields", {})
                performer_ids = fields.get("Performer", [])
                
                # Проверяем является ли пользователь исполнителем
                if isinstance(performer_ids, list):
                    for perf_id in performer_ids:
                        if isinstance(perf_id, str) and perf_id == user_person.get("id"):
                            task_name = fields.get("Task", "Без названия")
                            status = fields.get("Status", "Unknown")
                            tasks_info.append(f"📹 Production: {task_name} ({status})")
                            break
        except Exception as e:
            logger.error(f"Error getting Production tasks: {e}")
        
        # Ищем задачи в Project Tasks  
        try:
            proj_data = airtable_query("Project Tasks", max_records=limit)
            for record in proj_data.get("records", []):
                fields = record.get("fields", {})
                performer_ids = fields.get("Performer", [])
                
                # Проверяем является ли пользователь исполнителем по ID
                if isinstance(performer_ids, list):
                    for perf_id in performer_ids:
                        if isinstance(perf_id, str) and perf_id == user_person.get("id"):
                            task_name = fields.get("Task", "Без названия")
                            status = fields.get("Status", "Unknown")
                            priority = fields.get("Priority", "Normal")
                            tasks_info.append(f"📋 Project: {task_name} ({status}, {priority})")
                            break
        except Exception as e:
            logger.error(f"Error getting Project tasks: {e}")
        
        if tasks_info:
            return f"Недавние задачи пользователя {user_name}:\n" + "\n".join(tasks_info[:5])
        else:
            return f"У пользователя {user_name} нет активных задач."
            
    except Exception as e:
        logger.error(f"Error getting user recent tasks: {e}")
        return "Не удалось получить информацию о задачах."

def process_user_text(message: telebot.types.Message, text: str) -> None:
    """СУПЕР-УЛУЧШЕННАЯ главная функция обработки текстовых сообщений"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    logger.info(f"Processing enhanced message from user {user_id}: {text[:100]}")
    
    # 1. ПРОВЕРЯЕМ PENDING СОСТОЯНИЯ (ПРИОРИТЕТ)
    
    # Подтверждение операций с таблицами (ИСПРАВЛЕНО)
    if user_id in PENDING_TABLE_ACTION:
        if handle_table_action_confirmation_enhanced(message, text):
            return
    
    # Ввод данных при закрытии задач (НОВОЕ)
    if user_id in PENDING_TASK_CLOSURE:
        if handle_task_closure_input_enhanced(message, text):
            return
    
    # Другие pending состояния
    if user_id in PENDING_TASK_CONFIRMATION:
        if handle_task_confirmation_enhanced(message, text):
            return
    
    if user_id in PENDING_TASK_EDIT:
        if handle_task_edit(message, text):
            return
    
    if user_id in PENDING_DUPLICATE_HANDLING:
        if handle_duplicate_choice(message, text):
            return
    
    if user_id in PENDING_PERFORMER:
        state = PENDING_PERFORMER.pop(user_id)
        candidates: List[Dict[str, Any]] = state["candidates"]
        plan: Dict[str, Any] = state["plan"]
        
        try:
            choice = int(text.strip())
        except ValueError:
            bot.send_message(chat_id, "Введи номер виконавця зі списку.")
            PENDING_PERFORMER[user_id] = state
            return
        
        if not (1 <= choice <= len(candidates)):
            bot.send_message(chat_id, "Номер поза діапазоном, спробуй ще раз.")
            PENDING_PERFORMER[user_id] = state
            return
        
        performer = candidates[choice - 1]
        
        # УЛУЧШЕНО: Сохраняем выбор исполнителя в память
        save_chat_memory_enhanced(
            chat_id, user_id, text,
            f"Выбран исполнитель: {performer.get('Name', '')}",
            "",
            "performer_selected",
            plan.get("table", ""),
            performer.get("Name", ""),
            ""
        )
        
        apply_plan_with_performer_smart(message, plan, performer)
        return
    
    # 2. АНАЛИЗ ЗАПРОСА ЧЕРЕЗ УЛУЧШЕННЫЙ AI
    
    try:
        people = load_people()
        plan = ai_understand_query_enhanced(text, user_id, chat_id, people)
        
        action = plan.get("action", "help")
        confidence = plan.get("confidence", 0.5)
        
        logger.info(f"Enhanced AI plan: action={action}, confidence={confidence}")
        
        # УЛУЧШЕНО: Сохраняем запрос пользователя в память (всегда с деталями!)
        performer_hint = plan.get("performer_hint", "")
        table = plan.get("table", "")
        search_params = plan.get("search_params", {})
        keywords = search_params.get("task_contains", "")
        
        save_chat_memory_enhanced(
            chat_id, user_id, text,
            f"Запрос обработан: {action}",
            "",
            f"request_{action}",
            table,
            performer_hint,
            keywords
        )
        
        # 3. ВЫПОЛНЕНИЕ ДЕЙСТВИЙ (ВСЕ ЧЕРЕЗ ПОДТВЕРЖДЕНИЕ!)
        
        if action == "create":
            handle_create_action_enhanced(plan, chat_id, user_id, text)
            
        elif action == "close":
            handle_close_action_enhanced(plan, chat_id, user_id, text)
            
        elif action == "query":
            handle_query_action_enhanced(plan, chat_id, user_id, text)
            
        elif action == "delete":
            handle_delete_action_enhanced(plan, chat_id, user_id, text)
            
        elif action == "update":
            handle_update_action_enhanced(plan, chat_id, user_id, text)
            
        elif action == "reminder":
            bot.send_message(chat_id, "⏰ Нагадування поки в розробці")
            
        elif action == "help":
            handle_help(message)
            
        else:
            bot.send_message(chat_id, f"❓ Не зрозумів дію: {action}. Спробуйте /help")
    
    except Exception as e:
        logger.error(f"Error processing enhanced message: {e}")
        bot.send_message(chat_id, f"❌ Помилка обробки повідомлення: {e}")
        
        # Очищаем состояние пользователя в случае ошибки
        clear_user_state_enhanced(user_id)
    
def handle_create_action_enhanced(plan: Dict[str, Any], chat_id: int, user_id: int, user_text: str) -> None:
    """ИСПРАВЛЕННАЯ обработка создания задач через подтверждение"""
    
    table = plan.get("table", "Project Tasks")
    fields = plan.get("fields", {})
    performer_hint = plan.get("performer_hint")
    
    # Находим исполнителя если указан (УЛУЧШЕНО)
    performer = None
    performer_name = "Не призначено"
    performer_id = None
    
    if performer_hint:
        people = load_people()
        performer = find_performer_with_ai(performer_hint, people)  # УЛУЧШЕННАЯ ФУНКЦИЯ
        if performer:
            performer_name = performer.get("Name", "")
            performer_id = performer.get("id")
        else:
            # УЛУЧШЕНО: Показываем что не нашли, но не останавливаемся
            bot.send_message(chat_id, f"⚠️ Виконавець '{performer_hint}' не знайдений. Задача буде створена без виконавця.")
    
    # Подготавливаем данные операции
    operation_data = {
        "table": table,
        "fields": fields,
        "performer": performer,
        "performer_name": performer_name,
        "performer_id": performer_id
    }
    
    # ВСЕ ЧЕРЕЗ ПОДТВЕРЖДЕНИЕ!
    prepare_table_operation_enhanced("create", user_id, chat_id, operation_data, user_text)

def handle_query_action_enhanced(plan: Dict[str, Any], chat_id: int, user_id: int, user_text: str) -> None:
    """ИСПРАВЛЕННАЯ обработка запросов с поиском в двух таблицах"""
    
    search_params = plan.get("search_params", {})
    performer_hint = plan.get("performer_hint")
    table = plan.get("table", "both")
    
    # Дополняем параметры поиска
    if performer_hint:
        search_params["performer_name"] = performer_hint
    
    # УЛУЧШЕНО: Поиск ВСЕГДА в обеих таблицах если не указано иное
    if table == "both" or table is None:
        search_results = search_tasks_in_both_tables_enhanced(search_params)
    else:
        # Поиск в конкретной таблице, но через тот же механизм
        if table in ["Production Tasks", "Project Tasks"]:
            all_results = search_tasks_in_both_tables_enhanced(search_params)
            search_results = {table: all_results.get(table, [])}
        else:
            search_results = search_tasks_in_both_tables_enhanced(search_params)
    
    # Форматируем результаты (УЛУЧШЕНО)
    total_found = sum(len(records) for records in search_results.values())
    
    if total_found == 0:
        # Сохраняем неудачный поиск в память
        save_chat_memory_enhanced(
            chat_id, user_id, user_text,
            "Поиск не дал результатов",
            "",
            "query_no_results",
            table or "both",
            performer_hint or "",
            search_params.get("task_contains", "")
        )
        
        bot.send_message(chat_id, f"""
📭 **ЗАДАЧ НЕ ЗНАЙДЕНО**

🔍 **Параметри пошуку:**
👤 Виконавець: {performer_hint or 'будь-який'}  
📝 Ключові слова: {search_params.get('task_contains', 'відсутні')}
📊 Таблиці: {table if table != 'both' else 'обидві'}

💡 **Спробуйте:**
• Змінити ім'я виконавця
• Додати ключові слова
• Перевірити статус задач
""", parse_mode="Markdown")
        return
    
    # УЛУЧШЕННОЕ форматирование результатов
    response_lines = [f"🔍 **РЕЗУЛЬТАТИ ПОШУКУ** ({total_found} задач)", ""]
    
    for table_name, records in search_results.items():
        if not records:
            continue
            
        table_emoji = "📹" if table_name == "Production Tasks" else "📋"
        response_lines.append(f"{table_emoji} **{table_name}** ({len(records)} задач):")
        
        for record in records[:10]:  # Показываем максимум 10 на таблицу
            fields = record.get("fields", {})
            task_name = fields.get("Task", "Без назви")[:60]
            status = fields.get("Status", "Unknown")
            performer_names = get_performer_names_from_record_enhanced(record, table_name)
            deadline = fields.get("Dead Line", "")
            
            status_emoji = "✅" if status in ["Done", "Completed"] else "🔄" if status == "In Progress" else "⏳"
            
            task_line = f"• {status_emoji} **{task_name}**"
            if performer_names != "Не назначен":
                task_line += f" | 👤 {performer_names}"
            if deadline:
                task_line += f" | ⏰ {deadline}"
            
            response_lines.append(task_line)
        
        if len(records) > 10:
            response_lines.append(f"... і ще {len(records) - 10} задач")
        
        response_lines.append("")
    
    # Сохраняем успешный поиск в память
    save_chat_memory_enhanced(
        chat_id, user_id, user_text,
        f"Показано {total_found} задач",
        "",
        "query_success",
        table or "both",
        performer_hint or "",
        search_params.get("task_contains", "")
    )
    
    bot.send_message(chat_id, "\n".join(response_lines), parse_mode="Markdown")

def handle_delete_action_enhanced(plan: Dict[str, Any], chat_id: int, user_id: int, user_text: str) -> None:
    """УЛУЧШЕННАЯ обработка удаления задач через подтверждение"""
    
    search_params = plan.get("search_params", {})
    performer_hint = plan.get("performer_hint")
    
    # Дополняем параметры поиска
    if performer_hint:
        search_params["performer_name"] = performer_hint
    
    # Ищем задачи в ОБЕИХ таблицах
    search_results = search_tasks_in_both_tables_enhanced(search_params)
    
    # Собираем все задачи для удаления
    tasks_to_delete = []
    
    for table, records in search_results.items():
        for record in records:
            fields = record.get("fields", {})
            performer_names = get_performer_names_from_record_enhanced(record, table)
            
            task_info = {
                "record_id": record["id"],
                "table": table,
                "task_name": fields.get("Task", "Без назви"),
                "status": fields.get("Status", "Unknown"),
                "performer_name": performer_names
            }
            tasks_to_delete.append(task_info)
    
    if not tasks_to_delete:
        bot.send_message(chat_id, "❌ Задач для видалення не знайдено")
        return
    
    # Подготавливаем операцию удаления
    operation_data = {
        "tasks_to_delete": tasks_to_delete,
        "search_params": search_params
    }
    
    # ВСЕ ЧЕРЕЗ ПОДТВЕРЖДЕНИЕ!
    prepare_table_operation_enhanced("delete", user_id, chat_id, operation_data, user_text)

def handle_update_action_enhanced(plan: Dict[str, Any], chat_id: int, user_id: int, user_text: str) -> None:
    """УЛУЧШЕННАЯ обработка обновления задач"""
    bot.send_message(chat_id, "🔄 Оновлення задач поки в розробці. Використовуйте /close3 для скидання стану.")

def clear_user_state_enhanced(user_id: int) -> int:
    """УЛУЧШЕННАЯ функция очистки состояний пользователя"""
    cleared_count = 0
    
    # Очищаем все состояния одного пользователя
    states_to_clear = [
        PENDING_TASK_CONFIRMATION,
        PENDING_TASK_EDIT,
        PENDING_TABLE_ACTION,
        PENDING_DUPLICATE_HANDLING,
        PENDING_PERFORMER,
        PENDING_TASK_CLOSURE,
        PENDING_NAME_CHOICE,
        PENDING_TASK_CREATION
    ]
    
    for state_dict in states_to_clear:
        if user_id in state_dict:
            state_dict.pop(user_id)
            cleared_count += 1

    logger.info(f"Enhanced: Cleared {cleared_count} states for user {user_id}")
    return cleared_count

# ============================================
# ОСНОВНЫЕ ФУНКЦИИ AIRTABLE (ИСПРАВЛЕНО)
# ============================================

def airtable_create_record(table: str, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Создание записи в Airtable с правильной обработкой ошибок"""
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{table}"
    headers = {
        "Authorization": f"Bearer {AIRTABLE_TOKEN}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.post(url, headers=headers, json={"fields": fields}, timeout=30)
        
        if response.status_code == 200:
            result = response.json()
            logger.info(f"Successfully created record in {table}")
            return result
        else:
            logger.error(f"Error creating record: {response.status_code} - {response.text}")
            return None
            
    except Exception as e:
        logger.error(f"Error creating record: {e}")
        return None

def airtable_update_record(table: str, record_id: str, fields: Dict[str, Any]) -> bool:
    """Обновление записи в Airtable"""
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{table}/{record_id}"
    headers = {
        "Authorization": f"Bearer {AIRTABLE_TOKEN}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.patch(url, headers=headers, json={"fields": fields}, timeout=30)
        
        if response.status_code == 200:
            logger.info(f"Successfully updated record {record_id} in {table}")
            return True
        else:
            logger.error(f"Error updating record: {response.status_code} - {response.text}")
            return False
            
    except Exception as e:
        logger.error(f"Error updating record {record_id}: {e}")
        return False

def airtable_delete_record(table: str, record_id: str) -> bool:
    """Удаление записи из Airtable"""
    url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{table}/{record_id}"
    headers = {
        "Authorization": f"Bearer {AIRTABLE_TOKEN}"
    }
    
    try:
        response = requests.delete(url, headers=headers, timeout=30)
        
        if response.status_code == 200:
            logger.info(f"Successfully deleted record {record_id} from {table}")
            return True
        else:
            logger.error(f"Error deleting record: {response.status_code} - {response.text}")
            return False
            
    except Exception as e:
        logger.error(f"Error deleting record {record_id}: {e}")
        return False

    # Перевірка команд закриття з обов'язковими полями
    close_patterns = ["закрити", "закрыть", "close", "завершити", "готово"]
    if any(pattern in text.lower() for pattern in close_patterns):
        for pattern in close_patterns:
            if pattern in text.lower():
                parts = text.lower().split(pattern)
                if len(parts) > 1:
                    task_hint = parts[1].strip()
                    if task_hint:
                        process_task_closure_with_required_fields(message, task_hint)
                        return
        bot.send_message(chat_id, "❓ Яку задачу закрити? Напиши: 'закрити [назва задачі]'")
        return
    
    # Основна логіка
    bot.send_message(chat_id, "🤖 Аналізую запит...")
    
    people = load_people()
    try:
        plan = ai_understand_query_enhanced(text, user_id, chat_id, people)
    except Exception as e:
        logger.exception("Помилка AI: %s", e)
        bot.send_message(chat_id, f"❌ Помилка розбору запиту: {str(e)}")
        return
    
    action = plan.get("action")
    
    # Обробка створення з автозаповненням
    if action == "create":
        # ПЕРЕВІРКА ПРАВ ДОСТУПУ
        can_create, error_msg = check_task_creation_permission(user_id, plan.get("performer_hint"))
        if not can_create:
            bot.send_message(chat_id, error_msg)
            return
        
        # АВТОЗАПОВНЕННЯ ПАРАМЕТРІВ
        enhanced_plan = auto_fill_task_parameters(plan, people)
        
        # ПОКАЗУЄМО ПІДТВЕРДЖЕННЯ ЗАВЖДИ
        show_smart_confirmation_enhanced(message, enhanced_plan)
        return
    
    # Збереження в пам'ять
    context_summary = plan.get("context_summary", "")
    save_chat_memory(chat_id, user_id, text, context_summary)
    
    # Решта обробки (нагадування, допомога, etc.)
    if action == "reminder":
        reminder_data = plan.get("reminder", {})
        time_text = reminder_data.get("time_text")
        reminder_message = reminder_data.get("message")
        
        if time_text and reminder_message:
            remind_time = parse_reminder_time(time_text)
            if remind_time:
                save_reminder(chat_id, user_id, remind_time, reminder_message)
                formatted_time = remind_time.strftime('%Y-%m-%d %H:%M')
                bot.send_message(
                    chat_id,
                    f"⏰ Нагадування встановлено на {formatted_time}:\n*{reminder_message}*",
                    parse_mode="Markdown"
                )
                return
    
    if action == "help":
        handle_start(message)
        return
    
    # Перевірка виконавця
    performer_hint = plan.get("performer_hint") or plan.get("performer_name")
    performer_id = plan.get("performer_id")
    performer: Optional[Dict[str, Any]] = plan.get("performer")
    
    if performer_id and not performer:
        people_cache = load_people()
        for person in people_cache:
            if person.get("id") == performer_id:
                performer = person
                break
    elif performer_hint and not performer:
        resolved = resolve_performer_from_hint(performer_hint, people)
        if resolved:
            performer = resolved
        else:
            candidates = find_performer_candidates(performer_hint, people)
            if len(candidates) == 1:
                performer = candidates[0]
            elif len(candidates) > 1:
                lines = ["Знайшов кількох виконавців, вибери:"]
                for i, p in enumerate(candidates, start=1):
                    lines.append(f"{i}) {p['Name']} ({p.get('Position','')}) {p.get('Telegram','')}")
                lines.append("\nВідправ номер потрібного виконавця.")
                bot.send_message(chat_id, "\n".join(lines))
                PENDING_PERFORMER[user_id] = {"candidates": candidates, "plan": plan}
                return
    
    if performer:
        plan["performer"] = performer
    
    apply_plan_with_performer_smart(message, plan, performer)

def auto_fill_task_parameters(plan: Dict[str, Any], people: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Автоматичне заповнення параметрів задачі на основі існуючих даних"""
    fields = plan.get("fields", {})
    enhanced_plan = dict(plan)
    
    # 1. АВТОВИЗНАЧЕННЯ ТАБЛИЦІ
    table = plan.get("table")
    if not table:
        task_text = fields.get("Task", "").lower()
        description_text = fields.get("Description", "").lower()
        all_text = f"{task_text} {description_text}"
        
        # Ключові слова для Production
        production_words = ["відео", "video", "монтаж", "edit", "дизайн", "design", "графіка", "стаття", "article", "контент", "content", "зйомка", "filming"]
        # Ключові слова для Project
        project_words = ["розробка", "development", "код", "code", "сайт", "website", "планування", "planning", "зустріч", "meeting", "аналітика", "analytics"]
        
        if any(word in all_text for word in production_words):
            table = TABLE_PRODUCTION_TASKS
        else:
            table = TABLE_PROJECT_TASKS
        
        enhanced_plan["table"] = table
    
    # 2. АВТОЗАПОВНЕННЯ TYPE OF TASK на основі існуючих
    if not fields.get("Type of Task"):
        task_text = fields.get("Task", "").lower()
        
        if table == TABLE_PRODUCTION_TASKS:
            if any(word in task_text for word in ["відео", "video", "монтаж", "edit"]):
                fields["Type of Task"] = "Video Edit"
            elif any(word in task_text for word in ["дизайн", "design", "графіка"]):
                fields["Type of Task"] = "Design"
            elif any(word in task_text for word in ["стаття", "article", "текст"]):
                fields["Type of Task"] = "Article"
            else:
                fields["Type of Task"] = "Generation"
        else:
            if any(word in task_text for word in ["код", "code", "розробка", "development"]):
                fields["Type of Task"] = "Development"
            elif any(word in task_text for word in ["планування", "planning"]):
                fields["Type of Task"] = "Management"
            else:
                fields["Type of Task"] = "Additional"
    
    # 3. АВТОЗАПОВНЕННЯ CHANNEL для Production
    if table == TABLE_PRODUCTION_TASKS and not fields.get("Channel"):
        task_text = fields.get("Task", "").lower()
        type_task = fields.get("Type of Task", "").lower()
        
        if "video" in task_text or "video" in type_task:
            fields["Channel"] = "Video"
        elif "design" in task_text or "design" in type_task:
            fields["Channel"] = "Design"
        elif "web" in task_text:
            fields["Channel"] = "Web"
        else:
            fields["Channel"] = "Video"  # За замовчуванням
    
    # 4. АВТОЗАПОВНЕННЯ PRIORITY для Project
    if table == TABLE_PROJECT_TASKS and not fields.get("Priority"):
        fields["Priority"] = "Medium"  # За замовчуванням
    
    # 5. АВТОЗАПОВНЕННЯ ДЕДЛАЙНУ якщо не вказано
    if not fields.get("Dead Line"):
        # За замовчуванням - завтра
        tomorrow = (get_current_time() + timedelta(days=1)).strftime('%Y-%m-%d')
        fields["Dead Line"] = tomorrow
    
    # 6. ПОШУК ВИКОНАВЦЯ
    performer = plan.get("performer")
    performer_hint = plan.get("performer_hint") or fields.get("performer_name")
    if not performer and performer_hint:
        performer = resolve_performer_from_hint(performer_hint, people)
        if performer:
            enhanced_plan["performer"] = performer
    
    enhanced_plan["fields"] = fields
    return enhanced_plan

def find_performer_with_ai(text: str, people: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """СУПЕР-УЛУЧШЕННАЯ функция поиска исполнителя с AI помощью"""
    text_lower = text.lower()
    
    # 1. Прямое совпадение имен (улучшенное)
    for person in people:
        name = person.get("Name", "").lower()
        if name == text_lower:
            logger.info(f"Exact performer match: {person['Name']}")
            return person
        # Проверяем совпадение по частям имени
        name_parts = name.split()
        text_parts = text_lower.split()
        if any(part in text_parts for part in name_parts if len(part) > 2):
            logger.info(f"Partial performer match: {person['Name']}")
            return person
    
    # 2. Расширенный поиск по прозвищам и падежам
    enhanced_name_mappings = {
        "назар": "Назар Ушаков", "назару": "Назар Ушаков", "назара": "Назар Ушаков",
        "вадим": "Вадим Кожан", "вадиму": "Вадим Кожан", "вадима": "Вадим Кожан",
        "виталий": "Віталій Югов", "виталію": "Віталій Югов", "виталия": "Віталій Югов",
        "виталій": "Віталій Югов", "віталію": "Віталій Югов", "віталія": "Віталій Югов",
        "артур": "Артур Овчаров", "артуру": "Артур Овчаров", "артура": "Артур Овчаров",
        "славик": "Славік Зверянський", "славіку": "Славік Зверянський", "славіка": "Славік Зверянський",
        "славік": "Славік Зверянський", "славику": "Славік Зверянський", "славика": "Славік Зверянський",
        "саша": "Сашко Правдивий", "саші": "Сашко Правдивий", "сашу": "Сашко Правдивий",
        "сашко": "Сашко Правдивий", "сашку": "Сашко Правдивий", "сашка": "Сашко Правдивий",
        "алина": "Аліна Гомонова", "аліна": "Аліна Гомонова", "аліні": "Аліна Гомонова", "аліну": "Аліна Гомонова",
        "андрей": "Андрій Бугайов", "андрею": "Андрій Бугайов", "андрея": "Андрій Бугайов",
        "андрій": "Андрій Бугайов", "андрію": "Андрій Бугайов", "андрія": "Андрій Бугайов",
        "ян": "Ян Борисов", "яну": "Ян Борисов", "яна": "Ян Борисов",
        "анатолий": "Анатолій Бугайов", "анатолию": "Анатолій Бугайов",
        "анатолій": "Анатолій Бугайов", "анатолію": "Анатолій Бугайов",
        "толя": "Анатолій Бугайов", "толе": "Анатолій Бугайов", "толю": "Анатолій Бугайов"
    }
    
    # Ищем по расширенному маппингу
    for variant, full_name in enhanced_name_mappings.items():
        if variant in text_lower:
            # Ищем полное имя в списке people
            for person in people:
                if person.get("Name") == full_name:
                    logger.info(f"Enhanced mapping match: {variant} -> {full_name}")
                    return person
    
    # 3. AI-powered анализ для сложных случаев
    try:
        if len(text_lower) > 2:  # Только для содержательных запросов
            people_names = [p.get("Name", "") for p in people if p.get("Name")]
            
            ai_prompt = f"""
Найди наиболее подходящее имя исполнителя для запроса: "{text}"

Список доступных людей: {', '.join(people_names)}

Учитывай:
- Падежи: "Вадиму" = "Вадим Кожан"
- Сокращения: "Славик" = "Славік Зверянський"  
- Контекст: если упоминается роль, найди подходящего человека

Верни ТОЛЬКО точное имя из списка или "НЕ НАЙДЕНО".
Никаких дополнительных слов!
"""
            
            response = claude.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=50,
                messages=[{"role": "user", "content": ai_prompt}]
            )
            
            ai_result = response.content[0].text.strip()
            
            # Проверяем результат AI
            if ai_result != "НЕ НАЙДЕНО":
                for person in people:
                    if person.get("Name", "").strip() == ai_result.strip():
                        logger.info(f"AI performer match: {text} -> {ai_result}")
                        return person
            
    except Exception as e:
        logger.error(f"AI performer search error: {e}")
    
    # 4. Если ничего не нашли
    logger.warning(f"No performer found for: {text}")
    return None

def show_smart_confirmation_enhanced(message: telebot.types.Message, plan: Dict[str, Any]):
    """Показує розумне підтвердження з автозаповненими даними"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    table = plan.get("table", "")
    fields = plan.get("fields", {})
    performer = plan.get("performer")
    
    # Перевіряємо які поля КРИТИЧНО відсутні
    critical_missing = []
    if not fields.get("Task"):
        critical_missing.append("📝 Назва задачі")
    if not fields.get("Description"):
        critical_missing.append("📋 Опис")
    if not performer and not fields.get("performer_name"):
        critical_missing.append("👤 Виконавець")
    
    # Якщо критичні поля відсутні - питаємо їх
    if critical_missing:
        missing_text = "\n".join([f"• {field}" for field in critical_missing])
        bot.send_message(
            chat_id,
            f"❌ **Не вистачає критичної інформації:**\n\n{missing_text}\n\n"
            f"💬 Надай ці дані:",
            parse_mode="Markdown"
        )
        return
    
    # ПОКАЗУЄМО ПІДТВЕРДЖЕННЯ
    table_emoji = "📹" if table == TABLE_PRODUCTION_TASKS else "📋"
    table_name = "Production Tasks" if table == TABLE_PRODUCTION_TASKS else "Project Tasks"
    
    confirmation_lines = [
        f"✅ **Все правильно зрозумів?** {table_emoji}",
        "",
        f"📝 **Назва:** {fields.get('Task')}",
        f"📋 **Опис:** {fields.get('Description', '')[:80]}{'...' if len(fields.get('Description', '')) > 80 else ''}",
        f"🏷️ **Тип:** {fields.get('Type of Task')} *(автозаповнено)*",
        f"👤 **Виконавець:** {performer['Name'] if performer else 'Не знайдено'}",
        f"⏰ **Дедлайн:** {fields.get('Dead Line')} *(автозаповнено)*"
    ]
    
    # Додаткові поля
    if table == TABLE_PRODUCTION_TASKS:
        confirmation_lines.append(f"📺 **Канал:** {fields.get('Channel')} *(автозаповнено)*")
    else:
        confirmation_lines.append(f"⚡ **Пріоритет:** {fields.get('Priority')} *(автозаповнено)*")
    
    confirmation_lines.extend([
        "",
        "❓ **Все правильно?**",
        "",
        "👍 `так` - створити задачу",
        "👎 `ні` - змінити параметри",
        "",
        "📋 `проект` - перенести в Project Tasks",
        "📹 `продакшн` - перенести в Production Tasks"
    ])
    
    bot.send_message(chat_id, "\n".join(confirmation_lines), parse_mode="Markdown")
    
    # Зберігаємо для підтвердження
    PENDING_TASK_CONFIRMATION[user_id] = {
        "plan": plan,
        "performer": performer,
        "fields": fields
    }

def handle_task_confirmation(message: telebot.types.Message, text: str) -> bool:
    """Обробка підтвердження з можливістю змін"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TASK_CONFIRMATION:
        return False
    
    confirmation_data = PENDING_TASK_CONFIRMATION.pop(user_id)
    plan = confirmation_data["plan"]
    performer = confirmation_data["performer"]
    fields = confirmation_data["fields"]
    
    response = text.lower().strip()
    
    if response in ["так", "yes", "да", "y", "ok", "добре", "правильно"]:
        # Створюємо задачу
        create_confirmed_task(message, plan, performer)
    elif response in ["ні", "no", "нет", "n", "неправильно", "змінити"]:
        # Питаємо що змінити
        bot.send_message(
            chat_id,
            "🔧 **Що саме потрібно змінити?**\n\n"
            "Напиши що хочеш поправити:\n"
            "• назва: нова назва\n"
            "• опис: новий опис\n"  
            "• тип: новий тип\n"
            "• виконавець: ім'я\n"
            "• дедлайн: 2024-12-01\n"
            "• канал: Video/Design/Web\n\n"
            "Або напиши все заново.",
            parse_mode="Markdown"
        )
    else:
        bot.send_message(chat_id, "❓ Відповідь `так` або `ні`")
        # Повертаємо стан
        PENDING_TASK_CONFIRMATION[user_id] = confirmation_data
    
    return True



def handle_task_confirmation(message: telebot.types.Message, text: str) -> bool:
    """Обробка підтвердження створення задачі"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TASK_CONFIRMATION:
        return False
    
    confirmation_data = PENDING_TASK_CONFIRMATION.pop(user_id)
    plan = confirmation_data["plan"]
    performer = confirmation_data["performer"]
    
    response = text.lower().strip()
    
    if response in ["так", "yes", "да", "y", "ok", "підтверджую"]:
        # Створюємо задачу
        create_confirmed_task(message, plan, performer)
    elif response in ["ні", "no", "нет", "n", "cancel", "скасувати"]:
        bot.send_message(chat_id, "❌ Створення задачі скасовано.")
    else:
        bot.send_message(chat_id, "❓ Відповідь `так` або `ні`")
        # Повертаємо стан
        PENDING_TASK_CONFIRMATION[user_id] = confirmation_data
    
    return True

def create_confirmed_task(message: telebot.types.Message, plan: Dict[str, Any], performer: Optional[Dict[str, Any]]):
    """Створення підтвердженої задачі"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    table = plan.get("table")
    fields = plan.get("fields", {})
    
    try:
        # Підготовка полів без помилок 422
        clean_fields = prepare_fields_safely(table, fields, performer)
        
        bot.send_message(chat_id, f"📝 Створюю задачу в *{table}*...", parse_mode="Markdown")
        
        # Створюємо в Airtable
        created = airtable_create(table, clean_fields)
        record_id = created.get("id")
        
        # Зберігаємо в історію
        task_name = fields.get("Task", "")
        if task_name and record_id:
            save_task_record_with_user(task_name, table, chat_id, record_id, user_id)
            save_chat_memory(chat_id, user_id, "", "", f"Створена задача: {task_name}")
        
        # Показуємо успіх
        table_emoji = "📹" if table == TABLE_PRODUCTION_TASKS else "📋"
        created_fields = created.get("fields", {})
        
        summary_lines = [
            f"✅ **Задача створена!** {table_emoji}",
            "",
            f"📋 **{created_fields.get('Task', task_name)}**",
            f"📊 Статус: {created_fields.get('Status', 'To Do')}",
            f"🆔 ID: {record_id[:8]}..."
        ]
        
        bot.send_message(chat_id, "\n".join(summary_lines), parse_mode="Markdown")
        
        # Сповіщення виконавцю
        if performer:
            user = message.from_user
            creator_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or f"@{user.username}" or "менеджера"
            send_task_notification_to_performer(performer, creator_name, table, fields)
        
    except Exception as e:
        logger.error(f"Error creating task: {e}")
        bot.send_message(chat_id, f"❌ Помилка створення: {str(e)}")

def prepare_fields_safely(table: str, fields: Dict[str, Any], performer: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Безпечна підготовка полів без помилок 422"""
    clean_fields = {}
    
    logger.info(f"Preparing fields for {table}: {json.dumps(fields, ensure_ascii=False)}")
    
    # Основні текстові поля
    if fields.get("Task"):
        clean_fields["Task"] = str(fields["Task"])
    
    if fields.get("Description"):
        clean_fields["Description"] = str(fields["Description"])
    
    # Type of Task - тільки текст, НЕ linked record
    if fields.get("Type of Task"):
        clean_fields["Type of Task"] = str(fields["Type of Task"])
    
    # Status - завжди To Do
    clean_fields["Status"] = "To Do"
    
    # Dead Line - тільки дата
    if fields.get("Dead Line"):
        clean_fields["Dead Line"] = str(fields["Dead Line"])
    
    # Performer - linked record
    if performer and performer.get("id"):
        clean_fields["Performer"] = [{"id": performer["id"]}]
        logger.info(f"Using performer: {performer['Name']} ({performer['id']})")
    elif fields.get("performer_name"):
        # Шукаємо по імені
        people = load_people()
        for person in people:
            if person.get("Name", "").lower() == fields["performer_name"].lower():
                clean_fields["Performer"] = [{"id": person["id"]}]
                logger.info(f"Found performer by name: {person['Name']} ({person['id']})")
                break
        else:
            logger.warning(f"Performer not found: {fields['performer_name']}")
    
    # Специфічні поля
    if table == TABLE_PRODUCTION_TASKS:
        if fields.get("Channel"):
            clean_fields["Channel"] = str(fields["Channel"])
        if fields.get("Content Production"):
            clean_fields["Content Production"] = str(fields["Content Production"])
        if fields.get("Reference"):
            clean_fields["Reference"] = str(fields["Reference"])
    
    elif table == TABLE_PROJECT_TASKS:
        if fields.get("Priority"):
            clean_fields["Priority"] = str(fields["Priority"])
        if fields.get("Reference"):
            clean_fields["Reference"] = str(fields["Reference"])
    
    # Cost - завжди 0 для нових
    clean_fields["Actual Cost"] = 0
    
    logger.info(f"Final clean fields: {json.dumps(clean_fields, ensure_ascii=False)}")
    return clean_fields

# ============================================
# ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ СОСТОЯНИЙ
# ============================================

# Глобальні змінні для станів
PENDING_TASK_CONFIRMATION = {}
PENDING_TASK_EDIT = {}
PENDING_DUPLICATE_HANDLING = {}  # Обробка дублікатів
PENDING_PERFORMER: Dict[int, Dict[str, Any]] = {}
PENDING_TABLE_ACTION: Dict[int, Dict[str, Any]] = {}
PENDING_TASK_CLOSURE = {}
PENDING_NAME_CHOICE = {}
PENDING_TASK_CREATION = {}  # Нова система поетапного створення

# ============================================
# ФУНКЦИИ ПОДТВЕРЖДЕНИЯ ОПЕРАЦИЙ С ТАБЛИЦАМИ
# ============================================

def request_table_action_confirmation(message: telebot.types.Message, action: str, table: str, filters: Dict[str, Any]):
    """СУПЕР-УМНАЯ функция запроса подтверждения с поиском задач по контексту"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    user_text = message.text or ""
    
    # НОВЫЙ АЛГОРИТМ: Ищем задачи по ключевым словам из сообщения пользователя
    try:
        # Извлекаем ключевые слова для поиска задач
        search_keywords = []
        user_lower = user_text.lower()
        
        # Ищем упоминания видов задач
        if any(word in user_lower for word in ["видео", "video"]):
            search_keywords.append("video")
        if any(word in user_lower for word in ["таскер", "tasker"]):
            search_keywords.append("таскер")
        if any(word in user_lower for word in ["сайт", "website", "код", "code"]):
            search_keywords.append("сайт")
        
        # Ищем упоминания исполнителей
        performer_mentioned = None
        name_mappings = {
            "славик": "Славік Зверянський",
            "вадим": "Вадим Кожан", 
            "назар": "Назар Ушаков",
            "виталий": "Віталій Югов",
            "артур": "Артур Овчаров"
        }
        
        for short_name, full_name in name_mappings.items():
            if short_name in user_lower:
                performer_mentioned = full_name
                break
        
        # Формируем умные фильтры для поиска
        smart_filters = {}
        if performer_mentioned:
            smart_filters["performer_name"] = performer_mentioned
        if search_keywords:
            smart_filters["task_contains"] = search_keywords[0]
        
        # Ищем задачи с умными фильтрами
        found_records = []
        
        # Поиск в указанной таблице или обеих
        search_tables = [table] if table and table != "auto" else ["Production Tasks", "Project Tasks"]
        
        for search_table in search_tables:
            try:
                data = query_from_airtable_smart(search_table, smart_filters, user_text)
                table_records = data.get("records", [])
                
                # Фильтруем только активные задачи для закрытия
                for record in table_records:
                    fields = record.get("fields", {})
                    status = fields.get("Status", "")
                    if status not in ["Done", "Completed", "Closed"]:
                        found_records.append({
                            "id": record["id"],
                            "table": search_table,
                            "fields": fields
                        })
                        
            except Exception as e:
                logger.error(f"Error searching {search_table}: {e}")
        
        if not found_records:
            bot.send_message(chat_id, f"❌ Задачі для операції '{action}' не знайдено.\n\n💡 Спробуйте більш конкретний запит або перевірте чи є активні задачі.")
            return
            
        action_emoji = "❌" if action == "delete" else "✅"
        action_text = "ВИДАЛИТИ" if action == "delete" else "ЗАКРИТИ"
        action_verb = "видалення" if action == "delete" else "закриття"
        
        confirmation_lines = [
            f"{action_emoji} **ПІДТВЕРДЖЕННЯ {action_text.upper()}**",
            "",
            f"🔍 **Знайдено задач:** {len(found_records)}",
            ""
        ]
        
        # Показываем найденные задачи (максимум 5)
        for i, record_info in enumerate(found_records[:5]):
            fields = record_info["fields"]
            table_name = record_info["table"]
            task_name = fields.get("Task", "Без назви")[:50]
            
            # Получаем исполнителя
            performer = "Не призначено"
            if table_name == "Production Tasks":
                performer_ids = fields.get("Performer", [])
                if performer_ids:
                    # Ищем имя исполнителя по ID
                    people = load_people()
                    for person in people:
                        if person.get("id") in performer_ids:
                            performer = person.get("Name", "Невідомий")
                            break
            else:  # Project Tasks
                performer_field = fields.get("Performer", [])
                if isinstance(performer_field, list) and performer_field:
                    performer = performer_field[0]
            
            status = fields.get("Status", "Unknown")
            table_emoji = "📹" if "Production" in table_name else "📋"
            
            confirmation_lines.append(f"**{i+1}.** {table_emoji} {task_name}")
            confirmation_lines.append(f"   👤 {performer} | 📊 {status}")
            
        if len(found_records) > 5:
            confirmation_lines.append(f"   ... і ще {len(found_records) - 5} задач")
            
        confirmation_lines.extend([
            "",
            f"⚠️ **УВАГА:** Ця операція {action_verb} {len(found_records)} задач!",
            "",
            "❓ **Підтвердити операцію?**",
            f"✅ `так` - {action_text.lower()} задачі",
            "❌ `ні` - скасувати"
        ])
        
        bot.send_message(chat_id, "\n".join(confirmation_lines), parse_mode="Markdown")
        
        # Сохраняем состояние для подтверждения
        PENDING_TABLE_ACTION[user_id] = {
            "action": action,
            "records": found_records,
            "original_message": user_text,
            "search_info": f"Знайдено {len(found_records)} задач по запиту"
        }
        
    except Exception as e:
        logger.error(f"Error in smart table action confirmation: {e}")
        bot.send_message(chat_id, f"❌ Помилка при підготовці операції: {e}")

def handle_table_action_confirmation(message: telebot.types.Message, text: str) -> bool:
    """Обрабатывает подтверждение действий с таблицами с СУПЕР-УМНЫМ поиском"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TABLE_ACTION:
        return False
        
    action_data = PENDING_TABLE_ACTION[user_id]
    action = action_data["action"]
    found_records = action_data["records"]  # Новая структура!
    
    response = text.lower().strip()
    
    if response in ["так", "yes", "да", "y", "підтверджую", "ok"]:
        # Выполняем действие
        try:
            success_count = 0
            failed_count = 0
            
            for record_info in found_records:
                record_id = record_info.get("id")
                table_name = record_info.get("table")
                
                if not record_id or not table_name:
                    failed_count += 1
                    continue
                    
                try:
                    if action == "delete":
                        # Удаляем запись
                        airtable_delete_record(table_name, record_id)
                        logger.info(f"Deleted record {record_id} from {table_name}")
                    else:  # close
                        # Закрываем задачу
                        update_fields = {"Status": "Done"}
                        airtable_update_record(table_name, record_id, update_fields)
                        logger.info(f"Closed record {record_id} in {table_name}")
                    
                    success_count += 1
                except Exception as e:
                    logger.error(f"Error processing record {record_id}: {e}")
                    failed_count += 1
            
            # Отчет о результатах
            action_text = "видалено" if action == "delete" else "закрито"
            result_lines = [
                f"✅ **ОПЕРАЦІЯ ЗАВЕРШЕНА**",
                "",
                f"✅ **Успішно {action_text}:** {success_count}",
            ]
            
            if failed_count > 0:
                result_lines.append(f"❌ **Помилок:** {failed_count}")
                
            # Показываем какие задачи были обработаны
            if success_count > 0:
                result_lines.extend([
                    "",
                    "📋 **Оброблені задачі:**"
                ])
                
                count = 0
                for record_info in found_records:
                    if count >= 3:  # Показываем максимум 3
                        break
                    fields = record_info.get("fields", {})
                    task_name = fields.get("Task", "Без назви")[:40]
                    table_emoji = "📹" if "Production" in record_info.get("table", "") else "📋"
                    result_lines.append(f"• {table_emoji} {task_name}")
                    count += 1
                
                if success_count > 3:
                    result_lines.append(f"• ... і ще {success_count - 3}")
                
            bot.send_message(chat_id, "\n".join(result_lines), parse_mode="Markdown")
            
        except Exception as e:
            logger.error(f"Error executing table action: {e}")
            bot.send_message(chat_id, f"❌ Помилка виконання операції: {e}")
            
        finally:
            PENDING_TABLE_ACTION.pop(user_id)
            
    elif response in ["ні", "no", "нет", "n", "скасувати", "cancel"]:
        PENDING_TABLE_ACTION.pop(user_id)
        action_text = "видалення" if action == "delete" else "закриття"
        bot.send_message(chat_id, f"❌ Операцію {action_text} скасовано")
    else:
        bot.send_message(chat_id, "❓ Відповідь `так` або `ні`")
        
    return True

def handle_task_confirmation(message: telebot.types.Message, text: str) -> bool:
    """ПОКРАЩЕНА обробка підтвердження з вибором таблиці"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TASK_CONFIRMATION:
        return False
    
    confirmation_data = PENDING_TASK_CONFIRMATION[user_id]
    plan = confirmation_data["plan"]
    performer = confirmation_data["performer"]
    fields = confirmation_data["fields"]
    
    response = text.lower().strip()
    
    if response in ["так", "yes", "да", "y", "ok", "добре", "правильно", "створити"]:
        # Створюємо задачу
        PENDING_TASK_CONFIRMATION.pop(user_id)
        create_confirmed_task_old_way(message, plan, performer)
        
    elif response in ["ні", "no", "нет", "n", "неправильно", "змінити"]:
        # Показуємо меню редагування
        PENDING_TASK_CONFIRMATION.pop(user_id)
        show_edit_menu(message, plan)
        
    elif response in ["проект", "project", "project tasks"]:
        # Перемикаємо на Project Tasks
        plan["table"] = TABLE_PROJECT_TASKS
        PENDING_TASK_CONFIRMATION.pop(user_id)
        bot.send_message(chat_id, "📋 Перемикаю на Project Tasks...")
        enhanced_plan = auto_fill_task_parameters(plan, load_people())
        show_smart_confirmation_enhanced(message, enhanced_plan)
        
    elif response in ["продакшн", "production", "production tasks", "відео", "video"]:
        # Перемикаємо на Production Tasks
        plan["table"] = TABLE_PRODUCTION_TASKS
        PENDING_TASK_CONFIRMATION.pop(user_id)
        bot.send_message(chat_id, "📹 Перемикаю на Production Tasks...")
        enhanced_plan = auto_fill_task_parameters(plan, load_people())
        show_smart_confirmation_enhanced(message, enhanced_plan)
        
    else:
        bot.send_message(chat_id, "❓ Відповідь:\n• `так` - створити\n• `ні` - змінити\n• `проект` - Project Tasks\n• `продакшн` - Production Tasks")
    
    return True

def create_confirmed_task_old_way(message: telebot.types.Message, plan: Dict[str, Any], performer: Optional[Dict[str, Any]]):
    """ПОВНІСТЮ ВИПРАВЛЕНА ВЕРСІЯ з ВИВЧЕНИМИ таблицями"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    table = plan.get("table")
    fields = plan.get("fields", {})
    
    try:
        bot.send_message(chat_id, f"📝 Створюю задачу в *{table}*...", parse_mode="Markdown")
        
        # ПЕРЕВІРКА НА ДУБЛІКАТИ З ВИБОРОМ
        task_name = fields.get("Task", "")
        if task_name and check_task_duplicate(table, task_name):
            # Зберігаємо стан для обробки вибору
            PENDING_DUPLICATE_HANDLING[user_id] = {
                "plan": plan,
                "performer": performer,
                "table": table,
                "original_task_name": task_name
            }
            
            bot.send_message(
                chat_id,
                f"⚠️ **Задача з назвою '{task_name}' вже існує!**\n\n"
                f"Що робити?\n\n"
                f"1️⃣ `перейменувати` - створити з іншою назвою\n"
                f"2️⃣ `створити` - створити з тією ж назвою\n"
                f"3️⃣ `скасувати` - не створювати задачу",
                parse_mode="Markdown"
            )
            return
        
        clean_fields = {}
        
        # Task - multilineText (ЗАВЖДИ ПОТРІБНО)
        if fields.get("Task"):
            # АНАЛІЗ ЗАДАЧІ ЗА ШАБЛОНАМИ З ТАБЛИЦІ
            task_name = str(fields["Task"])
            analyzed_task = analyze_task_from_templates(task_name)
            clean_fields["Task"] = analyzed_task.get("enhanced_name", task_name)
        else:
            clean_fields["Task"] = "Нова задача"
        
        # Description - multilineText  
        if fields.get("Description"):
            clean_fields["Description"] = str(fields["Description"])
        
        # ОБРОБКА ПО ТАБЛИЦЯХ
        if table == "Production Tasks":
            # Status для Production
            clean_fields["Status"] = "To Do"
            
            # Performer як multipleRecordLinks
            if performer and performer.get("id"):
                clean_fields["Performer"] = [performer["id"]]
            
            # TYPE OF TASK - LINKED RECORD до Type of Task table (тільки якщо є ID)
            task_type_id = determine_production_task_type(task_name)
            if task_type_id:
                # Перевіряємо чи це дійсно ID (починається з rec)
                if isinstance(task_type_id, str) and task_type_id.startswith("rec"):
                    clean_fields["Type of Task"] = [task_type_id]
                else:
                    logger.warning(f"Invalid Type of Task ID: {task_type_id}, skipping")
            # Якщо не знайшли - не додаємо (Airtable може створити автоматично або буде помилка)
            
            # CHANNEL - аналіз за шаблонами
            channel = determine_production_channel(task_name)
            if channel:
                clean_fields["Channel"] = channel
            
            # CONTENT PRODUCTION - якщо є в шаблонах
            content_prod = analyzed_task.get("content_production")
            if content_prod:
                clean_fields["Content Production"] = content_prod
            
            # Dead Line для Production (формат M/D/YYYY)
            if fields.get("Dead Line"):
                clean_fields["Dead Line"] = convert_date_to_us_format(fields["Dead Line"])
                
        elif table == "Project Tasks":
            # Status для Project 
            clean_fields["Status"] = "To Do"
            
            # Performer для Project Tasks - это multipleRecordLinks с ID записей!
            if performer:
                performer_name = performer.get("Name", "")
                
                # Получаем данные People для поиска ID
                people_data = load_people()
                person_record = None
                
                # Ищем точное совпадение имени
                for person in people_data:
                    person_name = person.get("Name", "").strip()
                    if person_name.lower() == performer_name.strip().lower():
                        person_record = person
                        break
                
                # Если точного нет - ищем частичное совпадение
                if not person_record:
                    for person in people_data:
                        person_name = person.get("Name", "").strip().lower()
                        performer_lower = performer_name.strip().lower()
                        if performer_lower in person_name or person_name in performer_lower:
                            person_record = person
                            break
                
                if person_record:
                    # КРИТИЧНО: Project Tasks Performer - это multipleRecordLinks с ID!
                    clean_fields["Performer"] = [person_record.get("id")]
                    logger.info(f"Project Tasks Performer ID: {person_record.get('id')} ({person_record.get('Name')})")
                else:
                    logger.warning(f"No Person record found for: {performer_name}")
            
            # ИСПРАВЛЯЮ Type of Task для Project Tasks
            clean_fields["Type of Task"] = ["Project Task"]  # МАССИВ!
            
            # Priority для Project Tasks
            if fields.get("Priority"):
                priority = fields["Priority"]
                # Исправляем маппинг приоритетов
                if priority == "High":
                    clean_fields["Priority"] = "Hight"  # Точное написание в Airtable
                elif priority in ["Urgent", "Hight", "Normal"]:
                    clean_fields["Priority"] = priority
                else:
                    clean_fields["Priority"] = "Normal"
            else:
                # Автоматическое определение приоритета
                task_text = str(fields.get("Task", "")).lower()
                if any(word in task_text for word in ["срочно", "urgent", "критично", "термін"]):
                    clean_fields["Priority"] = "Urgent"
                elif any(word in task_text for word in ["важливо", "high", "приоритет", "важно"]):
                    clean_fields["Priority"] = "Hight"  # Точное написание
                else:
                    clean_fields["Priority"] = "Normal"
            
            # Type of Task - ТІЛЬКИ валідні значення
            task_type = fields.get("Type of Task", "Project Task")
            if task_type in ["Project Task", "Personal Task"]:
                clean_fields["Type of Task"] = task_type
            else:
                clean_fields["Type of Task"] = "Project Task"  # За замовчуванням
            
            # Part of Milestone - визначаємо за контентом
            milestone = determine_milestone_from_task(fields.get("Task", ""))
            if milestone:
                clean_fields["Part of Milestone"] = milestone
        
        logger.info(f"Creating in {table} with fields: {json.dumps(clean_fields, ensure_ascii=False, indent=2)}")
        
        # Створюємо через airtable_create
        created = airtable_create(table, clean_fields)
        record_id = created.get("id")
        
        # Показуємо успіх
        table_emoji = "📹" if table == "Production Tasks" else "📋"
        
        summary_lines = [
            f"✅ **ЗАДАЧА УСПІШНО СТВОРЕНА!** {table_emoji}",
            "",
            f"📋 **{clean_fields.get('Task', 'Задача')}**"
        ]
        
        if clean_fields.get("Description"):
            desc = clean_fields["Description"][:50] + "..." if len(clean_fields["Description"]) > 50 else clean_fields["Description"]
            summary_lines.append(f"📝 {desc}")
            
        summary_lines.append(f"👤 **Виконавець:** {performer['Name'] if performer else 'Не призначено'}")
        summary_lines.append(f"📊 **Статус:** To Do")
        
        if clean_fields.get("Dead Line"):
            summary_lines.append(f"⏰ **Дедлайн:** {clean_fields['Dead Line']}")
        if clean_fields.get("Priority"):
            priority_emoji = {"Normal": "🔶", "Hight": "🔺", "Urgent": "🔥"}
            emoji = priority_emoji.get(clean_fields["Priority"], "")
            summary_lines.append(f"⚡ **Пріоритет:** {emoji} {clean_fields['Priority']}")
        if clean_fields.get("Channel"):
            summary_lines.append(f"📺 **Канал:** {clean_fields['Channel']}")
        if clean_fields.get("Part of Milestone"):
            summary_lines.append(f"🎯 **Етап:** {clean_fields['Part of Milestone'][:40]}...")
        
        summary_lines.extend([
            "",
            f"🆔 **ID:** `{record_id[:8]}...`",
            f"📅 **Створено:** {get_current_time().strftime('%H:%M')}"
        ])
        
        success_message = "\n".join(summary_lines)
        bot.send_message(chat_id, success_message, parse_mode="Markdown")
        
        # Зберігаємо в історію
        if task_name and record_id:
            save_task_record_with_user(task_name, table, chat_id, record_id, user_id)
        
        # Сповіщення виконавцю
        if performer:
            user = message.from_user
            creator_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or f"@{user.username}" or "менеджера"
            send_task_notification_to_performer(performer, creator_name, table, fields)
        
    except Exception as e:
        logger.error(f"Error creating task: {e}")
        bot.send_message(chat_id, f"❌ Помилка створення: {str(e)}\n\nПоля: {json.dumps(clean_fields, ensure_ascii=False, indent=2) if 'clean_fields' in locals() else 'N/A'}")

def analyze_task_from_templates(task_name: str) -> Dict[str, Any]:
    """Аналізує задачу на основі шаблонів з таблиць"""
    task_lower = task_name.lower()
    
    # Шаблони з реальних Production Tasks
    if "slot review" in task_lower or "слот" in task_lower:
        return {
            "enhanced_name": f"{task_name}",
            "content_production": extract_content_production_name(task_name),
            "type": "Long Video Edit",
            "channel": "Casquad | YT"
        }
    
    if "casino review" in task_lower or "казино" in task_lower:
        return {
            "enhanced_name": f"{task_name}",
            "content_production": extract_content_production_name(task_name),
            "type": "Web Article", 
            "channel": "Casquad | Web"
        }
    
    if "short" in task_lower or "шорт" in task_lower:
        return {
            "enhanced_name": f"{task_name}",
            "type": "Short Video Edit",
            "channel": "Hype Up"
        }
    
    if "design" in task_lower or "дизайн" in task_lower:
        return {
            "enhanced_name": f"{task_name}",
            "type": "Design",
            "channel": "Pixel Bloom"
        }
    
    return {"enhanced_name": task_name}

def extract_content_production_name(task_name: str) -> str:
    """Витягує назву для Content Production поля"""
    # Видаляємо префікси типу "Teaser -" 
    name = task_name.replace("Teaser -", "").strip()
    return name

def determine_production_task_type(task_name: str) -> Optional[str]:
    """Визначає Type of Task ID для Production Tasks на основі аналізу"""
    task_lower = task_name.lower()
    
    # MAPPED IDS з Type of Task таблиці
    type_mapping = {
        "design": "rec1GZf7wV9mOZ6Kw",  # Design
        "video generation": "rec3ZewJHrKU2ECwj",  # Video Generation  
        "filming": "rec6fk9eLg70GF3Cb",  # Filming Long Video
        "short video edit": "rec7akS9IkeZBTDbL",  # Short Video Edit
        "web article": "rec8MoDOvxN8jKF2Q",  # Web Article
        "long video edit": "rec9iaInnzBhm7CqZ",  # Long Video Edit
        "script": "recCRWJRGuF2j8I8m",  # Script Short Video
        "teaser": "recDObj5hrOiBkKto",  # Video Teaser
        "development": "recFkZP1nmeUKwIXt"  # Development
    }
    
    if any(word in task_lower for word in ["дизайн", "design", "thumbnail", "ui"]):
        return type_mapping["design"]
    elif any(word in task_lower for word in ["short", "шорт"]):
        return type_mapping["short video edit"]  
    elif any(word in task_lower for word in ["review", "огляд", "video"]) and "short" not in task_lower:
        return type_mapping["long video edit"]
    elif any(word in task_lower for word in ["teaser", "тизер"]):
        return type_mapping["teaser"]
    elif any(word in task_lower for word in ["article", "стаття", "casino", "казино"]):
        return type_mapping["web article"]
    elif any(word in task_lower for word in ["розробка", "development", "таскер", "код"]):
        return type_mapping["development"]
    
    return type_mapping["long video edit"]  # За замовчуванням

def determine_production_channel(task_name: str) -> Optional[str]:
    """Визначає Channel для Production Tasks"""
    task_lower = task_name.lower()
    
    # Валідні канали з Airtable
    if any(word in task_lower for word in ["web", "article", "casino", "стаття"]):
        return "Casquad | Web"
    elif any(word in task_lower for word in ["short", "шорт", "hype"]):
        return "Hype Up"
    elif any(word in task_lower for word in ["music", "музика", "song"]):
        return "Music"
    elif any(word in task_lower for word in ["design", "дизайн", "pixel"]):
        return "Pixel Bloom"
    elif any(word in task_lower for word in ["timeless", "cuts"]):
        return "Timeless Cuts"
    else:
        return "Casquad | YT"  # За замовчуванням

def determine_milestone_from_task(task_name: str) -> Optional[str]:
    """Визначає Part of Milestone для Project Tasks"""
    task_lower = task_name.lower()
    
    if any(word in task_lower for word in ["таскер", "airtable", "трекінг", "канбан"]):
        return "Трекінг завдань (Airtable)"
    elif any(word in task_lower for word in ["розробка", "development", "архітектура"]):
        return "Архітектура автоматизації"
    elif any(word in task_lower for word in ["дизайн", "інтерфейс", "ui"]):
        return "Покращення інтерфейсів Airtable"
    elif any(word in task_lower for word in ["автоматизація", "automation"]):
        return "Автоматизація збору статистики"
    elif any(word in task_lower for word in ["команда", "розвиток", "roadmap"]):
        return "Roadmap розвитку команди"
    elif any(word in task_lower for word in ["документація", "confluence"]):
        return "Документація (Confluence)"
    
    return None  # Не обов'язкове поле

def convert_date_to_us_format(date_str: str) -> str:
    """Конвертує дату в формат M/D/YYYY"""
    try:
        from datetime import datetime
        if "-" in date_str:  # YYYY-MM-DD → M/D/YYYY
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            return dt.strftime("%m/%d/%Y")
        else:
            return date_str
    except:
        return date_str

def check_task_duplicate(table: str, task_name: str) -> bool:
    """ПОКРАЩЕНА перевірка дублікатів з обробкою помилок"""
    if not task_name or not table:
        return False
        
    try:
        # Шукаємо задачі з такою ж назвою
        safe_name = task_name.replace('"', '\\"').replace("'", "\\'")
        filter_formula = f'{{Task}} = "{safe_name}"'
        
        data = airtable_query(table, max_records=5, filter_formula=filter_formula)
        records = data.get("records", [])
        
        if records:
            logger.info(f"Found {len(records)} duplicate tasks with name: {task_name}")
            return True
        return False
        
    except Exception as e:
        logger.error(f"Error checking duplicates: {e}")
        # При помилці не блокуємо створення
        return False

def sanitize_fields_v6_way(table: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    """ТОЧНА КОПІЯ з v6 - без змін, щоб працювало БЕЗ ПОМИЛОК"""
    f = dict(fields)
    
    # Видаляємо пусті значення
    clean_f = {}
    for k, v in f.items():
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue
        clean_f[k] = v
    f = clean_f
    
    # ВАЖЛИВО: статус завжди має бути валідний
    if "Status" in f and isinstance(f["Status"], str):
        st = f["Status"].strip()
        valid_statuses = ["Done", "Paused", "Rejected", "To Do", "In Progress", "Waiting (Third Party)"]
        if st not in valid_statuses:
            f["Status"] = "To Do"
    elif "Status" not in f:
        f["Status"] = "To Do"
    
    # Priority для Project Tasks  
    if table == TABLE_PROJECT_TASKS:
        if "Priority" in f and isinstance(f["Priority"], str):
            pr = f["Priority"].strip()
            valid_priorities = ["Low", "Medium", "High", "Urgent"]
            if pr not in valid_priorities:
                f["Priority"] = "Medium"
        elif "Priority" not in f:
            f["Priority"] = "Medium"
    
    # НЕ ДОДАЄМО автоматично Channel - тільки якщо користувач дав
    
    return f

def show_edit_menu(message: telebot.types.Message, plan: Dict[str, Any]):
    """Показує меню редагування параметрів"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    table = plan.get("table", "")
    fields = plan.get("fields", {})
    
    table_emoji = "📹" if table == TABLE_PRODUCTION_TASKS else "📋"
    
    menu_lines = [
        f"🔧 **Що змінити?** {table_emoji}",
        "",
        f"1️⃣ Назва: `{fields.get('Task', 'Не задано')}`",
        f"2️⃣ Опис: `{fields.get('Description', 'Не задано')[:50]}...`",
        f"3️⃣ Тип: `{fields.get('Type of Task', 'Не задано')}`",
        f"4️⃣ Виконавець: `{plan.get('performer', {}).get('Name', 'Не задано')}`",
        f"5️⃣ Дедлайн: `{fields.get('Dead Line', 'Не задано')}`"
    ]
    
    if table == TABLE_PRODUCTION_TASKS:
        menu_lines.append(f"6️⃣ Канал: `{fields.get('Channel', 'Не задано')}`")
    else:
        menu_lines.append(f"6️⃣ Пріоритет: `{fields.get('Priority', 'Не задано')}`")
    
    menu_lines.extend([
        "",
        "💡 **Напиши номер що змінити:**",
        "Наприклад: `1` для зміни назви"
    ])
    
    bot.send_message(chat_id, "\n".join(menu_lines), parse_mode="Markdown")
    
    # Зберігаємо стан редагування
    PENDING_TASK_EDIT[user_id] = {
        "plan": plan,
        "step": "menu"
    }

def handle_task_edit(message: telebot.types.Message, text: str) -> bool:
    """ПОКРАЩЕНА обробка редагування задачі з вибором виконавця"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TASK_EDIT:
        return False
    
    edit_data = PENDING_TASK_EDIT[user_id]
    plan = edit_data["plan"]
    fields = plan.get("fields", {})
    table = plan.get("table", "")
    
    # ОБРОБКА ВИБОРУ ВИКОНАВЦЯ
    if edit_data["step"] == "selecting_performer":
        people_list = edit_data.get("people", [])
        
        if text.lower().strip() == "назад":
            PENDING_TASK_EDIT.pop(user_id)
            show_smart_confirmation_enhanced(message, plan)
            return True
        
        # Спроба вибору по номеру
        try:
            choice = int(text.strip())
            if table == "Project Tasks":
                if 1 <= choice <= len(people_list):
                    selected_name = people_list[choice - 1]
                    # Створюємо фейкового performer для Project Tasks
                    plan["performer"] = {"Name": selected_name, "id": None}
                    bot.send_message(chat_id, f"✅ Виконавець змінено на: **{selected_name}**", parse_mode="Markdown")
                    PENDING_TASK_EDIT.pop(user_id)
                    show_smart_confirmation_enhanced(message, plan)
                    return True
            else:  # Production Tasks
                if 1 <= choice <= len(people_list):
                    selected_person = people_list[choice - 1]
                    plan["performer"] = selected_person
                    bot.send_message(chat_id, f"✅ Виконавець змінено на: **{selected_person['Name']}**", parse_mode="Markdown")
                    PENDING_TASK_EDIT.pop(user_id)
                    show_smart_confirmation_enhanced(message, plan)
                    return True
        except ValueError:
            pass
        
        # Пошук по імені
        search_name = text.strip()
        people = load_people()
        candidates = find_performer_candidates(search_name, people)
        
        if candidates:
            selected_performer = candidates[0]
            plan["performer"] = selected_performer
            bot.send_message(chat_id, f"✅ Виконавець змінено на: **{selected_performer['Name']}**", parse_mode="Markdown")
            PENDING_TASK_EDIT.pop(user_id)
            show_smart_confirmation_enhanced(message, plan)
        else:
            bot.send_message(chat_id, f"❌ Виконавець '{search_name}' не знайдений. Спробуй ще раз або напиши `назад`")
        
        return True
    
    # СТАРА ЛОГІКА РЕДАГУВАННЯ
    if edit_data["step"] == "menu":
        # Вибір що редагувати
        if text.lower().strip() == "готово":
            PENDING_TASK_EDIT.pop(user_id)
            show_smart_confirmation_enhanced(message, plan)
            return True
        
        try:
            choice = int(text.strip())
        except ValueError:
            bot.send_message(chat_id, "❌ Введи номер пункту (1-6) або `готово`")
            return True
        
        if choice == 1:
            edit_data["editing"] = "Task"
            bot.send_message(chat_id, f"📝 **Нова назва задачі:**\n\nПоточна: `{fields.get('Task', '')}`")
        elif choice == 2:
            edit_data["editing"] = "Description"
            bot.send_message(chat_id, f"📋 **Новий опис:**\n\nПоточний: `{fields.get('Description', '')}`")
        elif choice == 3:
            # Виконавець - показуємо меню вибору
            PENDING_TASK_EDIT.pop(user_id)
            show_performer_selection_menu(message, plan)
            return True
        elif choice == 4:
            edit_data["editing"] = "Dead Line"
            bot.send_message(chat_id, f"⏰ **Новий дедлайн:**\n\nПоточний: `{fields.get('Dead Line', '')}`\n\nФормат: YYYY-MM-DD (наприклад: 2024-12-25)")
        elif choice == 5:
            if table == "Production Tasks":
                edit_data["editing"] = "Channel"
                bot.send_message(chat_id, f"📺 **Новий канал:**\n\nПоточний: `{fields.get('Channel', '')}`\n\nВаріанти: Casquad | YT, Casquad | Web, Hype Up, Music, Pixel Bloom")
            else:  # Project Tasks
                edit_data["editing"] = "Priority"
                bot.send_message(chat_id, f"⚡ **Новий пріоритет:**\n\nПоточний: `{fields.get('Priority', '')}`\n\nВаріанти: Normal, Hight, Urgent")
        elif choice == 6:
            if table == "Production Tasks":
                edit_data["editing"] = "Type of Task"
                bot.send_message(chat_id, f"🏷️ **Новий тип:**\n\nПоточний: `{fields.get('Type of Task', '')}`\n\nПриклади: Video Edit, Design, Development")
            else:  # Project Tasks
                edit_data["editing"] = "Part of Milestone"
                bot.send_message(chat_id, f"🎯 **Новий етап:**\n\nПоточний: `{fields.get('Part of Milestone', '')}`\n\nПриклади: Трекінг завдань (Airtable), Архітектура автоматизації")
        else:
            bot.send_message(chat_id, "❌ Вибери номер від 1 до 6")
            return True
        
        edit_data["step"] = "editing"
        
    elif edit_data["step"] == "editing":
        # Оновлення значення
        editing_field = edit_data["editing"]
        new_value = text.strip()
        
        if editing_field == "Dead Line":
            # Валідація дати
            if not validate_date_format(new_value):
                bot.send_message(chat_id, "❌ Невірний формат дати! Використай YYYY-MM-DD")
                return True
            fields[editing_field] = new_value
            bot.send_message(chat_id, f"✅ {editing_field} змінено на: **{new_value}**", parse_mode="Markdown")
        else:
            # Звичайне поле
            fields[editing_field] = new_value
            bot.send_message(chat_id, f"✅ {editing_field} змінено на: **{new_value}**", parse_mode="Markdown")
        
        # Показуємо оновлене підтвердження
        PENDING_TASK_EDIT.pop(user_id)
        show_smart_confirmation_enhanced(message, plan)
    
    return True

def validate_date_format(date_str: str) -> bool:
    """Валідація формату дати YYYY-MM-DD"""
    try:
        datetime.strptime(date_str, '%Y-%m-%d')
        return True
    except ValueError:
        return False

def format_records_beautifully(table_name: str, data: Dict[str, Any], limit: int = 10) -> str:
    """Красиве форматування задач з правильною обробкою linked records"""
    recs = data.get("records", [])[:limit]
    if not recs:
        return f"📭 У таблиці «{table_name}» записів не знайдено."

    table_emoji = "📹" if "Production" in table_name else "📋"
    lines = [f"{table_emoji} **{table_name}** ({len(recs)} записів):", ""]

    for i, record in enumerate(recs, start=1):
        fields = record.get("fields", {})
        if not fields:
            continue
            
        # Основна інформація
        task = fields.get("Task", "Без назви")
        description = fields.get("Description", "")
        status = fields.get("Status", "")
        
        # Правильна обробка Performer
        performer = "Не призначено"
        performer_field = fields.get("Performer")
        
        # Для Production Tasks - це multipleRecordLinks
        if "Production" in table_name and isinstance(performer_field, list) and performer_field:
            try:
                # Отримуємо ім'я виконавця за ID
                performer_id = performer_field[0]
                performer_record = airtable_get_record("People", performer_id)
                if performer_record and "fields" in performer_record:
                    performer = performer_record["fields"].get("Name", "Невідомо")
                else:
                    performer = f"ID: {performer_id[:8]}"
            except:
                performer = "Помилка завантаження"
        
        # Для Project Tasks - це multipleSelects (список імен)
        elif "Project" in table_name and isinstance(performer_field, list) and performer_field:
            performer = ", ".join(performer_field)
        elif isinstance(performer_field, str) and performer_field:
            performer = performer_field
        
        # Статус з емодзі
        status_emoji = {
            "To Do": "🔴",
            "In Progress": "🟡", 
            "Done": "✅",
            "Paused": "⏸️"
        }.get(status, "⚪")
        
        # Заголовок задачі
        lines.append(f"**{i}. {task}** {status_emoji}")
        
        # Опис якщо є
        if description:
            short_desc = description[:80] + "..." if len(description) > 80 else description
            lines.append(f"   📝 {short_desc}")
        
        # Виконавець і статус
        lines.append(f"   👤 {performer} | 📊 {status}")
        
        # Додаткові поля залежно від таблиці
        if "Production" in table_name:
            channel = fields.get("Channel", "")
            deadline = fields.get("Dead Line", "")
            if channel:
                lines.append(f"   📺 Канал: {channel}")
            if deadline:
                lines.append(f"   ⏰ Дедлайн: {deadline}")
        else:  # Project Tasks
            priority = fields.get("Priority", "")
            deadline = fields.get("Dead Line", "")
            if priority:
                priority_emoji = {"Normal": "🔶", "Hight": "🔺", "Urgent": "🔥"}.get(priority, "")
                lines.append(f"   {priority_emoji} Пріоритет: {priority}")
            if deadline:
                lines.append(f"   ⏰ Дедлайн: {deadline}")
        
        lines.append("")  # Пуста лінія між задачами

    return "\n".join(lines)

def airtable_get_record(table_name: str, record_id: str) -> Dict[str, Any]:
    """Отримання одного запису з Airtable за ID"""
    try:
        url = f"https://api.airtable.com/v0/{AIRTABLE_BASE_ID}/{requests.utils.quote(table_name)}/{record_id}"
        resp = requests.get(url, headers=airtable_headers(json_mode=False), timeout=30)
        if resp.status_code == 200:
            return resp.json()
    except Exception as e:
        logger.error(f"Error getting record {record_id}: {e}")
    return {}

def search_across_all_tables_beautiful(filters: Dict[str, Any], preferred_table: Optional[str] = None) -> str:
    """Красивий пошук по всіх таблицях з логуванням"""
    search_order = [TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS]
    if preferred_table in search_order:
        search_order = [preferred_table] + [t for t in search_order if t != preferred_table]
    
    search_results = []
    total_found = 0
    
    logger.info(f"Running combined search across tables {search_order} with filters: {filters}")
    
    for table_name in search_order:
        try:
            data = query_from_airtable(table_name, filters)
            records = data.get("records", [])
            if records:
                total_found += len(records)
                formatted = format_records_beautifully(table_name, data, 5)
                search_results.append(formatted)
        except Exception as e:
            logger.error(f"Error searching {table_name}: {e}")
    
    if not search_results:
        return "📭 **Результат пошуку**\n\nНічого не знайдено в жодній таблиці."
    
    header = f"🔍 **Результат пошуку** (знайдено {total_found} записів)\n\n"
    return header + "\n".join(search_results)

def clear_user_state(user_id: int) -> bool:
    cleared = False
    for state_dict in [
        PENDING_TASK_CONFIRMATION,
        PENDING_TASK_EDIT,
        PENDING_DUPLICATE_HANDLING,
        PENDING_PERFORMER,
        PENDING_TABLE_ACTION,
        PENDING_TASK_CLOSURE,
        PENDING_TASK_CREATION,
    ]:
        if user_id in state_dict:
            state_dict.pop(user_id, None)
            cleared = True
    return cleared
def start_task_creation_wizard(message: telebot.types.Message, initial_plan: Dict[str, Any]):
    """Запуск майстра створення задачі з поетапним збором"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    # Визначаємо таблицю якщо не визначена
    table = initial_plan.get("table")
    if not table or table not in (TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS):
        fields = initial_plan.get("fields", {})
        task_name = fields.get("Task", "").lower()
        type_task = fields.get("Type of Task", "").lower()
        
        production_keywords = ["video", "відео", "монтаж", "edit", "design", "дизайн", "filming"]
        project_keywords = ["development", "розробка", "код", "meeting", "планування"]
        
        if any(word in task_name or word in type_task for word in production_keywords):
            table = TABLE_PRODUCTION_TASKS
        else:
            table = TABLE_PROJECT_TASKS
    
    # Починаємо збір даних
    wizard_data = {
        "table": table,
        "fields": initial_plan.get("fields", {}),
        "step": 1,
        "max_step": 7 if table == TABLE_PRODUCTION_TASKS else 6,
        "required_fields": get_required_fields_for_table(table)
    }
    
    PENDING_TASK_CREATION[user_id] = wizard_data
    ask_next_field(message, wizard_data)

def get_required_fields_for_table(table: str) -> List[Dict[str, Any]]:
    """Повертає список обов'язкових полів для таблиці"""
    common_fields = [
        {"name": "Task", "question": "📝 Як називатиметься задача?", "example": "Video For Product Launch"},
        {"name": "Description", "question": "📋 Опиши детально що потрібно зробити:", "example": "Змонтувати 2-хв відео з інтро і аутро"},
        {"name": "Type of Task", "question": "🏷️ Який тип задачі?", "example": "Video Edit, Design, Development"},
        {"name": "Performer", "question": "👤 Хто виконавець? (ім'я або @username)", "example": "@vadym або Вадим"},
        {"name": "Dead Line", "question": "⏰ Коли дедлайн? (формат: 2024-12-25)", "example": "2024-12-31"}
    ]
    
    if table == TABLE_PRODUCTION_TASKS:
        common_fields.append({
            "name": "Channel", 
            "question": "📺 Який канал/напрямок?", 
            "example": "Video, Web, Design, Marketing"
        })
        common_fields.append({
            "name": "Reference", 
            "question": "🔗 Посилання на референс? (опціонально, можна пропустити)", 
            "example": "https://drive.google.com/... або 'немає'"
        })
    else:  # PROJECT_TASKS
        common_fields.append({
            "name": "Priority", 
            "question": "⚡ Який пріоритет?", 
            "example": "Low, Medium, High, Urgent"
        })
        common_fields.append({
            "name": "Reference", 
            "question": "🔗 Посилання на документи? (опціонально)", 
            "example": "https://... або 'немає'"
        })
    
    return common_fields

def ask_next_field(message: telebot.types.Message, wizard_data: Dict[str, Any]):
    """Запитує наступне поле"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    current_step = wizard_data["step"]
    required_fields = wizard_data["required_fields"]
    collected_fields = wizard_data["fields"]
    
    # Знаходимо наступне незаповнене поле
    next_field = None
    for i, field_info in enumerate(required_fields):
        field_name = field_info["name"]
        if not collected_fields.get(field_name) and not collected_fields.get(f"{field_name.lower()}_name"):
            next_field = field_info
            wizard_data["step"] = i + 1
            break
    
    if not next_field:
        # Всі поля зібрані - створюємо задачу
        finish_task_creation(message, wizard_data)
        return
    
    # Формуємо питання
    progress = f"({wizard_data['step']}/{len(required_fields)})"
    table_emoji = "📹" if wizard_data["table"] == TABLE_PRODUCTION_TASKS else "📋"
    
    question_text = (
        f"{table_emoji} **Створення задачі** {progress}\n\n"
        f"{next_field['question']}\n\n"
        f"💡 Приклад: `{next_field['example']}`"
    )
    
    # Додаткова інформація для спеціальних полів
    if next_field["name"] == "Type of Task":
        # Показуємо доступні типи
        existing_types = get_available_task_types()
        if existing_types:
            question_text += f"\n\n📚 Доступні типи:\n{existing_types[:200]}..."
    
    bot.send_message(chat_id, question_text, parse_mode="Markdown")

def handle_wizard_response(message: telebot.types.Message, text: str) -> bool:
    """Обробка відповіді в майстрі створення"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TASK_CREATION:
        return False
    
    wizard_data = PENDING_TASK_CREATION[user_id]
    required_fields = wizard_data["required_fields"]
    current_step = wizard_data["step"]
    
    if current_step > len(required_fields):
        return False
    
    field_info = required_fields[current_step - 1]
    field_name = field_info["name"]
    
    # Обробляємо відповідь
    response = text.strip()
    
    # Спеціальна обробка для різних полів
    if field_name == "Dead Line":
        # Валідація дати
        if not validate_date_format(response):
            bot.send_message(
                chat_id, 
                "❌ Невірний формат дати!\n\n"
                "Використай формат: YYYY-MM-DD\n"
                "Приклад: 2024-12-31\n\n"
                "Спробуй ще раз:"
            )
            return True
    
    elif field_name == "Reference":
        # Reference опціонально
        if response.lower() in ["немає", "нет", "no", "skip", "пропустити"]:
            response = ""
    
    elif field_name == "Performer":
        # Шукаємо виконавця
        people = load_people()
        candidates = find_performer_candidates(response, people)
        
        if len(candidates) > 1:
            lines = ["🔍 Знайшов кількох виконавців:"]
            for i, p in enumerate(candidates, start=1):
                lines.append(f"{i}) {p['Name']} ({p.get('Position', '')}) {p.get('Telegram', '')}")
            lines.append("\nВідправ номер потрібного виконавця:")
            
            bot.send_message(chat_id, "\n".join(lines))
            
            # Зберігаємо кандидатів для вибору
            wizard_data["performer_candidates"] = candidates
            return True
        
        elif len(candidates) == 1:
            wizard_data["selected_performer"] = candidates[0]
            wizard_data["fields"]["performer_name"] = candidates[0]["Name"]
        else:
            bot.send_message(
                chat_id,
                f"❌ Не знайшов виконавця: {response}\n\n"
                f"Спробуй написати ім'я або @username по-іншому:"
            )
            return True
    
    # Обробка вибору виконавця по номеру
    elif "performer_candidates" in wizard_data:
        try:
            choice = int(response)
            candidates = wizard_data["performer_candidates"]
            if 1 <= choice <= len(candidates):
                selected = candidates[choice - 1]
                wizard_data["selected_performer"] = selected
                wizard_data["fields"]["performer_name"] = selected["Name"]
                wizard_data.pop("performer_candidates", None)
            else:
                bot.send_message(chat_id, "❌ Номер поза діапазоном, спробуй ще раз:")
                return True
        except ValueError:
            bot.send_message(chat_id, "❌ Введи номер виконавця:")
            return True
    
    # Зберігаємо відповідь
    if field_name != "Performer" or "performer_candidates" not in wizard_data:
        wizard_data["fields"][field_name] = response
        
        # Переходимо до наступного поля
        wizard_data["step"] += 1
        ask_next_field(message, wizard_data)
    
    return True

def finish_task_creation(message: telebot.types.Message, wizard_data: Dict[str, Any]):
    """Завершення створення задачі"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    try:
        table = wizard_data["table"]
        fields = wizard_data["fields"]
        performer = wizard_data.get("selected_performer")
        
        # Створюємо задачу
        created = create_task_in_airtable_enhanced(table, fields, performer)
        record_id = created.get("id")
        
        # Зберігаємо в історію
        task_name = fields.get("Task", "")
        if task_name and record_id:
            save_task_record_with_user(task_name, table, chat_id, record_id, user_id)
            save_chat_memory(chat_id, user_id, "", "", f"Створена задача: {task_name}")
        
        # Показуємо результат
        table_emoji = "📹" if table == TABLE_PRODUCTION_TASKS else "📋"
        created_fields = created.get("fields", {})
        
        summary_lines = [
            f"✅ **Задача створена!** {table_emoji}",
            "",
            f"📋 **{created_fields.get('Task', task_name)}**",
            f"📝 Опис: {created_fields.get('Description', '')[:100]}...",
            f"👤 Виконавець: {created_fields.get('Performer', 'Призначено')}",
            f"⏰ Дедлайн: {created_fields.get('Dead Line', '')}",
            f"📊 Статус: {created_fields.get('Status', 'To Do')}"
        ]
        
        bot.send_message(chat_id, "\n".join(summary_lines), parse_mode="Markdown")
        
        # Сповіщення виконавцю
        if performer:
            user = message.from_user
            creator_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or f"@{user.username}" or "менеджера"
            send_task_notification_to_performer(performer, creator_name, table, fields)
        
    except Exception as e:
        logger.error(f"Error creating task: {e}")
        bot.send_message(chat_id, f"❌ Помилка створення: {str(e)}")
    finally:
        # Очищаємо стан
        PENDING_TASK_CREATION.pop(user_id, None)

def get_available_task_types() -> str:
    """Отримати доступні типи задач"""
    try:
        types_data = airtable_query(TABLE_TYPE_OF_TASK, max_records=20)
        types_list = []
        for record in types_data.get("records", []):
            task_type = record.get("fields", {}).get("Type of Task")
            if task_type:
                types_list.append(task_type)
        
        return ", ".join(types_list[:10])
    except:
        return "Video Edit, Design, Development, Management"

def apply_plan_with_performer(message: telebot.types.Message, plan: Dict[str, Any], performer: Optional[Dict[str, Any]]) -> None:
    chat_id = message.chat.id
    user = message.from_user
    user_id = message.from_user.id
    
    action = plan.get("action")
    table = plan.get("table")
    fields = plan.get("fields") or {}
    filters = plan.get("filters") or {}
    duplicate_check = plan.get("duplicate_check", True)
    
    if table not in (TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS, TABLE_TYPE_OF_TASK, TABLE_PEOPLE):
        bot.send_message(chat_id, f"❌ Невідома таблиця: {table}")
        return
    
    if action not in ("create", "query", "update", "close", "delete"):
        bot.send_message(chat_id, f"❌ Невідома дія: {action}")
        return
    
    # Додавання виконавця
    if performer and table in (TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS):
        fields["Performer"] = performer["Name"]
    
    # CREATE з покращеною логікою
    if action == "create":
        # ПЕРЕВІРКА ПРАВ ДОСТУПУ
        can_create, error_msg = check_task_creation_permission(user_id, plan.get("performer_hint"))
        if not can_create:
            bot.send_message(chat_id, error_msg)
            return
        
        task_name = fields.get("Task", "")
        
        # Перевірка дублікатів З УРАХУВАННЯМ РОЛІ
        if duplicate_check and task_name and check_task_duplicate_by_role(task_name, table, user_id):
            user_role = get_user_role(user_id)
            if user_role in (ROLE_ADMIN, ROLE_MANAGER):
                warning_text = f"⚠️ Подібна задача вже створювалася в системі сьогодні.\n\n"
            else:
                warning_text = f"⚠️ Ви вже створювали подібну задачу сьогодні.\n\n"
            
            bot.send_message(
                chat_id,
                warning_text + f"Якщо все одно хочете створити, напишіть: *створити примусово*",
                parse_mode="Markdown"
            )
            return
        
        # Автоматичне визначення таблиці якщо не вказано
        if not table or table not in (TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS):
            task_lower = task_name.lower()
            type_of_task = fields.get("Type of Task", "").lower()
            
            # Логіка визначення таблиці
            production_keywords = ["video", "відео", "монтаж", "edit", "съемка", "filming", "generation", "design", "дизайн"]
            project_keywords = ["development", "розробка", "meeting", "зустріч", "planning", "планування", "specification", "analysis"]
            
            if any(word in task_lower or word in type_of_task for word in production_keywords):
                table = TABLE_PRODUCTION_TASKS
                bot.send_message(chat_id, "📹 Автоматично визначено як Production задача")
            elif any(word in task_lower or word in type_of_task for word in project_keywords):
                table = TABLE_PROJECT_TASKS
                bot.send_message(chat_id, "📋 Автоматично визначено як Project задача")
            else:
                # За замовчуванням Project
                table = TABLE_PROJECT_TASKS
                bot.send_message(chat_id, "📋 За замовчуванням створюється Project задача")
        
        bot.send_message(chat_id, f"📝 Створюю задачу в *{table}*...", parse_mode="Markdown")
        
        try:
            # Використовуємо покращену функцію створення
            created = create_task_in_airtable_enhanced(table, fields, performer)
            record_id = created.get("id")
            
            # Зберігаємо запис про задачу З USER_ID
            if task_name and record_id:
                save_task_record_with_user(task_name, table, chat_id, record_id, user_id)
                save_chat_memory(chat_id, user_id, "", "", f"Створена задача: {task_name}")
            
            user_role = get_user_role(user_id)
            role_emoji = {"admin": "👑", "manager": "🎯", "performer": "⚡"}.get(user_role, "👤")
            
            # Показуємо створену задачу
            created_fields = created.get("fields", {})
            summary_lines = [
                f"✅ Задача створена! {role_emoji}",
                "",
                f"📋 **{created_fields.get('Task', task_name)}**",
                f"📝 Опис: {created_fields.get('Description', 'Без опису')[:100]}{'...' if len(created_fields.get('Description', '')) > 100 else ''}",
                f"👤 Виконавець: {created_fields.get('Performer', 'Не призначено') if isinstance(created_fields.get('Performer'), str) else 'Призначено'}",
                f"📊 Статус: {created_fields.get('Status', 'To Do')}",
                f"⏰ Дедлайн: {created_fields.get('Dead Line', 'Не встановлено')}"
            ]
            
            bot.send_message(chat_id, "\n".join(summary_lines), parse_mode="Markdown")
            
            # Сповіщення виконавцю
            if performer and table in (TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS):
                creator_mention = f"{user.first_name or ''} {user.last_name or ''}".strip() or f"@{user.username}" or "менеджера"
                send_task_notification_to_performer(performer, creator_mention, table, fields)
                
        except Exception as e:
            logger.exception("Помилка створення: %s", e)
            bot.send_message(chat_id, f"❌ Помилка створення: {str(e)}")
        return
    
    # QUERY
    if action == "query":
        # Перевірка прав на перегляд
        user_role = get_user_role(message.from_user.id)
        search_filters = dict(filters or {})
        preferred_table = table if table in (TABLE_PRODUCTION_TASKS, TABLE_PROJECT_TASKS) else None
        
        if user_role == ROLE_PERFORMER:
            performer_id = message.from_user.id
            me = find_person_by_telegram_id(performer_id)
            if me:
                my_name = me.get("fields", {}).get("Name", "")
                if my_name:
                    existing_filters = search_filters.get("filter_formula", "")
                    my_filter = f'FIND("{my_name}", {{Performer}}) > 0'
                    if existing_filters:
                        search_filters["filter_formula"] = f"AND({existing_filters}, {my_filter})"
                    else:
                        search_filters["filter_formula"] = my_filter
            bot.send_message(chat_id, "📦 Завантажую ваші задачі в обох таблицях... ⚡", parse_mode="Markdown")
        else:
            target_info = preferred_table or "двох таблицях"
            bot.send_message(chat_id, f"📦 Шукаю задачі у *{target_info}*...", parse_mode="Markdown")
        
        try:
            result_text = search_across_all_tables_beautiful(search_filters, preferred_table)
            bot.send_message(chat_id, result_text, parse_mode="Markdown")
            save_chat_memory(chat_id, user_id, message.text, f"Пошук задач ({preferred_table or 'обидві таблиці'})")
        except Exception as e:
            logger.exception("Помилка запиту: %s", e)
            bot.send_message(chat_id, f"❌ Помилка запиту: {str(e)}")
        return
    
    # CLOSE / DELETE
    if action in ("close", "delete"):
        try:
            msg, _ = close_or_delete_task(action, table, filters)
            bot.send_message(chat_id, msg)
        except Exception as e:
            logger.exception("Помилка зміни статусу: %s", e)
            bot.send_message(chat_id, f"❌ Помилка зміни статусу: {str(e)}")
        return

# ============================================
# 🎙 ВИПРАВЛЕНА ОБРОБКА ГОЛОСУ
# ============================================

def transcribe_voice_fixed(file_bytes: bytes) -> str:
    """ВИПРАВЛЕНА функція розпізнавання голосу з перевіркою розміру"""
    if not ASSEMBLYAI_API_KEY or ASSEMBLYAI_API_KEY == "YOUR_KEY_HERE":
        logger.error("AssemblyAI API key not configured")
        return ""
    
    # Перевірка розміру файлу (макс 25MB)
    if len(file_bytes) > 25 * 1024 * 1024:
        logger.error(f"File too large: {len(file_bytes)} bytes")
        return ""
    
    headers = {
        "authorization": ASSEMBLYAI_API_KEY,
        "content-type": "application/octet-stream"
    }

    try:
        # 1) upload з правильними заголовками
        up_resp = requests.post(
            "https://api.assemblyai.com/v2/upload",
            headers=headers,
            data=file_bytes,
            timeout=120,
        )
        up_resp.raise_for_status()
        upload_url = up_resp.json()["upload_url"]
        logger.info(f"File uploaded successfully: {upload_url}")

        # 2) create transcript з правильною конфігурацією
        transcript_headers = {
            "authorization": ASSEMBLYAI_API_KEY,
            "content-type": "application/json"
        }
        
        # ВИПРАВЛЕНО: не можна використовувати language_detection і language_code одночасно
        payload = {
            "audio_url": upload_url,
            "language_code": "ru"  # Українська (без language_detection)
        }
        
        tr_resp = requests.post(
            "https://api.assemblyai.com/v2/transcript",
            headers=transcript_headers,
            json=payload,
            timeout=60,
        )
        tr_resp.raise_for_status()
        tr_data = tr_resp.json()
        tr_id = tr_data["id"]
        logger.info(f"Transcript created: {tr_id}")

        # 3) poll результату
        max_attempts = 60  # Збільшуємо час очікування
        for attempt in range(max_attempts):
            s_resp = requests.get(
                f"https://api.assemblyai.com/v2/transcript/{tr_id}",
                headers=transcript_headers,
                timeout=30,
            )
            s_resp.raise_for_status()
            data = s_resp.json()
            status = data.get("status")
            
            logger.info(f"Attempt {attempt + 1}: status = {status}")
            
            if status == "completed":
                text = data.get("text", "")
                logger.info(f"Transcription completed: {text}")
                return text
            elif status == "error":
                error_msg = data.get("error", "Unknown error")
                logger.error(f"AssemblyAI transcription error: {error_msg}")
                return ""
            elif status in ["queued", "processing"]:
                time.sleep(2)  # Короткі інтервали
            else:
                logger.warning(f"Unknown status: {status}")
                time.sleep(2)
        
        logger.error("Transcription timeout")
        return ""
            
    except requests.exceptions.RequestException as e:
        logger.error(f"Request error in voice transcription: {e}")
        return ""
    except Exception as e:
        logger.error(f"Voice transcription error: {e}")
        return ""

def apply_plan_with_performer_smart(
    message: telebot.types.Message,
    plan: Dict[str, Any],
    performer: Optional[Dict[str, Any]],
) -> None:
    """РОЗУМНА обробка плану з кращим аналізом"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    user = message.from_user

    action = plan.get("action")
    table = plan.get("table")
    fields = plan.get("fields") or {}
    filters = plan.get("filters") or {}

    # Збереження в пам'ять
    try:
        context_summary = plan.get("context_summary", "")
        task_created = fields.get("Task", "") if action == "create" else ""
        user_message = message.text or ""
        save_chat_memory(chat_id, user_id, user_message, context_summary, task_created)
    except Exception as e:
        logger.error(f"Error saving chat memory: {e}")

    # РОЗУМНЕ ВИЗНАЧЕННЯ ТАБЛИЦІ з урахуванням контексту та пам'яті
    if not table or table == "null" or table is None:
        user_text = message.text or ""
        # Отримуємо контекст з пам'яті
        chat_memory = get_chat_memory(chat_id, limit=3)
        context_text = user_text.lower()
        
        # Додаємо контекст з попередніх повідомлень
        for mem in chat_memory:
            if mem.get("context"):
                context_text += " " + mem["context"].lower()
            if mem.get("task"):
                context_text += " " + mem["task"].lower()
        
        table = determine_best_table(context_text, fields)
        plan["table"] = table
        logger.info(f"Auto-determined table: {table} from context: {context_text[:100]}")

    # ВАЛІДАЦІЯ ТАБЛИЦІ з покращеним визначенням
    valid_tables = ["Production Tasks", "Project Tasks"]
    if table not in valid_tables:
        logger.warning(f"Invalid table: {table}, determining from context")
        user_text = message.text or ""
        # Отримуємо більше контексту
        chat_memory = get_chat_memory(chat_id, limit=5)
        context_text = user_text.lower()
        for mem in chat_memory:
            if mem.get("context"):
                context_text += " " + mem["context"].lower()
        
        table = determine_best_table(context_text, fields)
        plan["table"] = table
        
        if not table or table not in valid_tables:
            # Якщо все одно не визначили - використовуємо за замовчуванням
            table = "Project Tasks"
            plan["table"] = table
            logger.warning(f"Using default table: {table}")
        
        bot.send_message(chat_id, f"✅ Обрано таблицю: **{table}**", parse_mode="Markdown")

    # CREATE
    if action == "create":
        enhanced_plan = auto_fill_task_parameters(plan, load_people())
        enhanced_plan["performer"] = performer
        show_smart_confirmation_enhanced(message, enhanced_plan)
        return

    # CLOSE / DELETE з підтвердженням
    if action in ("close", "delete"):
        request_table_action_confirmation(message, action, table, filters)
        return

    # QUERY с розумним пошуком по обеим таблицам
    if action == "query":
        try:
            user_text = message.text or ""
            # Используем улучшенный поиск с памятью
            enhanced_filters = enhanced_memory_search(chat_id, user_text)
            
            # Если фильтры пусты, используем базовые
            if not enhanced_filters:
                enhanced_filters = filters
            
            # Ищем во всех таблицах
            search_result = search_in_both_tables(enhanced_filters, user_text, 
                                                limit=int(filters.get("max_records", 10)))
            bot.send_message(chat_id, search_result, parse_mode="Markdown")
            
        except Exception as e:
            logger.error(f"Query error: {e}")
            bot.send_message(chat_id, f"❌ Помилка пошуку: {e}")
        return

def query_from_airtable_smart(table: str, filters: Dict[str, Any], user_text: str) -> Dict[str, Any]:
    """СУПЕР-УМНЫЙ пошук з контекстом та правильним пошуком по іменах"""
    max_records = int(filters.get("max_records") or 50)
    
    # Будуємо розумний фільтр
    filter_parts = []
    
    # КРИТИЧНЕ ВИПРАВЛЕННЯ: Пошук по виконавцю
    performer_name = filters.get("performer_name")
    if not performer_name and user_text:
        # Витягуємо імена з тексту
        user_lower = user_text.lower()
        name_mappings = {
            "славик": "Славік Зверянський",
            "славік": "Славік Зверянський", 
            "вадим": "Вадим Кожан",
            "назар": "Назар Ушаков",
            "виталий": "Віталій Югов",
            "виталій": "Віталій Югов",
            "артур": "Артур Овчаров",
            "саша": "Сашко Правдивий",
            "сашко": "Сашко Правдивий",
            "алина": "Аліна Гомонова",
            "аліна": "Аліна Гомонова",
            "андрей": "Андрій Бугайов",
            "андрій": "Андрій Бугайов",
            "ян": "Ян Борисов",
            "анатолий": "Анатолій Бугайов",
            "анатолій": "Анатолій Бугайов"
        }
        
        for short_name, full_name in name_mappings.items():
            if short_name in user_lower:
                performer_name = full_name
                break
    
    # Формируем фильтры для разных таблиц
    if table == "Production Tasks":
        # Production Tasks: Performer это linked records
        if performer_name:
            # Ищем ID исполнителя в People
            people = load_people()
            performer_id = None
            for person in people:
                if person.get("Name", "").lower() == performer_name.lower():
                    performer_id = person.get("id")
                    break
            
            if performer_id:
                filter_parts.append(f'FIND("{performer_id}", ARRAYJOIN({{Performer}}))')
                logger.info(f"Production search by performer ID: {performer_id}")
    
    elif table == "Project Tasks":
        # Project Tasks: Performer это ТОЖЕ multipleRecordLinks с ID!
        if performer_name:
            # Ищем ID исполнителя в People
            people = load_people()
            performer_id = None
            for person in people:
                person_name = person.get("Name", "").lower()
                if person_name == performer_name.lower() or performer_name.lower() in person_name:
                    performer_id = person.get("id")
                    break
            
            if performer_id:
                filter_parts.append(f'FIND("{performer_id}", ARRAYJOIN({{Performer}}))')
                logger.info(f"Project search by performer ID: {performer_id}")
            else:
                logger.warning(f"No performer ID found for: {performer_name}")
    
    # Пошук по назві задачі
    task_contains = filters.get("task_contains")
    if not task_contains and user_text and not performer_name:
        # Витягуємо ключові слова з запиту користувача
        keywords = extract_keywords_from_query(user_text)
        if keywords:
            task_contains = keywords[0]
    
    if task_contains:
        safe_text = task_contains.replace('"', '\\"')
        filter_parts.append(f'FIND("{safe_text}", {{Task}})')
    
    # Пошук по статусу
    status = filters.get("status")
    if status:
        safe_status = status.replace('"', '\\"')
        filter_parts.append(f'{{Status}}="{safe_status}"')
    
    # Формуємо фінальний фільтр
    if filter_parts:
        if len(filter_parts) == 1:
            filter_formula = filter_parts[0]
        else:
            filter_formula = "AND(" + ",".join(filter_parts) + ")"
    else:
        filter_formula = None
    
    logger.info(f"Final filter for {table}: {filter_formula}")
    return airtable_query(table, max_records=max_records, filter_formula=filter_formula)

def search_in_both_tables(filters: Dict[str, Any], user_text: str, limit: int = 10) -> str:
    """Улучшенный поиск по обеим таблицам сразу"""
    results = []
    total_found = 0
    
    for table_name in ["Production Tasks", "Project Tasks"]:
        try:
            data = query_from_airtable_smart(table_name, filters, user_text)
            records = data.get("records", [])
            
            if records:
                total_found += len(records)
                table_emoji = "📹" if table_name == "Production Tasks" else "📋"
                formatted = format_records_beautifully(table_name, data, limit=min(limit, len(records)))
                
                # Добавляем заголовок таблицы
                result_with_header = f"{table_emoji} **{table_name}** ({len(records)} задач)\n{formatted}"
                results.append(result_with_header)
                
        except Exception as e:
            logger.error(f"Error searching in {table_name}: {e}")
            continue
    
    if results:
        header = f"🔍 **РЕЗУЛЬТАТИ ПОШУКУ** (знайдено {total_found} задач)\n\n"
        return header + "\n\n".join(results)
    else:
        return "📭 Нічого не знайдено в жодній таблиці."

def enhanced_memory_search(chat_id: int, user_text: str) -> Dict[str, Any]:
    """Улучшенный поиск с использованием памяти чата"""
    # Получаем контекст из памяти
    chat_memory = get_chat_memory(chat_id, limit=5)
    context_keywords = []
    
    # Извлекаем ключевые слова из контекста
    for mem in chat_memory:
        if mem.get("context"):
            context_keywords.extend(extract_keywords_from_query(mem["context"]))
        if mem.get("task"):
            context_keywords.extend(extract_keywords_from_query(mem["task"]))
    
    # Добавляем ключевые слова из текущего запроса
    current_keywords = extract_keywords_from_query(user_text)
    all_keywords = current_keywords + context_keywords[:3]  # Ограничиваем контекст
    
    # Формируем улучшенные фильтры
    enhanced_filters = {}
    
    # Определяем тип поиска
    if any(word in user_text.lower() for word in ["мої", "мои", "my", "мене", "меня"]):
        # Поиск своих задач - нужен performer
        enhanced_filters["search_type"] = "my_tasks"
    elif any(word in user_text.lower() for word in ["активні", "активные", "в роботі", "в работе", "active"]):
        enhanced_filters["status"] = "In Progress"
    elif any(word in user_text.lower() for word in ["готові", "готовые", "завершені", "done", "completed"]):
        enhanced_filters["status"] = "Done"
    
    # Добавляем ключевые слова для поиска по задачам
    if all_keywords:
        enhanced_filters["task_contains"] = " ".join(all_keywords[:2])  # Берем топ 2 ключевых слова
    
    return enhanced_filters

def extract_keywords_from_query(text: str) -> List[str]:
    """Витягує ключові слова з запиту"""
    text_lower = text.lower()
    
    # Видаляємо службові слова
    stop_words = {"покажи", "показати", "дай", "які", "задачі", "задач", "у", "в", "на", "мої", "мене", "я", "є", "та", "і", "або", "для", "з", "до"}
    
    words = [word.strip(".,!?") for word in text_lower.split()]
    keywords = [word for word in words if word not in stop_words and len(word) > 2]
    
    return keywords[:3]  # Повертаємо топ 3 ключових слова

def show_smart_confirmation_enhanced(message: telebot.types.Message, plan: Dict[str, Any]) -> None:
    """ПОКРАЩЕНЕ підтвердження з перевіркою імен і вибором таблиці"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    table = plan.get("table")
    fields = plan.get("fields", {})
    performer = plan.get("performer")
    
    # ПЕРЕВІРКА НЕВІДОМИХ ІМЕН
    performer_status = "✅ Знайдено"
    performer_name = "Не призначено"
    performer_warning = ""
    
    if performer:
        performer_name = performer.get("Name", "")
        # Перевіряємо чи можемо використати ім'я (БЕЗ мапінгу)
        if table == "Project Tasks":
            mapped_name = get_mapped_performer_name(performer_name)
            if not mapped_name or mapped_name == "UNKNOWN":
                performer_status = "❌ НЕВІДОМЕ ІМ'я"
                performer_warning = f"\n⚠️ **УВАГА:** Ім'я '{performer_name}' не знайдено в системі!\n❌ **НЕ МОЖУ СТВОРИТИ** задачу з невідомим виконавцем."
            else:
                # Використовуємо реальне ім'я без мапінгу
                performer_name = mapped_name
        elif table == "Production Tasks":
            if not performer.get("id"):
                performer_status = "❌ НЕВІДОМЕ ІМ'я" 
                performer_warning = f"\n⚠️ **УВАГА:** Ім'я '{performer_name}' не знайдено в People!\n❌ **НЕ МОЖУ СТВОРИТИ** задачу з невідомим виконавцем."
    
    # РОЗУМНА ПЕРЕВІРКА ТАБЛИЦЬ
    task_name = fields.get("Task", "").lower()
    suggested_table = determine_best_table(task_name, fields)
    table_suggestion = ""
    if not table or table != suggested_table:
        table = suggested_table
        plan["table"] = table
        table_suggestion = f" *(автовизначено)*"
    
    table_emoji = "📹" if table == "Production Tasks" else "📋"
    
    confirmation_lines = [
        f"🔍 **ПЕРЕВІРКА ПЕРЕД СТВОРЕННЯМ** {table_emoji}",
        "",
        f"📋 **Назва:** {fields.get('Task', 'Не вказано')}",
    ]
    
    if fields.get("Description"):
        desc = fields["Description"][:60] + "..." if len(fields["Description"]) > 60 else fields["Description"]
        confirmation_lines.append(f"📝 **Опис:** {desc}")
    
    # БЛОК ВИКОНАВЦЯ З ПЕРЕВІРКОЮ
    confirmation_lines.extend([
        f"👤 **Виконавець:** {performer_name}",
        f"   {performer_status}"
    ])
    
    # БЛОК ТАБЛИЦІ З МОЖЛИВІСТЮ ЗМІНИ
    confirmation_lines.extend([
        "",
        f"📊 **Таблиця:** {table}{table_suggestion}",
        f"   {'📹 Production Tasks - відео/дизайн/контент' if table == 'Production Tasks' else '📋 Project Tasks - розробка/планування'}"
    ])
    
    if table == "Production Tasks":
        if fields.get("Channel"):
            confirmation_lines.append(f"📺 **Канал:** {fields['Channel']}")
        if fields.get("Type of Task"):
            confirmation_lines.append(f"🏷️ **Тип:** {fields['Type of Task']}")
    else:  # Project Tasks
        if fields.get("Priority"):
            priority_emoji = {"Normal": "🔶", "Hight": "🔺", "Urgent": "🔥"}
            emoji = priority_emoji.get(fields["Priority"], "")
            confirmation_lines.append(f"⚡ **Пріоритет:** {emoji} {fields['Priority']}")
        if fields.get("Part of Milestone"):
            confirmation_lines.append(f"🎯 **Етап:** {fields['Part of Milestone'][:40]}...")
    
    if fields.get("Dead Line"):
        confirmation_lines.append(f"⏰ **Дедлайн:** {fields['Dead Line']}")
    
    # ДОДАЄМО ПОПЕРЕДЖЕННЯ ПРО НЕВІДОМЕ ІМ'Я
    if performer_warning:
        confirmation_lines.append(performer_warning)
        confirmation_lines.extend([
            "",
            "🔧 **Що робити:**",
            "• `ні` - змінити виконавця",
            "• `таблиця` - змінити таблицю"
        ])
    else:
        confirmation_lines.extend([
            "",
            "❓ **Все правильно?**",
            "👍 `так` - створити задачу",
            "👎 `ні` - змінити параметри", 
            "🔄 `таблиця` - змінити таблицю",
            "👤 `виконавець` - змінити виконавця"
        ])
    
    bot.send_message(chat_id, "\n".join(confirmation_lines), parse_mode="Markdown")
    
    # Зберігаємо стан підтвердження
    PENDING_TASK_CONFIRMATION[user_id] = {
        "plan": plan,
        "performer": performer,
        "fields": fields,
        "can_create": performer_warning == ""  # Можна створювати тільки якщо немає попередження
    }

def get_existing_project_performers() -> List[str]:
    """Получает список существующих исполнителей из Project Tasks"""
    try:
        data = airtable_query("Project Tasks", max_records=50)
        performers = set()
        
        for record in data.get("records", []):
            performer_field = record.get("fields", {}).get("Performer", [])
            if isinstance(performer_field, list):
                for performer in performer_field:
                    if isinstance(performer, str) and performer.strip():
                        performers.add(performer.strip())
        
        return sorted(list(performers))
    except Exception as e:
        logger.error(f"Error getting existing performers: {e}")
        return []

def find_best_performer_match(search_name: str, existing_performers: List[str]) -> Optional[str]:
    """Находит лучшее совпадение исполнителя из существующих"""
    search_lower = search_name.lower()
    
    # Прямое совпадение
    for performer in existing_performers:
        if performer.lower() == search_lower:
            return performer
    
    # Частичное совпадение 
    for performer in existing_performers:
        performer_lower = performer.lower()
        # Проверяем вхождение имени или фамилии
        search_parts = search_lower.split()
        performer_parts = performer_lower.split()
        
        for search_part in search_parts:
            if len(search_part) > 2:  # Игнорируем короткие части
                for performer_part in performer_parts:
                    if search_part in performer_part or performer_part in search_part:
                        return performer
    
    return None

def get_mapped_performer_name(performer_name: str) -> str:
    """Повертає ім'я виконавця БЕЗ мапінгу - використовуємо реальні імена"""
    # ВАЛІДНІ ІМЕНА для Project Tasks (реальні імена без мапінгу)
    valid_project_performers = [
        "Назар Ушаков", "Вадим Кожан", "Віталій Югов", 
        "Артур Овчаров", "Славік Зверянський", "Сашко Правдивий", 
        "Аліна Гомонова", "Андрій Бугайов", "Ян Борисов",
        "Анатолій Бугайов"  # Якщо хтось вже використовує це ім'я
    ]
    
    # Перевіряємо чи вже є валідне ім'я
    if performer_name in valid_project_performers:
        return performer_name
    
    # Спробуємо знайти часткове співпадіння
    name_lower = performer_name.lower()
    for valid_name in valid_project_performers:
        if name_lower in valid_name.lower() or valid_name.lower() in name_lower:
            return valid_name
    
    return "UNKNOWN"  # Невідоме ім'я

def handle_task_confirmation_enhanced(message: telebot.types.Message, text: str) -> bool:
    """ПОКРАЩЕНА обробка підтвердження з блокуванням невідомих імен"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    if user_id not in PENDING_TASK_CONFIRMATION:
        return False
    
    confirmation_data = PENDING_TASK_CONFIRMATION[user_id]
    plan = confirmation_data["plan"]
    performer = confirmation_data["performer"]
    fields = confirmation_data["fields"]
    can_create = confirmation_data.get("can_create", True)
    
    response = text.lower().strip()
    
    if response in ["так", "yes", "да", "y", "ok", "добре", "правильно", "створити"]:
        if not can_create:
            bot.send_message(chat_id, "❌ **НЕ МОЖУ СТВОРИТИ** задачу з невідомим виконавцем!\n\n🔧 Спочатку виправ виконавця: `ні` → `3` → введи правильне ім'я")
            return True
        
        # Створюємо задачу
        PENDING_TASK_CONFIRMATION.pop(user_id)
        create_confirmed_task_old_way(message, plan, performer)
        
    elif response in ["ні", "no", "нет", "n", "неправильно", "змінити", "редагувати"]:
        # Показуємо меню редагування
        PENDING_TASK_CONFIRMATION.pop(user_id)
        show_edit_menu_enhanced(message, plan)
        
    elif response in ["таблиця", "table", "змінити таблицю", "інша таблиця"]:
        # ДІАЛОГ ЗМІНИ ТАБЛИЦІ
        current_table = plan.get("table", "Production Tasks")
        
        table_options = [
            "📹 **Production Tasks**",
            "   • Відео, дизайн, контент",
            "   • Монтаж, стрім-нарізки", 
            "   • Статті для сайту",
            "",
            "📋 **Project Tasks**", 
            "   • Розробка, код",
            "   • Планування, управління",
            "   • Системи, автоматизація",
            "",
            f"🔄 **Поточна таблиця:** {current_table}",
            "",
            "💬 **Яку таблицю обрати?**",
            "• `продакшн` або `1` - Production Tasks",
            "• `проєкт` або `2` - Project Tasks"
        ]
        
        bot.send_message(chat_id, "\n".join(table_options), parse_mode="Markdown")
        
        # Зберігаємо стан вибору таблиці
        PENDING_TASK_CONFIRMATION[user_id] = {
            **confirmation_data,
            "selecting_table": True
        }
        
    elif response in ["виконавець", "performer", "змінити виконавця", "інший виконавець"]:
        # Показуємо меню зміни виконавця
        PENDING_TASK_CONFIRMATION.pop(user_id)
        show_performer_selection_menu(message, plan)
        
    else:
        # Перевіряємо чи вибирає таблицю
        if confirmation_data.get("selecting_table"):
            new_table = None
            if response in ["продакшн", "production", "1", "відео", "контент"]:
                new_table = "Production Tasks"
            elif response in ["проєкт", "project", "2", "розробка", "код"]:
                new_table = "Project Tasks"
            
            if new_table:
                plan["table"] = new_table
                bot.send_message(chat_id, f"🔄 **Таблицю змінено на:** {new_table}", parse_mode="Markdown")
                show_smart_confirmation_enhanced(message, plan)
            else:
                bot.send_message(chat_id, "❓ Відповідь `продакшн` або `проєкт`")
        else:
            bot.send_message(chat_id, "❓ Відповідь: `так`, `ні`, `таблиця` або `виконавець`")
    
    return True

def show_performer_selection_menu(message: telebot.types.Message, plan: Dict[str, Any]):
    """Показує меню вибору виконавця"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    people = load_people()
    table = plan.get("table", "Production Tasks")
    
    menu_lines = [
        "👤 **ВИБІР ВИКОНАВЦЯ**",
        "",
        f"📊 Таблиця: {table}",
        ""
    ]
    
    # Показуємо доступних людей
    if table == "Project Tasks":
        menu_lines.append("📋 **Доступні для Project Tasks:**")
        valid_performers = ["Назар Ушаков", "Вадим Кожан", "Віталій Югов", "Артур Овчаров", "Славік Зверянський", "Сашко Правдивий", "Аліна Гомонова", "Андрій Бугайов", "Ян Борисов", "Анатолій Бугайов"]
        for i, name in enumerate(valid_performers, 1):
            menu_lines.append(f"{i}. {name}")
    else:
        menu_lines.append("📹 **Доступні для Production Tasks:**")
        for i, person in enumerate(people[:10], 1):
            menu_lines.append(f"{i}. {person['Name']} ({person.get('Position', '')})")
    
    menu_lines.extend([
        "",
        "💬 **Як вибрати:**",
        "• Напиши номер (1, 2, 3...)",
        "• Або ім'я виконавця",
        "• `назад` - повернутись"
    ])
    
    bot.send_message(chat_id, "\n".join(menu_lines), parse_mode="Markdown")
    
    # Зберігаємо стан вибору виконавця
    PENDING_TASK_EDIT[user_id] = {
        "plan": plan,
        "step": "selecting_performer",
        "people": people if table == "Production Tasks" else valid_performers
    }

def determine_best_table(task_name: str, fields: Dict[str, Any]) -> str:
    """Розумно визначає найкращу таблицю для задачі з урахуванням контексту"""
    if isinstance(task_name, str):
        task_lower = task_name.lower()
    else:
        task_lower = str(task_name).lower()
    
    description_lower = fields.get("Description", "").lower() if fields else ""
    type_task_lower = fields.get("Type of Task", "").lower() if fields else ""
    combined = f"{task_lower} {description_lower} {type_task_lower}"
    
    # Ключові слова для Production Tasks (з вагами)
    production_keywords = {
        "відео": 3, "video": 3, "edit": 2, "монтаж": 3, "дизайн": 2, "design": 2,
        "thumbnail": 2, "канал": 2, "channel": 2, "контент": 2, "content": 2,
        "slot": 2, "casino": 2, "review": 2, "огляд": 2, "стаття": 2, "article": 2,
        "short": 2, "шорт": 2, "teaser": 2, "тизер": 2, "filming": 2, "зйомка": 2,
        "графіка": 2, "graphics": 2, "монтаж": 3, "стрім": 1, "stream": 1
    }
    
    # Ключові слова для Project Tasks (з вагами)
    project_keywords = {
        "розробка": 3, "development": 3, "код": 3, "code": 3, "таскер": 2, "tasker": 2,
        "airtable": 2, "автоматизація": 2, "automation": 2, "система": 2, "system": 2,
        "проєкт": 2, "project": 2, "планування": 2, "planning": 2, "управління": 2,
        "архітектура": 2, "architecture": 2, "інтерфейс": 2, "interface": 2, "ui": 2,
        "api": 2, "база": 1, "database": 1, "бекенд": 2, "backend": 2
    }
    
    # Підрахунок балів з вагами
    production_score = sum(weight for keyword, weight in production_keywords.items() if keyword in combined)
    project_score = sum(weight for keyword, weight in project_keywords.items() if keyword in combined)
    
    logger.info(f"Table determination: production={production_score}, project={project_score}, text={combined[:100]}")
    
    if project_score > production_score:
        return "Project Tasks"
    elif production_score > 0:
        return "Production Tasks"
    else:
        # Якщо немає ключових слів - використовуємо за замовчуванням Project
        return "Project Tasks"

def show_edit_menu_enhanced(message: telebot.types.Message, plan: Dict[str, Any]):
    """ПОКРАЩЕНЕ меню редагування з кращим UX"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    table = plan.get("table", "")
    fields = plan.get("fields", {})
    
    table_emoji = "📹" if table == "Production Tasks" else "📋"
    
    menu_lines = [
        f"🔧 **РЕДАГУВАННЯ ЗАДАЧІ** {table_emoji}",
        "",
        f"**1️⃣ Назва**",
        f"   `{fields.get('Task', 'Не задано')}`",
        "",
        f"**2️⃣ Опис**",
        f"   `{(fields.get('Description', 'Не задано')[:50] + '...' if len(fields.get('Description', '')) > 50 else fields.get('Description', 'Не задано'))}`",
        "",
        f"**3️⃣ Виконавець**", 
        f"   `{plan.get('performer', {}).get('Name', 'Не призначено')}`",
        "",
        f"**4️⃣ Дедлайн**",
        f"   `{fields.get('Dead Line', 'Не задано')}`"
    ]
    
    if table == "Production Tasks":
        menu_lines.extend([
            "",
            f"**5️⃣ Канал**",
            f"   `{fields.get('Channel', 'Автовизначення')}`",
            "",
            f"**6️⃣ Тип задачі**",
            f"   `{fields.get('Type of Task', 'Автовизначення')}`"
        ])
    else:  # Project Tasks
        menu_lines.extend([
            "",
            f"**5️⃣ Пріоритет**",
            f"   `{fields.get('Priority', 'Normal')}`",
            "",
            f"**6️⃣ Етап проєкту**", 
            f"   `{fields.get('Part of Milestone', 'Автовизначення')[:30]}...`"
        ])
    
    menu_lines.extend([
        "",
        "💡 **Як редагувати:**",
        "• Напиши номер (1-6) що змінити",
        "• Або `готово` для збереження"
    ])
    
    bot.send_message(chat_id, "\n".join(menu_lines), parse_mode="Markdown")
    
    # Зберігаємо стан редагування
    PENDING_TASK_EDIT[user_id] = {
        "plan": plan,
        "step": "menu"
    }

# Оновлюємо старий обробник підтвердження
def handle_task_confirmation(message: telebot.types.Message, text: str) -> bool:
    """Переадресація на покращену версію"""
    return handle_task_confirmation_enhanced(message, text)

# Оновлюємо старий обробник голосу
@bot.message_handler(content_types=["voice", "audio"])
def handle_voice_enhanced(message: telebot.types.Message) -> None:
    """ВИПРАВЛЕНА обробка голосу"""
    chat_id = message.chat.id

    bot.send_message(chat_id, "🎙 Розпізнаю голос через AssemblyAI...")

    try:
        if message.content_type == "voice":
            file_id = message.voice.file_id
        else:
            file_id = message.audio.file_id

        file_info = bot.get_file(file_id)
        file_url = f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{file_info.file_path}"
        
        file_response = requests.get(file_url, timeout=120)
        file_response.raise_for_status()
        file_bytes = file_response.content

        text = transcribe_voice_fixed(file_bytes)
        if not text:
            bot.send_message(chat_id, "❌ Не вдалося розпізнати текст з голосового повідомлення.")
            return

        bot.send_message(chat_id, f"📝 Розпізнаний текст:\n*{text}*", parse_mode="Markdown")
        
        # Обробляємо як звичайний текст
        process_user_text(message, text)

    except Exception as e:
        logger.exception(f"Помилка при обробці голосового: {e}")
        bot.send_message(chat_id, f"❌ Помилка розпізнавання голосу: {str(e)}")

# ============================================
# 💡 ПОКРАЩЕНІ КОМАНДИ ІНТЕРФЕЙСУ
# ============================================

@bot.message_handler(commands=["close"])
def handle_close_request(message: telebot.types.Message) -> None:
    """Завершує поточний запит і очищує всі pending стани"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    # Очищаємо всі pending стани
    if user_id in PENDING_TASK_CONFIRMATION:
        PENDING_TASK_CONFIRMATION.pop(user_id)
        
    if user_id in PENDING_TASK_EDIT:
        PENDING_TASK_EDIT.pop(user_id)
        
    if user_id in PENDING_TABLE_ACTION:
        PENDING_TABLE_ACTION.pop(user_id)
    
    bot.send_message(chat_id, "✅ **Поточний запит завершено**\n\n💬 Можете почати новий діалог!", parse_mode="Markdown")

@bot.message_handler(commands=["mystatus"])
def handle_my_status(message: telebot.types.Message) -> None:
    """Мій статус і швидкі задачі"""
    user_id = message.from_user.id
    
    # Шукаємо користувача
    people = load_people()
    user_person = None
    for person in people:
        tg_id = person.get("Telegram ID", "").strip()
        if tg_id == str(user_id):
            user_person = person
            break
    
    if user_person:
        status_text = f"""
👤 **{user_person['Name']}**
🏢 {user_person.get('Position', 'Не вказано')}
🎯 {user_person.get('Team', 'Не вказано')}

📋 **Швидкі команди:**
• `мої задачі` - активні задачі
• `створи задачу` - нова задача
• `статус проектів` - огляд

🎤 Або просто скажи що потрібно!
"""
    else:
        status_text = """
❌ **Не знайдено в системі**

Зверніться до адміна для додавання в базу People.

💬 Поки що можете тільки переглядати задачі.
"""
    
    bot.send_message(message.chat.id, status_text, parse_mode="Markdown")

@bot.message_handler(commands=["quick"])
def handle_quick_actions(message: telebot.types.Message) -> None:
    """Швидкі дії"""
    quick_text = """
⚡ **ШВИДКІ ДІЇ**

📝 **Створення:**
• `відео Вадиму` - нова задача відео
• `дизайн терміново` - терміновий дизайн
• `код Назару` - задача розробки

🔍 **Пошук:**
• `мої` - мої задачі
• `в роботі` - активні задачі  
• `готові` - завершені

⏰ **Нагадування:**
• `нагадай о 15:00` - нагадування
• `дедлайн завтра` - нагадування про дедлайн

🎙 **Говори природно - я розумію!**
"""
    
    bot.send_message(message.chat.id, quick_text, parse_mode="Markdown")

# ============================================
# ЗАПУСК
# ============================================

if __name__ == "__main__":
    try:
        logger.info("Enhanced Tasker bot v8 is starting...")
        
        # Проверка необходимых модулей
        required_modules = ['telebot', 'requests', 'anthropic']
        missing_modules = []
        
        for module_name in required_modules:
            try:
                __import__(module_name)
            except ImportError:
                missing_modules.append(module_name)
        
        if missing_modules:
            print(f"❌ ОШИБКА: Отсутствуют обязательные модули: {', '.join(missing_modules)}")
            print("Установите их командой: pip install " + " ".join(missing_modules))
            sys.exit(1)
        
        # Инициализация базы данных
        init_db()
        
        # Запускаємо планувальник нагадувань
        start_reminder_scheduler()
        
        print("✅ Бот успешно запущен!")
        print("📱 Telegram Bot готов к работе")
        print("🔗 Airtable подключен")
        print("🤖 Claude AI активен")
        if schedule is not None:
            print("⏰ Напоминания включены")
        else:
            print("⚠️ Напоминания отключены (schedule не установлен)")
        
        # Запускаємо бота
        bot.infinity_polling(timeout=10, long_polling_timeout=5)
        
    except KeyboardInterrupt:
        print("\n🛑 Бот остановлен пользователем")
        
    except Exception as e:
        logger.exception(f"Critical error: {e}")
        print(f"❌ Критическая ошибка: {e}")
        print("Проверьте логи для подробностей")
        sys.exit(1)