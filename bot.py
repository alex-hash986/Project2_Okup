import os
import re
import logging
from datetime import datetime
from dotenv import load_dotenv
import gspread
from oauth2client.service_account import ServiceAccountCredentials

from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

# Включаем логирование, чтобы видеть ошибки в терминале
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# Загружаем переменные из .env
load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")
MANAGER_ID = os.getenv("MANAGER_CHAT_ID")
SHEET_NAME = os.getenv("GOOGLE_SHEET_NAME")

# Этапы диалога
NAME, PHONE, REQUEST, CONFIRM = range(4)

# --- ФУНКЦИЯ ЗАПИСИ В GOOGLE SHEETS ---
def append_to_sheets(user_data):
    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        creds_path = os.path.join(base_dir, 'credentials.json')
        
        scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
        creds = ServiceAccountCredentials.from_json_keyfile_name(creds_path, scope)
        client = gspread.authorize(creds)
        
        sheet = client.open(SHEET_NAME).sheet1
        
        # Подготавливаем строку для записи
        row = [
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            user_data.get("name"),
            user_data.get("phone"),
            user_data.get("request")
        ]
        sheet.append_row(row)
        return True
    except Exception as e:
        logger.error(f"Ошибка при записи в Google Sheets: {e}")
        return False

# --- ОБРАБОТЧИКИ КОМАНД И ДИАЛОГА ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало диалога по команде /start"""
    await update.message.reply_text(
        "Привет! Я бот для приёма заявок. Как я могу к вам обращаться? Введите ваше имя:",
        reply_markup=ReplyKeyboardRemove()
    )
    return NAME

async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сохраняем имя и запрашиваем телефон"""
    context.user_data["name"] = update.message.text
    await update.message.reply_text(
        f"Приятно познакомиться, {update.message.text}! Теперь введите ваш номер телефона:"
    )
    return PHONE

async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Валидация и сохранение телефона, запрос описания проблемы"""
    phone_input = update.message.text
    
    # Простейшая регулярка: ищет от 10 до 15 цифр, допускает +, -, пробелы и скобки
    clean_phone = re.sub(r'[-+\s()値]', '', phone_input)
    if not clean_phone.isdigit() or len(clean_phone) < 10 or len(clean_phone) > 15:
        await update.message.reply_text(
            "Похоже, номер введен некорректно. Пожалуйста, введите номер телефона еще раз (например, +79991234567):"
        )
        return PHONE

    context.user_data["phone"] = phone_input
    await update.message.reply_text(
        "Отлично! Опишите ваш запрос или суть обращения в одном сообщении:"
    )
    return REQUEST

async def get_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сохраняем запрос и выводим клавиатуру для подтверждения"""
    context.user_data["request"] = update.message.text
    
    reply_keyboard = [["Всё верно", "Заполнить заново"]]
    
    summary = (
        f"Проверьте ваши данные:\n\n"
        f"👤 Имя: {context.user_data['name']}\n"
        f"📞 Телефон: {context.user_data['phone']}\n"
        f"📝 Запрос: {context.user_data['request']}"
    )
    
    await update.message.reply_text(
        summary,
        reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True, resize_keyboard=True)
    )
    return CONFIRM

async def confirm_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Финальный шаг: отправка данных в таблицу и менеджеру"""
    choice = update.message.text

    if choice == "Всё верно":
        await update.message.reply_text("Секунду, сохраняю вашу заявку...", reply_markup=ReplyKeyboardRemove())
        
        # 1. Пишем в таблицы
        success = append_to_sheets(context.user_data)
        
        if success:
            await update.message.reply_text("✅ Заявка успешно отправлена! Менеджер свяжется с вами в ближайшее время.")
            
            # 2. Уведомляем менеджера
            if MANAGER_ID:
                try:
                    manager_msg = (
                        f"🚨 **Новая заявка в боте!**\n\n"
                        f"👤 Имя: {context.user_data['name']}\n"
                        f"📞 Телефон: {context.user_data['phone']}\n"
                        f"📝 Запрос: {context.user_data['request']}"
                    )
                    await context.bot.send_message(chat_id=MANAGER_ID, text=manager_msg, parse_mode="Markdown")
                except Exception as e:
                    logger.error(f"Не удалось отправить уведомление менеджеру: {e}")
        else:
            await update.message.reply_text("❌ Произошла ошибка при сохранении. Пожалуйста, попробуйте позже или используйте /start.")
            
        return ConversationHandler.END

    else:
        await update.message.reply_text("Хорошо, начнем заново. Как вас зовут?", reply_markup=ReplyKeyboardRemove())
        return NAME

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сброс диалога по команде /cancel"""
    await update.message.reply_text("Заполнение заявки отменено.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /help"""
    await update.message.reply_text("Чтобы оставить заявку, введите команду /start. Для отмены заполнения используйте /cancel.")

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /status"""
    await update.message.reply_text("Бот работает в штатном режиме 24/7.")

def main():
    """Запуск приложения"""
    if not TOKEN:
        print("Ошибка: Токен бота не найден в .env файле!")
        return

    app = Application.builder().token(TOKEN).build()

    # Настраиваем логику диалога (ConversationHandler)
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
            REQUEST: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_request)],
            CONFIRM: [MessageHandler(filters.TEXT & ~filters.COMMAND, confirm_data)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    # Регистрируем хендлеры в приложении
    app.add_handler(conv_handler)
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("status", status_command))

    print("🚀 Бот успешно запущен локально. Нажмите Ctrl+C для остановки.")
    app.run_polling()

if __name__ == "__main__":
    main()