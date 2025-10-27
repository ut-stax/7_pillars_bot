import os
import pytz
import gspread
import pandas as pd
import asyncio
from datetime import datetime
from google.oauth2.service_account import Credentials
from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv
from telegram import Update, ReplyKeyboardRemove, Bot
from telegram.ext import (
    Application, CommandHandler, ConversationHandler,
    MessageHandler, ContextTypes, filters
)

# ======================
# 🔐 Environment Setup
# ======================
load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")
SHEET_ID = os.getenv("SHEET_ID")

if not TOKEN or not SHEET_ID:
    raise ValueError("Missing TELEGRAM_TOKEN or SHEET_ID in environment variables.")

# ======================
# 📊 Google Sheet Setup
# ======================
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
creds = Credentials.from_service_account_file("credentials.json", scopes=SCOPES)
client = gspread.authorize(creds)
sheet = client.open_by_key(SHEET_ID).sheet1

# ======================
# ⚙️ Helper Functions
# ======================
def add_entry(answers):
    tz = pytz.timezone("Asia/Kolkata")
    now = datetime.now(tz)
    date_str = now.strftime("%d/%m/%Y")
    time_str = now.strftime("%I:%M %p")
    row = [date_str] + answers + [time_str, "Done"]

    data = sheet.get_all_values()
    dates = [r[0] for r in data]
    if date_str in dates:
        sheet.delete_rows(dates.index(date_str) + 1)
    sheet.append_row(row)

def log_missed_entry():
    tz = pytz.timezone("Asia/Kolkata")
    date_str = datetime.now(tz).strftime("%d/%m/%Y")
    data = sheet.get_all_values()
    dates = [r[0] for r in data]
    if date_str not in dates:
        missed = ["You Looser 😅 (No data submitted)"] * 7
        sheet.append_row([date_str] + missed + ["12:00 AM", "Missed"])
        print(f"⚠️ Missed entry logged for {date_str}")

def get_summary():
    data = sheet.get_all_values()
    if len(data) <= 1:
        return "No entries yet 🫠"
    last7 = data[-7:]
    msg = "📊 *Last 7 Days Summary:*\n"
    for r in last7:
        msg += f"{r[0]} – {r[-1]}\n"
    return msg

def get_progress():
    data = sheet.get_all_values()[1:]
    done = sum(1 for r in data if len(r) > 0 and r[-1] == "Done")
    missed = sum(1 for r in data if len(r) > 0 and r[-1] == "Missed")
    total = done + missed
    percent = (done / total * 100) if total > 0 else 0
    return f"🔥 Progress: {done}/{total} days completed ({percent:.1f}%)"

# ======================
# 💬 Pillar Questions
# ======================
PILLARS = [
    "Which *mindset/confidence video* did you watch and your key takeaway?",
    "What *supportive gesture* did you do for your girlfriend today?",
    "What *tech topic or coding project* did you work on?",
    "Describe your *cricket performance* (runs, fitness, etc.)?",
    "Did you perform *pooja/jap/prayer*? How did it feel?",
    "M count today (0 = control, 1 = relapse) and feelings?",
    "Write your *reflection or gratitude* for today."
]

# ======================
# 🤖 Telegram Bot Logic
# ======================
ASK, CONFIRM = range(2)
CHAT_ID = None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global CHAT_ID
    CHAT_ID = update.effective_chat.id
    await update.message.reply_text(
        "Hey Utkarsh 👋\nWelcome to your *7-Pillar Growth Tracker!* 🌱\n\n"
        "Use /update to log today's progress.\n"
        "Use /summary to view your last 7 days.\n"
        "Use /progress to see your consistency.\n"
        "Let's build discipline 🔥",
        parse_mode="Markdown"
    )

async def update_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["answers"] = []
    context.user_data["pillar_index"] = 0
    await update.message.reply_text(PILLARS[0], parse_mode="Markdown")
    return ASK

async def ask_next(update: Update, context: ContextTypes.DEFAULT_TYPE):
    answer = update.message.text
    context.user_data["answers"].append(answer)
    idx = context.user_data["pillar_index"] + 1
    if idx < len(PILLARS):
        context.user_data["pillar_index"] = idx
        await update.message.reply_text(PILLARS[idx], parse_mode="Markdown")
        return ASK
    else:
        summary = "\n\n".join(
            [f"{i+1}. {PILLARS[i]} → {context.user_data['answers'][i]}" for i in range(7)]
        )
        await update.message.reply_text(
            f"Here’s your summary for today:\n\n{summary}\n\n✅ Type *yes* to submit or *no* to cancel.",
            parse_mode="Markdown"
        )
        return CONFIRM

async def confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.lower()
    if text == "yes":
        add_entry(context.user_data["answers"])
        await update.message.reply_text("🎯 Your daily progress has been recorded. Keep growing bro 💪")
    else:
        await update.message.reply_text("❌ Entry canceled.")
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Entry canceled.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

async def summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(get_summary(), parse_mode="Markdown")

async def progress(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(get_progress())

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start - Start the bot\n"
        "/update - Log today's 7 pillars\n"
        "/summary - Last 7 days summary\n"
        "/progress - Show overall progress\n"
        "/help - Help & commands"
    )

# ======================
# ⏰ Reminder Scheduler
# ======================
bot = Bot(token=TOKEN)

def send_reminder():
    if CHAT_ID:
        bot.send_message(
            chat_id=CHAT_ID,
            text="🌙 Utkarsh! 11:00 PM hai — apna daily 7-pillar tracker fill kar lo ⏳\n12:00 ke baad entry close ho jayegi!"
        )

def start_scheduler():
    tz = pytz.timezone("Asia/Kolkata")
    sched = BackgroundScheduler(timezone=tz)
    sched.add_job(send_reminder, "cron", hour=23, minute=0)
    sched.add_job(log_missed_entry, "cron", hour=0, minute=1)
    sched.start()
    print("⏰ Scheduler active: 11 PM reminder + 12 AM missed logger")

# ======================
# 🚀 Main Entry
# ======================
async def main():
    app = Application.builder().token(TOKEN).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("update", update_cmd)],
        states={
            ASK: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_next)],
            CONFIRM: [MessageHandler(filters.TEXT & ~filters.COMMAND, confirm)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("summary", summary))
    app.add_handler(CommandHandler("progress", progress))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(conv)

    start_scheduler()

    print("🤖 Bot running... keep this Render service alive ⏳")
    await app.run_polling()

if __name__ == "__main__":
    import asyncio

    async def main():
        app = Application.builder().token(TOKEN).build()

        conv = ConversationHandler(
            entry_points=[CommandHandler("update", update_cmd)],
            states={
                ASK: [MessageHandler(filters.TEXT & ~filters.COMMAND, ask_next)],
                CONFIRM: [MessageHandler(filters.TEXT & ~filters.COMMAND, confirm)],
            },
            fallbacks=[CommandHandler("cancel", cancel)],
        )

        app.add_handler(CommandHandler("start", start))
        app.add_handler(CommandHandler("summary", summary))
        app.add_handler(CommandHandler("progress", progress))
        app.add_handler(CommandHandler("help", help_cmd))
        app.add_handler(conv)

        # Capture chat id dynamically
        async def capture_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
            global CHAT_ID
            CHAT_ID = update.effective_chat.id
        app.add_handler(MessageHandler(filters.COMMAND, capture_chat))

        # Start reminders
        start_scheduler()
        print("⏰ Scheduler active: 11 PM reminder + 12 AM missed logger")
        print("🤖 Bot running... keep this Render service alive ⏳")

        await app.run_polling(allowed_updates=Update.ALL_TYPES)

    asyncio.run(main())
