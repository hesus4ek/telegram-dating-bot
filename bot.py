import sqlite3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup # type: ignore
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)

# 🔐 Укажи свой Telegram ID для доступа к админ-панели
ADMIN_ID = 5553423536  # ← замени на свой ID

# 📦 Инициализация базы данных
conn = sqlite3.connect("database.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    chat_id INTEGER PRIMARY KEY,
    name TEXT,
    age INTEGER,
    gender TEXT,
    interests TEXT,
    photo_id TEXT
)
""")
cursor.execute("""
CREATE TABLE IF NOT EXISTS likes (
    liker_id INTEGER,
    liked_id INTEGER
)
""")
cursor.execute("""
CREATE TABLE IF NOT EXISTS matches (
    user1 INTEGER,
    user2 INTEGER
)
""")
conn.commit()

# 🧠 Временное хранилище шагов регистрации
steps = {}

# 🔍 Получение username
async def get_username(context, user_id):
    try:
        user = await context.bot.get_chat(user_id)
        return user.username or ""
    except:
        return ""
    # 🚀 Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    steps[chat_id] = {"step": "name"}
    await update.message.reply_text("Привет! Как тебя зовут?")

# 📋 Обработка текстовых сообщений
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    text = update.message.text

    if chat_id not in steps:
        await update.message.reply_text("Напиши /start, чтобы начать.")
        return

    step = steps[chat_id]["step"]

    if step == "name":
        steps[chat_id]["name"] = text
        steps[chat_id]["step"] = "age"
        await update.message.reply_text("Сколько тебе лет?")
    elif step == "age":
        try:
            steps[chat_id]["age"] = int(text)
            steps[chat_id]["step"] = "gender"
            await update.message.reply_text("Укажи свой пол (м/ж):")
        except ValueError:
            await update.message.reply_text("Пожалуйста, введи число.")
    elif step == "gender":
        steps[chat_id]["gender"] = text.lower()
        steps[chat_id]["step"] = "interests"
        await update.message.reply_text("Опиши свои интересы через запятую:")
    elif step == "interests":
        steps[chat_id]["interests"] = text.lower()
        steps[chat_id]["step"] = "photo"
        await update.message.reply_text("Отправь своё фото:")
    elif step == "done":
        await update.message.reply_text("Ты уже зарегистрирован. Вот анкета другого пользователя:")
        await show_profile (update, context)
    else:
        await update.message.reply_text("Жду фото!")
    # 🖼️ Обработка фото
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id in steps and steps[chat_id]["step"] == "photo":
        photo = update.message.photo[-1]
        file_id = photo.file_id
        steps[chat_id]["photo_id"] = file_id
        steps[chat_id]["step"] = "done"

        cursor.execute("REPLACE INTO users VALUES (?, ?, ?, ?, ?, ?)", (
            chat_id,
            steps[chat_id]["name"],
            steps[chat_id]["age"],
            steps[chat_id]["gender"],
            steps[chat_id]["interests"],
            file_id
        ))
        conn.commit()

        await update.message.reply_text("Анкета сохранена! Вот пример другой анкеты:")
        await show_profile(update, context)
    else:
        await update.message.reply_text("Фото получено, но ты не на этапе регистрации.")

# 🔍 Показ анкеты с фильтрацией
async def show_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    cursor.execute("SELECT * FROM users WHERE chat_id = ?", (chat_id,))
    me = cursor.fetchone()
    if not me:
        await update.message.reply_text("Ты ещё не зарегистрирован.")
        return

    my_age = me[2]
    my_gender = me[3]
    my_interests = set(me[4].split(","))

    cursor.execute("SELECT * FROM users WHERE chat_id != ?", (chat_id,))
    for row in cursor.fetchall():
        other_id, name, age, gender, interests, photo_id = row

        if gender == my_gender:
            continue
        if abs(age - my_age) > 5:
            continue
        other_interests = set(interests.split(","))
        if not my_interests & other_interests:
            continue

        msg = f"Имя: {name}\nВозраст: {age}\nПол: {gender}\nИнтересы: {interests}"
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("👍 Лайк", callback_data=f"like_{other_id}"),
             InlineKeyboardButton("❌ Пропустить", callback_data=f"skip_{other_id}")]
        ])
        await update.message.reply_photo(photo=photo_id, caption=msg, reply_markup=keyboard)
        return

    await update.message.reply_text("Нет подходящих анкет.")
    # 💘 Обработка кнопок лайка и пропуска
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.from_user.id
    data = query.data

    if data.startswith("like_"):
        liked_id = int(data.split("_")[1])
        cursor.execute("INSERT INTO likes VALUES (?, ?)", (chat_id, liked_id))
        conn.commit()

        cursor.execute("SELECT * FROM likes WHERE liker_id = ? AND liked_id = ?", (liked_id, chat_id))
        if cursor.fetchone():
            cursor.execute("INSERT INTO matches VALUES (?, ?)", (chat_id, liked_id))
            conn.commit()

            cursor.execute("SELECT name, age, gender, interests, photo_id FROM users WHERE chat_id = ?", (liked_id,))
            match = cursor.fetchone()
            if match:
                name, age, gender, interests, photo_id = match
                username = await get_username(context, liked_id)
                msg = f"💘 У вас совпадение!\nИмя: {name}\nВозраст: {age}\nПол: {gender}\nИнтересы: {interests}"
                keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("💬 Написать", url=f"https://t.me/{username}")]
                ])
                await query.message.reply_photo(photo=photo_id, caption=msg, reply_markup=keyboard)

                cursor.execute("SELECT name, age, gender, interests, photo_id FROM users WHERE chat_id = ?", (chat_id,))
                me = cursor.fetchone()
                if me:
                    name2, age2, gender2, interests2, photo_id2 = me
                    username2 = await get_username(context, chat_id)
                    msg2 = f"💘 У вас совпадение!\nИмя: {name2}\nВозраст: {age2}\nПол: {gender2}\nИнтересы: {interests2}"
                    keyboard2 = InlineKeyboardMarkup([
                        [InlineKeyboardButton("💬 Написать", url=f"https://t.me/{username2}")]
                    ])
                    await context.bot.send_photo(chat_id=liked_id, photo=photo_id2, caption=msg2, reply_markup=keyboard2)

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("Ты поставил лайк!")

    elif data.startswith("skip_"):
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("Ты пропустил анкету.")

# 👤 Команда /profile — показать свою анкету
async def show_profile_self(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    cursor.execute("SELECT name, age, gender, interests, photo_id FROM users WHERE chat_id = ?", (chat_id,))
    user = cursor.fetchone()
    if not user:
        await update.message.reply_text("Ты ещё не зарегистрирован.")
        return

    name, age, gender, interests, photo_id = user
    msg = f"👤 Твоя анкета:\nИмя: {name}\nВозраст: {age}\nПол: {gender}\nИнтересы: {interests}"
    await update.message.reply_photo(photo=photo_id, caption=msg)

# 💞 Команда /matches — показать совпадения
async def show_matches(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    cursor.execute("""
        SELECT user2 FROM matches WHERE user1 = ?
        UNION
        SELECT user1 FROM matches WHERE user2 = ?
    """, (chat_id, chat_id))
    matched_ids = [row[0] for row in cursor.fetchall()]

    if not matched_ids:
        await update.message.reply_text("У тебя пока нет совпадений 💔")
        return

    for match_id in matched_ids:
        cursor.execute("SELECT name, age, gender, interests, photo_id FROM users WHERE chat_id = ?", (match_id,))
        match = cursor.fetchone()
        if match:
            name, age, gender, interests, photo_id = match
            username = await get_username(context, match_id)
            msg = f"💘 Совпадение:\nИмя: {name}\nВозраст: {age}\nПол: {gender}\nИнтересы: {interests}"
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("💬 Написать", url=f"https://t.me/{username}")]
            ])
            await update.message.reply_photo (photo=photo_id, caption=msg, reply_markup=keyboard)

# 🛡️ Команда /admin — панель администратора
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id != ADMIN_ID:
        await update.message.reply_text("У тебя нет прав для доступа к админ-панели.")
        return

    cursor.execute("SELECT chat_id, name, age, gender, interests FROM users")
    users = cursor.fetchall()
    msg = f"👥 Всего анкет: {len(users)}\n\n"
    for u in users:
        msg += f"ID: {u[0]}\nИмя: {u[1]}\nВозраст: {u[2]}\nПол: {u[3]}\nИнтересы: {u[4]}\n\n"
    await update.message.reply_text(msg)

    cursor.execute("SELECT user1, user2 FROM matches")
    matches = cursor.fetchall()
    if matches:
        match_msg = "💘 Совпадения:\n"
        for m in matches:
            match_msg += f"{m[0]} ↔ {m[1]}\n"
        await update.message.reply_text(match_msg)
    else:
        await update.message.reply_text("Нет совпадений.") 
        # 🚀 Запуск приложения и подключение обработчиков
app = ApplicationBuilder().token("7972259386:AAEZTYC92Wbg1HlnDmK_MToY1giSrUQwR-k").build()

# Команды
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("profile", show_profile_self))
app.add_handler(CommandHandler("matches", show_matches))
app.add_handler(CommandHandler("admin", admin_panel))

# Сообщения
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
app.add_handler(MessageHandler(filters.PHOTO, handle_photo))

# Кнопки
app.add_handler(CallbackQueryHandler(button_handler))

# Запуск
app.run_polling()   