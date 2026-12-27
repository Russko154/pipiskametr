import asyncio
import html
import logging
import os
import random
import sqlite3
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

# ==========================
# НАСТРОЙКИ
# ==========================
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
DB_PATH = os.getenv("DB_PATH", "bot_data.db")

_raw_allowed = os.getenv("ALLOWED_CHAT_IDS", "").strip()
ALLOWED_CHAT_IDS: set[int] = set()
for _item in _raw_allowed.split(","):
    _item = _item.strip()
    if not _item:
        continue
    try:
        ALLOWED_CHAT_IDS.add(int(_item))
    except ValueError:
        logging.warning(f"Игнорирую некорректный ID в ALLOWED_CHAT_IDS: {_item!r}")


def is_chat_allowed(chat_id: int) -> bool:
    # Мягкий вариант (Вариант А): если ALLOWED_CHAT_IDS пуст, бот работает во всех чатах,
    # но при старте пишет громкий WARNING в лог.
    if not ALLOWED_CHAT_IDS:
        return True
    return chat_id in ALLOWED_CHAT_IDS


# Явные часовые пояса (F-01)
UTC = timezone.utc
NSK_TZ = ZoneInfo("Asia/Novosibirsk")


def now_utc() -> datetime:
    return datetime.now(UTC)


def now_nsk() -> datetime:
    return datetime.now(NSK_TZ)


def today_nsk() -> date:
    return now_nsk().date()


BATTLE_COOLDOWN_MIN = 30
BATTLE_DAILY_LIMIT = 5
BATTLE_TTL_MIN = 45
BET_AMOUNT = 3
SNITCH_COST = 5
SNITCH_REVEAL_COST = 4
BOMB_DURATION_MIN = 10
BOMB_DAMAGE = 5

# 08:00 по Новосибирску (UTC+7) = 01:00 UTC
AUTO_DAILY_HOUR_NSK = 8
TAX_WEEKDAY_NSK = 6   # Воскресенье (6)
TAX_HOUR_NSK = 18     # 18:00 по Новосибирску

BOSS_HP_MIN = 55
BOSS_HP_MAX = 83
BOSS_HIT_COOLDOWN_SEC = 180  # 3 минуты между ударами
BOSS_DURATION_MIN = 120
BOSS_SPAWN_HOURS_NSK = (13, 22)  # Дневное окно для НСК (13:00–22:00)

MUTINY_NEEDED = 3
MUTINY_DURATION_MIN = 30

CONTEXT_COOLDOWN_SEC = 120  # Кулдаун на контекстные ответы бота в чате

# Лёгкий антифлуд (F-08): минимум 0.5 сек между командами/коллбэками от одного юзера
THROTTLE_SEC = 0.5
_last_action_ts: dict[tuple[int, int], float] = {}

# ==========================
# БАЗА ФРАЗ, ТИТУЛОВ И АЧИВОК
# ==========================
TITLES = {
    "pidor": "Пидор дня",
    "krasavchik": "Красавчик дня",
    "dushnila": "Душнила дня",
}

TITLES_PHRASES = {
    "Пидор дня": [
        "Анализ завершён. {name}, ты официально отправляешься в раздевалку к Dungeon Master. Надевай кожаные перчатки и не задавай лишних вопросов, fucking slave!",
        "Система проанализировала чат и пришла к выводу, что сегодня очередь {name} отрабатывать fisting на триста баксов.",
        "Поздравляем, {name}! Из всех пидоров в этом чате рандом сегодня выбрал именно тебя. Гордись, блять, это судьба.",
        "Барабанная дробь... и главный приз уходит {name}! Снимай штаны, сейчас будем отмечать победу.",
        "Нейросеть перегрелась, проанализировав историю сообщений {name}, и вынесла однозначный приговор. Поздравляю, fucking slave.",
        "Сегодня звёзды, ретроградный Меркурий и наш бот единогласно решили: очередь {name} идти в качалку к Dungeon Master.",
        "{name} сегодня слишком много выёбывался, и карма сработала моментально. Получай титул и не ной.",
        "Официальное уведомление: гетеросексуальность {name} сегодня приостановлена на 24 часа в связи с плановыми техработами.",
        "Поздравляем, {name}! Ты выиграл бесплатный абонемент в leather club — он всего в двух кварталах отсюда.",
        "Рандом — штука бессердечная, но сегодня он попал прямо в точку. Как и будущий напарник {name} по раздевалке.",
    ],
    "Красавчик дня": [
        "Внимание, расступитесь! В чат зашёл настолько охуенный экземпляр, что у сервера аж кулеры задымились. {name}, можешь сегодня вообще ничего не делать, просто существуй.",
        "Уровень тестостерона и база-содержания в чате пробили потолок. {name}, спустись с небес, дай остальным хотя бы подышать.",
        "Официально: сегодняшний день принадлежит {name}. Иди и разъеби его так же красиво, как ты выглядишь.",
        "Внимание, от {name} в чате зафиксирован критический передоз базы. Всем срочно надеть очки, чтобы не ослепнуть от этого сияния.",
        "{name} настолько хорош, что ему даже не нужно оправдываться за свои косяки. Сегодня закон — это ты.",
        "Уровень харизмы {name} пробил дно графика и улетел в стратосферу. Завидуйте молча, челядь.",
        "Бот хотел выбрать кого-то другого, но аура {name} просто не оставила ему шансов. Иди правь этим миром, легенда.",
        "Если бы у термина «красота» был синоним в словаре, там бы просто висела аватарка {name}. С днём абсолютного превосходства!",
        "Официально разрешаем {name} сегодня нести любую хуйню — с таким статусом тебе всё сойдёт с рук.",
        "Снимаем шляпы перед главным альфой этого чата. {name}, можешь идти отдыхать, ты уже выиграл этот день.",
    ],
    "Душнила дня": [
        "Срочно откройте кто-нибудь форточку, у нас тут критическая концентрация «ну вообще-то, если разобраться...» от {name}.",
        "Бля, {name}, ты бы ещё ГОСТ на шутки сюда прикрепил. Отдохни сегодня от фактов, попей пивка.",
        "Поздравляем с почётным титулом, {name}! Твои аргументы сегодня настолько душные, что у бота чуть не закончился кислород.",
        "{name}, мы все очень рады, что ты в курсе всех правил, терминов и ГОСТов, но, пожалуйста, закрой рот и открой форточку.",
        "В чате резко упал уровень кислорода — сработала сигнализация, и виновник найден. {name}, поздравляем с заслуженной наградой!",
        "«Вообще-то, если разобраться с точки зрения логики...» — {name}, стоп, хватит! Получи свой титул и дай людям спокойно потупить.",
        "{name}, тебя случайно не звали на вечеринки только ради того, чтобы ты проверил, правильно ли гости держат вилки?",
        "Даже у этого бота, который работает на сухом коде, сегодня закружилась голова от душных телег {name}.",
        "Почётная грамота «Главный зануда всея чата» торжественно вручается {name}. Забирай и не забудь поправить пунктуацию в этом сообщении.",
        "Если кто-то вдруг захочет поспорить с {name} сегодня — мы заранее выражаем ему свои соболезнования.",
    ],
}

GROW_DEBUFF_LABELS = {
    "edem": "Отёк",
    "complex": "Комплекс",
    "curse": "Проклятие",
}

SNITCH_PHRASES = [
    "Тут на {target} анонимку принесли. Короче, ты редкостный долбоёб, все в чате это знают.",
    "Заказали публичную порку для {target}. Иди нахуй, мелкохуй, даже не спрашивай кто сдал.",
    "По секретным данным, {target} втихую подрачивает на таблицу лидеров и всё равно в жопе.",
    "У {target} сегодня день открытых дверей — заходите, кому не лень поорать с этого ублюдка.",
    "Передаю от анонима: {target}, помой голову и не позорься своими сантиметрами.",
    "Анонимный сигнал: {target} опять делает вид, что у него длиннее, чем есть.",
]

BOSS_HIT_PHRASES = [
    "«Ай, блядь! Кто кинул штангенциркуль?!»",
    "«Неплохо прилетело, но у меня печень крепче твоей самооценки!»",
    "«Ты чё, сука, на трудовика руку поднял? Оценку снижу!»",
    "«Мимо носа просвистело, но щеку задел, гандон.»",
    "«Ух ты, какой резкий. Мамке своей так вмажешь.»",
    "«Ладно, это было больно. Держись, линейка не спасёт!»",
]

BOSS_CRIT_PHRASES = [
    "«ЕБАТЬ! Да ты мне чуть ножовку в жопу не засунул!»",
    "«ААА, СУКА, ПО БОЛЬНОМУ! КТО ЕМУ РАЗРЕШИЛ КРИТОВАТЬ?!»",
    "«Вот это плюха! Я аж протрезвел на секунду, тварь!»",
    "«Блядь, зубы высыпались... Откуда у мелкохуя столько дури?!»",
]

BOSS_WEAK_PHRASES = [
    "«И это всё? Комар больнее кусает, позорище!»",
    "«Ты меня погладил, пидор? Я вообще не почувствовал.»",
    "«Поскользнулся на опилках, ебанько. Иди тренируйся.»",
    "«Даже первоклассница сильнее бьёт, стыдоба.»",
]

BOSS_DEFEAT_PHRASES = [
    "Пауэр рэйнджеры ебаные, я ещё вернусь!",
    "Собрались тут адепты голландского штурвала... Ладно, в этот раз вы победили, пидоры.",
    "Ебать вы дружные, когда дело доходит до моих пиздюлей. Запомнил каждого!",
    "Ну всё, черти, я ушёл за более длинной ножовкой. Ждите.",
    "Херово, конечно, толпой на одного старика. Но ваши сантиметры я ещё отпилю!",
    "Завалили-таки, сукины дети. Но завтра похмелье пройдёт — всем пизда.",
]

BOSS_WIN_PHRASES = [
    "Слабаки ебаные! Даже трудовика не осилили. Всем по -3 см, идите плачьте.",
    "Время вышло, вы обосрались. Ножовка делает вжжж — минус 3 см каждому!",
    "Не вывезли старика. Срезаю всем по 3 см на дрова.",
]

# Контекстные триггеры: тема -> (ключевые слова, список ответов)
CONTEXT_TRIGGERS = {
    "work": (
        ("работ", "завод", "офис", "начальник", "дедлайн", "смен", "зарплат", "уволь"),
        [
            "Работать — не линейкой мериться, терпи.",
            "Начальнику только не ной, а то и премию, и сантиметры срежет.",
            "Все мы рабы системы, только у кого-то ещё и размер маленький.",
            "Иди вкалывай, солнце ещё высоко.",
            "Опять про работу? Лучше бы дуэль кинул.",
        ],
    ),
    "alcohol": (
        ("пиво", "пивк", "водк", "виск", "бухат", "напиться", "похмел", "пьян", "выпит", "бар "),
        [
            "Печень не резиновая, а вот линейка — железная.",
            "Одобряю, только потом трудовика в чат не зовите.",
            "Кто бухает, тот утром на авто-замере стабильно в минус уходит.",
            "Сначала скиньтесь мне на чай, потом бухайте.",
            "Ага, опять «по одной кружечке» до утра?",
        ],
    ),
    "money": (
        ("деньг", "бабл", "рубл", "доллар", "цен", "дорог", "кредит", "нищ", "богат"),
        [
            "Сантиметры за деньги не купишь... ну, кроме Чёрного рынка.",
            "Главное — не сколько на карте, а сколько в статистике /me.",
            "Богатый? Так скинь другу через /give, не жлобься.",
            "Жизнь боль, особенно когда и в кармане пусто, и в трусах.",
        ],
    ),
    "sleep": (
        ("спать", "устал", "недосып", "выспат", "зеваю", "усну", "сонн", "кроват"),
        [
            "Ложись, завтра в 8 утра авто-замер всё равно тебя догонит.",
            "Устал он, бедненький. А линейку держать не устал?",
            "Слабаки спят, легенды ждут петарду в трусы.",
            "Спокойной ночи, мелкохуй.",
        ],
    ),
    "weather": (
        ("холод", "мороз", "жар", "дожд", "снег", "погод", "ветер", "сыро"),
        [
            "В такую погоду размер по законам физики сам сжимается.",
            "Похолодало — самое время оправдывать свой минус.",
            "У природы нет плохой погоды, есть только плохие дуэлянты.",
            "Сидите дома, нечего там морозить остатки.",
        ],
    ),
    "games": (
        ("катка", "дота", "кс ", "контр", "игру", "играть", "тиммейт", "рак "),
        [
            "Опять катку сливаете? Лучше бы в босса ударили.",
            "Тиммейты виноваты, ага, конечно.",
            "Если так же метко играешь, как в рулетку крутишь — земля пухом.",
            "Задроты, идите хоть по /shop закупитесь.",
        ],
    ),
    "size": (
        ("линейк", "размер", "сантиметр", "дуэль", "длинный", "коротк"),
        [
            "Разговоры про размер? Вся правда только в /top.",
            "Не пизди, вызывай сразу на /battle!",
            "У кого длиннее — покажет воскресный налог на роскошь.",
            "Слова дешёвые, ставка в дуэли — реальная.",
        ],
    ),
}

ACHIEVEMENTS = {
    "sniper": ("Снайпер", "Выиграл 5 дуэлей подряд — остальные просто терпилы."),
    "terpila": ("Терпила", "Проиграл 5 дуэлей подряд. Твой хуй уже в кредитах."),
    "mega_win": ("Властелин линейки", "Словил эпический крит и вырос за раз больше чем на 20 см."),
    "mega_fail": ("Безногий снайпер", "Поймал критический провал и лишился куска гордости."),
    "dushnila_king": ("Почётный душнила", "3 раза забрал титул «Душнила дня»."),
    "pidor_king": ("Король вечеринки", "3 раза стал «Пидором дня»."),
    "roulette_win": ("Фартовый ублюдок", "Выжил в русской рулетке и забрал куш."),
    "roulette_fail": ("Почти угадал", "Поймал пулю в русской рулетке и потерял половину."),
    "immune": ("Непробиваемый", "Словил иммунитет от дебафов и дуэлей."),
    "thief": ("Карманник", "Успешно обнёс товарища через /steal."),
    "boss_slayer": ("Гроза трудовиков", "Нанёс добивающий удар по рейд-боссу."),
    "rebel": ("Революционер", "Успешно сверг бота в бунте."),
    "bomber": ("Сапёр-неудачник", "У кого в трусах рванула петарда — тот и молодец."),
    "detective": ("Шерлок ебаный", "Вычислил крысу, заказавшую на тебя донос."),
    "airdrop_win": ("Шустрый крыс", "Первым спиздил выпавшую заначку."),
}

DEBUFF_NAMES = {
    "edem": "Отёк (нельзя в дуэли)",
    "complex": "Комплекс (прирост режется пополам)",
    "curse": "Проклятие (выше шанс минуса)",
    "immunity": "🛡 Иммунитет (защита от дебафов и вызовов)",
    "lube": "💦 Смазка (гарантированный плюс на авто-замере)",
}


# ==========================
# РАБОТА С БАЗОЙ (С МИГРАЦИЕЙ)
# ==========================
def db_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def init_db():
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                chat_id INTEGER,
                user_id INTEGER,
                full_name TEXT,
                username TEXT,
                length INTEGER DEFAULT 0,
                last_grow_date TEXT,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS title_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                user_id INTEGER,
                title TEXT,
                win_date TEXT
            )
        """)

        cur.execute("PRAGMA table_info(users)")
        existing_cols = {row[1] for row in cur.fetchall()}
        new_cols = {
            "max_length": "INTEGER DEFAULT 0",
            "battle_wins": "INTEGER DEFAULT 0",
            "battle_losses": "INTEGER DEFAULT 0",
            "win_streak": "INTEGER DEFAULT 0",
            "lose_streak": "INTEGER DEFAULT 0",
            "battles_today": "INTEGER DEFAULT 0",
            "last_battle_ts": "TEXT",
            "last_battle_date": "TEXT",
            "debuff": "TEXT",
            "debuff_until": "TEXT",
            "annoy_score": "INTEGER DEFAULT 0",
            "last_annoy_ts": "TEXT",
            "last_roulette_date": "TEXT",
            "last_steal_date": "TEXT",
            "week_steals": "INTEGER DEFAULT 0",
            "week_snitches": "INTEGER DEFAULT 0",
            "week_battle_losses": "INTEGER DEFAULT 0",
            "week_boss_dmg": "INTEGER DEFAULT 0",
            "last_pity_date": "TEXT",
        }
        for col, col_def in new_cols.items():
            if col not in existing_cols:
                cur.execute(f"ALTER TABLE users ADD COLUMN {col} {col_def}")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS user_achievements (
                chat_id INTEGER,
                user_id INTEGER,
                code TEXT,
                earned_date TEXT,
                PRIMARY KEY (chat_id, user_id, code)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS daily_title_by_key (
                chat_id INTEGER,
                title_key TEXT,
                win_date TEXT,
                user_id INTEGER,
                PRIMARY KEY (chat_id, title_key)
            )
        """)

        # Идемпотентность ежедневных и воскресных запусков (F-01)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS daily_runs (
                chat_id INTEGER NOT NULL,
                kind TEXT NOT NULL,          -- 'grow', 'titles', 'tax'
                run_date TEXT NOT NULL,      -- YYYY-MM-DD в Asia/Novosibirsk
                created_at TEXT,
                PRIMARY KEY (chat_id, kind, run_date)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS pending_battles (
                battle_id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                attacker_id INTEGER,
                defender_id INTEGER,
                stake INTEGER,
                created_ts TEXT
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS battle_bets (
                battle_id INTEGER,
                user_id INTEGER,
                bet_on INTEGER,
                amount INTEGER,
                PRIMARY KEY (battle_id, user_id)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS snitch_logs (
                snitch_id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                sender_id INTEGER,
                target_id INTEGER,
                resolved INTEGER DEFAULT 0
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS active_bomb (
                chat_id INTEGER PRIMARY KEY,
                holder_id INTEGER,
                expires_ts TEXT,
                message_id INTEGER,
                event_id INTEGER DEFAULT 0
            )
        """)
        cur.execute("PRAGMA table_info(active_bomb)")
        if "event_id" not in {r[1] for r in cur.fetchall()}:
            cur.execute("ALTER TABLE active_bomb ADD COLUMN event_id INTEGER DEFAULT 0")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS active_airdrop (
                chat_id INTEGER PRIMARY KEY,
                amount INTEGER,
                is_trap INTEGER,
                message_id INTEGER,
                event_id INTEGER DEFAULT 0
            )
        """)
        cur.execute("PRAGMA table_info(active_airdrop)")
        if "event_id" not in {r[1] for r in cur.fetchall()}:
            cur.execute("ALTER TABLE active_airdrop ADD COLUMN event_id INTEGER DEFAULT 0")
        # R-04: очищаем зависшие legacy-аирдропы без event_id, чтобы не блокировали спавн
        cur.execute("DELETE FROM active_airdrop WHERE COALESCE(event_id, 0) = 0")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS chat_state (
                chat_id INTEGER PRIMARY KEY,
                silenced_until TEXT,
                last_mutiny_date TEXT,
                last_boss_date TEXT,
                last_bomb_date TEXT,
                last_airdrop_date TEXT,
                last_context_ts TEXT,
                event_seq INTEGER DEFAULT 0
            )
        """)
        cur.execute("PRAGMA table_info(chat_state)")
        cs_cols = {row[1] for row in cur.fetchall()}
        for c_name, c_def in (
            ("last_bomb_date", "TEXT"),
            ("last_airdrop_date", "TEXT"),
            ("last_context_ts", "TEXT"),
            ("event_seq", "INTEGER DEFAULT 0"),
        ):
            if c_name not in cs_cols:
                cur.execute(f"ALTER TABLE chat_state ADD COLUMN {c_name} {c_def}")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS active_boss (
                chat_id INTEGER PRIMARY KEY,
                hp INTEGER,
                max_hp INTEGER,
                expires_ts TEXT,
                message_id INTEGER,
                event_id INTEGER DEFAULT 0
            )
        """)
        cur.execute("PRAGMA table_info(active_boss)")
        if "event_id" not in {r[1] for r in cur.fetchall()}:
            cur.execute("ALTER TABLE active_boss ADD COLUMN event_id INTEGER DEFAULT 0")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS boss_hits (
                chat_id INTEGER,
                user_id INTEGER,
                damage INTEGER,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        cur.execute("PRAGMA table_info(boss_hits)")
        bh_cols = {row[1] for row in cur.fetchall()}
        for col, col_def in {
            "hits_count": "INTEGER DEFAULT 0",
            "max_hits": "INTEGER DEFAULT 2",
            "last_hit_ts": "TEXT",
        }.items():
            if col not in bh_cols:
                cur.execute(f"ALTER TABLE boss_hits ADD COLUMN {col} {col_def}")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS active_mutiny (
                chat_id INTEGER PRIMARY KEY,
                expires_ts TEXT,
                message_id INTEGER,
                event_id INTEGER DEFAULT 0
            )
        """)
        cur.execute("PRAGMA table_info(active_mutiny)")
        if "event_id" not in {r[1] for r in cur.fetchall()}:
            cur.execute("ALTER TABLE active_mutiny ADD COLUMN event_id INTEGER DEFAULT 0")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS mutiny_votes (
                chat_id INTEGER,
                user_id INTEGER,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        conn.commit()


def next_event_id(cur: sqlite3.Cursor, chat_id: int) -> int:
    cur.execute("""
        INSERT INTO chat_state (chat_id, event_seq) VALUES (?, 1)
        ON CONFLICT(chat_id) DO UPDATE SET event_seq = COALESCE(event_seq, 0) + 1
    """, (chat_id,))
    cur.execute("SELECT event_seq FROM chat_state WHERE chat_id=?", (chat_id,))
    return int(cur.fetchone()[0])


def ensure_user(chat_id: int, user_id: int, full_name: str, username: str | None):
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO users (chat_id, user_id, full_name, username)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET
                full_name = excluded.full_name,
                username = excluded.username
        """, (chat_id, user_id, full_name, username or ""))
        conn.commit()


def is_bot_silenced(chat_id: int) -> bool:
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT silenced_until FROM chat_state WHERE chat_id=?", (chat_id,))
        row = cur.fetchone()
    if row and row[0]:
        return now_utc() < parse_iso_utc(row[0])
    return False


def parse_iso_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


# F-02: единый курсор, никаких вложенных соединений SQLite
def grant_achievement(cur: sqlite3.Cursor, chat_id: int, user_id: int, code: str) -> str | None:
    if code not in ACHIEVEMENTS:
        return None
    cur.execute(
        "SELECT 1 FROM user_achievements WHERE chat_id=? AND user_id=? AND code=?",
        (chat_id, user_id, code),
    )
    if cur.fetchone():
        return None
    cur.execute(
        "INSERT INTO user_achievements (chat_id, user_id, code, earned_date) VALUES (?, ?, ?, ?)",
        (chat_id, user_id, code, today_nsk().isoformat()),
    )
    name, desc = ACHIEVEMENTS[code]
    return f"🏅 <b>Новая ачивка:</b> {name} — <i>{desc}</i>"


# R-01: разделяем сырое имя для обычного текста и экранированное для HTML-сообщений
def format_name(full_name: str, username: str | None) -> str:
    if username:
        return f"@{username}"
    return full_name or "Безымянный"


def format_name_html(full_name: str, username: str | None) -> str:
    return html.escape(format_name(full_name, username), quote=False)


def find_user_by_username(chat_id: int, username: str):
    clean = username.lstrip("@").strip()
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT user_id, full_name, username, length, debuff, debuff_until "
            "FROM users WHERE chat_id=? AND LOWER(username)=LOWER(?)",
            (chat_id, clean),
        )
        return cur.fetchone()


def get_user_display(chat_id: int, user_id: int) -> str:
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT full_name, username FROM users WHERE chat_id=? AND user_id=?", (chat_id, user_id))
        row = cur.fetchone()
    return format_name_html(row[0], row[1]) if row else f"ID {user_id}"


def make_hp_bar(hp: int, max_hp: int, width: int = 10) -> str:
    if max_hp <= 0:
        return "░" * width
    filled = max(0, min(width, round((hp / max_hp) * width)))
    return "█" * filled + "░" * (width - filled)


def parse_positive_int(token: str) -> int | None:
    if not token or not token.isdecimal() or len(token) > 9:
        return None
    try:
        val = int(token)
        return val if val > 0 else None
    except ValueError:
        return None


def safe_parse_int(value: str) -> int | None:
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


async def clear_markup(chat_id: int, message_id: int | None):
    if not message_id:
        return
    try:
        await bot.edit_message_reply_markup(chat_id=chat_id, message_id=message_id, reply_markup=None)
    except Exception:
        pass


# ==========================
# ИНИЦИАЛИЗАЦИЯ БОТА И MIDDLEWARE
# ==========================
logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


@dp.message.outer_middleware()
async def chat_and_cleanup_middleware(handler, event: Message, data):
    cmd = None
    if event.text and event.text.startswith("/"):
        cmd = event.text.split()[0].split("@")[0].lower()

    if cmd == "/chatid":
        return await handler(event, data)

    if event.chat.type in ("group", "supergroup") and not is_chat_allowed(event.chat.id):
        try:
            await bot.leave_chat(event.chat.id)
        except Exception:
            pass
        return

    # Защита от анонимных админов / постов каналов (from_user is None)
    if cmd and not event.from_user:
        return

    # R-06: удаляем сообщение с командой ДО проверки антифлуда, чтобы спам не оставался в чате
    if cmd and event.chat.type in ("group", "supergroup"):
        try:
            await event.delete()
        except Exception:
            pass

    # Лёгкий антифлуд на команды (F-08)
    if cmd and event.from_user:
        key = (event.chat.id, event.from_user.id)
        loop_ts = asyncio.get_event_loop().time()
        last_ts = _last_action_ts.get(key, 0.0)
        if loop_ts - last_ts < THROTTLE_SEC:
            return
        _last_action_ts[key] = loop_ts

    return await handler(event, data)


@dp.callback_query.outer_middleware()
async def allowed_chat_callback_middleware(handler, event: CallbackQuery, data):
    if (
        event.message
        and event.message.chat.type in ("group", "supergroup")
        and not is_chat_allowed(event.message.chat.id)
    ):
        await event.answer("Этот бот не работает в этом чате.", show_alert=True)
        return

    # Лёгкий антифлуд на кнопки (F-08)
    if event.message and event.from_user:
        key = (event.message.chat.id, event.from_user.id)
        loop_ts = asyncio.get_event_loop().time()
        last_ts = _last_action_ts.get(key, 0.0)
        if loop_ts - last_ts < THROTTLE_SEC:
            await event.answer("Не тыкай так часто!", show_alert=False)
            return
        _last_action_ts[key] = loop_ts

    return await handler(event, data)


@dp.my_chat_member()
async def on_my_chat_member(event: ChatMemberUpdated):
    if event.chat.type not in ("group", "supergroup"):
        return
    if event.new_chat_member.status in ("member", "administrator") and not is_chat_allowed(event.chat.id):
        try:
            await bot.send_message(event.chat.id, "Этот бот приватный и работает только в своём чате. Ухожу.")
        except Exception:
            pass
        try:
            await bot.leave_chat(event.chat.id)
        except Exception:
            pass


@dp.message(Command("chatid"))
async def cmd_chatid(message: Message):
    await message.answer(f"ID этого чата: <code>{message.chat.id}</code>", parse_mode="HTML")


# ==========================
# ИНТЕРАКТИВНЫЙ /HELP
# ==========================
def help_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🌅 Авто-день", callback_data="help:auto"),
            InlineKeyboardButton(text="⚔️ Дуэли и ставки", callback_data="help:battle"),
        ],
        [
            InlineKeyboardButton(text="💰 Экономика и магазин", callback_data="help:econ"),
            InlineKeyboardButton(text="👹 Босс, бомба и бунт", callback_data="help:chaos"),
        ],
        [
            InlineKeyboardButton(text="📊 Статистика и топы", callback_data="help:stats"),
            InlineKeyboardButton(text="🧠 Характер бота", callback_data="help:rage"),
        ],
    ])


HELP_TEXTS = {
    "main": (
        "<b>Здарова, мелкохуи.</b> Выбирайте раздел, пока я добрый.\n"
        "Сообщения с командами я сам удаляю, чтобы не засорять чат."
    ),
    "auto": (
        "<b>🌅 Автоматический замер и титулы</b>\n"
        "• Каждый день в <b>08:00 по НСК</b> бот сам делает замер всем участникам и выкладывает сводку.\n"
        "• В это же время автоматически раздаются все 3 титула дня: <b>Пидор дня</b>, <b>Красавчик дня</b> и <b>Душнила дня</b>.\n"
        "• Аутсайдеру (0–3 см) раз в неделю бот может подкинуть <b>+2 см</b> из жалости.\n"
        "• <code>/roulette</code> (1 раз в день) — 1 патрон из 6: выжил <b>+10 см</b>, нет — минус половина."
    ),
    "battle": (
        "<b>⚔️ Дуэли и тотализатор (/battle)</b>\n"
        "• Вызов по тегу: <code>/battle @username 10</code> или <code>/battle @username all</code>\n"
        "• Остальные участники могут поставить <b>3 см</b> на любого из дуэлянтов, пока вызов не принят!\n"
        "• Угадал победителя — получаешь <b>+6 см</b> (чистыми +3). Вызов действует <b>45 минут</b>; при отказе или истечении времени ставки возвращаются."
    ),
    "econ": (
        "<b>💰 Экономика и грязные трюки</b>\n"
        "• <code>/steal @username</code> (1 раз в день) — гоп-стоп на 1–5 см (30% успеха, при провале двойной штраф).\n"
        "• <code>/give @username 5</code> — перевод другу (бот берёт 1–2 см на чай).\n"
        "• <code>/shop</code> — чёрный рынок (Смазка, Бронежилет, Подстава).\n"
        "• <code>/snitch @username</code> — донос (5 см), скрытый от других участников чата. Жертва может за <b>4 см</b> попытаться вычислить крысу (50% шанс)!"
    ),
    "chaos": (
        "<b>👹 Рейд-босс, бомба, заначка и бунт</b>\n"
        "• <b>Пьяный трудовик</b> (55–83 см HP) приходит сам или по <code>/boss</code>. У каждого рандомно <b>2–3 удара</b> (кулдаун 3 мин). Завалили — всем ударившим +4 см (добившему всего +6 см).\n"
        "• <b>Горячая картошка</b> (<code>/bomb</code> или авто-запуск) — у кого в трусах рванёт петарда через 10 мин, тот теряет <b>-5 см</b>.\n"
        "• <b>Аирдроп</b> — раз в пару дней в чат падает заначка (+4..7 см, но 20% шанс растяжки на -3 см).\n"
        "• <code>/mutiny</code> — бунт против бота (нужно <b>3 голоса</b>). При успехе бот молчит сутки в чате (триггеры) и даёт +5 см каждому."
    ),
    "stats": (
        "<b>📊 Статистика и топы</b>\n"
        "• <code>/me</code> — твоя карточка, рекорд, дебафы и ачивки.\n"
        "• <code>/top</code> — интерактивный рейтинг с кнопками.\n"
        "• По воскресеньям — <b>Налог на роскошь</b> (10% с лидера бедному) + <b>Сводка недели</b>."
    ),
    "rage": (
        "<b>🧠 Контекстный характер бота</b>\n"
        "• Бот больше не спамит на рандомные сообщения и слово «бот».\n"
        "• Он реагирует только на темы (работа, бухло, деньги, сон, погода, игры, размер) и держит кулдаун, чтобы не душнить."
    ),
}


@dp.message(Command("start", "help"))
async def cmd_help(message: Message):
    await message.answer(HELP_TEXTS["main"], reply_markup=help_keyboard(), parse_mode="HTML")

@dp.message(Command("grow"))
async def cmd_grow_hint(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    await message.answer(
        "ℹ️ Ручной замер больше не нужен — я сам каждое утро в <b>08:00 по НСК</b> "
        "рандомно раскидываю сантиметры всем участникам и раздаю титулы дня.\n"
        "Посмотреть свой размер можно в /me или /top, а помериться прямо сейчас — через /battle.",
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("help:"))
async def cb_help(callback: CallbackQuery):
    section = callback.data.split(":", 1)[1]
    text = HELP_TEXTS.get(section, HELP_TEXTS["main"])
    await callback.message.edit_text(text, reply_markup=help_keyboard(), parse_mode="HTML")


# ==========================
# АВТОМАТИЧЕСКИЙ ЗАМЕР И АВТО-ТИТУЛЫ (08:00 НСК)
# ==========================
def _pick_grow_comment(delta: int, new_len: int, event_key: str | None, got_pity: bool) -> str:
    if got_pity:
        return random.choice([
            "сочувствую, держи +2 см из жалости и вали плакать.",
            "бот всплакнул и подкинул +2 см на хлеб.",
            "пожалел тебя, мелкохуй — вот тебе +2 см.",
        ])
    if event_key == "crit":
        return random.choice([
            "вот это разгон, линейка чуть не треснула!",
            "куда тебя так прёт, монстр?",
        ])
    if event_key == "fail":
        return random.choice([
            "жёстко пробило дно, земля пухом.",
            "поздравляю, сегодня ты официально пострадал.",
        ])
    if event_key == "lube":
        return random.choice([
            "смазка отработала как часы, зашло гладко.",
            "не зря потратился на чёрном рынке!",
        ])
    if event_key == "immunity":
        return random.choice([
            "поймал броню, теперь тебя не пробить.",
            "отсиделся под щитом, хитрец.",
        ])
    if event_key == "edem":
        return random.choice([
            "ещё и отёк поймал — сегодня без дуэлей, отдыхай.",
            "отёк накрыл, посиди на скамейке.",
        ])
    if event_key in ("complex", "curse"):
        return random.choice([
            "не твой день, ещё и дебаф прилип.",
            "жизнь боль, держись там.",
        ])
    if delta == 0:
        return random.choice([
            "ни туда, ни сюда — стабильное болото.",
            "линейка даже не шелохнулась.",
        ])
    if delta > 0:
        if new_len >= 40:
            return random.choice([
                "и без того длинный, куда тебе ещё?",
                "зажравшийся лидер, делись давай!",
            ])
        if new_len <= 10:
            return random.choice([
                "о, проснулся наконец! Так держать.",
                "маленький шаг к большой мечте.",
            ])
        return random.choice([
            "неплохо насыпало, живи.",
            "сегодня удача на твоей стороне.",
        ])
    # delta < 0
    if new_len <= 5:
        return random.choice([
            "откуда там вообще минусовать?",
            "с таким запасом в минус уходить особенно больно.",
        ])
    if new_len >= 40:
        return random.choice([
            "с таким запасом даже не заметишь.",
            "богатые тоже плачут, но не сильно.",
        ])
    return random.choice([
        "обидный минус, но завтра отыграешься (наверное).",
        "судьба-злодейка решила тебя осадить.",
    ])


async def run_daily_auto_grow(chat_id: int):
    today = today_nsk()
    today_iso = today.isoformat()
    result_lines = []
    verdict_lines = []
    ach_lines = []

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")

        # F-01: идемпотентность
        cur.execute(
            "SELECT 1 FROM daily_runs WHERE chat_id=? AND kind='grow' AND run_date=?",
            (chat_id, today_iso),
        )
        if cur.fetchone():
            conn.rollback()
            return

        cur.execute("""
            SELECT user_id, full_name, username, length, max_length, debuff, debuff_until, last_pity_date
            FROM users WHERE chat_id=?
            ORDER BY length DESC
        """, (chat_id,))
        users = cur.fetchall()
        if not users:
            conn.rollback()
            return

        cur.execute(
            "INSERT INTO daily_runs (chat_id, kind, run_date, created_at) VALUES (?, 'grow', ?, ?)",
            (chat_id, today_iso, now_utc().isoformat()),
        )

        for uid, fn, un, length, max_len, debuff, debuff_until, last_pity in users:
            max_len = max_len or 0
            name = format_name_html(fn, un)
            active_debuff = debuff if (debuff and debuff_until and debuff_until >= today_iso) else None
            tags = []
            event_key = None

            if active_debuff == "lube":
                delta = random.randint(5, 18)
                tags.append("💦 Смазка")
                event_key = "lube"
                cur.execute(
                    "UPDATE users SET debuff=NULL, debuff_until=NULL WHERE chat_id=? AND user_id=?",
                    (chat_id, uid),
                )
            else:
                roll = random.random() * 100
                if roll < 3.0:
                    delta = random.randint(21, 35)
                    tags.append("🚀 КРИТ")
                    event_key = "crit"
                    if grant_achievement(cur, chat_id, uid, "mega_win"):
                        ach_lines.append(f"• {name} — <b>{ACHIEVEMENTS['mega_win'][0]}</b>")
                elif roll < 6.0:
                    if active_debuff == "immunity":
                        delta = random.randint(1, 5)
                        tags.append("🛡 спас")
                        event_key = "immunity"
                    else:
                        delta = -random.randint(15, 25)
                        tags.append("💀 ПРОВАЛ")
                        event_key = "fail"
                        if grant_achievement(cur, chat_id, uid, "mega_fail"):
                            ach_lines.append(f"• {name} — <b>{ACHIEVEMENTS['mega_fail'][0]}</b>")
                elif roll < 12.0:
                    if active_debuff == "immunity":
                        delta = random.randint(1, 6)
                        tags.append("🛡 спас")
                        event_key = "immunity"
                    else:
                        new_deb = random.choice(["edem", "complex", "curse"])
                        until = (today + timedelta(days=random.randint(1, 2))).isoformat()
                        cur.execute(
                            "UPDATE users SET debuff=?, debuff_until=? WHERE chat_id=? AND user_id=?",
                            (new_deb, until, chat_id, uid),
                        )
                        delta = random.randint(-4, 4)
                        tags.append(f"🧪 {GROW_DEBUFF_LABELS[new_deb]}")
                        event_key = new_deb
                elif roll < 16.0:
                    until = (today + timedelta(days=2)).isoformat()
                    cur.execute(
                        "UPDATE users SET debuff='immunity', debuff_until=? WHERE chat_id=? AND user_id=?",
                        (until, chat_id, uid),
                    )
                    delta = random.randint(2, 8)
                    tags.append("🛡 Иммунитет")
                    event_key = "immunity"
                    if grant_achievement(cur, chat_id, uid, "immune"):
                        ach_lines.append(f"• {name} — <b>{ACHIEVEMENTS['immune'][0]}</b>")
                elif roll < 21.0:
                    if active_debuff == "immunity":
                        delta = 0
                        tags.append("🛡 спас")
                        event_key = "immunity"
                    else:
                        delta = -random.randint(2, 8)
                        tags.append("😡 бот")
                else:
                    delta = random.randint(-8, 6) if active_debuff == "curse" else random.randint(-5, 15)

            if active_debuff == "complex" and delta > 0:
                delta = max(1, delta // 2)
                tags.append("Комплекс")

            got_pity = False
            if length <= 3 and (not last_pity or (today - date.fromisoformat(last_pity)).days >= 7):
                delta += 2
                got_pity = True
                tags.append("+2 из жалости")
                cur.execute(
                    "UPDATE users SET last_pity_date=? WHERE chat_id=? AND user_id=?",
                    (today_iso, chat_id, uid),
                )

            new_len = max(0, length + delta)
            new_max = max(max_len, new_len)
            cur.execute(
                "UPDATE users SET length=?, max_length=?, last_grow_date=? WHERE chat_id=? AND user_id=?",
                (new_len, new_max, today_iso, chat_id, uid),
            )
            sign = f"+{delta}" if delta > 0 else str(delta)
            tag_str = f" ({', '.join(tags)})" if tags else ""
            result_lines.append(f"• {name}: <b>{sign} см</b>{tag_str}")

            comment = _pick_grow_comment(delta, new_len, event_key, got_pity)
            verdict_lines.append(f"• {name} — {comment}")

        conn.commit()

    blocks = [
        "🌅 <b>УТРЕННИЙ АВТО-ЗАМЕР (08:00 НСК):</b>\n\n" + "\n".join(result_lines),
        "💬 <b>Вердикт:</b>\n" + "\n".join(verdict_lines),
    ]
    if ach_lines:
        blocks.append("🏅 <b>Новые ачивки:</b>\n" + "\n".join(ach_lines))

    await bot.send_message(chat_id, "\n\n".join(blocks), parse_mode="HTML")


async def run_daily_auto_titles(chat_id: int):
    today_iso = today_nsk().isoformat()
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")

        # F-01: идемпотентность
        cur.execute(
            "SELECT 1 FROM daily_runs WHERE chat_id=? AND kind='titles' AND run_date=?",
            (chat_id, today_iso),
        )
        if cur.fetchone():
            conn.rollback()
            return

        cur.execute("SELECT user_id, full_name, username FROM users WHERE chat_id=?", (chat_id,))
        participants = cur.fetchall()
        if not participants:
            conn.rollback()
            return

        cur.execute(
            "INSERT INTO daily_runs (chat_id, kind, run_date, created_at) VALUES (?, 'titles', ?, ?)",
            (chat_id, today_iso, now_utc().isoformat()),
        )

        title_blocks = []
        ach_lines = []
        for title_key, title_label in TITLES.items():
            cid, cfn, cun = random.choice(participants)
            name_html = format_name_html(cfn, cun)
            cur.execute("""
                INSERT INTO daily_title_by_key (chat_id, title_key, win_date, user_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chat_id, title_key) DO UPDATE SET
                    win_date = excluded.win_date,
                    user_id = excluded.user_id
            """, (chat_id, title_key, today_iso, cid))
            cur.execute(
                "INSERT INTO title_history (chat_id, user_id, title, win_date) VALUES (?, ?, ?, ?)",
                (chat_id, cid, title_label, today_iso),
            )
            cur.execute(
                "SELECT COUNT(*) FROM title_history WHERE chat_id=? AND user_id=? AND title=?",
                (chat_id, cid, title_label),
            )
            cnt = cur.fetchone()[0]

            phrase = random.choice(TITLES_PHRASES[title_label]).format(name=f"<b>{name_html}</b>")
            title_blocks.append(f"• <b>{title_label}:</b> {phrase}")

            if cnt >= 3 and title_key == "dushnila":
                if grant_achievement(cur, chat_id, cid, "dushnila_king"):
                    ach_lines.append(f"• {name_html} — <b>{ACHIEVEMENTS['dushnila_king'][0]}</b>")
            elif cnt >= 3 and title_key == "pidor":
                if grant_achievement(cur, chat_id, cid, "pidor_king"):
                    ach_lines.append(f"• {name_html} — <b>{ACHIEVEMENTS['pidor_king'][0]}</b>")
        conn.commit()

    text = "👑 <b>ТИТУЛЫ ДНЯ:</b>\n\n" + "\n\n".join(title_blocks)
    if ach_lines:
        text += "\n\n🏅 <b>Новые ачивки:</b>\n" + "\n".join(ach_lines)
    await bot.send_message(chat_id, text, parse_mode="HTML")


# ==========================
# /STEAL — ГОП-СТОП
# ==========================
@dp.message(Command("steal"))
async def cmd_steal(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    chat_id = message.chat.id
    thief = message.from_user
    thief_name = format_name(thief.full_name, thief.username)
    thief_name_html = format_name_html(thief.full_name, thief.username)
    today_iso = today_nsk().isoformat()
    ensure_user(chat_id, thief.id, thief.full_name, thief.username)

    parts = message.text.split()
    target = None
    for p in parts[1:]:
        if p.startswith("@") and len(p) > 1:
            target = find_user_by_username(chat_id, p)
            break
    if not target:
        await message.answer(f"{thief_name_html}, укажи жертву: <code>/steal @ivan</code>", parse_mode="HTML")
        return

    vic_id, vic_fn, vic_un, vic_len, vic_deb, vic_deb_u = target
    if vic_id == thief.id:
        await message.answer(f"{thief_name}, сам у себя воровать? Клинч какой-то.")
        return

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT length, max_length, last_steal_date FROM users WHERE chat_id=? AND user_id=?",
            (chat_id, thief.id),
        )
        thief_len, thief_max, last_s = cur.fetchone()
        thief_max = thief_max or 0

        if last_s == today_iso:
            conn.rollback()
            await message.answer(f"{thief_name}, ты уже выходил на гоп-стоп сегодня. Остынь до завтра.")
            return

        if vic_deb == "immunity" and vic_deb_u and vic_deb_u >= today_iso:
            cur.execute(
                "UPDATE users SET last_steal_date=?, week_steals=week_steals+1 WHERE chat_id=? AND user_id=?",
                (today_iso, chat_id, thief.id),
            )
            conn.commit()
            await message.answer(f"🛡 {thief_name}, у {format_name(vic_fn, vic_un)} иммунитет — тебя спалили с порога!")
            return

        if vic_len <= 0:
            conn.rollback()
            await message.answer(f"{thief_name}, у него там пусто, воровать нечего.")
            return

        amount = min(vic_len, random.randint(1, 5))
        if random.random() < 0.30:
            new_t = thief_len + amount
            cur.execute(
                "UPDATE users SET length=?, max_length=?, last_steal_date=?, week_steals=week_steals+1 WHERE chat_id=? AND user_id=?",
                (new_t, max(thief_max, new_t), today_iso, chat_id, thief.id),
            )
            cur.execute(
                "UPDATE users SET length=MAX(0, length - ?) WHERE chat_id=? AND user_id=?",
                (amount, chat_id, vic_id),
            )
            ach = grant_achievement(cur, chat_id, thief.id, "thief")
            conn.commit()
            txt = (
                f"🥷 <b>УСПЕШНЫЙ ГОП-СТОП!</b>\n"
                f"{thief_name_html} втихую отжал <b>{amount} см</b> у {format_name_html(vic_fn, vic_un)}!"
            )
            if ach:
                txt += f"\n{ach}"
        else:
            fine = min(thief_len, amount * 2)
            cur.execute(
                "UPDATE users SET length=MAX(0, length - ?), last_steal_date=?, week_steals=week_steals+1 WHERE chat_id=? AND user_id=?",
                (fine, today_iso, chat_id, thief.id),
            )
            conn.commit()
            txt = (
                f"🚨 <b>СПАЛИЛСЯ, КРЫСА!</b>\n"
                f"{thief_name_html} пытался обнести {format_name_html(vic_fn, vic_un)}, "
                f"получил по рукам и потерял <b>-{fine} см</b>!"
            )
    await message.answer(txt, parse_mode="HTML")


# ==========================
# /GIVE — ПЕРЕВОД ДРУГУ С КОМИССИЕЙ
# ==========================
@dp.message(Command("give"))
async def cmd_give(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    chat_id = message.chat.id
    sender = message.from_user
    s_name = format_name(sender.full_name, sender.username)
    s_name_html = format_name_html(sender.full_name, sender.username)
    ensure_user(chat_id, sender.id, sender.full_name, sender.username)

    parts = message.text.split()
    target = None
    amount = None
    for p in parts[1:]:
        if p.startswith("@") and len(p) > 1:
            target = find_user_by_username(chat_id, p)
        else:
            parsed = parse_positive_int(p)
            if parsed is not None:
                amount = parsed

    if not target or not amount or amount < 2:
        await message.answer(
            f"{s_name_html}, пример: <code>/give @ivan 5</code> (минимум 2 см, бот берёт комиссию).",
            parse_mode="HTML",
        )
        return

    rec_id, rec_fn, rec_un, _, _, _ = target
    if rec_id == sender.id:
        await message.answer(f"{s_name}, самому себе переводить? Гений экономики.")
        return

    fee = 1 if amount < 6 else 2
    received = amount - fee

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT length FROM users WHERE chat_id=? AND user_id=?", (chat_id, sender.id))
        s_len = cur.fetchone()[0]
        if s_len < amount:
            conn.rollback()
            await message.answer(f"{s_name}, у тебя столько нет (сейчас {s_len} см). Не позорься.")
            return
        cur.execute(
            "UPDATE users SET length = length - ? WHERE chat_id=? AND user_id=?",
            (amount, chat_id, sender.id),
        )
        cur.execute(
            "SELECT length, max_length FROM users WHERE chat_id=? AND user_id=?",
            (chat_id, rec_id),
        )
        r_len, r_max = cur.fetchone()
        new_r = r_len + received
        cur.execute(
            "UPDATE users SET length = ?, max_length = ? WHERE chat_id=? AND user_id=?",
            (new_r, max(r_max or 0, new_r), chat_id, rec_id),
        )
        conn.commit()

    await message.answer(
        f"💸 {s_name_html} скинул <b>{received} см</b> для {format_name_html(rec_fn, rec_un)}.\n"
        f"<i>(Бот забрал {fee} см на чай — спасибо, мелкохуй.)</i>",
        parse_mode="HTML",
    )


# ==========================
# /SHOP — ЧЁРНЫЙ РЫНОК
# ==========================
def shop_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💦 Смазка (10 см)", callback_data="shop:lube")],
        [InlineKeyboardButton(text="🛡 Бронежилет (20 см)", callback_data="shop:armor")],
    ])


@dp.message(Command("shop"))
async def cmd_shop(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    txt = (
        "<b>🛒 Чёрный рынок</b>\n"
        "• <b>Смазка (10 см)</b> — гарантированный плюс (+5..18 см) на следующий авто-замер.\n"
        "• <b>Бронежилет (20 см)</b> — иммунитет от дебафов, краж и дуэлей на 2 дня.\n"
        "• <b>Подстава (15 см)</b> — накинуть дебаф другу: <code>/sabotage @username</code>"
    )
    await message.answer(txt, reply_markup=shop_keyboard(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("shop:"))
async def cb_shop(callback: CallbackQuery):
    item = callback.data.split(":", 1)[1]
    if item not in ("lube", "armor"):
        await callback.answer("Неизвестный товар.", show_alert=True)
        return

    chat_id = callback.message.chat.id
    user = callback.from_user
    ensure_user(chat_id, user.id, user.full_name, user.username)
    today = today_nsk()
    today_iso = today.isoformat()
    cost = 10 if item == "lube" else 20

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT length, debuff, debuff_until FROM users WHERE chat_id=? AND user_id=?",
            (chat_id, user.id),
        )
        length, cur_deb, cur_deb_u = cur.fetchone()
        if cur_deb in ("lube", "immunity") and cur_deb_u and cur_deb_u >= today_iso:
            conn.rollback()
            await callback.answer(
                f"У тебя уже активен эффект «{DEBUFF_NAMES.get(cur_deb, cur_deb)}» до {cur_deb_u}!",
                show_alert=True,
            )
            return
        if length < cost:
            conn.rollback()
            await callback.answer(f"Недостаточно см! Нужно {cost} см, у тебя {length} см.", show_alert=True)
            return

        if item == "lube":
            until = (today + timedelta(days=3)).isoformat()
            cur.execute(
                "UPDATE users SET length = length - ?, debuff='lube', debuff_until=? WHERE chat_id=? AND user_id=?",
                (cost, until, chat_id, user.id),
            )
            msg = f"💦 {format_name_html(user.full_name, user.username)} купил <b>Смазку</b> за 10 см! Следующий авто-замер пойдёт как по маслу."
        else:
            until = (today + timedelta(days=2)).isoformat()
            cur.execute(
                "UPDATE users SET length = length - ?, debuff='immunity', debuff_until=? WHERE chat_id=? AND user_id=?",
                (cost, until, chat_id, user.id),
            )
            msg = f"🛡 {format_name_html(user.full_name, user.username)} купил <b>Бронежилет</b> за 20 см! Иммунитет до {until}."
        conn.commit()

    await callback.answer("Куплено!", show_alert=False)
    await callback.message.answer(msg, parse_mode="HTML")


@dp.message(Command("sabotage"))
async def cmd_sabotage(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    chat_id = message.chat.id
    sender = message.from_user
    s_name = format_name(sender.full_name, sender.username)
    s_name_html = format_name_html(sender.full_name, sender.username)
    ensure_user(chat_id, sender.id, sender.full_name, sender.username)

    parts = message.text.split()
    target = None
    for p in parts[1:]:
        if p.startswith("@") and len(p) > 1:
            target = find_user_by_username(chat_id, p)
            break
    if not target:
        await message.answer(f"{s_name_html}, пример: <code>/sabotage @ivan</code> (стоит 15 см).", parse_mode="HTML")
        return

    vic_id, vic_fn, vic_un, _, vic_deb, vic_deb_u = target
    cost = 15
    today = today_nsk()
    today_iso = today.isoformat()

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT length FROM users WHERE chat_id=? AND user_id=?", (chat_id, sender.id))
        s_len = cur.fetchone()[0]
        if s_len < cost:
            conn.rollback()
            await message.answer(f"{s_name}, подстава стоит 15 см, а у тебя {s_len} см.")
            return

        if vic_deb == "immunity" and vic_deb_u and vic_deb_u >= today_iso:
            cur.execute("UPDATE users SET length = length - ? WHERE chat_id=? AND user_id=?", (cost, chat_id, sender.id))
            conn.commit()
            await message.answer(f"🛡 У {format_name(vic_fn, vic_un)} иммунитет — 15 см {s_name} сгорели впустую, лох!")
            return

        if vic_deb == "lube" and vic_deb_u and vic_deb_u >= today_iso:
            conn.rollback()
            await message.answer(
                f"💦 У {format_name(vic_fn, vic_un)} активна Смазка — подстава не легла, см не списаны."
            )
            return

        cur.execute("UPDATE users SET length = length - ? WHERE chat_id=? AND user_id=?", (cost, chat_id, sender.id))
        new_deb = random.choice(["edem", "curse"])
        until = (today + timedelta(days=2)).isoformat()
        cur.execute(
            "UPDATE users SET debuff=?, debuff_until=? WHERE chat_id=? AND user_id=?",
            (new_deb, until, chat_id, vic_id),
        )
        conn.commit()

    await message.answer(
        f"🧪 <b>ПОДСТАВА!</b> {s_name_html} подкинул {format_name_html(vic_fn, vic_un)} "
        f"дебаф «<b>{DEBUFF_NAMES[new_deb]}</b>» до {until}!",
        parse_mode="HTML",
    )


# ==========================
# /SNITCH — АНОНИМНЫЙ ДОНОС + ОТВЕТКА
# ==========================
@dp.message(Command("snitch"))
async def cmd_snitch(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    chat_id = message.chat.id
    sender = message.from_user
    s_name = format_name(sender.full_name, sender.username)
    s_name_html = format_name_html(sender.full_name, sender.username)
    ensure_user(chat_id, sender.id, sender.full_name, sender.username)

    parts = message.text.split()
    target = None
    for p in parts[1:]:
        if p.startswith("@") and len(p) > 1:
            target = find_user_by_username(chat_id, p)
            break
    if not target:
        await message.answer(
            f"{s_name_html}, укажи, кого обосрать: <code>/snitch @ivan</code> (стоит {SNITCH_COST} см).",
            parse_mode="HTML",
        )
        return

    vic_id, vic_fn, vic_un, _, _, _ = target
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT length FROM users WHERE chat_id=? AND user_id=?", (chat_id, sender.id))
        s_len = cur.fetchone()[0]
        if s_len < SNITCH_COST:
            conn.rollback()
            await message.answer(f"{s_name}, донос стоит {SNITCH_COST} см, у тебя только {s_len} см.")
            return
        cur.execute(
            "UPDATE users SET length = length - ?, week_snitches=week_snitches+1 WHERE chat_id=? AND user_id=?",
            (SNITCH_COST, chat_id, sender.id),
        )
        cur.execute(
            "INSERT INTO snitch_logs (chat_id, sender_id, target_id) VALUES (?, ?, ?)",
            (chat_id, sender.id, vic_id),
        )
        snitch_id = cur.lastrowid
        conn.commit()

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"🕵️ Найти крысу ({SNITCH_REVEAL_COST} см)", callback_data=f"snitch_rev:{snitch_id}")
    ]])
    await bot.send_message(
        chat_id,
        random.choice(SNITCH_PHRASES).format(target=format_name_html(vic_fn, vic_un)),
        reply_markup=kb,
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("snitch_rev:"))
async def cb_snitch_reveal(callback: CallbackQuery):
    snitch_id = safe_parse_int(callback.data.split(":", 1)[1])
    if snitch_id is None:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    user = callback.from_user

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT chat_id, sender_id, target_id, resolved FROM snitch_logs WHERE snitch_id=?",
            (snitch_id,),
        )
        row = cur.fetchone()
        if not row:
            conn.rollback()
            await callback.answer("Запись устарела.", show_alert=True)
            return
        chat_id, sender_id, target_id, resolved = row
        if resolved:
            conn.rollback()
            await callback.answer("Уже пробивали!", show_alert=True)
            return
        if user.id != target_id:
            conn.rollback()
            await callback.answer("Не на тебя донос, не суй нос!", show_alert=True)
            return

        cur.execute("SELECT length FROM users WHERE chat_id=? AND user_id=?", (chat_id, user.id))
        u_len = cur.fetchone()[0]
        if u_len < SNITCH_REVEAL_COST:
            conn.rollback()
            await callback.answer(f"Нужно {SNITCH_REVEAL_COST} см, у тебя {u_len} см.", show_alert=True)
            return

        cur.execute(
            "UPDATE users SET length = length - ? WHERE chat_id=? AND user_id=?",
            (SNITCH_REVEAL_COST, chat_id, user.id),
        )
        cur.execute("UPDATE snitch_logs SET resolved=1 WHERE snitch_id=?", (snitch_id,))
        found = random.random() < 0.5
        ach = grant_achievement(cur, chat_id, target_id, "detective") if found else None
        conn.commit()

    base_txt = html.escape(callback.message.text or "", quote=False)
    if found:
        rat = get_user_display(chat_id, sender_id)
        txt = f"{base_txt}\n\n🕵️ <b>Крыса найдена!</b> Это {rat} заказал донос, иди бей ему ебало!"
        if ach:
            txt += f"\n{ach}"
        await callback.message.edit_text(txt, parse_mode="HTML")
    else:
        await callback.message.edit_text(
            f"{base_txt}\n\n💨 <b>Мимо!</b> {SNITCH_REVEAL_COST} см сгорели впустую, крыса замела следы.",
            parse_mode="HTML",
        )


# ==========================
# АИРДРОП («ВЫПАЛА ЗАНАЧКА»)
# ==========================
async def spawn_airdrop(chat_id: int) -> bool:
    today_iso = today_nsk().isoformat()
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT 1 FROM active_airdrop WHERE chat_id=?", (chat_id,))
        if cur.fetchone():
            conn.rollback()
            return False
        amount = random.randint(4, 7)
        is_trap = 1 if random.random() < 0.20 else 0
        event_id = next_event_id(cur, chat_id)
        cur.execute(
            "INSERT INTO active_airdrop (chat_id, amount, is_trap, message_id, event_id) VALUES (?, ?, ?, NULL, ?)",
            (chat_id, amount, is_trap, event_id),
        )
        cur.execute("""
            INSERT INTO chat_state (chat_id, last_airdrop_date) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET last_airdrop_date=excluded.last_airdrop_date
        """, (chat_id, today_iso))
        conn.commit()

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="💰 Спиздить первым", callback_data=f"airdrop:grab:{event_id}")
    ]])
    try:
        msg = await bot.send_message(
            chat_id,
            "📦 <b>ВЫПАЛА ЗАНАЧКА!</b>\nКто первый нажмёт — заберёт содержимое (но может быть растяжка...).",
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception:
        with db_connect() as conn:
            conn.execute("DELETE FROM active_airdrop WHERE chat_id=? AND event_id=?", (chat_id, event_id))
            conn.commit()
        return False

    with db_connect() as conn:
        conn.execute(
            "UPDATE active_airdrop SET message_id=? WHERE chat_id=? AND event_id=?",
            (msg.message_id, chat_id, event_id),
        )
        conn.commit()
    return True


@dp.callback_query(F.data.startswith("airdrop:grab:"))
async def cb_airdrop_grab(callback: CallbackQuery):
    event_id = safe_parse_int(callback.data.split(":", 2)[2])
    if event_id is None:
        await callback.answer("Старая кнопка.", show_alert=True)
        return
    chat_id = callback.message.chat.id
    user = callback.from_user
    ensure_user(chat_id, user.id, user.full_name, user.username)
    name = format_name_html(user.full_name, user.username)

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT amount, is_trap, event_id, message_id FROM active_airdrop WHERE chat_id=?",
            (chat_id,),
        )
        row = cur.fetchone()
        if not row or row[2] != event_id or (row[3] and callback.message.message_id != row[3]):
            conn.rollback()
            await callback.answer("Опоздал, уже забрали или кнопка устарела!", show_alert=True)
            return
        amount, is_trap, _, _ = row
        cur.execute("DELETE FROM active_airdrop WHERE chat_id=? AND event_id=?", (chat_id, event_id))

        if is_trap:
            cur.execute("UPDATE users SET length = MAX(0, length - 3) WHERE chat_id=? AND user_id=?", (chat_id, user.id))
            conn.commit()
            txt = f"💥 <b>РАСТЯЖКА!</b> {name} полез в заначку первым и словил <b>-3 см</b>!"
        else:
            cur.execute("SELECT length, max_length FROM users WHERE chat_id=? AND user_id=?", (chat_id, user.id))
            u_len, u_max = cur.fetchone()
            new_len = u_len + amount
            cur.execute(
                "UPDATE users SET length = ?, max_length = ? WHERE chat_id=? AND user_id=?",
                (new_len, max(u_max or 0, new_len), chat_id, user.id),
            )
            ach = grant_achievement(cur, chat_id, user.id, "airdrop_win")
            conn.commit()
            txt = f"💰 <b>ЗАНАЧКА ВЗЯТА!</b> {name} успел первым и урвал <b>+{amount} см</b>!"
            if ach:
                txt += f"\n{ach}"

    await callback.message.edit_text(txt, parse_mode="HTML")


# ==========================
# «ГОРЯЧАЯ КАРТОШКА» (БОМБА)
# ==========================
def bomb_keyboard(event_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="💣 Перекинуть другому", callback_data=f"bomb:pass:{event_id}")
    ]])


async def spawn_bomb(chat_id: int) -> bool:
    today_iso = today_nsk().isoformat()
    # F-06: резервируем событие в БД ДО await bot.send_message
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT 1 FROM active_bomb WHERE chat_id=?", (chat_id,))
        if cur.fetchone():
            conn.rollback()
            return False
        cur.execute("SELECT user_id, full_name, username FROM users WHERE chat_id=?", (chat_id,))
        participants = cur.fetchall()
        if len(participants) < 2:
            conn.rollback()
            return False
        holder_id, h_fn, h_un = random.choice(participants)
        expires = (now_utc() + timedelta(minutes=BOMB_DURATION_MIN)).isoformat()
        event_id = next_event_id(cur, chat_id)
        cur.execute(
            "INSERT INTO active_bomb (chat_id, holder_id, expires_ts, message_id, event_id) VALUES (?, ?, ?, NULL, ?)",
            (chat_id, holder_id, expires, event_id),
        )
        cur.execute("""
            INSERT INTO chat_state (chat_id, last_bomb_date) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET last_bomb_date=excluded.last_bomb_date
        """, (chat_id, today_iso))
        conn.commit()

    try:
        msg = await bot.send_message(
            chat_id,
            f"💣 <b>ГОРЯЧАЯ КАРТОШКА!</b>\n"
            f"У {format_name_html(h_fn, h_un)} в трусах тикает петарда!\n"
            f"Осталось {BOMB_DURATION_MIN} мин. Кто останется с ней — теряет <b>-{BOMB_DAMAGE} см</b>!",
            reply_markup=bomb_keyboard(event_id),
            parse_mode="HTML",
        )
    except Exception:
        with db_connect() as conn:
            conn.execute("DELETE FROM active_bomb WHERE chat_id=? AND event_id=?", (chat_id, event_id))
            conn.commit()
        return False

    with db_connect() as conn:
        conn.execute(
            "UPDATE active_bomb SET message_id=? WHERE chat_id=? AND event_id=?",
            (msg.message_id, chat_id, event_id),
        )
        conn.commit()
    return True


@dp.message(Command("bomb"))
async def cmd_bomb(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    chat_id = message.chat.id
    today_iso = today_nsk().isoformat()
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM active_bomb WHERE chat_id=?", (chat_id,))
        if cur.fetchone():
            await message.answer("Петарда уже тикает выше, перекидывайте!")
            return
        cur.execute("SELECT last_bomb_date FROM chat_state WHERE chat_id=?", (chat_id,))
        row = cur.fetchone()
        if row and row[0] == today_iso:
            await message.answer("Сегодня петарду уже кидали. Хватит подрывать чат.")
            return
    if not await spawn_bomb(chat_id):
        await message.answer("Нужно минимум 2 участника в базе чата.")


@dp.callback_query(F.data.startswith("bomb:pass:"))
async def cb_bomb_pass(callback: CallbackQuery):
    event_id = safe_parse_int(callback.data.split(":", 2)[2])
    if event_id is None:
        await callback.answer("Старая кнопка.", show_alert=True)
        return
    chat_id = callback.message.chat.id
    user = callback.from_user
    now = now_utc()

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT holder_id, expires_ts, event_id, message_id FROM active_bomb WHERE chat_id=?",
            (chat_id,),
        )
        row = cur.fetchone()
        if not row or row[2] != event_id or (row[3] and callback.message.message_id != row[3]):
            conn.rollback()
            await callback.answer("Петарда уже рванула или кнопка устарела!", show_alert=True)
            return
        holder_id, exp_ts, _, _ = row
        if now >= parse_iso_utc(exp_ts):
            conn.rollback()
            await callback.answer("Время вышло, петарда вот-вот рванёт!", show_alert=True)
            return
        if user.id != holder_id:
            conn.rollback()
            await callback.answer("Петарда не у тебя, не трогай!", show_alert=True)
            return

        cur.execute(
            "SELECT user_id, full_name, username FROM users WHERE chat_id=? AND user_id!=?",
            (chat_id, user.id),
        )
        others = cur.fetchall()
        if not others:
            conn.rollback()
            await callback.answer("Некому перекинуть!", show_alert=True)
            return
        new_id, new_fn, new_un = random.choice(others)
        cur.execute(
            "UPDATE active_bomb SET holder_id=? WHERE chat_id=? AND event_id=?",
            (new_id, chat_id, event_id),
        )
        conn.commit()

    mins_left = max(1, int((parse_iso_utc(exp_ts) - now).total_seconds() // 60) + 1)
    await callback.answer("Фух, скинул!", show_alert=False)
    await callback.message.edit_text(
        f"💣 <b>ГОРЯЧАЯ КАРТОШКА!</b>\n"
        f"{format_name_html(user.full_name, user.username)} ловко перекинул петарду в трусы к "
        f"<b>{format_name_html(new_fn, new_un)}</b>!\n"
        f"Осталось примерно <b>{mins_left} мин.</b>",
        reply_markup=bomb_keyboard(event_id),
        parse_mode="HTML",
    )


# ==========================
# РЕЙД-БОСС («ПЬЯНЫЙ ТРУДОВИК» 55–83 HP, 2–3 удара, кулдаун 3 мин)
# ==========================
def boss_keyboard(event_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="👊 Пиздануть", callback_data=f"boss:hit:{event_id}")
    ]])


async def spawn_boss(chat_id: int) -> bool:
    hp = random.randint(BOSS_HP_MIN, BOSS_HP_MAX)
    expires = (now_utc() + timedelta(minutes=BOSS_DURATION_MIN)).isoformat()
    today_iso = today_nsk().isoformat()

    # F-06: резервируем событие в БД ДО await bot.send_message
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT 1 FROM active_boss WHERE chat_id=?", (chat_id,))
        if cur.fetchone():
            conn.rollback()
            return False
        cur.execute("DELETE FROM boss_hits WHERE chat_id=?", (chat_id,))
        event_id = next_event_id(cur, chat_id)
        cur.execute(
            "INSERT INTO active_boss (chat_id, hp, max_hp, expires_ts, message_id, event_id) VALUES (?, ?, ?, ?, NULL, ?)",
            (chat_id, hp, hp, expires, event_id),
        )
        cur.execute("""
            INSERT INTO chat_state (chat_id, last_boss_date) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET last_boss_date=excluded.last_boss_date
        """, (chat_id, today_iso))
        conn.commit()

    bar = make_hp_bar(hp, hp)
    try:
        msg = await bot.send_message(
            chat_id,
            f"👹 <b>НАБЕГ НА ЛИНЕЙКУ!</b>\n"
            f"Пришёл пьяный трудовик с ножовкой!\n"
            f"HP: <code>[{bar}]</code> <b>{hp} / {hp} см</b>\n"
            f"У каждого <b>2–3 удара</b> (кулдаун 3 мин). Завалите за {BOSS_DURATION_MIN} мин — всем по +4 см (добившему всего +6 см). "
            f"Не успеете — всем по -3 см!",
            reply_markup=boss_keyboard(event_id),
            parse_mode="HTML",
        )
    except Exception:
        with db_connect() as conn:
            conn.execute("DELETE FROM active_boss WHERE chat_id=? AND event_id=?", (chat_id, event_id))
            conn.commit()
        return False

    with db_connect() as conn:
        conn.execute(
            "UPDATE active_boss SET message_id=? WHERE chat_id=? AND event_id=?",
            (msg.message_id, chat_id, event_id),
        )
        conn.commit()
    return True


@dp.message(Command("boss"))
async def cmd_boss(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    chat_id = message.chat.id
    today_iso = today_nsk().isoformat()
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM active_boss WHERE chat_id=?", (chat_id,))
        if cur.fetchone():
            await message.answer("Трудовик уже в чате, бей его кнопкой выше!")
            return
        cur.execute("SELECT last_boss_date FROM chat_state WHERE chat_id=?", (chat_id,))
        row = cur.fetchone()
        if row and row[0] == today_iso:
            await message.answer("Сегодня трудовик уже приходил. Хватит с него.")
            return
    await spawn_boss(chat_id)


@dp.callback_query(F.data.startswith("boss:hit:"))
async def cb_boss_hit(callback: CallbackQuery):
    event_id = safe_parse_int(callback.data.split(":", 2)[2])
    if event_id is None:
        await callback.answer("Старая кнопка.", show_alert=True)
        return
    chat_id = callback.message.chat.id
    user = callback.from_user
    now = now_utc()
    ensure_user(chat_id, user.id, user.full_name, user.username)

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT hp, max_hp, expires_ts, event_id, message_id FROM active_boss WHERE chat_id=?",
            (chat_id,),
        )
        row = cur.fetchone()
        if not row or row[3] != event_id or (row[4] and callback.message.message_id != row[4]):
            conn.rollback()
            await callback.answer("Босс уже ушёл или кнопка устарела!", show_alert=True)
            return
        hp, max_hp, exp_ts, _, _ = row
        if now >= parse_iso_utc(exp_ts):
            conn.rollback()
            await callback.answer("Время боя вышло, трудовик уже сваливает!", show_alert=True)
            return

        cur.execute(
            "SELECT damage, hits_count, max_hits, last_hit_ts FROM boss_hits WHERE chat_id=? AND user_id=?",
            (chat_id, user.id),
        )
        hit_row = cur.fetchone()
        if hit_row:
            prev_dmg, hits_count, max_hits, last_hit_ts = hit_row
            hits_count = hits_count or 0
            max_hits = max_hits or 2
            if hits_count >= max_hits:
                conn.rollback()
                await callback.answer(f"Ты уже выдохся! Лимит ({max_hits} удара) исчерпан.", show_alert=True)
                return
            if last_hit_ts:
                elapsed = (now - parse_iso_utc(last_hit_ts)).total_seconds()
                if elapsed < BOSS_HIT_COOLDOWN_SEC:
                    wait = int(BOSS_HIT_COOLDOWN_SEC - elapsed)
                    mins, secs = divmod(wait, 60)
                    conn.rollback()
                    await callback.answer(f"Передышка! Следующий удар через {mins} мин {secs} сек.", show_alert=True)
                    return
        else:
            prev_dmg = 0
            hits_count = 0
            max_hits = random.choice([2, 3])

        roll = random.random()
        if roll < 0.14:
            dmg = random.randint(10, 14)
            hit_label = f"КРИТ на <b>{dmg} см</b>!"
            boss_quote = random.choice(BOSS_CRIT_PHRASES)
        elif roll < 0.25:
            dmg = 1
            hit_label = f"поскользнулся и задел всего на <b>{dmg} см</b>."
            boss_quote = random.choice(BOSS_WEAK_PHRASES)
        else:
            dmg = random.randint(3, 8)
            hit_label = f"вмазал на <b>{dmg} см</b>."
            boss_quote = random.choice(BOSS_HIT_PHRASES)

        new_hp = max(0, hp - dmg)
        hits_count += 1
        cur.execute("""
            INSERT INTO boss_hits (chat_id, user_id, damage, hits_count, max_hits, last_hit_ts)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET
                damage = excluded.damage,
                hits_count = excluded.hits_count,
                max_hits = excluded.max_hits,
                last_hit_ts = excluded.last_hit_ts
        """, (chat_id, user.id, prev_dmg + dmg, hits_count, max_hits, now.isoformat()))
        cur.execute(
            "UPDATE users SET week_boss_dmg = week_boss_dmg + ? WHERE chat_id=? AND user_id=?",
            (dmg, chat_id, user.id),
        )

        if new_hp == 0:
            cur.execute("SELECT user_id FROM boss_hits WHERE chat_id=?", (chat_id,))
            hitters = [r[0] for r in cur.fetchall()]
            for uid in hitters:
                bonus = 6 if uid == user.id else 4
                cur.execute("SELECT length, max_length FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid))
                u_len, u_max = cur.fetchone()
                nl = u_len + bonus
                cur.execute(
                    "UPDATE users SET length = ?, max_length = ? WHERE chat_id=? AND user_id=?",
                    (nl, max(u_max or 0, nl), chat_id, uid),
                )
            cur.execute("DELETE FROM active_boss WHERE chat_id=? AND event_id=?", (chat_id, event_id))
            cur.execute("DELETE FROM boss_hits WHERE chat_id=?", (chat_id,))
            ach = grant_achievement(cur, chat_id, user.id, "boss_slayer")
            conn.commit()
            txt = (
                f"☠️ <b>ТРУДОВИК ПОВЕРЖЕН!</b>\n"
                f"{format_name_html(user.full_name, user.username)} нанёс добивающий удар ({hit_label})!\n\n"
                f"🗣 <i>«{random.choice(BOSS_DEFEAT_PHRASES)}»</i>\n\n"
                f"Награда: всем ударившим <b>+4 см</b>, добившему <b>+6 см</b>!"
            )
            if ach:
                txt += f"\n{ach}"
            await callback.message.edit_text(txt, parse_mode="HTML")
        else:
            cur.execute("UPDATE active_boss SET hp=? WHERE chat_id=? AND event_id=?", (new_hp, chat_id, event_id))
            conn.commit()
            left = max_hits - hits_count
            pop = f"Урон: {dmg} см! Осталось ударов: {left}" + (" (след. через 3 мин)" if left > 0 else "")
            await callback.answer(pop, show_alert=False)
            bar = make_hp_bar(new_hp, max_hp)
            await callback.message.edit_text(
                f"👹 <b>НАБЕГ НА ЛИНЕЙКУ!</b>\n"
                f"HP: <code>[{bar}]</code> <b>{new_hp} / {max_hp} см</b>\n\n"
                f"Последний удар: {format_name_html(user.full_name, user.username)} — {hit_label}\n"
                f"<i>(ударов осталось: {left})</i>\n\n"
                f"🗣 <i>{boss_quote}</i>",
                reply_markup=boss_keyboard(event_id),
                parse_mode="HTML",
            )


# ==========================
# /MUTINY — БУНТ ПРОТИВ БОТА
# ==========================
def mutiny_keyboard(event_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔥 Свергнуть железяку", callback_data=f"mutiny:vote:{event_id}")
    ]])


@dp.message(Command("mutiny"))
async def cmd_mutiny(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    chat_id = message.chat.id
    today = today_nsk()
    today_iso = today.isoformat()

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute("SELECT 1 FROM active_mutiny WHERE chat_id=?", (chat_id,))
        if cur.fetchone():
            conn.rollback()
            await message.answer("Бунт уже идёт, жми кнопку выше!")
            return
        cur.execute("SELECT last_mutiny_date FROM chat_state WHERE chat_id=?", (chat_id,))
        row = cur.fetchone()
        if row and row[0]:
            days_ago = (today - date.fromisoformat(row[0])).days
            if days_ago < 7:
                conn.rollback()
                await message.answer(f"Бунтовать можно раз в неделю. Следующий через {7 - days_ago} дн.")
                return

        expires = (now_utc() + timedelta(minutes=MUTINY_DURATION_MIN)).isoformat()
        event_id = next_event_id(cur, chat_id)
        cur.execute("DELETE FROM mutiny_votes WHERE chat_id=?", (chat_id,))
        cur.execute(
            "INSERT INTO active_mutiny (chat_id, expires_ts, message_id, event_id) VALUES (?, ?, NULL, ?)",
            (chat_id, expires, event_id),
        )
        cur.execute("""
            INSERT INTO chat_state (chat_id, last_mutiny_date) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET last_mutiny_date=excluded.last_mutiny_date
        """, (chat_id, today_iso))
        conn.commit()

    try:
        msg = await message.answer(
            f"🔥 <b>БУНТ ПРОТИВ БОТА!</b>\n"
            f"Нужно <b>{MUTINY_NEEDED} голоса</b> за {MUTINY_DURATION_MIN} мин.\n"
            f"Успех — я замолкаю на сутки (триггеры) и каждому по +5 см. Провал — всем бунтовщикам -4 см!",
            reply_markup=mutiny_keyboard(event_id),
            parse_mode="HTML",
        )
    except Exception:
        with db_connect() as conn:
            conn.execute("DELETE FROM active_mutiny WHERE chat_id=? AND event_id=?", (chat_id, event_id))
            conn.commit()
        return

    with db_connect() as conn:
        conn.execute(
            "UPDATE active_mutiny SET message_id=? WHERE chat_id=? AND event_id=?",
            (msg.message_id, chat_id, event_id),
        )
        conn.commit()


@dp.callback_query(F.data.startswith("mutiny:vote:"))
async def cb_mutiny_vote(callback: CallbackQuery):
    event_id = safe_parse_int(callback.data.split(":", 2)[2])
    if event_id is None:
        await callback.answer("Старая кнопка.", show_alert=True)
        return
    chat_id = callback.message.chat.id
    user = callback.from_user
    now = now_utc()
    ensure_user(chat_id, user.id, user.full_name, user.username)

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT expires_ts, event_id, message_id FROM active_mutiny WHERE chat_id=?",
            (chat_id,),
        )
        row = cur.fetchone()
        if not row or row[1] != event_id or (row[2] and callback.message.message_id != row[2]):
            conn.rollback()
            await callback.answer("Бунт уже закончился или кнопка устарела.", show_alert=True)
            return
        if now >= parse_iso_utc(row[0]):
            conn.rollback()
            await callback.answer("Время бунта вышло!", show_alert=True)
            return

        cur.execute("SELECT 1 FROM mutiny_votes WHERE chat_id=? AND user_id=?", (chat_id, user.id))
        if cur.fetchone():
            conn.rollback()
            await callback.answer("Ты уже в деле, жди остальных!", show_alert=True)
            return

        cur.execute("INSERT INTO mutiny_votes (chat_id, user_id) VALUES (?, ?)", (chat_id, user.id))
        cur.execute("SELECT user_id FROM mutiny_votes WHERE chat_id=?", (chat_id,))
        voters = [r[0] for r in cur.fetchall()]

        if len(voters) >= MUTINY_NEEDED:
            silenced = (now + timedelta(hours=24)).isoformat()
            cur.execute("""
                INSERT INTO chat_state (chat_id, silenced_until) VALUES (?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET silenced_until=excluded.silenced_until
            """, (chat_id, silenced))
            for uid in voters:
                cur.execute("SELECT length, max_length FROM users WHERE chat_id=? AND user_id=?", (chat_id, uid))
                u_len, u_max = cur.fetchone()
                nl = u_len + 5
                cur.execute(
                    "UPDATE users SET length = ?, max_length = ? WHERE chat_id=? AND user_id=?",
                    (nl, max(u_max or 0, nl), chat_id, uid),
                )
                grant_achievement(cur, chat_id, uid, "rebel")
            cur.execute("DELETE FROM active_mutiny WHERE chat_id=? AND event_id=?", (chat_id, event_id))
            cur.execute("DELETE FROM mutiny_votes WHERE chat_id=?", (chat_id,))
            conn.commit()
            await callback.message.edit_text(
                "😤 <b>БУНТ УДАЛСЯ!</b> Ладно, блядь, заткнусь на 24 часа. Всем бунтовщикам по <b>+5 см</b>!",
                parse_mode="HTML",
            )
        else:
            conn.commit()
            await callback.answer("Голос учтён!", show_alert=False)
            await callback.message.edit_text(
                f"🔥 <b>БУНТ ПРОТИВ БОТА!</b>\n"
                f"Собрано голосов: <b>{len(voters)} / {MUTINY_NEEDED}</b>.\n"
                f"Успех — бот молчит сутки и +5 см каждому. Провал — всем бунтовщикам -4 см!",
                reply_markup=mutiny_keyboard(event_id),
                parse_mode="HTML",
            )


# ==========================
# /ROULETTE — РУССКАЯ РУЛЕТКА
# ==========================
@dp.message(Command("roulette"))
async def cmd_roulette(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    user = message.from_user
    chat_id = message.chat.id
    u_name = format_name(user.full_name, user.username)
    u_name_html = format_name_html(user.full_name, user.username)
    today_iso = today_nsk().isoformat()
    ensure_user(chat_id, user.id, user.full_name, user.username)

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT length, max_length, last_roulette_date FROM users WHERE chat_id=? AND user_id=?",
            (chat_id, user.id),
        )
        length, max_len, last_r = cur.fetchone()
        max_len = max_len or 0

        if last_r == today_iso:
            conn.rollback()
            await message.answer(f"{u_name}, ты уже крутил барабан сегодня, адреналиновый наркоман. Приходи завтра.")
            return

        if length < 2:
            conn.rollback()
            await message.answer(f"{u_name}, у тебя даже терять нечего (меньше 2 см). Жди утренний авто-замер.")
            return

        if random.randint(1, 6) == 1:
            loss = max(1, length // 2)
            new_len = max(0, length - loss)
            ach = grant_achievement(cur, chat_id, user.id, "roulette_fail")
            text = (
                f"💥 <b>БАХ!</b> {u_name_html} поймал пулю!\n"
                f"Потерял половину (<b>-{loss} см</b>). Осталось: <b>{new_len} см</b>."
            )
        else:
            gain = 10
            new_len = length + gain
            ach = grant_achievement(cur, chat_id, user.id, "roulette_win")
            text = (
                f"😅 <b>Щёлк!</b> Повезло, патрон мимо!\n"
                f"{u_name_html} забирает <b>+{gain} см</b>. Теперь: <b>{new_len} см</b>."
            )

        cur.execute(
            "UPDATE users SET length=?, max_length=?, last_roulette_date=? WHERE chat_id=? AND user_id=?",
            (new_len, max(max_len, new_len), today_iso, chat_id, user.id),
        )
        conn.commit()

    if ach:
        text += f"\n{ach}"
    await message.answer(text, parse_mode="HTML")


# ==========================
# /BATTLE — ВЫЗОВ + ТОТАЛИЗАТОР
# ==========================
def battle_keyboard(battle_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⚔️ Принять", callback_data=f"bat_acc:{battle_id}"),
            InlineKeyboardButton(text="🐔 Зассал", callback_data=f"bat_dec:{battle_id}"),
        ],
        [
            InlineKeyboardButton(text=f"🎰 На 1-го ({BET_AMOUNT} см)", callback_data=f"bet:{battle_id}:att"),
            InlineKeyboardButton(text=f"🎰 На 2-го ({BET_AMOUNT} см)", callback_data=f"bet:{battle_id}:def"),
        ],
    ])


def _refund_battle_bets(cur: sqlite3.Cursor, chat_id: int, battle_id: int) -> int:
    cur.execute("SELECT user_id, amount FROM battle_bets WHERE battle_id=?", (battle_id,))
    bets = cur.fetchall()
    for b_uid, b_amt in bets:
        cur.execute(
            "UPDATE users SET length = length + ? WHERE chat_id=? AND user_id=?",
            (b_amt, chat_id, b_uid),
        )
    cur.execute("DELETE FROM battle_bets WHERE battle_id=?", (battle_id,))
    return len(bets)


@dp.message(Command("battle"))
async def cmd_battle(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    chat_id = message.chat.id
    attacker = message.from_user
    att_name = format_name(attacker.full_name, attacker.username)
    att_name_html = format_name_html(attacker.full_name, attacker.username)
    ensure_user(chat_id, attacker.id, attacker.full_name, attacker.username)

    parts = message.text.split()
    defender_id = None
    defender_name = None
    defender_username = None
    raw_stake = None

    for p in parts[1:]:
        if p.startswith("@") and len(p) > 1:
            found = find_user_by_username(chat_id, p)
            if not found:
                # F-03: экранируем p в HTML
                await message.answer(
                    f"{att_name_html}, не нашёл <b>{html.escape(p, quote=False)}</b> в базе этого чата.",
                    parse_mode="HTML",
                )
                return
            defender_id, defender_name, defender_username, _, def_deb, def_deb_u = found
            if def_deb == "immunity" and def_deb_u and def_deb_u >= today_nsk().isoformat():
                await message.answer(f"🛡 {att_name}, у {format_name(defender_name, defender_username)} иммунитет!")
                return
        elif p.lower() == "all":
            raw_stake = "all"
        else:
            parsed = parse_positive_int(p)
            if parsed is not None:
                raw_stake = str(parsed)

    if defender_id is None and message.reply_to_message and message.reply_to_message.from_user:
        def_u = message.reply_to_message.from_user
        if not def_u.is_bot:
            ensure_user(chat_id, def_u.id, def_u.full_name, def_u.username)
            defender_id, defender_name, defender_username = def_u.id, def_u.full_name, def_u.username

    if defender_id is None:
        await message.answer(
            f"{att_name_html}, укажи соперника через <code>@username</code>!\n"
            f"Пример: <code>/battle @ivan 10</code> или <code>/battle @ivan all</code>",
            parse_mode="HTML",
        )
        return

    if attacker.id == defender_id:
        await message.answer(f"{att_name}, сам с собой решил помериться? Не смеши.")
        return

    now = now_utc()
    today_iso = today_nsk().isoformat()

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")

        # F-04: не более 1 открытого вызова от атакующего
        cur.execute(
            "SELECT created_ts FROM pending_battles WHERE chat_id=? AND attacker_id=?",
            (chat_id, attacker.id),
        )
        existing_att = cur.fetchone()
        if existing_att:
            conn.rollback()
            await message.answer(f"{att_name}, у тебя уже есть открытый вызов! Дождись ответа или истечения таймера.")
            return

        cur.execute("""
            SELECT length, battles_today, last_battle_ts, last_battle_date, debuff, debuff_until
            FROM users WHERE chat_id=? AND user_id=?
        """, (chat_id, attacker.id))
        att_len, b_today, last_b_ts, last_b_date, att_debuff, att_deb_until = cur.fetchone()

        cur.execute(
            "SELECT length, debuff, debuff_until FROM users WHERE chat_id=? AND user_id=?",
            (chat_id, defender_id),
        )
        def_len, def_debuff, def_deb_until = cur.fetchone()

        if def_debuff == "immunity" and def_deb_until and def_deb_until >= today_iso:
            conn.rollback()
            await message.answer(f"🛡 {att_name}, у соперника иммунитет, дуэль отменяется.")
            return
        if def_debuff == "edem" and def_deb_until and def_deb_until >= today_iso:
            conn.rollback()
            await message.answer(f"{att_name}, у соперника «Отёк», он не может участвовать в дуэлях.")
            return
        if att_debuff == "edem" and att_deb_until and att_deb_until >= today_iso:
            conn.rollback()
            await message.answer(f"{att_name}, у тебя «Отёк», какие дуэли? Посиди на скамейке.")
            return
        if last_b_date != today_iso:
            b_today = 0
        if b_today >= BATTLE_DAILY_LIMIT:
            conn.rollback()
            await message.answer(f"{att_name}, лимит ({BATTLE_DAILY_LIMIT} дуэлей в день) исчерпан.")
            return
        if last_b_ts:
            diff_min = (now - parse_iso_utc(last_b_ts)).total_seconds() / 60
            if diff_min < BATTLE_COOLDOWN_MIN:
                wait = int(BATTLE_COOLDOWN_MIN - diff_min) + 1
                conn.rollback()
                await message.answer(f"{att_name_html}, передышка! Следующий батл через <b>{wait} мин.</b>", parse_mode="HTML")
                return
        if att_len == 0 or def_len == 0:
            conn.rollback()
            await message.answer(f"{att_name}, у обоих должно быть больше 0 см.")
            return

        max_stake = min(att_len, def_len)
        if raw_stake == "all":
            stake = max_stake
        elif raw_stake and raw_stake.isdecimal():
            stake = max(1, min(int(raw_stake), max_stake))
        else:
            stake = min(random.randint(1, 10), max_stake)

        cur.execute(
            "INSERT INTO pending_battles (chat_id, attacker_id, defender_id, stake, created_ts) VALUES (?, ?, ?, ?, ?)",
            (chat_id, attacker.id, defender_id, stake, now.isoformat()),
        )
        battle_id = cur.lastrowid
        conn.commit()

    await message.answer(
        f"⚔️ <b>ВЫЗОВ НА ДУЭЛЬ!</b>\n"
        f"1️⃣ {att_name_html} вызывает 2️⃣ {format_name_html(defender_name, defender_username)}\n"
        f"Ставка: <b>{stake} см</b> (действует {BATTLE_TTL_MIN} мин).\n"
        f"<i>Остальные могут поставить по {BET_AMOUNT} см в тотализаторе!</i>",
        reply_markup=battle_keyboard(battle_id),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("bet:"))
async def cb_battle_bet(callback: CallbackQuery):
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    _, bid_str, side = parts
    battle_id = safe_parse_int(bid_str)
    if battle_id is None or side not in ("att", "def"):
        await callback.answer("Некорректная ставка.", show_alert=True)
        return
    user = callback.from_user
    now = now_utc()

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT chat_id, attacker_id, defender_id, created_ts FROM pending_battles WHERE battle_id=?",
            (battle_id,),
        )
        row = cur.fetchone()
        if not row:
            conn.rollback()
            await callback.answer("Дуэль уже закончилась!", show_alert=True)
            return
        chat_id, att_id, def_id, created_ts = row
        if created_ts and (now - parse_iso_utc(created_ts)).total_seconds() >= BATTLE_TTL_MIN * 60:
            _refund_battle_bets(cur, chat_id, battle_id)
            cur.execute("DELETE FROM pending_battles WHERE battle_id=?", (battle_id,))
            conn.commit()
            await callback.answer("Вызов истёк, ставки возвращены!", show_alert=True)
            return
        if user.id in (att_id, def_id):
            conn.rollback()
            await callback.answer("На себя ставить нельзя, хитрец!", show_alert=True)
            return
        cur.execute("""
            INSERT INTO users (chat_id, user_id, full_name, username)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET
                full_name = excluded.full_name,
                username = excluded.username
        """, (chat_id, user.id, user.full_name, user.username or ""))
        cur.execute("SELECT 1 FROM battle_bets WHERE battle_id=? AND user_id=?", (battle_id, user.id))
        if cur.fetchone():
            conn.rollback()
            await callback.answer("Ты уже поставил!", show_alert=True)
            return
        cur.execute("SELECT length FROM users WHERE chat_id=? AND user_id=?", (chat_id, user.id))
        u_len = cur.fetchone()[0]
        if u_len < BET_AMOUNT:
            conn.rollback()
            await callback.answer(f"Нужно минимум {BET_AMOUNT} см для ставки!", show_alert=True)
            return
        bet_on = att_id if side == "att" else def_id
        cur.execute("UPDATE users SET length = length - ? WHERE chat_id=? AND user_id=?", (BET_AMOUNT, chat_id, user.id))
        cur.execute(
            "INSERT INTO battle_bets (battle_id, user_id, bet_on, amount) VALUES (?, ?, ?, ?)",
            (battle_id, user.id, bet_on, BET_AMOUNT),
        )
        conn.commit()
    await callback.answer(f"Ставка {BET_AMOUNT} см принята!", show_alert=False)


@dp.callback_query(F.data.startswith(("bat_acc:", "bat_dec:")))
async def cb_battle(callback: CallbackQuery):
    action, bid_str = callback.data.split(":", 1)
    battle_id = safe_parse_int(bid_str)
    if battle_id is None:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    user_id = callback.from_user.id
    now = now_utc()
    today_iso = today_nsk().isoformat()

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "SELECT chat_id, attacker_id, defender_id, stake, created_ts FROM pending_battles WHERE battle_id=?",
            (battle_id,),
        )
        row = cur.fetchone()
        if not row:
            conn.rollback()
            await callback.answer("Эта дуэль уже неактуальна.", show_alert=True)
            return
        chat_id, att_id, def_id, stake, created_ts = row
        if user_id != def_id:
            conn.rollback()
            await callback.answer("Не тебя вызывают, отойди!", show_alert=True)
            return

        # F-04: проверка TTL вызова
        if created_ts and (now - parse_iso_utc(created_ts)).total_seconds() >= BATTLE_TTL_MIN * 60:
            bets_cnt = _refund_battle_bets(cur, chat_id, battle_id)
            cur.execute("DELETE FROM pending_battles WHERE battle_id=?", (battle_id,))
            conn.commit()
            refund = " Ставки возвращены." if bets_cnt else ""
            await callback.message.edit_text(f"⌛ Время вызова на дуэль истекло.{refund}")
            return

        if action == "bat_dec":
            bets_cnt = _refund_battle_bets(cur, chat_id, battle_id)
            cur.execute("DELETE FROM pending_battles WHERE battle_id=?", (battle_id,))
            conn.commit()
            refund = " (ставки возвращены)" if bets_cnt else ""
            await callback.message.edit_text(
                f"🐔 {format_name_html(callback.from_user.full_name, callback.from_user.username)} "
                f"<b>зассал</b> и слился с дуэли!{refund}",
                parse_mode="HTML",
            )
            return

        # F-04 + R-05: повторная проверка лимита, кулдауна и дебафов обеих сторон при принятии
        cur.execute(
            "SELECT full_name, username, length, battles_today, last_battle_ts, last_battle_date, debuff, debuff_until "
            "FROM users WHERE chat_id=? AND user_id=?",
            (chat_id, att_id),
        )
        att_fn, att_un, att_len, att_bt, att_last_ts, att_bd, att_deb, att_deb_u = cur.fetchone()
        cur.execute(
            "SELECT full_name, username, length, debuff, debuff_until FROM users WHERE chat_id=? AND user_id=?",
            (chat_id, def_id),
        )
        def_fn, def_un, def_len, def_deb, def_deb_u = cur.fetchone()

        att_bt = att_bt if att_bd == today_iso else 0
        cancel_reason = None
        if att_bt >= BATTLE_DAILY_LIMIT:
            cancel_reason = "У вызывающего исчерпан дневной лимит дуэлей."
        elif att_last_ts and (now - parse_iso_utc(att_last_ts)).total_seconds() / 60 < BATTLE_COOLDOWN_MIN:
            cancel_reason = "У вызывающего ещё идёт передышка после прошлой дуэли."
        elif att_deb == "edem" and att_deb_u and att_deb_u >= today_iso:
            cancel_reason = "У вызывающего активен «Отёк»."
        elif def_deb == "edem" and def_deb_u and def_deb_u >= today_iso:
            cancel_reason = "У защитника активен «Отёк»."
        elif def_deb == "immunity" and def_deb_u and def_deb_u >= today_iso:
            cancel_reason = "У защитника появился иммунитет."

        if cancel_reason:
            bets_cnt = _refund_battle_bets(cur, chat_id, battle_id)
            cur.execute("DELETE FROM pending_battles WHERE battle_id=?", (battle_id,))
            conn.commit()
            refund = " Ставки возвращены." if bets_cnt else ""
            await callback.message.edit_text(f"🚫 Дуэль отменена: {cancel_reason}{refund}")
            return

        cur.execute("SELECT user_id, bet_on, amount FROM battle_bets WHERE battle_id=?", (battle_id,))
        bets = cur.fetchall()
        cur.execute("DELETE FROM battle_bets WHERE battle_id=?", (battle_id,))
        cur.execute("DELETE FROM pending_battles WHERE battle_id=?", (battle_id,))

        actual_stake = min(stake, att_len, def_len)
        if actual_stake <= 0:
            for b_uid, _, b_amt in bets:
                cur.execute(
                    "UPDATE users SET length = length + ? WHERE chat_id=? AND user_id=?",
                    (b_amt, chat_id, b_uid),
                )
            conn.commit()
            await callback.message.edit_text("Не на что драться — у кого-то уже ноль. Ставки возвращены.")
            return

        now_iso = now.isoformat()
        att_bt = att_bt + 1
        cur.execute(
            "UPDATE users SET battles_today=?, last_battle_ts=?, last_battle_date=? WHERE chat_id=? AND user_id=?",
            (att_bt, now_iso, today_iso, chat_id, att_id),
        )

        if random.random() < 0.5:
            win_id, win_fn, win_un, win_len = att_id, att_fn, att_un, att_len
            lose_id, lose_fn, lose_un = def_id, def_fn, def_un
        else:
            win_id, win_fn, win_un, win_len = def_id, def_fn, def_un, def_len
            lose_id, lose_fn, lose_un = att_id, att_fn, att_un

        cur.execute("SELECT max_length FROM users WHERE chat_id=? AND user_id=?", (chat_id, win_id))
        win_max = cur.fetchone()[0] or 0
        new_win_len = win_len + actual_stake
        cur.execute("""
            UPDATE users SET
                length = ?, max_length = ?,
                battle_wins = battle_wins + 1, win_streak = win_streak + 1, lose_streak = 0
            WHERE chat_id=? AND user_id=?
        """, (new_win_len, max(win_max, new_win_len), chat_id, win_id))

        cur.execute("""
            UPDATE users SET
                length = MAX(0, length - ?),
                battle_losses = battle_losses + 1, week_battle_losses = week_battle_losses + 1,
                lose_streak = lose_streak + 1, win_streak = 0
            WHERE chat_id=? AND user_id=?
        """, (actual_stake, chat_id, lose_id))

        bet_winners = []
        for b_uid, b_on, b_amt in bets:
            if b_on == win_id:
                payout = b_amt * 2
                cur.execute("SELECT length, max_length FROM users WHERE chat_id=? AND user_id=?", (chat_id, b_uid))
                bl, bm = cur.fetchone()
                nl = bl + payout
                cur.execute(
                    "UPDATE users SET length = ?, max_length = ? WHERE chat_id=? AND user_id=?",
                    (nl, max(bm or 0, nl), chat_id, b_uid),
                )
                bet_winners.append(b_uid)

        cur.execute("SELECT win_streak FROM users WHERE chat_id=? AND user_id=?", (chat_id, win_id))
        ws = cur.fetchone()[0]
        cur.execute("SELECT lose_streak FROM users WHERE chat_id=? AND user_id=?", (chat_id, lose_id))
        ls = cur.fetchone()[0]

        extras = []
        if ws >= 5:
            a = grant_achievement(cur, chat_id, win_id, "sniper")
            if a:
                extras.append(a)
        if ls >= 5:
            a = grant_achievement(cur, chat_id, lose_id, "terpila")
            if a:
                extras.append(a)
        conn.commit()

    if bet_winners:
        names = ", ".join(get_user_display(chat_id, uid) for uid in bet_winners)
        extras.insert(0, f"🎰 <b>Тотализатор:</b> угадали и забрали по +{BET_AMOUNT * 2} см: {names}")
    elif bets:
        extras.insert(0, "🎰 <b>Тотализатор:</b> все ставившие пролетели!")

    text = (
        f"⚔️ <b>БАТЛ ЗАВЕРШЁН!</b>\n"
        f"{format_name_html(att_fn, att_un)} vs {format_name_html(def_fn, def_un)}\n"
        f"Ставка: <b>{actual_stake} см</b>.\n\n"
        f"🏆 Победил: <b>{format_name_html(win_fn, win_un)}</b> и отжал +{actual_stake} см у "
        f"{format_name_html(lose_fn, lose_un)}!"
    )
    if extras:
        text += "\n\n" + "\n".join(extras)
    await callback.message.edit_text(text, parse_mode="HTML")


# ==========================
# /ME И /TOP
# ==========================
@dp.message(Command("me"))
async def cmd_me(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    chat_id = message.chat.id
    user = message.from_user
    ensure_user(chat_id, user.id, user.full_name, user.username)

    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT length, max_length, battle_wins, battle_losses, debuff, debuff_until
            FROM users WHERE chat_id=? AND user_id=?
        """, (chat_id, user.id))
        ln, mx, bw, bl, deb, deb_u = cur.fetchone()
        cur.execute("SELECT code FROM user_achievements WHERE chat_id=? AND user_id=?", (chat_id, user.id))
        achs = [row[0] for row in cur.fetchall()]
        cur.execute(
            "SELECT title, COUNT(*) FROM title_history WHERE chat_id=? AND user_id=? GROUP BY title",
            (chat_id, user.id),
        )
        t_rows = cur.fetchall()

    deb_line = (
        f"Активный эффект: <b>{DEBUFF_NAMES.get(deb, deb)}</b> (до {deb_u})"
        if deb and deb_u and deb_u >= today_nsk().isoformat()
        else "Эффектов нет"
    )
    titles_str = ", ".join(f"{t} ({c})" for t, c in t_rows) if t_rows else "пока нет"
    ach_str = "\n".join(f"• {ACHIEVEMENTS[c][0]}" for c in achs if c in ACHIEVEMENTS) if achs else "пока нет"

    text = (
        f"👤 <b>Карточка {format_name_html(user.full_name, user.username)}</b>\n"
        f"Размер: <b>{ln} см</b> (рекорд: {mx} см)\n"
        f"Дуэли: <b>{bw} побед / {bl} поражений</b>\n"
        f"Титулы: {titles_str}\n"
        f"{deb_line}\n\n"
        f"<b>Ачивки:</b>\n{ach_str}"
    )
    await message.answer(text, parse_mode="HTML")


def top_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="📏 Размер", callback_data="top:len"),
        InlineKeyboardButton(text="📅 Титулы (мес)", callback_data="top:month"),
        InlineKeyboardButton(text="👑 Всё время", callback_data="top:all"),
    ]])


def render_top(chat_id: int, mode: str) -> str:
    with db_connect() as conn:
        cur = conn.cursor()
        if mode == "len":
            cur.execute(
                "SELECT full_name, username, length FROM users WHERE chat_id=? ORDER BY length DESC LIMIT 10",
                (chat_id,),
            )
            rows = cur.fetchall()
            lines = ["<b>🏆 Топ-10 по размеру:</b>"]
            lines += [f"{i}. {format_name_html(fn, un)} — <b>{ln} см</b>" for i, (fn, un, ln) in enumerate(rows, 1)] or ["Пока пусто."]
        elif mode == "month":
            mp = now_nsk().strftime("%Y-%m")
            cur.execute("""
                SELECT u.full_name, u.username, COUNT(th.id) as cnt
                FROM title_history th
                JOIN users u ON u.chat_id = th.chat_id AND u.user_id = th.user_id
                WHERE th.chat_id = ? AND th.win_date LIKE ?
                GROUP BY th.user_id ORDER BY cnt DESC LIMIT 10
            """, (chat_id, f"{mp}%"))
            rows = cur.fetchall()
            lines = ["<b>📅 Топ титулов за месяц:</b>"]
            lines += [f"{i}. {format_name_html(fn, un)} — <b>{c} раз(а)</b>" for i, (fn, un, c) in enumerate(rows, 1)] or ["Пока пусто."]
        else:
            cur.execute("""
                SELECT u.full_name, u.username, COUNT(th.id) as cnt
                FROM title_history th
                JOIN users u ON u.chat_id = th.chat_id AND u.user_id = th.user_id
                WHERE th.chat_id = ?
                GROUP BY th.user_id ORDER BY cnt DESC LIMIT 10
            """, (chat_id,))
            rows = cur.fetchall()
            lines = ["<b>👑 Топ титулов за всё время:</b>"]
            lines += [f"{i}. {format_name_html(fn, un)} — <b>{c} раз(а)</b>" for i, (fn, un, c) in enumerate(rows, 1)] or ["Пока пусто."]
    return "\n".join(lines)


@dp.message(Command("top"))
async def cmd_top(message: Message):
    if message.chat.type in ("group", "supergroup"):
        await message.answer(render_top(message.chat.id, "len"), reply_markup=top_keyboard(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("top:"))
async def cb_top(callback: CallbackQuery):
    mode = callback.data.split(":", 1)[1]
    if mode not in ("len", "month", "all"):
        mode = "len"
    await callback.message.edit_text(
        render_top(callback.message.chat.id, mode),
        reply_markup=top_keyboard(),
        parse_mode="HTML",
    )


# ==========================
# КОНТЕКСТНЫЕ ТРИГГЕРЫ (БЕЗ РАНДОМНОГО СПАМА)
# ==========================
@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def group_text_handler(message: Message):
    if not message.from_user or message.from_user.is_bot:
        return

    chat_id = message.chat.id
    ensure_user(chat_id, message.from_user.id, message.from_user.full_name, message.from_user.username)

    if not message.text or message.text.startswith("/") or is_bot_silenced(chat_id):
        return

    txt = message.text.lower().strip()
    now = now_utc()

    # Проверяем кулдаун на контекстные ответы в этом чате
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT last_context_ts FROM chat_state WHERE chat_id=?", (chat_id,))
        row = cur.fetchone()
        if row and row[0] and (now - parse_iso_utc(row[0])).total_seconds() < CONTEXT_COOLDOWN_SEC:
            return

    for keywords, replies in CONTEXT_TRIGGERS.values():
        if any(kw in txt for kw in keywords):
            if random.random() < 0.55:
                with db_connect() as conn:
                    cur = conn.cursor()
                    cur.execute("""
                        INSERT INTO chat_state (chat_id, last_context_ts) VALUES (?, ?)
                        ON CONFLICT(chat_id) DO UPDATE SET last_context_ts=excluded.last_context_ts
                    """, (chat_id, now.isoformat()))
                    conn.commit()
                await message.reply(random.choice(replies))
            return


# ==========================
# НАЛОГ НА ЛИДЕРА + СВОДКА НЕДЕЛИ
# ==========================
async def apply_leader_tax_and_digest(chat_id: int):
    today_iso = today_nsk().isoformat()
    parts = []
    with db_connect() as conn:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")

        # F-01: идемпотентность
        cur.execute(
            "SELECT 1 FROM daily_runs WHERE chat_id=? AND kind='tax' AND run_date=?",
            (chat_id, today_iso),
        )
        if cur.fetchone():
            conn.rollback()
            return
        cur.execute(
            "INSERT INTO daily_runs (chat_id, kind, run_date, created_at) VALUES (?, 'tax', ?, ?)",
            (chat_id, today_iso, now_utc().isoformat()),
        )

        cur.execute(
            "SELECT user_id, full_name, username, length FROM users WHERE chat_id=? ORDER BY length DESC LIMIT 1",
            (chat_id,),
        )
        top = cur.fetchone()
        cur.execute(
            "SELECT user_id, full_name, username, length, max_length FROM users WHERE chat_id=? ORDER BY length ASC LIMIT 1",
            (chat_id,),
        )
        bot_u = cur.fetchone()

        if top and bot_u and top[0] != bot_u[0] and top[3] >= 10:
            tax = max(1, int(top[3] * 0.1))
            cur.execute("UPDATE users SET length = length - ? WHERE chat_id=? AND user_id=?", (tax, chat_id, top[0]))
            new_bot_len = bot_u[3] + tax
            cur.execute(
                "UPDATE users SET length = ?, max_length = ? WHERE chat_id=? AND user_id=?",
                (new_bot_len, max(bot_u[4] or 0, new_bot_len), chat_id, bot_u[0]),
            )
            parts.append(
                f"💸 <b>НАЛОГ НА РОСКОШЬ!</b>\n"
                f"С лидера {format_name_html(top[1], top[2])} списано 10% (<b>{tax} см</b>) и отдано в фонд бедных — "
                f"{format_name_html(bot_u[1], bot_u[2])}!"
            )

        # Сводка недели
        digest = ["📊 <b>СВОДКА НЕДЕЛИ:</b>"]
        cur.execute(
            "SELECT full_name, username, week_battle_losses FROM users WHERE chat_id=? AND week_battle_losses > 0 ORDER BY week_battle_losses DESC LIMIT 1",
            (chat_id,),
        )
        loser = cur.fetchone()
        if loser:
            digest.append(f"• Главный лузер в дуэлях: <b>{format_name_html(loser[0], loser[1])}</b> ({loser[2]} пораж.)")

        cur.execute(
            "SELECT full_name, username, (week_steals + week_snitches) AS rat FROM users WHERE chat_id=? AND (week_steals + week_snitches) > 0 ORDER BY rat DESC LIMIT 1",
            (chat_id,),
        )
        rat = cur.fetchone()
        if rat:
            digest.append(f"• Крыса недели (steal + snitch): <b>{format_name_html(rat[0], rat[1])}</b> ({rat[2]} раз)")

        cur.execute(
            "SELECT full_name, username, week_boss_dmg FROM users WHERE chat_id=? AND week_boss_dmg > 0 ORDER BY week_boss_dmg DESC LIMIT 1",
            (chat_id,),
        )
        slayer = cur.fetchone()
        if slayer:
            digest.append(f"• Любимчик трудовика (урон боссу): <b>{format_name_html(slayer[0], slayer[1])}</b> ({slayer[2]} см)")

        if len(digest) > 1:
            parts.append("\n".join(digest))

        # Сбрасываем недельные счётчики
        cur.execute(
            "UPDATE users SET week_steals=0, week_snitches=0, week_battle_losses=0, week_boss_dmg=0 WHERE chat_id=?",
            (chat_id,),
        )
        conn.commit()

    if parts:
        await bot.send_message(chat_id, "\n\n".join(parts), parse_mode="HTML")


async def check_expired_events():
    now = now_utc()
    boss_msgs = []
    mutiny_msgs = []
    bomb_msgs = []

    with db_connect() as conn:
        cur = conn.cursor()
        # Боссы
        cur.execute("SELECT chat_id, expires_ts, message_id FROM active_boss")
        for chat_id, exp_ts, msg_id in cur.fetchall():
            if now >= parse_iso_utc(exp_ts):
                cur.execute("UPDATE users SET length = MAX(0, length - 3) WHERE chat_id=?", (chat_id,))
                cur.execute("DELETE FROM active_boss WHERE chat_id=?", (chat_id,))
                cur.execute("DELETE FROM boss_hits WHERE chat_id=?", (chat_id,))
                boss_msgs.append((chat_id, msg_id, f"👹 {random.choice(BOSS_WIN_PHRASES)}"))

        # Бунты
        cur.execute("SELECT chat_id, expires_ts, message_id FROM active_mutiny")
        for chat_id, exp_ts, msg_id in cur.fetchall():
            if now >= parse_iso_utc(exp_ts):
                cur.execute("SELECT user_id FROM mutiny_votes WHERE chat_id=?", (chat_id,))
                voters = [r[0] for r in cur.fetchall()]
                for uid in voters:
                    cur.execute(
                        "UPDATE users SET length = MAX(0, length - 4) WHERE chat_id=? AND user_id=?",
                        (chat_id, uid),
                    )
                cur.execute("DELETE FROM active_mutiny WHERE chat_id=?", (chat_id,))
                cur.execute("DELETE FROM mutiny_votes WHERE chat_id=?", (chat_id,))
                mutiny_msgs.append((chat_id, msg_id, "🤡 Бунт провалился! Не набрали 3 голоса. Всем бунтовщикам по <b>-4 см</b>."))

        # Петарды
        cur.execute("SELECT chat_id, holder_id, expires_ts, message_id FROM active_bomb")
        for chat_id, holder_id, exp_ts, msg_id in cur.fetchall():
            if now >= parse_iso_utc(exp_ts):
                cur.execute(
                    "UPDATE users SET length = MAX(0, length - ?) WHERE chat_id=? AND user_id=?",
                    (BOMB_DAMAGE, chat_id, holder_id),
                )
                cur.execute("DELETE FROM active_bomb WHERE chat_id=?", (chat_id,))
                ach = grant_achievement(cur, chat_id, holder_id, "bomber")
                cur.execute("SELECT full_name, username FROM users WHERE chat_id=? AND user_id=?", (chat_id, holder_id))
                u_row = cur.fetchone()
                name = format_name_html(u_row[0], u_row[1]) if u_row else f"ID {holder_id}"
                txt = f"💥 <b>БАБАХ!</b> Петарда рванула в трусах у {name}! Минус <b>-{BOMB_DAMAGE} см</b>."
                if ach:
                    txt += f"\n{ach}"
                bomb_msgs.append((chat_id, msg_id, txt))

        # Истёкшие дуэли с возвратом ставок (F-04)
        cur.execute("SELECT battle_id, chat_id, created_ts FROM pending_battles")
        for battle_id, chat_id, created_ts in cur.fetchall():
            if created_ts and (now - parse_iso_utc(created_ts)).total_seconds() >= BATTLE_TTL_MIN * 60:
                _refund_battle_bets(cur, chat_id, battle_id)
                cur.execute("DELETE FROM pending_battles WHERE battle_id=?", (battle_id,))

        conn.commit()

    for chat_id, msg_id, txt in boss_msgs + mutiny_msgs + bomb_msgs:
        await clear_markup(chat_id, msg_id)
        try:
            await bot.send_message(chat_id, txt, parse_mode="HTML")
        except Exception:
            pass


async def scheduler_loop():
    while True:
        nsk = now_nsk()
        try:
            await check_expired_events()
        except Exception as e:
            logging.warning(f"Expired events error: {e}")

        with db_connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT chat_id FROM users")
            chats = [row[0] for row in cur.fetchall() if is_chat_allowed(row[0])]

        # 08:00 по Новосибирску — авто-замер и все 3 титула дня (защита от дублей через daily_runs)
        if nsk.hour == AUTO_DAILY_HOUR_NSK:
            for cid in chats:
                try:
                    await run_daily_auto_grow(cid)
                    await run_daily_auto_titles(cid)
                except Exception as e:
                    logging.warning(f"Daily auto error for {cid}: {e}")

        # Воскресенье, 18:00 по Новосибирску — налог + сводка недели
        if nsk.weekday() == TAX_WEEKDAY_NSK and nsk.hour == TAX_HOUR_NSK:
            for cid in chats:
                try:
                    await apply_leader_tax_and_digest(cid)
                except Exception as e:
                    logging.warning(f"Tax/digest error for {cid}: {e}")

        if BOSS_SPAWN_HOURS_NSK[0] <= nsk.hour <= BOSS_SPAWN_HOURS_NSK[1]:
            if random.random() < 0.002:
                for cid in chats:
                    try:
                        await spawn_boss(cid)
                    except Exception:
                        pass
            if random.random() < 0.0015:
                for cid in chats:
                    try:
                        await spawn_bomb(cid)
                    except Exception:
                        pass
            if random.random() < 0.0018:
                for cid in chats:
                    try:
                        await spawn_airdrop(cid)
                    except Exception:
                        pass

        await asyncio.sleep(60)


async def main():
    if not ALLOWED_CHAT_IDS:
        logging.warning(
            "ALLOWED_CHAT_IDS не задан! Бот работает во всех группах (Вариант А). "
            "Чтобы ограничить доступ, задайте Environment=ALLOWED_CHAT_IDS=<chat_id> в systemd."
        )
    init_db()
    asyncio.create_task(scheduler_loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())