import telebot
from telebot import types
import sqlite3
import threading

BOT_TOKEN = "your token here"

bot = telebot.TeleBot(BOT_TOKEN)

DB_PATH = "members.db"
DB_LOCK = threading.Lock()

def init_db():
    with DB_LOCK, sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS chat_members (
            chat_id     INTEGER NOT NULL,
            user_id     INTEGER NOT NULL,
            username    TEXT,
            first_name  TEXT,
            last_name   TEXT,
            PRIMARY KEY (chat_id, user_id)
        );
        """)
        conn.commit()

init_db()


# бд приколы 

def upsert_member(chat_id: int, user: types.User):
    with DB_LOCK, sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO chat_members (chat_id, user_id, username, first_name, last_name)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                last_name=excluded.last_name;
        """, (
            chat_id,
            user.id,
            user.username,
            user.first_name,
            user.last_name
        ))
        conn.commit()


def remove_member(chat_id: int, user_id: int):
    """Опционально: вычищать ушедших людей. Сейчас НЕ вызываем по умолчанию."""
    with DB_LOCK, sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.execute("""
            DELETE FROM chat_members
            WHERE chat_id = ? AND user_id = ?;
        """, (chat_id, user_id))
        conn.commit()


def fetch_members(chat_id: int):
    """Вернёт список участников (user_id, username, first_name, last_name) для этого чата."""
    with DB_LOCK, sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT user_id, username, first_name, last_name
            FROM chat_members
            WHERE chat_id = ?
            ORDER BY COALESCE(username, first_name, last_name, '') COLLATE NOCASE;
        """, (chat_id,))
        return cur.fetchall()



def chat_is_group_or_supergroup(chat: types.Chat) -> bool:
    #"private", "group", "supergroup", "channel"
    return chat.type in ("group", "supergroup")

def format_display_name(username, first_name, last_name, user_id):
    if username:
        return f"@{username}"
    parts = []
    if first_name:
        parts.append(first_name)
    if last_name:
        parts.append(last_name)
    if parts:
        return " ".join(parts)
    return f"id:{user_id}"



@bot.message_handler(commands=['start'])
def handle_start(msg: types.Message):
    if msg.chat.type == "private":
        bot.reply_to(
            msg,
            "Привет 👋\n"
            "Добавь меня в группу (с выключенным privacy mode), "
            "Все кто пишет сообщения будут медленно добавляться в группу для тега в @all"
        )
    else:
        return

@bot.message_handler(commands=['all'])
def handle_start(msg: types.Message):
        if not chat_is_group_or_supergroup(msg.chat):
            return
        else:
            rows = fetch_members(msg.chat.id)
            tag_message = ""
            for line in rows:
                if line[1] is not None: tag_message += f"@{line[1]}\n"
            bot.send_message(msg.chat.id, tag_message)

# Любой контент в ГРУППЕ -> запомнить автора
@bot.message_handler(func=lambda m: True,
                     content_types=[
                         "text", "photo", "sticker", "video", "voice", "audio",
                         "document", "location", "contact", "video_note"
                     ])
def handle_any_message(msg: types.Message):
    chat = msg.chat
    # Обрабатываем только групповые чаты
    if not chat_is_group_or_supergroup(chat):
        return

    upsert_member(chat.id, msg.from_user)
    if msg.text == "@all":
            rows = fetch_members(msg.chat.id)
            tag_message = ""
            for line in rows:
                if line[1] is not None: tag_message += f"@{line[1]}\n"
            bot.send_message(msg.chat.id, tag_message)


# Новые участники зашли
@bot.message_handler(content_types=['new_chat_members'])
def handle_new_members(msg: types.Message):
    chat = msg.chat
    if not chat_is_group_or_supergroup(chat):
        return

    new_usernames = []
    for user in msg.new_chat_members:
        upsert_member(chat.id, user)
        disp = format_display_name(user.username, user.first_name, user.last_name, user.id)
        new_usernames.append(disp)

    


# Участник ушёл/кикнут
@bot.message_handler(content_types=['left_chat_member'])
def handle_left_member(msg: types.Message):
    chat = msg.chat
    if not chat_is_group_or_supergroup(chat):
        return

    user = msg.left_chat_member
    disp = format_display_name(user.username, user.first_name, user.last_name, user.id)

    # удаление с бд чела который ливнул
    remove_member(chat.id, user.id)



# # /members -> показать известных участников ТОЛЬКО если это группа/супергруппа
# @bot.message_handler(commands=['members'])
# def handle_members(msg: types.Message):
#     chat = msg.chat

#     if not chat_is_group_or_supergroup(chat):
#         return # Плевать

#     # это действительно групповая беседа -> берём людей из БД
#     rows = fetch_members(chat.id)
#     if not rows:
#         bot.reply_to(
#             msg,
#             "У меня пока нет никого в базе по этому чату 🥲\n"
#             "Люди должны что-то написать (или зайти), пока я здесь."
#         )
#         return

#     lines = []
#     for idx, (user_id, username, first_name, last_name) in enumerate(rows, start=1):
#         disp = format_display_name(username, first_name, last_name, user_id)
#         lines.append(f"{idx}. {disp}")

#     # Telegram лимит сообщения ~4096 символов, оставим запас
#     MAX_LEN = 3800
#     header = "Известные участники этого чата:\n"
#     chunk = header
#     for line in lines:
#         if len(chunk) + len(line) + 1 > MAX_LEN:
#             bot.reply_to(msg, chunk)
#             chunk = ""
#         chunk += line + "\n"
#     if chunk:
#         bot.reply_to(msg, chunk)


# Стандарт
bot.infinity_polling(none_stop=True, skip_pending=True)
