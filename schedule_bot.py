import json
import logging
import io
from datetime import datetime, timedelta
from pathlib import Path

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
REMINDER_MINUTES_BEFORE = 10              # за сколько минут напоминать о следующем уроке
# ===================================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

WAITING_SCHEDULE = 1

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
    """
    Возвращает:
    {
        0: [("09:00", "Математика"), ("10:00", "Физика")],
        1: [...],
        ...
    }
    """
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

        # ожидаем формат "09:00 Название урока"
        parts = line.split(maxsplit=1)
        if len(parts) == 2 and ":" in parts[0]:
            time_str, subject = parts
            # немного чистим время
            time_str = time_str.replace(".", ":").strip()
            result[current_day].append((time_str, subject.strip()))

    # сортируем уроки по времени
    for day in result:
        result[day].sort(key=lambda x: x[0])

    return result

# ----------------- OCR (чтение текста с фото) -----------------
def extract_text_from_image(image_bytes: bytes) -> str:
    """Достаёт текст с фотографии с помощью Tesseract"""
    try:
        import pytesseract
        from PIL import Image
        import os
        from pathlib import Path as P
    except ImportError:
        raise RuntimeError(
            "Не установлены библиотеки для распознавания.\n"
            "Выполни: python -m pip install pytesseract pillow"
        )

    # Автоматически ищем tesseract.exe на Windows
    if os.name == "nt":  # Windows
        possible_paths = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            r"C:\Users\{}\AppData\Local\Programs\Tesseract-OCR\tesseract.exe".format(os.getenv("USERNAME")),
            r"C:\Tesseract-OCR\tesseract.exe",
        ]
        for path in possible_paths:
            if P(path).exists():
                pytesseract.pytesseract.tesseract_cmd = path
                break

    image = Image.open(io.BytesIO(image_bytes))
    # rus + eng — чтобы лучше читало и русские, и английские буквы
    text = pytesseract.image_to_string(image, lang="rus+eng")
    return text

# ----------------- команды -----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я бот-напоминалка об уроках.\n\n"
        "Как пользоваться:\n"
        "1. Отправь /set\n"
        "2. Пришли расписание текстом <b>или фотографией</b>\n\n"
        "Пример текстом:\n"
        "Понедельник:\n"
        "09:00 Математика\n"
        "10:00 Физика\n\n"
        "Дополнительные команды:\n"
        "/my — посмотреть своё расписание\n"
        "/now — какой сейчас урок\n"
        "/next — какой следующий урок\n"
        "/help — помощь",
        parse_mode="HTML"
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)

async def set_schedule_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Отправь расписание одним сообщением.\n\n"
        "Можно:\n"
        "• текстом\n"
        "• <b>фотографией</b> (просто кинь фото расписания)\n\n"
        "Формат текста:\n"
        "Понедельник:\n"
        "09:00 Математика\n"
        "10:00 Физика\n\n"
        "Можно писать сокращённо: Пн, Вт, Ср...",
        parse_mode="HTML"
    )
    return WAITING_SCHEDULE

async def set_schedule_from_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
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
                "Не удалось найти уроки в тексте.\n"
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

async def set_schedule_from_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)

    await update.message.reply_text("📷 Получил фото, распознаю текст... Подожди немного.")

    try:
        # Берём фото наибольшего размера
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)

        # Скачиваем в память
        image_bytes = await file.download_as_bytearray()

        # Распознаём текст
        text = extract_text_from_image(bytes(image_bytes))
        logger.info(f"OCR result for user {user_id}:\n{text}")

        if not text.strip():
            await update.message.reply_text(
                "Не смог прочитать текст на фото.\n"
                "Попробуй сделать фото чётче или отправь расписание текстом."
            )
            return ConversationHandler.END

        # Показываем, что распознали (чтобы пользователь мог проверить)
        preview = text.strip()
        if len(preview) > 800:
            preview = preview[:800] + "..."

        await update.message.reply_text(
            f"Распознал вот такой текст:\n\n<code>{preview}</code>\n\n"
            "Сейчас попробую превратить это в расписание...",
            parse_mode="HTML"
        )

        schedule = parse_schedule(text)
        data = load_data()
        data[user_id] = schedule
        save_data(data)

        total = sum(len(v) for v in schedule.values())
        if total == 0:
            await update.message.reply_text(
                "Текст распознал, но не нашёл уроки в нужном формате.\n\n"
                "Лучше всего работает, когда на фото видно:\n"
                "Понедельник:\n09:00 Математика\n10:00 Физика\n\n"
                "Можешь отправить текстом через /set."
            )
        else:
            await update.message.reply_text(
                f"✅ Расписание сохранено с фото! Всего уроков: {total}\n"
                "Теперь я буду напоминать тебе о них.\n\n"
                "Проверь командой /my"
            )

    except RuntimeError as e:
        await update.message.reply_text(str(e))
    except Exception as e:
        logger.exception(e)
        await update.message.reply_text(
            "Произошла ошибка при распознавании фото.\n"
            "Попробуй ещё раз или отправь расписание текстом."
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

    now = datetime.now()
    weekday = now.weekday()  # 0 = пн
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

    now = datetime.now()
    weekday = now.weekday()
    current_time = now.strftime("%H:%M")

    # ищем следующий урок сегодня
    lessons_today = schedule.get(str(weekday), schedule.get(weekday, []))
    for t, subj in lessons_today:
        if t > current_time:
            await update.message.reply_text(
                f"Следующий урок: <b>{subj}</b> в {t}",
                parse_mode="HTML"
            )
            return

    # если сегодня больше нет — ищем ближайший в следующие дни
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

# ----------------- напоминания -----------------
async def check_and_remind(context: ContextTypes.DEFAULT_TYPE):
    """Запускается каждую минуту и проверяет, кому нужно напомнить"""
    data = load_data()
    now = datetime.now()
    weekday = now.weekday()
    current_time = now.strftime("%H:%M")

    # время, когда нужно напомнить о следующем уроке
    remind_time = (now + timedelta(minutes=REMINDER_MINUTES_BEFORE)).strftime("%H:%M")

    for user_id, schedule in data.items():
        lessons = schedule.get(str(weekday), schedule.get(weekday, []))
        for t, subj in lessons:
            # напоминание за N минут до начала
            if t == remind_time:
                try:
                    await context.bot.send_message(
                        chat_id=int(user_id),
                        text=f"⏰ Через {REMINDER_MINUTES_BEFORE} минут начинается:\n<b>{subj}</b>",
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.warning(f"Не смог написать пользователю {user_id}: {e}")

            # сообщение в момент начала урока
            if t == current_time:
                try:
                    await context.bot.send_message(
                        chat_id=int(user_id),
                        text=f"🔔 Сейчас начинается: <b>{subj}</b>",
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.warning(f"Не смог написать пользователю {user_id}: {e}")

# ----------------- запуск -----------------
def main():
    app = Application.builder().token(TOKEN).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("set", set_schedule_start)],
        states={
            WAITING_SCHEDULE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, set_schedule_from_text),
                MessageHandler(filters.PHOTO, set_schedule_from_photo),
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

    # проверка каждую минуту
    if app.job_queue:
        app.job_queue.run_repeating(check_and_remind, interval=60, first=10)
    else:
        logger.warning("JobQueue не доступен. Напоминания работать не будут.")

    print("Бот запущен...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
