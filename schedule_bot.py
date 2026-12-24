import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
    ConversationHandler,
)

# ==================== НАСТРОЙКИ ====================
TOKEN = "9181575370:AAHZ-MVYAc3IAKQtJBlFv4sf97R3OKrBkBM"
DATA_FILE = Path("schedules.json")
REMINDER_MINUTES_BEFORE = 10              # за сколько минут напоминать
MOSCOW = ZoneInfo("Europe/Moscow")        # московское время
# ===================================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

WAITING_SCHEDULE = 1

def now_moscow() -> datetime:
    """Текущее время по Москве"""
    return datetime.now(MOSCOW)

# ----------------- работа с данными -----------------
def load_data() -> dict:
    if DATA_FILE.exists():
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_data(data: dict):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ----------------- парсинг расписания -----------------
DAYS = {
    "понедельник": 0, "пн": 0,
    "вторник": 1, "вт": 1,
    "среда": 2, "ср": 2,
    "четверг": 3, "чт": 3,
    "пятница": 4, "пт": 4,
    "суббота": 5, "сб": 5,
    "воскресенье": 6, "вс": 6,
}

def parse_schedule(text: str) -> dict:
    result = {i: [] for i in range(7)}
    current_day = None

    for line in text.strip().splitlines():
        line = line.strip()
        if not line:
            continue

        lower = line.lower().rstrip(":")
        if lower in DAYS:
            current_day = DAYS[lower]
            continue

        if current_day is None:
            continue

        parts = line.split(maxsplit=1)
        if len(parts) == 2 and ":" in parts[0]:
            time_str, subject = parts
            time_str = time_str.replace(".", ":").strip()
            result[current_day].append((time_str, subject.strip()))

    for day in result:
        result[day].sort(key=lambda x: x[0])

    return result

# ----------------- команды -----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я бот-напоминалка об уроках.\n\n"
        "Как пользоваться:\n"
        "1. Отправь /set\n"
        "2. Пришли расписание текстом\n\n"
        "Пример:\n"
        "Понедельник:\n"
        "09:00 Математика\n"
        "10:00 Физика\n\n"
        "Также можно написать:\n"
        "напомни через 2 часа разморозить курицу\n\n"
        "Команды:\n"
        "/my — моё расписание\n"
        "/now — какой сейчас урок\n"
        "/next — какой следующий урок"
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)

async def set_schedule_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Отправь расписание одним сообщением.\n\n"
        "Формат:\n"
        "Понедельник:\n"
        "09:00 Математика\n"
        "10:00 Физика\n\n"
        "Вторник:\n"
        "09:00 Русский\n"
        "...\n\n"
        "Можно писать сокращённо: Пн, Вт, Ср..."
    )
    return WAITING_SCHEDULE

async def set_schedule_receive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text

    try:
        schedule = parse_schedule(text)
        data = load_data()
        data[user_id] = schedule
        save_data(data)

        total = sum(len(v) for v in schedule.values())
        if total == 0:
            await update.message.reply_text(
                "Не удалось найти уроки.\n"
                "Проверь формат и попробуй ещё раз (/set)."
            )
        else:
            await update.message.reply_text(
                f"✅ Расписание сохранено! Всего уроков: {total}\n"
                "Теперь я буду напоминать тебе о них."
            )
    except Exception as e:
        logger.exception(e)
        await update.message.reply_text(
            "Не получилось разобрать расписание.\n"
            "Проверь формат и попробуй ещё раз (/set)."
        )

    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Отменено.")
    return ConversationHandler.END

async def my_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    data = load_data()
    schedule = data.get(user_id)

    if not schedule:
        await update.message.reply_text("У тебя ещё нет расписания. Отправь /set")
        return

    day_names = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
    lines = []
    for day_num, lessons in schedule.items():
        if not lessons:
            continue
        lines.append(f"<b>{day_names[int(day_num)]}</b>")
        for t, subj in lessons:
            lines.append(f"  {t} — {subj}")
        lines.append("")

    await update.message.reply_text("\n".join(lines) or "Расписание пустое", parse_mode="HTML")

async def now_lesson(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    data = load_data()
    schedule = data.get(user_id)

    if not schedule:
        await update.message.reply_text("Сначала отправь расписание через /set")
        return

    now = now_moscow()
    weekday = now.weekday()
    current_time = now.strftime("%H:%M")

    lessons = schedule.get(str(weekday), schedule.get(weekday, []))
    if not lessons:
        await update.message.reply_text("Сегодня уроков нет 😴")
        return

    current = None
    for t, subj in lessons:
        if t <= current_time:
            current = (t, subj)
        else:
            break

    if current:
        await update.message.reply_text(f"Сейчас: <b>{current[1]}</b> (с {current[0]})", parse_mode="HTML")
    else:
        await update.message.reply_text("Сейчас уроков нет (ещё не начались)")

async def next_lesson(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    data = load_data()
    schedule = data.get(user_id)

    if not schedule:
        await update.message.reply_text("Сначала отправь расписание через /set")
        return

    now = now_moscow()
    weekday = now.weekday()
    current_time = now.strftime("%H:%M")

    lessons_today = schedule.get(str(weekday), schedule.get(weekday, []))
    for t, subj in lessons_today:
        if t > current_time:
            await update.message.reply_text(
                f"Следующий урок: <b>{subj}</b> в {t}",
                parse_mode="HTML"
            )
            return

    day_names = ["понедельник", "вторник", "среду", "четверг", "пятницу", "субботу", "воскресенье"]
    for offset in range(1, 8):
        day = (weekday + offset) % 7
        lessons = schedule.get(str(day), schedule.get(day, []))
        if lessons:
            t, subj = lessons[0]
            await update.message.reply_text(
                f"Следующий урок: <b>{subj}</b>\n"
                f"в {day_names[day]} в {t}",
                parse_mode="HTML"
            )
            return

    await update.message.reply_text("В расписании больше нет уроков 📭")

# ----------------- произвольные напоминания -----------------
TIME_UNITS = {
    "минуту": 1, "минуты": 1, "минут": 1,
    "час": 60, "часа": 60, "часов": 60,
    "день": 1440, "дня": 1440, "дней": 1440,
}

def parse_custom_reminder(text: str):
    """Парсит: напомни через 2 часа разморозить курицу"""
    low = text.lower().strip()
    m = re.match(r"напомни\s+через\s+(\d+)\s+(\w+)\s+(.+)", low)
    if not m:
        return None
    amount = int(m.group(1))
    unit = m.group(2)
    what = m.group(3).strip()
    if unit not in TIME_UNITS:
        return None
    total_minutes = amount * TIME_UNITS[unit]
    if total_minutes <= 0 or total_minutes > 60 * 24 * 30:  # максимум месяц
        return None
    return total_minutes, what

async def custom_reminder_job(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    chat_id = job.chat_id
    text = job.data
    await context.bot.send_message(
        chat_id,
        f"🔔 Напоминание: {text}"
    )

async def handle_custom_reminder(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    text = update.message.text or ""
    parsed = parse_custom_reminder(text)
    if not parsed:
        return False
    minutes, what = parsed
    when = now_moscow() + timedelta(minutes=minutes)
    context.job_queue.run_once(
        custom_reminder_job,
        when=when,
        chat_id=update.effective_chat.id,
        data=what,
        name=f"custom_{update.effective_user.id}_{int(when.timestamp())}"
    )
    await update.message.reply_text(
        f"✅ Напомню через {minutes} мин.: «{what}»\n"
        f"Время: {when.strftime('%d.%m %H:%M')}"
    )
    return True

# ----------------- напоминания уроков -----------------
async def check_and_remind(context: ContextTypes.DEFAULT_TYPE):
    data = load_data()
    now = now_moscow()
    weekday = now.weekday()
    current_time = now.strftime("%H:%M")
    remind_time = (now + timedelta(minutes=REMINDER_MINUTES_BEFORE)).strftime("%H:%M")

    for user_id, schedule in data.items():
        lessons = schedule.get(str(weekday), schedule.get(weekday, []))
        for t, subj in lessons:
            if t == remind_time:
                try:
                    await context.bot.send_message(
                        chat_id=int(user_id),
                        text=f"⏰ Через {REMINDER_MINUTES_BEFORE} минут начинается:\n<b>{subj}</b>",
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.warning(f"Не смог написать {user_id}: {e}")

            if t == current_time:
                try:
                    await context.bot.send_message(
                        chat_id=int(user_id),
                        text=f"🔔 Сейчас начинается: <b>{subj}</b>",
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.warning(f"Не смог написать {user_id}: {e}")

async def on_custom_reminder_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await handle_custom_reminder(update, context)

# ----------------- запуск -----------------
def main():
    app = Application.builder().token(TOKEN).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("set", set_schedule_start)],
        states={
            WAITING_SCHEDULE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, set_schedule_receive)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(conv)
    app.add_handler(CommandHandler("my", my_schedule))
    app.add_handler(CommandHandler("now", now_lesson))
    app.add_handler(CommandHandler("next", next_lesson))
    # Произвольные напоминания
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND & filters.Regex(r"(?i)^напомни\s+через"),
        on_custom_reminder_message
    ))

    if app.job_queue:
        app.job_queue.run_repeating(check_and_remind, interval=60, first=10)
    else:
        logger.warning("JobQueue не доступен")

    print("Бот запущен...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
