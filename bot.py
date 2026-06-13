import sqlite3
import random
import threading
import time
import os
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import Updater, CommandHandler, CallbackQueryHandler, MessageHandler, Filters

# گرفتن توکن از متغیر محیطی (برای امنیت در Railway)
TOKEN = os.environ.get("TELEGRAM_TOKEN", "8869054034:AAEVz_yasiemMHGIHs7_fgJvLEaz6yTZqSU")
ADMIN_PASS = "Ali139195"
REQUIRED_CHANNEL = "@TARGAN_2026"

conn = sqlite3.connect('game_data.db', check_same_thread=False)
cursor = conn.cursor()

# ========== جدول‌ها ==========
cursor.execute('''
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    balance INTEGER DEFAULT 0,
    is_banned INTEGER DEFAULT 0,
    join_date TEXT,
    last_daily_date TEXT,
    last_spin_date TEXT,
    games_played INTEGER DEFAULT 0,
    last_weekly_reward_week TEXT,
    last_monthly_reward_month TEXT
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS weekly_winners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_number TEXT,
    user_id INTEGER,
    rank INTEGER,
    reward_amount INTEGER,
    claimed INTEGER DEFAULT 0,
    claim_date TEXT
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS monthly_winners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month_number TEXT,
    user_id INTEGER,
    rank INTEGER,
    reward_amount INTEGER,
    claimed INTEGER DEFAULT 0,
    claim_date TEXT
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS gift_codes (
    code TEXT PRIMARY KEY,
    amount INTEGER,
    max_uses INTEGER DEFAULT 1,
    used_count INTEGER DEFAULT 0,
    created_by INTEGER,
    created_date TEXT
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS code_usage (
    code TEXT,
    user_id INTEGER,
    used_date TEXT,
    PRIMARY KEY (code, user_id)
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS waiting_players (
    user_id INTEGER PRIMARY KEY,
    bet_amount INTEGER,
    mode TEXT,
    join_time TEXT
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS daily_claims (
    user_id INTEGER PRIMARY KEY,
    last_claim_date TEXT
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS ads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ad_type TEXT,
    media_id TEXT,
    caption TEXT,
    total_shows INTEGER DEFAULT 0,
    remaining_shows INTEGER DEFAULT 0,
    reward INTEGER DEFAULT 5,
    is_active INTEGER DEFAULT 1,
    created_by INTEGER,
    created_date TEXT
)
''')

cursor.execute("DROP TABLE IF EXISTS ad_views")
cursor.execute('''
CREATE TABLE ad_views (
    ad_id INTEGER,
    user_id INTEGER,
    viewed_date TEXT,
    claimed INTEGER DEFAULT 0,
    claim_date TEXT,
    PRIMARY KEY (ad_id, user_id)
)
''')

conn.commit()

# ========== توابع کمکی ==========
def get_user_balance(user_id):
    cursor.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    return row[0] if row else 0

def update_balance(user_id, amount):
    cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, user_id))
    conn.commit()

def register_user(user_id, username):
    cursor.execute("INSERT OR IGNORE INTO users (user_id, username, join_date, games_played) VALUES (?, ?, ?, ?)", 
                   (user_id, username, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), 0))
    conn.commit()

def is_user_banned(user_id):
    cursor.execute("SELECT is_banned FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    return row[0] == 1 if row else False

def increment_games_played(user_id):
    cursor.execute("UPDATE users SET games_played = games_played + 1 WHERE user_id=?", (user_id,))
    conn.commit()

def reset_daily_games(user_id):
    cursor.execute("UPDATE users SET games_played = 0 WHERE user_id=?", (user_id,))
    conn.commit()

def get_games_played(user_id):
    cursor.execute("SELECT games_played FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    return row[0] if row else 0

def can_use_spin(user_id):
    cursor.execute("SELECT last_spin_date FROM users WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if not row or not row[0]:
        return True
    return row[0] != datetime.now().strftime("%Y-%m-%d")

def update_spin_date(user_id):
    cursor.execute("UPDATE users SET last_spin_date = ? WHERE user_id=?", 
                   (datetime.now().strftime("%Y-%m-%d"), user_id))
    conn.commit()

def can_claim_daily(user_id):
    cursor.execute("SELECT last_claim_date FROM daily_claims WHERE user_id=?", (user_id,))
    row = cursor.fetchone()
    if not row:
        return True
    return row[0] != datetime.now().strftime("%Y-%m-%d")

def update_daily_claim(user_id):
    cursor.execute("INSERT OR REPLACE INTO daily_claims (user_id, last_claim_date) VALUES (?, ?)", 
                   (user_id, datetime.now().strftime("%Y-%m-%d")))
    conn.commit()

def get_current_week_number():
    return datetime.now().strftime("%Y-W%W")

def get_current_month_number():
    return datetime.now().strftime("%Y-m%m")

def calculate_rankings():
    cursor.execute("""
        SELECT user_id, username, balance 
        FROM users 
        WHERE is_banned=0 
        ORDER BY balance DESC 
        LIMIT 10
    """)
    return cursor.fetchall()

def get_weekly_reward_amount(rank):
    rewards = {1: 50000, 2: 30000, 3: 20000, 4: 10000, 5: 5000, 6: 4000, 7: 3000, 8: 2000, 9: 1500, 10: 1000}
    return rewards.get(rank, 0)

def get_monthly_reward_amount(rank):
    rewards = {1: 500, 2: 300, 3: 200}
    return rewards.get(rank, 0)

def check_consecutive_win(user_id):
    cursor.execute("""
        SELECT week_number FROM weekly_winners 
        WHERE user_id=? 
        ORDER BY id DESC LIMIT 2
    """, (user_id,))
    weeks = cursor.fetchall()
    if len(weeks) >= 2:
        week1 = int(weeks[0][0].split('-')[1].replace('W', ''))
        week2 = int(weeks[1][0].split('-')[1].replace('W', ''))
        if week1 - week2 == 1:
            return False
    return True

def award_weekly_prizes():
    current_week = get_current_week_number()
    users = calculate_rankings()
    awarded = 0
    
    for i, (user_id, username, balance) in enumerate(users[:10]):
        rank = i + 1
        reward = get_weekly_reward_amount(rank)
        
        if reward > 0 and check_consecutive_win(user_id):
            cursor.execute("SELECT * FROM weekly_winners WHERE user_id=? AND week_number=?", (user_id, current_week))
            if not cursor.fetchone():
                cursor.execute("INSERT INTO weekly_winners (week_number, user_id, rank, reward_amount, claimed, claim_date) VALUES (?, ?, ?, ?, 1, ?)",
                               (current_week, user_id, rank, reward, datetime.now().strftime("%Y-%m-%d")))
                update_balance(user_id, reward)
                conn.commit()
                awarded += 1
                
                try:
                    updater.bot.send_message(user_id, f"🎉 **تبریک! شما برنده جایزه هفتگی شدید!** 🎉\n\n🏆 رتبه: {rank}\n💰 جایزه: {reward} سکه\n\n📅 هفته آینده نیز شرکت کنید!")
                except:
                    pass
    
    return awarded

def award_monthly_prize_to_user(user_id, rank, reward):
    current_month = get_current_month_number()
    cursor.execute("SELECT * FROM monthly_winners WHERE user_id=? AND month_number=?", (user_id, current_month))
    if not cursor.fetchone():
        cursor.execute("INSERT INTO monthly_winners (month_number, user_id, rank, reward_amount, claimed, claim_date) VALUES (?, ?, ?, ?, 1, ?)",
                       (current_month, user_id, rank, reward, datetime.now().strftime("%Y-%m-%d")))
        update_balance(user_id, reward)
        conn.commit()
        return True
    return False

# ========== منوها ==========
def main_menu_keyboard():
    keyboard = [
        ["🎮 بازی عادی (۵۰ سکه)"],
        ["✨ بازی اختصاصی (۱۰۰ سکه)"],
        ["🔥 سطح ۱ (۲۰۰ سکه)", "⚡ سطح ۲ (۴۰۰ سکه)"],
        ["💎 سطح ۳ (۸۰۰ سکه)", "👑 سطح ۴ (۱۶۰۰ سکه)"],
        ["🌟 سطح ۵ (۳۲۰۰ سکه)"],
        ["💰 موجودی من", "🎁 کد هدیه"],
        ["🎡 گردونه شانس", "📅 جایزه روزانه"],
        ["🏆 کاربران برتر", "🎁 لیست جوایز"],
        ["👤 پروفایل", "📊 آمار من"],
        ["🪙 سکه رایگان"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def hand_buttons():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✋ چپ", callback_data="left"), InlineKeyboardButton("🤚 راست", callback_data="right")]
    ])

def spin_button():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🎡 چرخاندن گردونه", callback_data="spin_wheel")]])

def cancel_search_button():
    return InlineKeyboardMarkup([[InlineKeyboardButton("❌ لغو جستجو", callback_data="cancel_search")]])

def cancel_gift_button():
    return InlineKeyboardMarkup([[InlineKeyboardButton("❌ انصراف از کد", callback_data="cancel_gift")]])

def admin_panel_keyboard():
    keyboard = [
        [InlineKeyboardButton("📊 آمار ربات", callback_data="admin_stats")],
        [InlineKeyboardButton("👥 لیست کاربران", callback_data="admin_users")],
        [InlineKeyboardButton("🏆 برندگان هفتگی", callback_data="admin_weekly_winners")],
        [InlineKeyboardButton("🏆 برندگان ماهانه", callback_data="admin_monthly_winners")],
        [InlineKeyboardButton("💰 توزیع جوایز هفتگی", callback_data="admin_award_weekly")],
        [InlineKeyboardButton("🎁 توزیع جوایز ماهانه", callback_data="admin_award_monthly")],
        [InlineKeyboardButton("📋 لیست کاربران برتر", callback_data="admin_top_users")],
        [InlineKeyboardButton("📢 پیام به برندگان هفتگی", callback_data="admin_msg_weekly")],
        [InlineKeyboardButton("📢 پیام به برندگان ماهانه", callback_data="admin_msg_monthly")],
        [InlineKeyboardButton("📢 پیام خصوصی به کاربر", callback_data="admin_private_msg")],
        [InlineKeyboardButton("❓ راهنمای پنل مدیریت", callback_data="admin_help")],
        [InlineKeyboardButton("🔙 بستن", callback_data="admin_close")]
    ]
    return InlineKeyboardMarkup(keyboard)

def ad_buttons(ad_id, has_claimed=False, has_next=False):
    if has_claimed:
        if has_next:
            return InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ دریافت شده", callback_data="already_claimed")],
                [InlineKeyboardButton("⏩ تبلیغ بعدی", callback_data=f"next_ad_{ad_id}"), InlineKeyboardButton("❌ بستن", callback_data="close_ad")]
            ])
        else:
            return InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ دریافت شده", callback_data="already_claimed")],
                [InlineKeyboardButton("❌ بستن", callback_data="close_ad")]
            ])
    else:
        if has_next:
            return InlineKeyboardMarkup([
                [InlineKeyboardButton("💰 دریافت سکه", callback_data=f"claim_ad_{ad_id}")],
                [InlineKeyboardButton("⏩ تبلیغ بعدی", callback_data=f"next_ad_{ad_id}"), InlineKeyboardButton("❌ بستن", callback_data="close_ad")]
            ])
        else:
            return InlineKeyboardMarkup([
                [InlineKeyboardButton("💰 دریافت سکه", callback_data=f"claim_ad_{ad_id}")],
                [InlineKeyboardButton("❌ بستن", callback_data="close_ad")]
            ])

def admin_help_text():
    return (
        "📖 **راهنمای پنل مدیریت** 📖\n\n"
        "🔹 **مدیریت کاربران:**\n"
        "   • `/stats` - آمار کامل ربات\n"
        "   • `/users` - لیست کاربران\n"
        "   • `/ban [id]` - بن کردن کاربر\n"
        "   • `/unban [id]` - رفع بن کاربر\n"
        "   • `/give [id] [مقدار]` - جایزه نقدی به کاربر\n"
        "   • `/addcoins [id] [مقدار]` - افزایش سکه کاربر\n\n"
        "🔹 **مدیریت کدهای هدیه:**\n"
        "   • `/addgift [کد] [مقدار] [تعداد]` - ساخت کد هدیه\n"
        "   • `/giftcodes` - لیست کدهای فعال\n"
        "   • `/delgift [کد]` - حذف کد هدیه\n\n"
        "🔹 **مدیریت تبلیغات:**\n"
        "   • `/addad text [متن] [تعداد] [جوایز]` - ساخت تبلیغ متنی\n"
        "   • `/adslist` - لیست تبلیغات\n"
        "   • `/delad [id]` - حذف تبلیغ\n\n"
        "🔹 **جوایز هفتگی (خودکار):**\n"
        "   • `/award_weekly` - توزیع جوایز هفتگی\n"
        "   • `/weekly_winners` - لیست برندگان هفتگی\n"
        "   • `/msg_weekly [متن]` - پیام به برندگان هفتگی\n\n"
        "🔹 **جوایز ماهانه (دستی):**\n"
        "   • `/topusers` - لیست ۱۰ کاربر برتر با آیدی\n"
        "   • `/monthly 1 [آیدی] 2 [آیدی] 3 [آیدی]` - توزیع جوایز ماهانه\n"
        "   • `/monthly_winners` - لیست برندگان ماهانه\n"
        "   • `/msg_monthly [متن]` - پیام به برندگان ماهانه\n\n"
        "🔹 **ارسال پیام:**\n"
        "   • `/broadcast` - ارسال همگانی (متن/عکس/فیلم)\n"
        "   • `/pv [id] [متن]` - پیام خصوصی به کاربر\n\n"
        "⭐ **نکته:** برای دیدن لیست کاربران برتر از `/topusers` استفاده کنید.\n"
        "📌 **جوایز ماهانه:** نفر اول ۵۰۰ تومان، نفر دوم ۳۰۰ تومان، نفر سوم ۲۰۰ تومان"
    )

# ========== هندلرهای اصلی ==========
def start(update, context):
    user = update.effective_user
    register_user(user.id, user.username)
    
    if is_user_banned(user.id):
        update.message.reply_text("⛔ شما توسط ادمین بن شده‌اید.")
        return
    
    balance = get_user_balance(user.id)
    update.message.reply_text(
        f"🌸 سلام {user.first_name}!\n\n"
        f"✨ **به ربات گل یا پوچ تارگان خوش آمدید** ✨\n\n"
        f"💰 موجودی فعلی: {balance} سکه\n\n"
        f"📌 **راهنمای بازی:**\n"
        f"🎮 عادی = ۵۰ سکه (برد = ۱۰۰ سکه)\n"
        f"✨ اختصاصی = ۱۰۰ سکه (برد = ۲۰۰ سکه)\n"
        f"🔥 سطوح بالاتر = جایزه بیشتر!\n\n"
        f"🎡 **گردونه شانس:** هر ۲ بازی، ۱ بار چرخوندن\n"
        f"📅 **جایزه روزانه:** روزی ۵۰ سکه\n\n"
        f"🏆 **مسابقات:**\n"
        f"├ جوایز هفتگی: ۱۰ نفر برتر (۱,۰۰۰ تا ۵۰,۰۰۰ سکه)\n"
        f"└ جوایز ماهانه: ۳ نفر برتر (۲۰۰ تا ۵۰۰ تومان) - توسط ادمین توزیع می‌شود\n\n"
        f"🪙 **سکه رایگان:** با دیدن تبلیغات و دریافت سکه بگیر!\n\n"
        f"⬇️ از دکمه‌های زیر استفاده کن ⬇️",
        reply_markup=main_menu_keyboard()
    )

def show_balance(update, context):
    balance = get_user_balance(update.effective_user.id)
    update.message.reply_text(f"💰 موجودی شما: **{balance}** سکه 🪙")

def profile(update, context):
    user_id = update.effective_user.id
    balance = get_user_balance(user_id)
    games = get_games_played(user_id)
    
    update.message.reply_text(
        f"👤 **پروفایل شما**\n\n"
        f"🆔 آیدی: `{user_id}`\n"
        f"📛 نام: {update.effective_user.first_name}\n"
        f"💰 سکه: {balance}\n"
        f"🎮 بازی امروز: {games}\n"
        f"⭐ وضعیت: {'✅ فعال' if not is_user_banned(user_id) else '⛔ بن شده'}"
    )

def my_stats(update, context):
    user_id = update.effective_user.id
    games = get_games_played(user_id)
    update.message.reply_text(
        f"📊 **آمار شما**\n\n"
        f"🎮 بازی امروز: {games}\n"
        f"💰 موجودی: {get_user_balance(user_id)}\n\n"
        f"🎡 برای گردونه شانس نیاز به ۲ بازی داری!"
    )

def top_users(update, context):
    users = calculate_rankings()
    
    if not users:
        update.message.reply_text("📭 هنوز کاربری وجود ندارد!")
        return
    
    msg = "🏆 **۱۰ کاربر برتر** 🏆\n\n"
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    
    for i, (uid, name, balance) in enumerate(users):
        name = name if name else f"کاربر{i+1}"
        msg += f"{medals[i]} {name[:15]} — 💰 {balance} سکه\n"
    
    update.message.reply_text(msg)

def prizes_list(update, context):
    msg = (
        "🎁 **لیست جوایز ربات گل یا پوچ تارگان** 🎁\n\n"
        "🏆 **جوایز هفتگی (۱۰ نفر برتر - خودکار):**\n"
        "🥇 نفر اول: ۵۰,۰۰۰ سکه\n"
        "🥈 نفر دوم: ۳۰,۰۰۰ سکه\n"
        "🥉 نفر سوم: ۲۰,۰۰۰ سکه\n"
        "4️⃣ نفر چهارم: ۱۰,۰۰۰ سکه\n"
        "5️⃣ نفر پنجم: ۵,۰۰۰ سکه\n"
        "6️⃣ نفر ششم: ۴,۰۰۰ سکه\n"
        "7️⃣ نفر هفتم: ۳,۰۰۰ سکه\n"
        "8️⃣ نفر هشتم: ۲,۰۰۰ سکه\n"
        "9️⃣ نفر نهم: ۱,۵۰۰ سکه\n"
        "🔟 نفر دهم: ۱,۰۰۰ سکه\n\n"
        "🏆 **جوایز ماهانه (۳ نفر برتر - توسط ادمین):**\n"
        "🥇 نفر اول: ۵۰۰ تومان\n"
        "🥈 نفر دوم: ۳۰۰ تومان\n"
        "🥉 نفر سوم: ۲۰۰ تومان\n\n"
        "🎮 **جوایز بازی:**\n"
        "├ 🎮 بازی عادی → ۵۰ سکه (برد = ۱۰۰ سکه)\n"
        "├ ✨ بازی اختصاصی → ۱۰۰ سکه (برد = ۲۰۰ سکه)\n"
        "├ 🔥 سطح ۱ → ۲۰۰ سکه (برد = ۴۰۰ سکه)\n"
        "├ ⚡ سطح ۲ → ۴۰۰ سکه (برد = ۸۰۰ سکه)\n"
        "├ 💎 سطح ۳ → ۸۰۰ سکه (برد = ۱۶۰۰ سکه)\n"
        "├ 👑 سطح ۴ → ۱۶۰۰ سکه (برد = ۳۲۰۰ سکه)\n"
        "└ 🌟 سطح ۵ → ۳۲۰۰ سکه (برد = ۶۴۰۰ سکه)\n\n"
        "🎡 **گردونه شانس:**\n"
        "└ جایزه تصادفی بین ۱ تا ۵۰۰ سکه (نیاز به ۲ بازی)\n\n"
        "📅 **جایزه روزانه:**\n"
        "└ روزی ۵۰ سکه\n\n"
        "🪙 **سکه رایگان:**\n"
        "└ هر تبلیغ را ببین و ۵ سکه دریافت کن!\n\n"
        "⭐ **هر روز کد هدیه رایگان در کانال قرار میگیره!**\n"
        f"📢 کانال: {REQUIRED_CHANNEL}\n\n"
        "⭐ **با ما همراه باشید** ⭐"
    )
    update.message.reply_text(msg)

def daily_reward(update, context):
    user_id = update.effective_user.id
    
    if can_claim_daily(user_id):
        update_balance(user_id, 50)
        update_daily_claim(user_id)
        update.message.reply_text(f"📅 **جایزه روزانه**\n\n✅ 50 سکه دریافت کردی!\n💰 موجودی: {get_user_balance(user_id)}")
    else:
        update.message.reply_text("⏰ امروز جایزه گرفتی! فردا بیا.")

# ========== سکه رایگان ==========
def free_coin(update, context):
    user_id = update.effective_user.id
    
    cursor.execute("SELECT id, ad_type, media_id, caption, reward, remaining_shows FROM ads WHERE is_active=1 AND remaining_shows>0 ORDER BY id LIMIT 1")
    ad = cursor.fetchone()
    
    if not ad:
        update.message.reply_text(
            "🪙 **سکه رایگان** 🪙\n\n"
            "⚠️ در حال حاضر تبلیغی وجود ندارد!\n"
            "⏰ بعداً دوباره تلاش کن.\n\n"
            f"📢 کانال: {REQUIRED_CHANNEL}"
        )
        return
    
    ad_id, ad_type, media_id, caption, reward, remaining = ad
    
    cursor.execute("SELECT claimed FROM ad_views WHERE ad_id=? AND user_id=?", (ad_id, user_id))
    result = cursor.fetchone()
    has_claimed = result[0] == 1 if result else False
    
    cursor.execute("SELECT COUNT(*) FROM ads WHERE is_active=1 AND remaining_shows>0 AND id > ?", (ad_id,))
    has_next = cursor.fetchone()[0] > 0
    
    context.user_data['current_ad'] = {'id': ad_id, 'reward': reward, 'type': ad_type, 'media_id': media_id, 'caption': caption}
    
    if ad_type == 'photo':
        context.bot.send_photo(chat_id=user_id, photo=media_id, caption=caption or f"🪙 تبلیغ {ad_id} - {reward} سکه", reply_markup=ad_buttons(ad_id, has_claimed, has_next))
    elif ad_type == 'video':
        context.bot.send_video(chat_id=user_id, video=media_id, caption=caption or f"🪙 تبلیغ {ad_id} - {reward} سکه", reply_markup=ad_buttons(ad_id, has_claimed, has_next))
    elif ad_type == 'text':
        context.bot.send_message(chat_id=user_id, text=caption or f"🪙 تبلیغ {ad_id}:\n\nبا دریافت این تبلیغ {reward} سکه بگیر!", reply_markup=ad_buttons(ad_id, has_claimed, has_next))

def claim_ad_reward(update, context, ad_id, user_id, message_id, chat_id):
    cursor.execute("SELECT claimed FROM ad_views WHERE ad_id=? AND user_id=?", (ad_id, user_id))
    result = cursor.fetchone()
    
    if result and result[0] == 1:
        temp_msg = context.bot.send_message(chat_id=user_id, text="⚠️ **شما قبلاً سکه این تبلیغ را دریافت کرده‌اید!** ⚠️")
        time.sleep(3)
        context.bot.delete_message(chat_id=user_id, message_id=temp_msg.message_id)
        return
    
    cursor.execute("SELECT 1 FROM ad_views WHERE ad_id=? AND user_id=?", (ad_id, user_id))
    if not cursor.fetchone():
        cursor.execute("INSERT INTO ad_views (ad_id, user_id, viewed_date, claimed) VALUES (?, ?, ?, 0)", (ad_id, user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
    
    cursor.execute("UPDATE ads SET remaining_shows = remaining_shows - 1 WHERE id=?", (ad_id,))
    cursor.execute("UPDATE ad_views SET claimed=1, claim_date=? WHERE ad_id=? AND user_id=?", (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ad_id, user_id))
    
    reward = context.user_data.get('current_ad', {}).get('reward', 5)
    update_balance(user_id, reward)
    conn.commit()
    
    cursor.execute("SELECT COUNT(*) FROM ads WHERE is_active=1 AND remaining_shows>0 AND id > ?", (ad_id,))
    has_next = cursor.fetchone()[0] > 0
    
    try:
        context.bot.edit_message_reply_markup(chat_id=chat_id, message_id=message_id, reply_markup=ad_buttons(ad_id, True, has_next))
    except:
        pass
    
    temp_msg = context.bot.send_message(chat_id=user_id, text=f"✅ **تبریک!** ✅\n\n🪙 {reward} سکه به حساب شما اضافه شد!\n💰 موجودی جدید: {get_user_balance(user_id)} سکه")
    time.sleep(3)
    context.bot.delete_message(chat_id=user_id, message_id=temp_msg.message_id)

def show_next_ad(update, context, current_ad_id, user_id, message_id, chat_id):
    try:
        context.bot.delete_message(chat_id=user_id, message_id=message_id)
    except:
        pass
    
    cursor.execute("SELECT id, ad_type, media_id, caption, reward, remaining_shows FROM ads WHERE is_active=1 AND remaining_shows>0 AND id > ? ORDER BY id LIMIT 1", (current_ad_id,))
    ad = cursor.fetchone()
    
    if not ad:
        context.bot.send_message(chat_id=user_id, text="🪙 **تبلیغ بعدی وجود ندارد!**\n\nهمه تبلیغات را مشاهده کردی.")
        return
    
    ad_id, ad_type, media_id, caption, reward, remaining = ad
    
    cursor.execute("SELECT claimed FROM ad_views WHERE ad_id=? AND user_id=?", (ad_id, user_id))
    result = cursor.fetchone()
    has_claimed = result[0] == 1 if result else False
    
    cursor.execute("SELECT COUNT(*) FROM ads WHERE is_active=1 AND remaining_shows>0 AND id > ?", (ad_id,))
    has_next = cursor.fetchone()[0] > 0
    
    context.user_data['current_ad'] = {'id': ad_id, 'reward': reward, 'type': ad_type, 'media_id': media_id, 'caption': caption}
    
    if ad_type == 'photo':
        context.bot.send_photo(chat_id=user_id, photo=media_id, caption=caption or f"🪙 تبلیغ {ad_id} - {reward} سکه", reply_markup=ad_buttons(ad_id, has_claimed, has_next))
    elif ad_type == 'video':
        context.bot.send_video(chat_id=user_id, video=media_id, caption=caption or f"🪙 تبلیغ {ad_id} - {reward} سکه", reply_markup=ad_buttons(ad_id, has_claimed, has_next))
    elif ad_type == 'text':
        context.bot.send_message(chat_id=user_id, text=caption or f"🪙 تبلیغ {ad_id}:\n\nبا دریافت این تبلیغ {reward} سکه بگیر!", reply_markup=ad_buttons(ad_id, has_claimed, has_next))

def handle_ad_callback(update, context):
    query = update.callback_query
    query.answer()
    user_id = query.from_user.id
    data = query.data
    message_id = query.message.message_id
    chat_id = query.message.chat_id
    
    if data == "close_ad":
        try:
            query.delete_message()
        except:
            query.edit_message_text("❌ تبلیغ بسته شد!")
        if 'current_ad' in context.user_data:
            del context.user_data['current_ad']
        return
    
    if data == "already_claimed":
        temp_msg = query.message.reply_text("⚠️ **شما قبلاً سکه این تبلیغ را دریافت کرده‌اید!** ⚠️")
        time.sleep(3)
        context.bot.delete_message(chat_id=user_id, message_id=temp_msg.message_id)
        return
    
    if data.startswith("claim_ad_"):
        ad_id = int(data.split("_")[2])
        def process_claim():
            claim_ad_reward(update, context, ad_id, user_id, message_id, chat_id)
        thread = threading.Thread(target=process_claim)
        thread.daemon = True
        thread.start()
        return
    
    if data.startswith("next_ad_"):
        current_ad_id = int(data.split("_")[2])
        show_next_ad(update, context, current_ad_id, user_id, message_id, chat_id)
        return

# ========== گردونه شانس ==========
def spin_wheel_menu(update, context):
    user_id = update.effective_user.id
    games = get_games_played(user_id)
    
    if games < 2:
        update.message.reply_text(f"⚠️ نیاز به {2-games} بازی دیگه داری! (بازی امروز: {games})")
        return
    
    if not can_use_spin(user_id):
        update.message.reply_text("⏰ امروز گردونه زدی! فردا بیا.")
        return
    
    update.message.reply_text("🎡 **گردونه شانس**\n\nروی دکمه بزن:", reply_markup=spin_button())

def spin_wheel_callback(update, context):
    query = update.callback_query
    query.answer()
    user_id = query.from_user.id
    
    games = get_games_played(user_id)
    if games < 2:
        query.edit_message_text(f"⚠️ نیاز به {2-games} بازی دیگه داری!")
        return
    
    if not can_use_spin(user_id):
        query.edit_message_text("⏰ امروز گردونه زدی!")
        return
    
    prize = random.randint(1, 500)
    update_balance(user_id, prize)
    update_spin_date(user_id)
    reset_daily_games(user_id)
    
    emoji = "🤩🎉" if prize >= 400 else "😍✨" if prize >= 200 else "😊🪙"
    query.edit_message_text(f"🎡 چرخید...\n{emoji} **{prize}** سکه بردی! {emoji}")

# ========== کد هدیه ==========
def gift_code_command(update, context):
    context.user_data['waiting_for_gift'] = True
    update.message.reply_text(
        "🎁 **کد هدیه خود را وارد کنید** 🎁\n\n"
        "📝 فقط کد رو بنویس (مثال: GIFT100)\n"
        "🔹 برای انصراف، روی دکمه زیر بزن 👇\n\n"
        "⭐ **هر روز کد هدیه رایگان در کانال قرار میگیره!**\n"
        f"📢 کانال: {REQUIRED_CHANNEL}",
        reply_markup=cancel_gift_button()
    )

def cancel_gift_callback(update, context):
    query = update.callback_query
    query.answer()
    if context.user_data.get('waiting_for_gift'):
        context.user_data['waiting_for_gift'] = False
        query.edit_message_text("❌ ورود کد هدیه لغو شد!")
    else:
        query.edit_message_text("⚠️ شما در حال وارد کردن کد نیستید!")

def handle_gift_code(update, context):
    if not context.user_data.get('waiting_for_gift'):
        return
    
    code = update.message.text.strip().upper()
    user_id = update.effective_user.id
    context.user_data['waiting_for_gift'] = False
    
    cursor.execute("SELECT amount, max_uses, used_count FROM gift_codes WHERE code=?", (code,))
    row = cursor.fetchone()
    
    if not row:
        update.message.reply_text("❌ **کد نامعتبر است!** ❌\n\n⭐ هر روز کد هدیه رایگان در کانال قرار میگیره!\n" f"📢 کانال: {REQUIRED_CHANNEL}")
        return
    
    amount, max_uses, used_count = row
    
    if used_count >= max_uses:
        update.message.reply_text(f"⚠️ **این کد دیگر قابل استفاده نیست!** ⚠️\n📊 {used_count}/{max_uses}")
        return
    
    cursor.execute("SELECT 1 FROM code_usage WHERE code=? AND user_id=?", (code, user_id))
    if cursor.fetchone():
        update.message.reply_text("⚠️ **شما قبلاً از این کد استفاده کرده‌اید!** ⚠️")
        return
    
    update_balance(user_id, amount)
    cursor.execute("UPDATE gift_codes SET used_count = used_count + 1 WHERE code=?", (code,))
    cursor.execute("INSERT INTO code_usage (code, user_id, used_date) VALUES (?, ?, ?)", (code, user_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    
    update.message.reply_text(f"✅ **تبریک!** ✅\n\n🎁 کد `{code}` با موفقیت استفاده شد.\n💰 {amount} سکه به حساب شما اضافه شد.\n\n🪙 موجودی جدید: {get_user_balance(user_id)} سکه\n\n⭐ هر روز کد هدیه رایگان در کانال قرار میگیره!\n📢 کانال: {REQUIRED_CHANNEL}")

# ========== بازی با زمان جستجوی 10 ثانیه ==========
def start_game(update, context, bet_amount, mode_name):
    user_id = update.effective_user.id
    balance = get_user_balance(user_id)
    
    if balance < bet_amount:
        update.message.reply_text(f"💰 سکه کافی ندارید!\nنیاز: {bet_amount} سکه\nموجودی: {balance} سکه")
        return
    
    update_balance(user_id, -bet_amount)
    
    cursor.execute("REPLACE INTO waiting_players (user_id, bet_amount, mode, join_time) VALUES (?, ?, ?, ?)", (user_id, bet_amount, mode_name, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    
    context.user_data['searching'] = True
    context.user_data['search_bet'] = bet_amount
    
    msg = update.message.reply_text(
        f"⏳ در حال جستجوی حریف برای **{mode_name}** ...\n"
        f"💰 جایزه: {bet_amount} سکه\n\n"
        f"⏱️ زمان جستجو: 10 ثانیه\n"
        f"💡 برای لغو جستجو روی دکمه زیر کلیک کن 👇",
        reply_markup=cancel_search_button()
    )
    context.user_data['search_msg_id'] = msg.message_id
    
    def find_opponent():
        time.sleep(10)
        if context.user_data.get('searching'):
            cursor.execute("SELECT user_id FROM waiting_players WHERE user_id != ?", (user_id,))
            opponent = cursor.fetchone()
            
            if opponent:
                p2_id = opponent[0]
                cursor.execute("DELETE FROM waiting_players WHERE user_id IN (?, ?)", (user_id, p2_id))
                conn.commit()
                
                context.user_data['searching'] = False
                chooser = random.choice([user_id, p2_id])
                
                context.user_data['game'] = {
                    'p1': user_id, 'p2': p2_id, 'bet': bet_amount, 'mode': mode_name,
                    'chooser': chooser, 'guesser': p2_id if chooser == user_id else user_id, 'hand': None
                }
                
                try:
                    context.bot.edit_message_reply_markup(chat_id=update.effective_chat.id, message_id=context.user_data['search_msg_id'], reply_markup=None)
                except:
                    pass
                
                context.bot.send_message(p2_id, f"🎲 **حریف پیدا شد!**\n💰 جایزه: {bet_amount} سکه")
                context.bot.send_message(user_id, f"✅ **حریف پیدا شد!**\n💰 جایزه: {bet_amount} سکه")
                
                context.bot.send_message(chooser, "✋ **نوبت شماست که دست خود را نشان دهید!** ✋\n\nیکی از دستان خود را انتخاب کنید:\n➡️ چپ\n⬅️ راست\n👇 روی دکمه مورد نظر کلیک کن 👇", reply_markup=hand_buttons())
                
                guesser = p2_id if chooser == user_id else user_id
                context.bot.send_message(guesser, "🔮 **منتظر بمان...** 🔮\n\nحریف در حال انتخاب دست خود است.\nبعد از انتخاب، نوبت شما برای حدس زدن است!")
            else:
                if context.user_data.get('searching'):
                    update_balance(user_id, bet_amount)
                    context.user_data['searching'] = False
                    try:
                        context.bot.edit_message_text(f"⏰ متاسفانه حریفی پیدا نشد!\n💰 {bet_amount} سکه به حساب شما برگردانده شد.", chat_id=update.effective_chat.id, message_id=context.user_data['search_msg_id'])
                    except:
                        pass
    
    thread = threading.Thread(target=find_opponent)
    thread.daemon = True
    thread.start()

def cancel_search_callback(update, context):
    query = update.callback_query
    query.answer()
    user_id = query.from_user.id
    
    if context.user_data.get('searching'):
        bet_amount = context.user_data.get('search_bet', 0)
        cursor.execute("DELETE FROM waiting_players WHERE user_id=?", (user_id,))
        conn.commit()
        if bet_amount > 0:
            update_balance(user_id, bet_amount)
        context.user_data['searching'] = False
        query.edit_message_text("❌ جستجوی حریف لغو شد!\n💰 سکه شما برگردانده شد.")
    else:
        query.edit_message_text("⚠️ شما در حال جستجو نیستید!")

def handle_hand_choice(update, context):
    query = update.callback_query
    query.answer()
    user_id = query.from_user.id
    choice = query.data
    
    game = context.user_data.get('game')
    if not game:
        query.edit_message_text("⚠️ بازی تمام شده یا پیدا نشد!")
        return
    
    if user_id != game['chooser']:
        query.edit_message_text("⚠️ نوبت شما نیست!")
        return
    
    if game.get('hand') is not None:
        query.edit_message_text("⚠️ شما قبلاً دست خود را انتخاب کرده‌اید!")
        return
    
    game['hand'] = choice
    context.user_data['game'] = game
    
    query.edit_message_text(f"✅ **دست شما ثبت شد!**\n\nشما دست { 'چپ' if choice == 'left' else 'راست' } خود را نشان دادید.\n\n🔮 اکنون منتظر بمانید تا حریف حدس بزند...")
    
    guesser_id = game['guesser']
    context.bot.send_message(guesser_id, f"🎯 **نوبت شما برای حدس زدن است!** 🎯\n\n💰 جایزه این بازی: {game['bet']} سکه\n\nحریف یکی از دستان خود را نشان داده است.\nبه نظر شما دست { 'چپ' if game['hand'] == 'left' else 'راست' } است یا دست دیگر؟\n\n👇 حدس بزنید 👇", reply_markup=hand_buttons())

def handle_guess_choice(update, context):
    query = update.callback_query
    query.answer()
    user_id = query.from_user.id
    choice = query.data
    
    game = context.user_data.get('game')
    if not game:
        query.edit_message_text("⚠️ بازی تمام شده یا پیدا نشد!")
        return
    
    if user_id != game['guesser']:
        query.edit_message_text("⚠️ نوبت شما نیست!")
        return
    
    if game.get('hand') is None:
        query.edit_message_text("⚠️ حریف هنوز دست خود را انتخاب نکرده! چند لحظه دیگر تلاش کن.")
        return
    
    is_correct = (choice == game['hand'])
    win_amount = game['bet'] * 2
    
    if is_correct:
        update_balance(user_id, win_amount)
        query.edit_message_text(f"✅ **درست حدس زدی!** ✅\n\nدست حریف { 'چپ' if game['hand'] == 'left' else 'راست' } بود.\n🎉 شما {win_amount} سکه بردی!\n\n💰 موجودی جدید: {get_user_balance(user_id)} سکه")
        context.bot.send_message(game['chooser'], f"😞 **حریف درست حدس زد!** 😞\n\nحدس زد که دست { 'چپ' if game['hand'] == 'left' else 'راست' } را نشان داده‌اید.\n💰 شما {game['bet']} سکه از دست دادی.")
    else:
        update_balance(game['chooser'], win_amount)
        query.edit_message_text(f"❌ **اشتباه حدس زدی!** ❌\n\nدست حریف { 'چپ' if game['hand'] == 'left' else 'راست' } بود.\n😞 شما {game['bet']} سکه از دست دادی.")
        context.bot.send_message(game['chooser'], f"🎉 **حریف اشتباه حدس زد!** 🎉\n\nحدس زد دست { 'راست' if game['hand'] == 'left' else 'چپ' } را نشان داده‌اید.\n💰 شما {win_amount} سکه بردی!\n\nموجودی جدید: {get_user_balance(game['chooser'])} سکه")
    
    increment_games_played(user_id)
    increment_games_played(game['chooser'])
    del context.user_data['game']

# ========== پنل ادمین ==========
def admin_panel(update, context):
    text = update.message.text
    if text.startswith("/admin"):
        parts = text.split()
        if len(parts) < 2 or parts[1] != ADMIN_PASS:
            update.message.reply_text("❌ رمز اشتباه! 🔑")
            return
        context.user_data['is_admin'] = True
        update.message.reply_text(
            "👑 **پنل مدیریت پیشرفته** 👑\n\n"
            "✅ ادمین عزیز خوش آمدید! 🌟\n\n"
            "📌 از دکمه‌های زیر استفاده کنید:\n\n"
            "برای راهنمایی کامل روی دکمه ❓ راهنمای پنل مدیریت کلیک کنید.\n\n"
            "🔹 **دستورات سریع:**\n"
            "• `/stats` - آمار ربات\n"
            "• `/users` - لیست کاربران\n"
            "• `/topusers` - کاربران برتر برای جوایز ماهانه\n"
            "• `/award_weekly` - توزیع جوایز هفتگی\n"
            "• `/monthly 1 [id] 2 [id] 3 [id]` - توزیع جوایز ماهانه\n"
            "• `/broadcast` - ارسال همگانی\n"
            "• `/pv [id] [متن]` - پیام خصوصی\n\n"
            "👇 از دکمه‌های زیر استفاده کنید 👇",
            reply_markup=admin_panel_keyboard()
        )
    else:
        update.message.reply_text("❌ رمز اشتباه است! 🔑")

def admin_callback_handler(update, context):
    query = update.callback_query
    query.answer()
    data = query.data
    
    if data == "admin_stats":
        show_stats(update, context)
        query.message.delete()
    elif data == "admin_users":
        users_list(update, context)
        query.message.delete()
    elif data == "admin_weekly_winners":
        list_weekly_winners(update, context)
        query.message.delete()
    elif data == "admin_monthly_winners":
        list_monthly_winners(update, context)
        query.message.delete()
    elif data == "admin_award_weekly":
        award_weekly_prizes_command(update, context)
        query.message.delete()
    elif data == "admin_award_monthly":
        query.edit_message_text("📝 برای توزیع جوایز ماهانه:\n\n1️⃣ ابتدا با دستور `/topusers` لیست کاربران برتر را ببینید\n2️⃣ سپس با دستور `/monthly 1 [id] 2 [id] 3 [id]` جوایز را توزیع کنید\n\nمثال:\n`/monthly 1 123456789 2 987654321 3 555555555`")
    elif data == "admin_top_users":
        show_top_users_for_admin(update, context)
        query.message.delete()
    elif data == "admin_msg_weekly":
        context.user_data['waiting_msg_weekly'] = True
        query.edit_message_text("📝 متن پیام برای برندگان هفتگی را ارسال کنید:")
    elif data == "admin_msg_monthly":
        context.user_data['waiting_msg_monthly'] = True
        query.edit_message_text("📝 متن پیام برای برندگان ماهانه را ارسال کنید:")
    elif data == "admin_private_msg":
        context.user_data['waiting_private_msg'] = True
        query.edit_message_text("📝 ابتدا آیدی کاربر و سپس متن پیام را ارسال کنید:\nمثال: `123456789 سلام!`")
    elif data == "admin_help":
        query.edit_message_text(admin_help_text(), parse_mode='Markdown')
    elif data == "admin_close":
        query.edit_message_text("🔙 پنل مدیریت بسته شد.")

def show_stats(update, context):
    if not context.user_data.get('is_admin'): return
    
    cursor.execute("SELECT COUNT(*) FROM users")
    total = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM users WHERE is_banned=1")
    banned = cursor.fetchone()[0]
    cursor.execute("SELECT SUM(balance) FROM users")
    coins = cursor.fetchone()[0] or 0
    cursor.execute("SELECT COUNT(*) FROM gift_codes")
    codes = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM code_usage")
    used = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM ads WHERE is_active=1")
    active_ads = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM weekly_winners")
    weekly_winners = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM monthly_winners")
    monthly_winners = cursor.fetchone()[0]
    
    update.message.reply_text(
        f"📊 **آمار کامل ربات** 📊\n\n"
        f"👥 **کاربران:**\n└ کل: {total} 👤\n└ بن شده: {banned} ⛔\n└ فعال: {total - banned} ✅\n\n"
        f"💰 **اقتصاد:**\n└ مجموع سکه‌ها: {coins} 🪙\n\n"
        f"🎁 **کدهای هدیه:**\n└ کل کدها: {codes} 🏷️\n└ مصرف شده: {used} ✅\n\n"
        f"📢 **تبلیغات:**\n└ فعال: {active_ads} 📢\n\n"
        f"🏆 **جوایز:**\n└ برندگان هفتگی: {weekly_winners} 🎁\n└ برندگان ماهانه: {monthly_winners} 🎁\n\n"
        f"⭐ **ربات با قدرت کار می‌کند** ⭐"
    )

def show_top_users_for_admin(update, context):
    if not context.user_data.get('is_admin'): return
    users = calculate_rankings()
    
    if not users:
        update.message.reply_text("📭 هنوز کاربری وجود ندارد!")
        return
    
    msg = "🏆 **۱۰ کاربر برتر (برای توزیع جوایز ماهانه)** 🏆\n\n"
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    
    for i, (uid, name, balance) in enumerate(users):
        name = name if name else f"کاربر{i+1}"
        msg += f"{medals[i]} {name[:15]} — 🆔 `{uid}` — 💰 {balance} سکه\n"
    
    msg += "\n📌 **دستور توزیع جوایز ماهانه:**\n"
    msg += "`/monthly 1 [آیدی_نفراول] 2 [آیدی_نفردوم] 3 [آیدی_نفرسوم]`\n\n"
    msg += "مثال:\n`/monthly 1 123456789 2 987654321 3 555555555`"
    
    update.message.reply_text(msg, parse_mode='Markdown')

def award_weekly_prizes_command(update, context):
    if not context.user_data.get('is_admin'): return
    count = award_weekly_prizes()
    update.message.reply_text(f"✅ جوایز هفتگی با موفقیت توزیع شد!\n🎁 تعداد برندگان: {count} نفر")

def award_monthly_prizes_command(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        args = context.args
        if len(args) != 6:
            update.message.reply_text("⚠️ فرمت صحیح:\n`/monthly 1 [آیدی] 2 [آیدی] 3 [آیدی]`")
            return
        
        awarded = []
        for i in range(0, 6, 2):
            rank = int(args[i])
            user_id = int(args[i+1])
            reward = get_monthly_reward_amount(rank)
            
            if reward > 0:
                if award_monthly_prize_to_user(user_id, rank, reward):
                    awarded.append(f"رتبه {rank}: {user_id} ({reward} تومان)")
                    try:
                        context.bot.send_message(user_id, f"🎉 **تبریک! شما برنده جایزه ماهانه شدید!** 🎉\n\n🏆 رتبه: {rank}\n💰 جایزه: {reward} تومان\n\nماه بعد نیز شرکت کنید!")
                    except:
                        pass
        
        if awarded:
            update.message.reply_text(f"✅ جوایز ماهانه با موفقیت توزیع شد!\n\n" + "\n".join(awarded))
        else:
            update.message.reply_text("❌ هیچ جایزه‌ای توزیع نشد!")
            
    except Exception as e:
        update.message.reply_text(f"⚠️ خطا: {str(e)}\nفرمت صحیح:\n`/monthly 1 [آیدی] 2 [آیدی] 3 [آیدی]`")

def give_reward(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        target_id = int(context.args[0])
        amount = int(context.args[1])
        update_balance(target_id, amount)
        update.message.reply_text(f"✅ {amount} سکه به `{target_id}` داده شد! 🎉")
        try:
            context.bot.send_message(target_id, f"🎁 **تبریک!** شما یک جایزه ویژه دریافت کردید!\n💰 {amount} سکه به حساب شما اضافه شد. 🎉")
        except:
            pass
    except:
        update.message.reply_text("⚠️ /give [id] [مقدار]")

def ban_user(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        uid = int(context.args[0])
        cursor.execute("UPDATE users SET is_banned=1 WHERE user_id=?", (uid,))
        conn.commit()
        update.message.reply_text(f"⛔ `{uid}` بن شد! 🔨")
        try:
            context.bot.send_message(uid, "⛔ **شما توسط ادمین بن شده‌اید!**")
        except:
            pass
    except:
        update.message.reply_text("⚠️ /ban [id]")

def unban_user(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        uid = int(context.args[0])
        cursor.execute("UPDATE users SET is_banned=0 WHERE user_id=?", (uid,))
        conn.commit()
        update.message.reply_text(f"✅ بن `{uid}` برداشته شد! 🔓")
        try:
            context.bot.send_message(uid, "✅ **بن شما برداشته شد!**")
        except:
            pass
    except:
        update.message.reply_text("⚠️ /unban [id]")

def add_gift_code(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        code = context.args[0].upper()
        amount = int(context.args[1])
        max_uses = int(context.args[2]) if len(context.args) > 2 else 1
        
        cursor.execute("INSERT OR REPLACE INTO gift_codes (code, amount, max_uses, used_count, created_by, created_date) VALUES (?, ?, ?, 0, ?, ?)", 
                       (code, amount, max_uses, update.effective_user.id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
        
        update.message.reply_text(f"✅ **کد هدیه ساخته شد!** 🎉\n\n🎫 کد: `{code}`\n💰 مبلغ: {amount} سکه\n📊 تعداد مصرف: {max_uses} نفر\n\n⭐ کاربران می‌توانند این کد را در بخش «🎁 کد هدیه» وارد کنند.")
    except:
        update.message.reply_text("⚠️ /addgift [کد] [مقدار] [تعداد]")

def delete_gift_code(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        code = context.args[0].upper()
        cursor.execute("DELETE FROM gift_codes WHERE code=?", (code,))
        cursor.execute("DELETE FROM code_usage WHERE code=?", (code,))
        conn.commit()
        update.message.reply_text(f"✅ کد هدیه `{code}` با موفقیت حذف شد!")
    except:
        update.message.reply_text("⚠️ /delgift [کد]")

def list_gift_codes(update, context):
    if not context.user_data.get('is_admin'): return
    cursor.execute("SELECT code, amount, max_uses, used_count FROM gift_codes")
    codes = cursor.fetchall()
    if not codes:
        update.message.reply_text("📭 کدی وجود ندارد!")
        return
    msg = "🎁 **لیست کدهای هدیه فعال** 🎁\n\n"
    for code, amount, max_uses, used in codes:
        remaining = max_uses - used
        msg += f"📌 `{code}` → {amount} سکه ({used}/{max_uses}) - باقی‌مانده: {remaining}\n"
    update.message.reply_text(msg)

def users_list(update, context):
    if not context.user_data.get('is_admin'): return
    cursor.execute("SELECT user_id, username, balance, is_banned FROM users LIMIT 20")
    users = cursor.fetchall()
    if not users:
        update.message.reply_text("📭 کاربری وجود ندارد!")
        return
    msg = "👥 **لیست کاربران** 👥\n\n"
    for uid, name, bal, banned in users:
        name = name if name else f"کاربر_{uid}"
        status = "⛔" if banned else "✅"
        msg += f"{status} `{uid}` | {name[:15]} | 💰 {bal}\n"
    update.message.reply_text(msg)

def add_coins(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        uid = int(context.args[0])
        amount = int(context.args[1])
        update_balance(uid, amount)
        update.message.reply_text(f"💰 {amount} سکه به `{uid}` اضافه شد! 💎")
    except:
        update.message.reply_text("⚠️ /addcoins [id] [مقدار]")

def list_weekly_winners(update, context):
    if not context.user_data.get('is_admin'): return
    cursor.execute("SELECT week_number, user_id, rank, reward_amount, claim_date FROM weekly_winners ORDER BY id DESC LIMIT 20")
    winners = cursor.fetchall()
    if not winners:
        update.message.reply_text("📭 هنوز برنده هفتگی وجود ندارد!")
        return
    msg = "🏆 **برندگان هفتگی** 🏆\n\n"
    for week, uid, rank, amount, date in winners:
        msg += f"📅 هفته: {week}\n🆔 کاربر: `{uid}`\n🏅 رتبه: {rank}\n💰 جایزه: {amount} سکه\n📆 تاریخ: {date}\n\n"
    update.message.reply_text(msg)

def list_monthly_winners(update, context):
    if not context.user_data.get('is_admin'): return
    cursor.execute("SELECT month_number, user_id, rank, reward_amount, claim_date FROM monthly_winners ORDER BY id DESC LIMIT 10")
    winners = cursor.fetchall()
    if not winners:
        update.message.reply_text("📭 هنوز برنده ماهانه وجود ندارد!")
        return
    msg = "🏆 **برندگان ماهانه** 🏆\n\n"
    for month, uid, rank, amount, date in winners:
        msg += f"📅 ماه: {month}\n🆔 کاربر: `{uid}`\n🏅 رتبه: {rank}\n💰 جایزه: {amount} تومان\n📆 تاریخ: {date}\n\n"
    update.message.reply_text(msg)

def send_message_to_weekly_winners(update, context):
    if not context.user_data.get('is_admin'): return
    if not context.args:
        update.message.reply_text("⚠️ /msg_weekly [متن پیام]")
        return
    message_text = ' '.join(context.args)
    current_week = get_current_week_number()
    cursor.execute("SELECT user_id FROM weekly_winners WHERE week_number=?", (current_week,))
    winners = cursor.fetchall()
    
    success = 0
    for (uid,) in winners:
        try:
            context.bot.send_message(uid, f"📢 **پیام ویژه به برندگان هفتگی** 📢\n\n{message_text}")
            success += 1
        except:
            pass
    update.message.reply_text(f"✅ پیام به {success} نفر از برندگان هفتگی ارسال شد!")

def send_message_to_monthly_winners(update, context):
    if not context.user_data.get('is_admin'): return
    if not context.args:
        update.message.reply_text("⚠️ /msg_monthly [متن پیام]")
        return
    message_text = ' '.join(context.args)
    current_month = get_current_month_number()
    cursor.execute("SELECT user_id FROM monthly_winners WHERE month_number=?", (current_month,))
    winners = cursor.fetchall()
    
    success = 0
    for (uid,) in winners:
        try:
            context.bot.send_message(uid, f"📢 **پیام ویژه به برندگان ماهانه** 📢\n\n{message_text}")
            success += 1
        except:
            pass
    update.message.reply_text(f"✅ پیام به {success} نفر از برندگان ماهانه ارسال شد!")

def send_private_message(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        args = context.args
        if len(args) < 2:
            update.message.reply_text("⚠️ /pv [id] [متن پیام]")
            return
        user_id = int(args[0])
        message_text = ' '.join(args[1:])
        context.bot.send_message(user_id, f"📢 **پیام از ادمین** 📢\n\n{message_text}")
        update.message.reply_text(f"✅ پیام به کاربر `{user_id}` ارسال شد!")
    except:
        update.message.reply_text("⚠️ /pv [id] [متن پیام]")

def add_ad(update, context):
    if not context.user_data.get('is_admin'): return
    
    try:
        ad_type = context.args[0].lower()
        
        if ad_type == 'text':
            remaining_args = ' '.join(context.args[1:])
            parts = remaining_args.rsplit(' ', 2)
            if len(parts) < 3:
                raise ValueError
            text = parts[0]
            total_shows = int(parts[1])
            reward = int(parts[2])
            
            cursor.execute("INSERT INTO ads (ad_type, caption, total_shows, remaining_shows, reward, is_active, created_by, created_date) VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
                           (ad_type, text, total_shows, total_shows, reward, update.effective_user.id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
            ad_id = cursor.lastrowid
            update.message.reply_text(f"✅ **تبلیغ متنی ساخته شد!**\n\n🆔 آیدی: {ad_id}\n📝 متن: {text[:50]}...\n👀 تعداد نمایش: {total_shows}\n🪙 جایزه: {reward} سکه")
            
        else:
            update.message.reply_text("⚠️ نوع تبلیغ نامعتبر! از text استفاده کن.")
            
    except (ValueError, IndexError):
        update.message.reply_text("⚠️ /addad text [متن] [تعدادنمایش] [جوایز]")

def list_ads(update, context):
    if not context.user_data.get('is_admin'): return
    cursor.execute("SELECT id, ad_type, total_shows, remaining_shows, reward, is_active FROM ads ORDER BY id DESC")
    ads = cursor.fetchall()
    if not ads:
        update.message.reply_text("📭 هیچ تبلیغی وجود ندارد!")
        return
    msg = "📢 **لیست تبلیغات** 📢\n\n"
    for ad_id, ad_type, total, remaining, reward, is_active in ads:
        status = "✅ فعال" if is_active else "❌ غیرفعال"
        msg += f"🆔 `{ad_id}` | {ad_type} | {status}\n   └ نمایش: {remaining}/{total} | جوایز: {reward} سکه\n\n"
    update.message.reply_text(msg)

def delete_ad(update, context):
    if not context.user_data.get('is_admin'): return
    try:
        ad_id = int(context.args[0])
        cursor.execute("DELETE FROM ads WHERE id=?", (ad_id,))
        cursor.execute("DELETE FROM ad_views WHERE ad_id=?", (ad_id,))
        conn.commit()
        update.message.reply_text(f"✅ تبلیغ `{ad_id}` با موفقیت حذف شد!")
    except:
        update.message.reply_text("⚠️ /delad [id]")

def broadcast_start(update, context):
    if not context.user_data.get('is_admin'): return
    context.user_data['broadcast'] = True
    update.message.reply_text("📢 **حالت ارسال همگانی فعال شد** 📢\n\nپیام خود را ارسال کنید.\n✅ پشتیبانی از: متن، عکس، فیلم\n🔹 برای لغو، /cancel بفرستید.")

def broadcast_handle(update, context):
    if not context.user_data.get('broadcast'): return
    
    if update.message.text and update.message.text == "/cancel":
        del context.user_data['broadcast']
        update.message.reply_text("❌ ارسال همگانی لغو شد.")
        return
    
    del context.user_data['broadcast']
    
    cursor.execute("SELECT user_id FROM users WHERE is_banned=0")
    users = cursor.fetchall()
    success = 0
    fail = 0
    
    status_msg = update.message.reply_text("⏳ در حال ارسال پیام به کاربران... 📨")
    
    for (uid,) in users:
        try:
            if update.message.text:
                context.bot.send_message(uid, update.message.text)
            elif update.message.photo:
                context.bot.send_photo(uid, update.message.photo[-1].file_id, caption=update.message.caption)
            elif update.message.video:
                context.bot.send_video(uid, update.message.video.file_id, caption=update.message.caption)
            success += 1
        except:
            fail += 1
    
    context.bot.edit_message_text(f"✅ **ارسال همگانی کامل شد!** ✅\n\n📨 ارسال شد به: {success} کاربر\n❌ ناموفق: {fail} کاربر",
                                  chat_id=update.effective_chat.id, message_id=status_msg.message_id)

def broadcast_cancel(update, context):
    if context.user_data.get('broadcast'):
        del context.user_data['broadcast']
        update.message.reply_text("❌ ارسال همگانی لغو شد.")

def handle_admin_messages(update, context):
    if context.user_data.get('waiting_msg_weekly'):
        context.user_data['waiting_msg_weekly'] = False
        send_message_to_weekly_winners(update, context)
    elif context.user_data.get('waiting_msg_monthly'):
        context.user_data['waiting_msg_monthly'] = False
        send_message_to_monthly_winners(update, context)
    elif context.user_data.get('waiting_private_msg'):
        context.user_data['waiting_private_msg'] = False
        parts = update.message.text.split(' ', 1)
        if len(parts) >= 2:
            try:
                user_id = int(parts[0])
                message = parts[1]
                context.bot.send_message(user_id, f"📢 **پیام از ادمین** 📢\n\n{message}")
                update.message.reply_text(f"✅ پیام به کاربر `{user_id}` ارسال شد!")
            except:
                update.message.reply_text("⚠️ فرمت صحیح: `123456789 متن پیام`")
        else:
            update.message.reply_text("⚠️ فرمت صحیح: `123456789 متن پیام`")

def handle_menu_buttons(update, context):
    text = update.message.text
    user_id = update.effective_user.id
    
    if context.user_data.get('waiting_for_gift') or context.user_data.get('waiting_msg_weekly') or context.user_data.get('waiting_msg_monthly') or context.user_data.get('waiting_private_msg'):
        return
    
    if is_user_banned(user_id):
        update.message.reply_text("⛔ شما بن هستید!")
        return
    
    if text == "💰 موجودی من":
        show_balance(update, context)
    elif text == "👤 پروفایل":
        profile(update, context)
    elif text == "📊 آمار من":
        my_stats(update, context)
    elif text == "🎁 کد هدیه":
        gift_code_command(update, context)
    elif text == "🎡 گردونه شانس":
        spin_wheel_menu(update, context)
    elif text == "📅 جایزه روزانه":
        daily_reward(update, context)
    elif text == "🏆 کاربران برتر":
        top_users(update, context)
    elif text == "🎁 لیست جوایز":
        prizes_list(update, context)
    elif text == "🪙 سکه رایگان":
        free_coin(update, context)
    elif text == "🎮 بازی عادی (۵۰ سکه)":
        start_game(update, context, 50, "عادی")
    elif text == "✨ بازی اختصاصی (۱۰۰ سکه)":
        start_game(update, context, 100, "اختصاصی")
    elif text == "🔥 سطح ۱ (۲۰۰ سکه)":
        start_game(update, context, 200, "سطح ۱")
    elif text == "⚡ سطح ۲ (۴۰۰ سکه)":
        start_game(update, context, 400, "سطح ۲")
    elif text == "💎 سطح ۳ (۸۰۰ سکه)":
        start_game(update, context, 800, "سطح ۳")
    elif text == "👑 سطح ۴ (۱۶۰۰ سکه)":
        start_game(update, context, 1600, "سطح ۴")
    elif text == "🌟 سطح ۵ (۳۲۰۰ سکه)":
        start_game(update, context, 3200, "سطح ۵")
    else:
        update.message.reply_text("❓ از دکمه‌های منو استفاده کن! 🌸")

def handle_text_messages(update: Update, context):
    if context.user_data.get('waiting_for_gift'):
        handle_gift_code(update, context)
    elif context.user_data.get('waiting_msg_weekly') or context.user_data.get('waiting_msg_monthly') or context.user_data.get('waiting_private_msg'):
        handle_admin_messages(update, context)
    else:
        handle_menu_buttons(update, context)

# ========== راه‌اندازی اصلی (برای Railway) ==========
def main():
    global updater
    try:
        updater = Updater(TOKEN, use_context=True)
        print("✅ ربات با موفقیت به تلگرام متصل شد!")
    except Exception as e:
        print(f"❌ خطا در اتصال: {e}")
        return
    
    dp = updater.dispatcher
    
    dp.add_handler(CommandHandler("start", start))
    dp.add_handler(CommandHandler("cancel", broadcast_cancel))
    
    dp.add_handler(CommandHandler("stats", show_stats))
    dp.add_handler(CommandHandler("give", give_reward))
    dp.add_handler(CommandHandler("ban", ban_user))
    dp.add_handler(CommandHandler("unban", unban_user))
    dp.add_handler(CommandHandler("addgift", add_gift_code))
    dp.add_handler(CommandHandler("delgift", delete_gift_code))
    dp.add_handler(CommandHandler("giftcodes", list_gift_codes))
    dp.add_handler(CommandHandler("broadcast", broadcast_start))
    dp.add_handler(CommandHandler("users", users_list))
    dp.add_handler(CommandHandler("addcoins", add_coins))
    dp.add_handler(CommandHandler("pv", send_private_message, pass_args=True))
    
    # دستورات جوایز
    dp.add_handler(CommandHandler("weekly_winners", list_weekly_winners))
    dp.add_handler(CommandHandler("monthly_winners", list_monthly_winners))
    dp.add_handler(CommandHandler("award_weekly", award_weekly_prizes_command))
    dp.add_handler(CommandHandler("monthly", award_monthly_prizes_command))
    dp.add_handler(CommandHandler("topusers", show_top_users_for_admin))
    dp.add_handler(CommandHandler("msg_weekly", send_message_to_weekly_winners, pass_args=True))
    dp.add_handler(CommandHandler("msg_monthly", send_message_to_monthly_winners, pass_args=True))
    
    dp.add_handler(CommandHandler("addad", add_ad))
    dp.add_handler(CommandHandler("adslist", list_ads))
    dp.add_handler(CommandHandler("delad", delete_ad))
    
    dp.add_handler(CallbackQueryHandler(handle_hand_choice, pattern='^(left|right)$'))
    dp.add_handler(CallbackQueryHandler(handle_guess_choice, pattern='^(left|right)$'))
    dp.add_handler(CallbackQueryHandler(spin_wheel_callback, pattern='spin_wheel'))
    dp.add_handler(CallbackQueryHandler(cancel_search_callback, pattern='cancel_search'))
    dp.add_handler(CallbackQueryHandler(cancel_gift_callback, pattern='cancel_gift'))
    dp.add_handler(CallbackQueryHandler(handle_ad_callback, pattern='^(claim_ad_|next_ad_|already_claimed|close_ad)'))
    dp.add_handler(CallbackQueryHandler(admin_callback_handler, pattern='^admin_'))
    
    dp.add_handler(MessageHandler(Filters.regex(r'^/admin'), admin_panel))
    dp.add_handler(MessageHandler(Filters.text & ~Filters.command, handle_text_messages))
    dp.add_handler(MessageHandler(Filters.photo | Filters.video, broadcast_handle))
    
    print("=" * 55)
    print("✅ ربات گل یا پوچ تارگان با موفقیت روشن شد!")
    print(f"🔑 رمز ادمین: {ADMIN_PASS}")
    print(f"📢 کانال: {REQUIRED_CHANNEL}")
    print("=" * 55)
    print("🎡 قابلیت‌ها:")
    print("   - بازی دست چپ/راست 🤚✋")
    print("   - گردونه شانس (۱ تا ۵۰۰ سکه) 🎡")
    print("   - جایزه روزانه ۵۰ سکه 📅")
    print("   - جوایز هفتگی خودکار (۱۰ نفر برتر) 🏆")
    print("   - جوایز ماهانه دستی توسط ادمین (۳ نفر برتر) 🏆")
    print("   - کد هدیه با قابلیت چندبار مصرف 🎁")
    print("   - جدول کاربران برتر 📊")
    print("   - پنل ادمین پیشرفته با دکمه و راهنما 👑")
    print("   - سکه رایگان با دیدن تبلیغات 🪙")
    print("   - پیام خصوصی به کاربران 📢")
    print("=" * 55)
    
    # شروع ربات
    updater.start_polling()
    updater.idle()

if __name__ == "__main__":
    main()