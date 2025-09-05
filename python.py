# Final Bot Code (v4 with User Authorization)
import logging
import os
import json
import asyncio
import nest_asyncio
import time
from datetime import datetime
from functools import wraps
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
import difflib

nest_asyncio.apply()

# --- CONFIGURATION ---
TELEGRAM_BOT_TOKEN = "7755299804:AAGT_5mKuuseVBZ0MwRx3DLfYQBvZsWe9Rw"
ADMIN_ID = 7145991193  # Super Admin User ID

# --- GLOBAL STATE & PERSISTENCE ---
DATA_FILE = "bot_data.json"
monitored_sites = {}
authorized_users = {ADMIN_ID} # Admin is always authorized
is_running = False
check_interval = 300
user_chat_id = None # Main channel/chat to send notifications
monitoring_task = None

def load_data():
    global monitored_sites, authorized_users, is_running, check_interval, user_chat_id
    try:
        with open(DATA_FILE, 'r') as f:
            data = json.load(f)
            monitored_sites = data.get('monitored_sites', {})
            # Load users as a set for efficient lookup
            authorized_users = set(data.get('authorized_users', {ADMIN_ID}))
            authorized_users.add(ADMIN_ID) # Ensure admin is always present
            is_running = data.get('is_running', False)
            check_interval = data.get('check_interval', 300)
            user_chat_id = data.get('user_chat_id')
    except (FileNotFoundError, json.JSONDecodeError):
        pass

def save_data():
    with open(DATA_FILE, 'w') as f:
        json.dump({
            'monitored_sites': monitored_sites,
            'authorized_users': list(authorized_users), # Store as a list in JSON
            'is_running': is_running,
            'check_interval': check_interval,
            'user_chat_id': user_chat_id
        }, f, indent=4)

# --- DECORATORS FOR AUTHORIZATION ---
def admin_only(func):
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id
        if user_id != ADMIN_ID:
            await update.message.reply_text("❌ দুঃখিত, শুধুমাত্র অ্যাডমিন এই কমান্ডটি ব্যবহার করতে পারবেন।")
            return
        return await func(update, context, *args, **kwargs)
    return wrapped

def authorized_only(func):
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id
        if user_id not in authorized_users:
            await update.message.reply_text("❌ দুঃখিত, এই বটটি ব্যবহার করার জন্য আপনার অনুমতি নেই।")
            return
        return await func(update, context, *args, **kwargs)
    return wrapped

# --- SELENIUM HELPER FUNCTION ---
def get_page_content(url):
    chrome_options = Options()
    chrome_options.add_argument("--headless")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--window-size=1920,1080")
    chrome_options.binary_location = "/usr/bin/google-chrome"
    service = Service(ChromeDriverManager().install())
    driver = None
    try:
        driver = webdriver.Chrome(service=service, options=chrome_options)
        driver.get(url)
        time.sleep(8)
        return driver.find_element(By.TAG_NAME, 'body').text
    except Exception as e:
        logging.error(f"Error fetching {url}: {e}")
        return None
    finally:
        if driver:
            driver.quit()

# --- BACKGROUND MONITORING TASK ---
async def monitor_websites(application: Application):
    while True:
        await asyncio.sleep(check_interval)
        if not is_running or not user_chat_id:
            continue
        
        logging.info("Checking websites for changes...")
        for url, old_content in list(monitored_sites.items()):
            new_content = await asyncio.to_thread(get_page_content, url)
            
            if new_content and old_content.strip() != new_content.strip():
                logging.info(f"Change detected for {url}")
                # Detailed diff logic
                old_lines = old_content.strip().splitlines()
                new_lines = new_content.strip().splitlines()
                d = difflib.unified_diff(old_lines, new_lines, lineterm='')
                changes = [line for line in d if line.startswith(('+', '-')) and not line.startswith(('---', '+++'))]
                added = "\n".join([line[1:] for line in changes if line.startswith('+')])
                removed = "\n".join([line[1:] for line in changes if line.startswith('-')])

                if not added and not removed: continue
                
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                message = f"🔔 **ওয়েবসাইটে পরিবর্তন শনাক্ত হয়েছে!**\n\n🔗 **লিঙ্ক:** `{url}`\n⏰ **সময়:** {timestamp}\n\n"
                if added: message += f"🟢 **নতুন যোগ হয়েছে:**\n```\n{added[:500]}...\n```\n\n"
                if removed: message += f"🔴 **ডিলিট হয়েছে:**\n```\n{removed[:500]}...\n```\n"
                
                await application.bot.send_message(chat_id=user_chat_id, text=message, parse_mode='Markdown')
                monitored_sites[url] = new_content
                save_data()
            await asyncio.sleep(5)

# --- TELEGRAM BOT HANDLERS ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global user_chat_id
    user_id = update.effective_user.id
    if user_id not in authorized_users:
        await update.message.reply_text("❌ দুঃখিত, এই বটটি ব্যবহার করার জন্য আপনার অনুমতি নেই।")
        return
    
    # Set the notification channel to the user who starts the bot
    if user_chat_id is None:
        user_chat_id = update.effective_chat.id
        save_data()

    await update.message.reply_text(
        f"নমস্কার! আমি আপনার ওয়েবসাইট মনিটরিং বট।\n\n"
        f"**ব্যবহারকারী কমান্ড:**\n"
        f"`/add <url>`\n`/delete <url>`\n`/list`\n`/interval <sec>`\n`/on` | `/off`\n\n"
        f"**অ্যাডমিন কমান্ড:**\n"
        f"`/adduser <ID>`\n`/dltuser <ID>`\n`/listuser`",
        parse_mode='Markdown'
    )

@authorized_only
async def add_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or not context.args[0].startswith('http'):
        await update.message.reply_text("⚠️ অনুগ্রহ করে একটি সঠিক URL দিন।")
        return
    url = context.args[0]
    if url in monitored_sites:
        await update.message.reply_text("⚠️ এই লিঙ্কটি ইতিমধ্যে তালিকায় আছে।")
        return
    await update.message.reply_text(f"🔍 `{url}` যোগ করা হচ্ছে...", parse_mode='Markdown')
    content = await asyncio.to_thread(get_page_content, url)
    if content and content.strip():
        monitored_sites[url] = content
        save_data()
        snippet = "\n".join(content.strip().splitlines()[:4])
        await update.message.reply_text(f"✅ লিঙ্কটি সফলভাবে যোগ করা হয়েছে।\n\n**শনাক্ত করা টেক্সটের কিছু অংশ:**\n```\n{snippet}...\n```", parse_mode='Markdown')
    else:
        await update.message.reply_text(f"❌ `{url}` থেকে কোনো টেক্সট পাওয়া যায়নি।", parse_mode='Markdown')

@authorized_only
async def delete_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args: await update.message.reply_text("⚠️ ব্যবহার: `/delete <url>`"); return
    url = context.args[0]
    if url in monitored_sites:
        del monitored_sites[url]
        save_data()
        await update.message.reply_text(f"🗑️ `{url}` সরানো হয়েছে।", parse_mode='Markdown')
    else: await update.message.reply_text("❌ লিঙ্কটি তালিকায় নেই।")

@authorized_only
async def list_urls(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not monitored_sites: await update.message.reply_text("📜 মনিটরিং তালিকা খালি।"); return
    msg = "📜 **মনিটর করা ওয়েবসাইটগুলো:**\n" + "\n".join([f"• `{url}`" for url in monitored_sites])
    await update.message.reply_text(msg, parse_mode='Markdown')

@authorized_only
async def set_interval(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global check_interval
    if not context.args: await update.message.reply_text(f"⚠️ ব্যবহার: `/interval <seconds>` (বর্তমানে: {check_interval}s)"); return
    try:
        sec = int(context.args[0])
        if sec < 60: await update.message.reply_text("❌ সর্বনিম্ন সময় ৬০ সেকেন্ড।"); return
        check_interval = sec
        save_data()
        await update.message.reply_text(f"✅ চেক করার সময় `{sec}` সেকেন্ড সেট করা হয়েছে।")
    except (ValueError, IndexError): await update.message.reply_text("❌ একটি বৈধ সংখ্যা দিন।")

@authorized_only
async def toggle_on(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global is_running
    if is_running: await update.message.reply_text("▶️ মনিটরিং ইতিমধ্যে চালু আছে।"); return
    is_running = True; save_data()
    await update.message.reply_text("✅ মনিটরিং চালু করা হয়েছে।")

@authorized_only
async def toggle_off(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global is_running
    if not is_running: await update.message.reply_text("⏸️ মনিটরিং ইতিমধ্যে বন্ধ আছে।"); return
    is_running = False; save_data()
    await update.message.reply_text("✅ মনিটরিং বন্ধ করা হয়েছে।")

# --- Admin Commands ---
@admin_only
async def add_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args: await update.message.reply_text("⚠️ ব্যবহার: `/adduser <user_id>`"); return
    try:
        user_id = int(context.args[0])
        authorized_users.add(user_id)
        save_data()
        await update.message.reply_text(f"✅ ব্যবহারকারী `{user_id}`-কে অনুমতি দেওয়া হয়েছে।")
    except ValueError: await update.message.reply_text("❌ অনুগ্রহ করে একটি সঠিক ইউজার আইডি দিন।")

@admin_only
async def dlt_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args: await update.message.reply_text("⚠️ ব্যবহার: `/dltuser <user_id>`"); return
    try:
        user_id = int(context.args[0])
        if user_id == ADMIN_ID: await update.message.reply_text("❌ অ্যাডমিনকে মুছে ফেলা যাবে না।"); return
        authorized_users.discard(user_id)
        save_data()
        await update.message.reply_text(f"🗑️ ব্যবহারকারী `{user_id}`-এর অনুমতি মুছে ফেলা হয়েছে।")
    except ValueError: await update.message.reply_text("❌ অনুগ্রহ করে একটি সঠিক ইউজার আইডি দিন।")

@admin_only
async def list_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = "👤 **অনুমোদিত ব্যবহারকারীর তালিকা:**\n" + "\n".join([f"• `{uid}` {'(Admin)' if uid == ADMIN_ID else ''}" for uid in authorized_users])
    await update.message.reply_text(msg, parse_mode='Markdown')

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logging.error('Update "%s" caused error "%s"', update, context.error)

# --- BOT STARTUP LOGIC ---
async def main() -> None:
    global monitoring_task
    logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
    load_data()
    
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    
    # Add handlers
    user_handlers = [
        CommandHandler("start", start), CommandHandler("add", add_url),
        CommandHandler("delete", delete_url), CommandHandler("list", list_urls),
        CommandHandler("interval", set_interval), CommandHandler("on", toggle_on),
        CommandHandler("off", toggle_off)
    ]
    admin_handlers = [
        CommandHandler("adduser", add_user), CommandHandler("dltuser", dlt_user),
        CommandHandler("listuser", list_user)
    ]
    application.add_handlers(user_handlers)
    application.add_handlers(admin_handlers)
    application.error_handler = error_handler
    
    logging.info("Starting bot...")
    monitoring_task = asyncio.create_task(monitor_websites(application))
    
    try:
        await application.run_polling(allowed_updates=Update.ALL_TYPES)
    except Exception as e:
        logging.error(f"Bot stopped with error: {e}")
    finally:
        if monitoring_task and not monitoring_task.done(): monitoring_task.cancel()
        logging.info("Bot has been shut down.")

if __name__ == '__main__':
    asyncio.run(main())