import logging
import random
import json
import os
from datetime import datetime, timedelta, time
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ConversationHandler, ContextTypes

TOKEN = "8825073734:AAE7Wo2rdUh40mhaf-8LWaR9gm0pivSRipM"

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

NAME, CHANGE_NAME, ASK_GOAL, ASK_AGE, ASK_ATHLETE, ASK_GENDER, ASK_HEIGHT, ASK_WEIGHT = range(8)

DATA_FILE = "data.json"

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

user_data = load_data()

def make_respectful(text):
    """Заменяет 'ты' на 'вы' для взрослых (40+)"""
    replacements = {
        'ты': 'вы',
        'твой': 'ваш',
        'твоя': 'ваша',
        'твоё': 'ваше',
        'твои': 'ваши',
        'тебя': 'вас',
        'тебе': 'вам',
        'тобой': 'вами',
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text

def get_xp_for_level(level):
    if level <= 1:
        return 0
    if level <= 19:
        n = level - 1
        return round(n * (30 + (n - 1) * 18.8888889 / 2))
    elif level <= 49:
        base = 3800
        n = level - 20
        add = round(n * (300 + (n - 1) * 26.89655 / 2)) if n > 0 else 0
        return base + add
    elif level <= 74:
        base = 3800 + 20700
        n = level - 50
        add = round(n * (800 + (n - 1) * 36.6667 / 2)) if n > 0 else 0
        return base + add
    else:
        base = 3800 + 20700 + 31000
        n = level - 75
        add = round(n * (700 + (n - 1) * 36.0 / 2)) if n > 0 else 0
        return base + add

def get_xp_for_training(level):
    if level <= 19:
        return 25
    elif level <= 49:
        return 45
    elif level <= 74:
        return 65
    else:
        return 95

def can_train_today(user):
    schedule = user.get('training_schedule', 'classic')
    if schedule == 'classic':
        return user.get('cycle_day', 1) not in [6, 7]
    else:
        last_training = user.get('last_training_date')
        if last_training:
            yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            return last_training != yesterday
        return True

def ensure_user(user_id):
    if user_id not in user_data:
        is_first_300 = len(user_data) < 300
        user_data[user_id] = {
            'name': '',
            'goal': 'tonus',
            'age_group': 'young',
            'is_athlete': False,
            'gender': 'unknown',
            'height': None,
            'weight': None,
            'bmi': None,
            'last_weight_date': None,
            'level': 1,
            'xp': 0,
            'trainings': 0,
            'extra_reps': 0,
            'extra_sets': 0,
            'run_distance': 1.0,
            'daily_trainings': 0,
            'daily_xp': 0,
            'last_xp_date': '',
            'cycle_day': 1,
            'training_schedule': 'classic',
            'free_until': (datetime.now() + timedelta(days=30)).isoformat() if is_first_300 else None,
            'free_level': 5 if not is_first_300 else None,
            'is_paid': False,
            'reminder_time': None,
            'reminder_enabled': False,
            'last_training_date': None,
            'ref_code': None,
            'referred_by': None,
            'referrals': 0,
            'paid_referrals': 0,
            'free_months_earned': 0,
            'free_months_used': 0,
            'last_free_month_date': None,
            'referred_users': [],
            'monthly_ref_count': 0,
            'monthly_ref_month': '',
            'monthly_sub_count': 0,
            'monthly_sub_month': '',
            'achievements': [],
            'has_virtual_ring': False,
            'has_physical_ring': False,
            'warmup_enabled': False,
            'warmup_time': '8:00'
        }
        save_data(user_data)
    return user_data[user_id]

def can_user_train(user):
    """Проверяет, может ли пользователь тренироваться (есть ли доступ)"""
    level = user.get('level', 1)
    free_until = user.get('free_until')
    free_level = user.get('free_level', 5)
    is_paid = user.get('is_paid', False)
    
    if is_paid:
        return True
    
    if free_until:
        try:
            if datetime.now() < datetime.fromisoformat(free_until):
                return True
        except:
            pass
        return False
    
    if free_level is not None:
        if level <= free_level:
            return True
        return False
    
    return False

def get_bmi_category(bmi, is_athlete=False):
    if is_athlete:
        return 'normal'
    if bmi is None:
        return 'normal'
    if bmi < 25:
        return 'normal'
    elif 25 <= bmi < 30:
        return 'overweight'
    else:
        return 'obese'

# ==================== РАЗМИНОЧНЫЕ УПРАЖНЕНИЯ ====================
WARMUP_EXERCISES = [
    {"name": "Наклоны головы вперёд-назад", "desc": "Медленно опусти подбородок к груди, затем подними голову назад, чтобы посмотреть в потолок. Плавно, без рывков.", "group": "neck"},
    {"name": "Повороты головы вправо-влево", "desc": "Медленно поверни голову вправо, задержись на 2 секунды, затем влево.", "group": "neck"},
    {"name": "Рывки руками", "desc": "Согни руки в локтях перед грудью. Резко отводи локти назад, сводя лопатки.", "group": "upper"},
    {"name": "Круговые движения руками", "desc": "Вытяни руки в стороны. Делай круги вперёд, затем назад.", "group": "upper"},
    {"name": "Пожимания плечами", "desc": "Поднимай плечи к ушам, задержись на 2 секунды, затем опускай.", "group": "upper"},
    {"name": "Махи руками вверх-вниз", "desc": "Поднимай прямые руки вверх через стороны, затем опускай вниз.", "group": "upper"},
    {"name": "Вращение кистями вперёд-назад", "desc": "Вытяни руки вперёд на уровне груди. Вращай кисти вперёд (к себе) и назад (от себя).", "group": "upper"},
    {"name": "Наклоны корпуса в стороны", "desc": "Стоя, руки на поясе. Наклоняйся влево, затем вправо.", "group": "core"},
    {"name": "Повороты корпуса стоя", "desc": "Руки на поясе. Поворачивай корпус влево и вправо, не двигая тазом.", "group": "core"},
    {"name": "Наклоны корпуса вперёд", "desc": "Стоя, руки опущены. Плавно наклоняйся вперёд, стараясь достать пальцами рук до колен или голеней.", "group": "core"},
    {"name": "Прогибы назад", "desc": "Руки на пояснице. Аккуратно прогнись назад, задержись на 2 секунды.", "group": "core"},
    {"name": "Вращение стопами стоя (с опорой)", "desc": "Держись за спинку стула или стену. Поочерёдно вращай стопу вправо и влево.", "group": "legs"},
    {"name": "Махи ногами вперёд-назад (держась за опору)", "desc": "Держись за спинку стула или стену. Махни прямой ногой вперёд, затем назад.", "group": "legs"},
    {"name": "Махи ногами в стороны (держась за опору)", "desc": "Держись за опору. Поднимай ногу в сторону и опускай.", "group": "legs"},
    {"name": "Подъёмы на носки", "desc": "Медленно поднимайся на носки, затем опускайся.", "group": "legs"},
    {"name": "Круговые движения голеностопом стоя", "desc": "Держись за опору. Делай круговые движения голеностопом вперёд и назад.", "group": "legs"},
    {"name": "Бег на месте", "desc": "Спокойный бег, невысоко поднимая ноги. (30–40 секунд)", "group": "cardio"},
    {"name": "Круговые движения тазом", "desc": "Стоя, руки на поясе. Вращай тазом по кругу в одну сторону, затем в другую. Плавно, без рывков.", "group": "core"},
    {"name": "Глубокое дыхание", "desc": "Вдох через нос, выдох через рот. (3–5 раз)", "group": "breath"},
    {"name": "Сведение и разведение лопаток", "desc": "Стоя, руки вдоль тела. Своди лопатки, задержись на 2 секунды, затем расслабь.", "group": "upper"}
]

RUNNING_WARMUP = [
    {"name": "Вращение стопами", "desc": "Держись за опору. Вращай стопами вперёд и назад."},
    {"name": "Махи ногами вперёд-назад", "desc": "Держись за опору. Махай прямой ногой вперёд и назад."},
    {"name": "Махи ногами в стороны", "desc": "Держись за опору. Поднимай ногу в сторону и опускай."},
    {"name": "Выпады без веса", "desc": "Делай выпады вперёд, чередуя ноги. Спина прямая."},
    {"name": "Подъёмы на носки", "desc": "Медленно поднимайся на носки, затем опускайся."},
    {"name": "Бег на месте", "desc": "Спокойный бег на месте, невысоко поднимая ноги. 30 секунд."}
]

def get_warmup_exercises(goal, is_running=False):
    if is_running:
        return RUNNING_WARMUP[:6]
    else:
        if goal == 'legs_glutes':
            priority_groups = ['legs', 'core']
            secondary_groups = ['upper']
        elif goal == 'upper_body':
            priority_groups = ['upper', 'core']
            secondary_groups = ['legs']
        elif goal == 'fat_burn':
            priority_groups = ['cardio', 'legs']
            secondary_groups = ['upper', 'core']
        else:
            priority_groups = ['upper', 'legs', 'core']
            secondary_groups = ['cardio', 'breath']
        selected = []
        for group in priority_groups:
            candidates = [ex for ex in WARMUP_EXERCISES if ex['group'] == group and ex not in selected]
            random.shuffle(candidates)
            selected.extend(candidates[:2])
            if len(selected) >= 6:
                break
        if len(selected) < 6:
            for group in secondary_groups:
                candidates = [ex for ex in WARMUP_EXERCISES if ex['group'] == group and ex not in selected]
                random.shuffle(candidates)
                needed = 6 - len(selected)
                selected.extend(candidates[:needed])
                if len(selected) >= 6:
                    break
        if len(selected) < 6:
            remaining = [ex for ex in WARMUP_EXERCISES if ex not in selected]
            random.shuffle(remaining)
            selected.extend(remaining[:6 - len(selected)])
        return selected[:6]

# ==================== ПРИВЕТСТВИЯ ====================
GREETINGS_YOUNG_MALE = [
    "Привет, атлет! Я — твой тренер в кармане. Готов доказать себе, на что способен? Без воды, без заумных слов — просто кайф и результат. Поехали!"
]
GREETINGS_ADULT_MALE = [
    "Привет! Я — ваш помощник для поддержания тонуса и бодрости. Подберу упражнения с учётом возраста, чтобы укрепить здоровье и не перегружать суставы. Начнём?"
]
GREETINGS_YOUNG_FEMALE = [
    "Привет, красавица! Я — твой персональный тренер. Помогу подтянуть тело, улучшить форму и чувствовать себя уверенно. Готова начать путь к лучшей версии себя?"
]
GREETINGS_ADULT_FEMALE = [
    "Привет! Я — ваш помощник в поддержании женского здоровья и тонуса. Упражнения подобраны так, чтобы укреплять тело, сохранять бодрость и хорошее настроение. Начнём?"
]

# ==================== МОТИВАЦИИ ====================
MOTIVATIONS_YOUNG_MALE = [
    "Сегодня ты сможешь больше, чем вчера! Докажи себе это!",
    "Каждая тренировка — это шаг к твоей лучшей версии. Начни прямо сейчас!",
    "Слабость уходит, когда ты начинаешь делать. Давай, включайся!",
    "Ты — воин. И сегодня ты это покажешь.",
    "Не жди чуда — создавай его сам."
]
MOTIVATIONS_ADULT_MALE = [
    "Здоровье — это главный капитал. Каждая тренировка укрепляет ваше тело.",
    "Регулярность важнее интенсивности. Вы на правильном пути.",
    "Даже небольшая активность даёт огромный плюс к самочувствию. Продолжайте!",
    "Вы заботитесь о себе — это достойно уважения.",
    "Каждое движение продлевает вашу активную жизнь."
]
MOTIVATIONS_YOUNG_FEMALE = [
    "Ты — огонь! Каждая тренировка делает тебя увереннее и сильнее.",
    "Сделай это для себя — результат не заставит ждать.",
    "Ты справишься! Твоё тело скажет тебе спасибо.",
    "Ты красива и сильна — и это видно.",
    "Ты заслуживаешь быть лучшей версией себя."
]
MOTIVATIONS_ADULT_FEMALE = [
    "Забота о себе — лучшее, что вы можете сделать. Вы молодец!",
    "Каждое движение — это вклад в ваше здоровье и энергию.",
    "Вы на правильном пути. Продолжайте радовать себя движением.",
    "Ваше тело — это ваш дом. Ухаживайте за ним с любовью.",
    "Вы пример для многих — продолжайте вдохновлять."
]
MOTIVATIONS_UNKNOWN = [
    "Отличная работа! Продолжайте в том же духе.",
    "Каждая тренировка приближает вас к цели.",
    "Вы делаете большое дело для своего здоровья.",
    "Вы заслуживаете уважения за вашу дисциплину.",
    "Продолжайте двигаться к своим целям!"
]

# ==================== ПОХВАЛА ====================
PRAISE_YOUNG = [
    "Ты сегодня просто огонь 🔥! Сделал всё чисто, без нытья. Так держать — я горжусь тобой!",
    "Красава! Ещё один день — ещё один шаг к твоей цели. Ты уже сильнее, чем вчера!",
    "Отлично! Ты не просто тренируешься — ты доказываешь себе, что можешь больше. Запомни это чувство!",
    "Ты справился! Это было круто. Теперь ты точно знаешь, что тело может больше, чем ты думал. Идём дальше?",
    "Ты сделал это! Пусть сегодня было непросто, но ты справился. Каждая такая победа — это кирпичик в твою уверенность. Продолжай в том же духе!",
    "Я горжусь тобой! Ты показал характер сегодня.",
    "Твоя дисциплина — это то, что отличает чемпионов. Продолжай!",
    "Ты не просто тренируешься — ты строишь себя. И это видно!",
    "Отличный темп! Сегодня ты был на высоте."
]
PRAISE_ADULT = [
    "Хорошая работа! Вы справились с нагрузкой. Так держать!",
    "Отличный результат! Вы показали, на что способны. Это достойно уважения.",
    "Вы молодец! Каждая тренировка укрепляет ваше тело и дух. Продолжайте!",
    "Благодарю вас за усилия! Ваш пример вдохновляет.",
    "Прекрасная работа! Вы заботитесь о себе — и это достойно уважения.",
    "Вы справились отлично! Пусть это станет вашей хорошей привычкой.",
    "Ваше упорство впечатляет. Продолжайте радовать себя движением.",
    "Отличная тренировка! Вы сегодня показали характер.",
    "Вы на правильном пути. Каждый шаг — это вклад в ваше здоровье.",
    "Вы сегодня сделали больше, чем вчера. Это и есть прогресс. Так держать!",
    "Ваша дисциплина — это то, что отличает сильных людей. Вы — один из них.",
    "Результат не заставит себя ждать, если продолжать в том же духе. Отличная работа!",
    "Вы не просто тренируетесь — вы заботитесь о себе. И это самое важное.",
    "Каждая тренировка — это инвестиция в ваше здоровье. Вы делаете правильный выбор."
]

# ==================== ШУТКИ ====================
JOKES_YOUNG = [
    "Ты только что сжёг примерно один пончик с корицей. Круто! Теперь можно съесть один и не корить себя. Но только один!))",
    "Знаешь, что мне нравится в тебе? Ты не ноешь. Ты просто делаешь. Это дорогого стоит.",
    "Мышцы как батарейки: без зарядки садятся. Ты сегодня подзарядился!",
    "Ты сжёг столько калорий, что можно смело съесть кусочек торта. Но я этого не говорил 🤫",
    "Если бы тренировки были игрой, ты бы уже прошёл уровень сложности \"Профи\"."
]
JOKES_ADULT = [
    "Отличная работа! Вы сегодня зарядили свой организм энергией на весь день.",
    "Знаете, что мне нравится в вас? Вы не ищете лёгких путей, вы просто делаете. Это дорогого стоит.",
    "Мышцы любят движение. Сегодня вы их порадовали!",
    "Вы сожгли калорий достаточно, чтобы позволить себе маленькое удовольствие. Только не злоупотребляйте!",
    "Каждая тренировка — это подарок вашему организму. Он вам обязательно скажет спасибо!"
]

# ==================== УНИВЕРСАЛЬНЫЕ ФРАЗЫ ====================
UNIVERSAL_YOUNG = [
    "Твоё тело — это самый важный проект в твоей жизни. Вкладывай в него время!",
    "Никто не станет сильным, просто думая об этом. Начинай делать.",
    "Если можешь сделать сегодня — делай. Не откладывай на завтра то, что можно сделать сейчас.",
    "Прогресс — это не когда ты прыгнул выше головы. Прогресс — это когда ты встал и пошёл, даже когда хотелось лежать.",
    "Я здесь для того, чтобы заменить тебе тренера и быть твоим напоминанием: ты можешь больше.",
    "Каждая тренировка приближает тебя к лучшей версии себя."
]
UNIVERSAL_ADULT = [
    "Ваше тело — это главный проект в вашей жизни. Вкладывайте в него время и внимание.",
    "Никто не станет сильным, просто думая об этом. Начинайте делать — по чуть-чуть, но каждый день.",
    "Если можете сделать сегодня — делайте. Откладывая, вы отдаляете себя от результата.",
    "Прогресс — это не когда вы сделали всё идеально. Прогресс — это когда вы встали и пошли, даже когда хотелось лежать.",
    "Я здесь, чтобы поддержать вас и напомнить: вы можете больше, чем думаете.",
    "Каждая тренировка — это шаг к вашему здоровью и долголетию."
]

# ==================== ОСНОВНЫЕ УПРАЖНЕНИЯ ====================
EXERCISES = [
    {"name": "Приседания", "sets": 3, "reps": 15, "desc": "Ноги на ширине плеч, спина прямая, таз отводим назад, опускаемся до параллели бёдер с полом.", "group": "legs", "jumping": False},
    {"name": "Отжимания", "sets": 3, "reps": 12, "desc": "Упор лёжа на прямых руках, руки на ширине плеч. Опускаем грудь до угла 90° в локтях.", "group": "upper", "jumping": False},
    {"name": "Выпады", "sets": 3, "reps": 12, "desc": "Делаем шаг назад одной ногой, опускаем колено почти до пола. Корпус вертикально.", "group": "legs", "jumping": False},
    {"name": "Планка", "sets": 3, "reps": 30, "desc": "Стоим ровно на локтях и носках, корпус прямая линия. Держим заданное время в секундах.", "group": "core", "jumping": False},
    {"name": "Подъём ног лёжа", "sets": 3, "reps": 15, "desc": "Лёжа на спине, поднимаем прямые ноги до угла 90°, опускаем, не касаясь пола.", "group": "core", "jumping": False},
    {"name": "Скручивания", "sets": 3, "reps": 20, "desc": "Лёжа на спине, ноги согнуты, поднимаем корпус до лопаток, поясница прижата.", "group": "core", "jumping": False},
    {"name": "Бёрпи", "sets": 3, "reps": 10, "desc": "Присед → упор лёжа → отжимание → прыжок вверх с хлопком.", "group": "cardio", "jumping": True},
    {"name": "Альпинист", "sets": 3, "reps": 20, "desc": "Упор лёжа, поочерёдно подтягиваем колени к груди в быстром темпе.", "group": "cardio", "jumping": True},
    {"name": "Ягодичный мостик", "sets": 3, "reps": 15, "desc": "Лёжа на спине, ноги согнуты, стопы на полу. Поднимаем таз вверх, сжимая ягодицы.", "group": "legs", "jumping": False},
    {"name": "Тяга к поясу (с рюкзаком/бутылками)", "sets": 3, "reps": 12, "desc": "Наклоняем корпус до параллели с полом, тянем вес к груди, сводя лопатки.", "group": "upper", "jumping": False}
]

LOW_IMPACT_EXERCISES = {
    "Бёрпи": "Шагающее бёрпи",
    "Альпинист": "Альпинист шагом"
}
LOW_IMPACT_DESC = {
    "Бёрпи": "Из упора лёжа поочерёдно шагайте ногами к рукам и вставайте без прыжка.",
    "Альпинист": "Поочерёдно подтягивайте колени к груди в медленном темпе, без прыжков."
}

STRETCHING = [
    {"name": "Наклон к ногам сидя", "desc": "Сядь на пол, ноги выпрями вперёд. На выдохе медленно наклонись вперёд, стараясь достать руками до стоп. Тяни заднюю поверхность бедра и поясницу. Задержись на 15–20 секунд."},
    {"name": "Бабочка", "desc": "Сядь на пол, согни ноги в коленях и соедини стопы вместе. Руками мягко надави на колени, чтобы они опустились ближе к полу. Тяни внутреннюю поверхность бедра. Держи 20–30 секунд."},
    {"name": "Растяжка плеч и спины (Замок)", "desc": "Встань прямо. Заведи одну руку за спину снизу, а вторую — сверху. Постарайся соединить пальцы в замок. Тяни плечи, руки и спину. Держи 15–20 секунд на каждую руку."},
    {"name": "Растяжка квадрицепса (передняя часть бедра)", "desc": "Встань прямо, опираясь одной рукой на стену. Согни одну ногу в колене и возьми рукой за стопу, подтягивая пятку к ягодице. Тяни переднюю часть бедра. Держи 20–25 секунд на каждую ногу."},
    {"name": "Растяжка икр", "desc": "Встань лицом к стене, упрись руками в стену. Сделай шаг назад одной ногой, прижимая пятку к полу. Тяни икроножные мышцы (задняя поверхность голени). Держи 20–30 секунд на каждую ногу."},
    {"name": "Растяжка задней поверхности плеча и предплечий", "desc": "Подними одну руку вверх, согни её в локте и опусти ладонь за спину. Другой рукой мягко надави на локоть, усиливая растяжение. Тяни заднюю поверхность плеча и предплечья. Держи 20 секунд, поменяй руку."}
]

# ==================== ПОЗДРАВЛЕНИЯ ЗА УРОВНИ ====================
LEVEL_CONGRATS_YOUNG = {
    2: "Ты сделал первый шаг. Это самый важный уровень. Запомни это чувство — оно приведёт тебя к вершине. Поехали!",
    3: "Ты уже не просто смотришь — ты пробуешь. Открывай новые упражнения, экспериментируй. Ты — исследователь своего тела!",
    4: "Поздравляю! Ты вышел на тропу силы. Каждая тренировка — удар. Не сбавляй обороты, боец!",
    5: "Теперь ты не просто занимаешься — ты тренируешься как профи. Форма становится лучше, а ты — сильнее. Так держать!",
    6: "Ты достиг первого рубежа! Отныне ты — Новичок с опытом. Твоё тело и дух прошли первую инициацию. Поздравляю!",
    7: "Арена ждёт! Ты готов к любым испытаниям. Твоя выносливость растёт, а мышцы становятся сталью. Продолжай биться!",
    8: "Ты не просто выполняешь план — ты создаёшь свои комплексы. Ты — архитектор своего тела. Честь и хвала!",
    9: "Твоё имя появилось в рейтинге. Ты — пример для других. Не останавливайся, герой, впереди ещё много подвигов!",
    10: "Ты достиг двойного рубежа! Ты — Боец! Ты получаешь доступ к эксклюзивным челленджам. Докажи, что ты достоин этого звания!",
    15: "Ты достиг серьёзной высоты. Ты — Боец. Ты уже не новичок, ты — опытный боец. Продолжай в том же духе!",
    20: "ТЫ ПРОШЁЛ ПЕРВЫЙ РУБЕЖ! Ты — Хранитель. Ты получаешь доступ в Закрытый клуб FITBRO. Добро пожаловать в элиту! Дальше — больше!",
    50: "Ты достиг 50 уровня! Это серьёзный рубеж. Ты получаешь именной сертификат, виртуальный перстень и твоё имя навсегда высечено на Стене Легенд. Ты — часть истории FITBRO. Поздравляю, Ветеран!",
    75: "75 уровень! Ты уже почти у вершины. Твоя сила и дисциплина достойны уважения. Ещё немного — и ты войдёшь в историю.",
    99: "99 уровень! Ты стоишь на пороге бессмертия. Остался один шаг до того, чтобы стать Хранителем Вселенной. Сделай его!",
    100: "ТЫ ДОСТИГ АБСОЛЮТНОЙ ВЕРШИНЫ! Ты — Легенда FITBRO. Ты прошёл путь от новичка до легенды. Ты получаешь Вечный статус, именной перстень и личное видео-поздравление от создателя. Ты навсегда вписал своё имя в историю. Поздравляю, герой!"
}

LEVEL_CONGRATS_ADULT = {
    2: "Ты сделал первый шаг. Это самый важный уровень. Запомни это чувство — оно приведёт тебя к вершине. Поехали!",
    3: "Ты уже не просто смотришь — ты пробуешь. Открывай новые упражнения, экспериментируй. Ты — исследователь своего тела!",
    4: "Поздравляю! Ты вышел на тропу силы. Каждая тренировка — удар. Не сбавляй обороты, боец!",
    5: "Теперь ты не просто занимаешься — ты тренируешься как профи. Форма становится лучше, а ты — сильнее. Так держать!",
    6: "Ты достиг первого рубежа! Отныне ты — Новичок с опытом. Твоё тело и дух прошли первую инициацию. Поздравляю!",
    7: "Арена ждёт! Ты готов к любым испытаниям. Твоя выносливость растёт, а мышцы становятся сталью. Продолжай биться!",
    8: "Ты не просто выполняешь план — ты создаёшь свои комплексы. Ты — архитектор своего тела. Честь и хвала!",
    9: "Твоё имя появилось в рейтинге. Ты — пример для других. Не останавливайся, герой, впереди ещё много подвигов!",
    10: "Ты достиг двойного рубежа! Ты — Боец! Ты получаешь доступ к эксклюзивным челленджам. Докажи, что ты достоин этого звания!",
    15: "Ты достиг серьёзной высоты. Ты — Боец. Ты уже не новичок, ты — опытный боец. Продолжай в том же духе!",
    20: "ТЫ ПРОШЁЛ ПЕРВЫЙ РУБЕЖ! Ты — Хранитель. Ты получаешь доступ в Закрытый клуб FITBRO. Добро пожаловать в элиту! Дальше — больше!",
    50: "Ты достиг 50 уровня! Это серьёзный рубеж. Ты получаешь именной сертификат, виртуальный перстень и твоё имя навсегда высечено на Стене Легенд. Ты — часть истории FITBRO. Поздравляю, Ветеран!",
    75: "75 уровень! Ты уже почти у вершины.Твоя сила и дисциплина достойны уважения. Ещё немного — и ты войдёшь в историю.",
    99: "99 уровень! Ты стоишь на пороге бессмертия. Остался один шаг до того, чтобы стать Хранителем Вселенной. Сделай его!",
    100: "ТЫ ДОСТИГ АБСОЛЮТНОЙ ВЕРШИНЫ! Ты — Легенда FITBRO. Ты прошёл путь от новичка до легенды. Ты получаешь Вечный статус, именной перстень и личное видео-поздравление от создателя. Ты навсегда вписал своё имя в историю. Поздравляю, герой!"
}

LEVEL_TITLES = {
    1: "Новичок", 2: "Новичок", 3: "Новичок", 4: "Новичок",
    5: "Исследователь", 6: "Исследователь", 7: "Исследователь", 8: "Исследователь", 9: "Исследователь",
    10: "Боец", 11: "Боец", 12: "Боец", 13: "Боец", 14: "Боец", 15: "Боец", 16: "Боец", 17: "Боец", 18: "Боец", 19: "Боец",
    20: "Атлет", 21: "Атлет", 22: "Атлет", 23: "Атлет", 24: "Атлет", 25: "Атлет", 26: "Атлет", 27: "Атлет", 28: "Атлет", 29: "Атлет",
    30: "Атлет", 31: "Атлет", 32: "Атлет", 33: "Атлет", 34: "Атлет", 35: "Атлет", 36: "Атлет", 37: "Атлет", 38: "Атлет", 39: "Атлет",
    40: "Атлет", 41: "Атлет", 42: "Атлет", 43: "Атлет", 44: "Атлет", 45: "Атлет", 46: "Атлет", 47: "Атлет", 48: "Атлет", 49: "Атлет",
    50: "Ветеран", 51: "Ветеран", 52: "Ветеран", 53: "Ветеран", 54: "Ветеран", 55: "Ветеран", 56: "Ветеран", 57: "Ветеран", 58: "Ветеран", 59: "Ветеран",
    60: "Ветеран", 61: "Ветеран", 62: "Ветеран", 63: "Ветеран", 64: "Ветеран", 65: "Ветеран", 66: "Ветеран", 67: "Ветеран", 68: "Ветеран", 69: "Ветеран",
    70: "Ветеран", 71: "Ветеран", 72: "Ветеран", 73: "Ветеран", 74: "Ветеран",
    75: "Мастер", 76: "Мастер", 77: "Мастер", 78: "Мастер", 79: "Мастер", 80: "Мастер", 81: "Мастер", 82: "Мастер", 83: "Мастер", 84: "Мастер",
    85: "Мастер", 86: "Мастер", 87: "Мастер", 88: "Мастер", 89: "Мастер", 90: "Мастер", 91: "Мастер", 92: "Мастер", 93: "Мастер", 94: "Мастер",
    95: "Мастер", 96: "Мастер", 97: "Мастер", 98: "Мастер", 99: "Мастер",
    100: "Легенда FITBRO"
}

CONGRATS_TEMPLATES_YOUNG = [
    "Поздравляю с новым уровнем! Ты теперь **{title}**. Сила растёт с каждым днём. Так держать!",
    "Уровень прокачан! Ты теперь **{title}**! Каждая тренировка делает тебя ближе к абсолюту. Продолжай в том же духе!",
    "Отличный прогресс! Ты достиг **{title}** и продолжаешь двигаться вперёд. Твой путь — пример для других. Горжусь тобой!",
    "Новый уровень — новая сила! Ты — **{title}**. Ты уже не тот, кем был в начале пути. Впереди ещё много побед. Вперёд!"
]

CONGRATS_TEMPLATES_ADULT = [
    "Поздравляю с новым уровнем! Ты теперь **{title}**. Сила растёт с каждым днём. Так держать!",
    "Уровень прокачан! Ты теперь **{title}**! Каждая тренировка делает тебя ближе к абсолюту. Продолжай в том же духе!",
    "Отличный прогресс! Ты достиг **{title}** и продолжаешь двигаться вперёд. Твой путь — пример для других. Горжусь тобой!",
    "Новый уровень — новая сила! Ты — **{title}**. Ты уже не тот, кем был в начале пути. Впереди ещё много побед. Вперёд!"
]

# ==================== АЧИВКИ ====================
ACHIEVEMENTS = {
    'first_workout': {'name': 'Первый шаг', 'desc': 'Выполни первую тренировку', 'xp': 10},
    '10_workouts': {'name': 'Начинающий', 'desc': 'Выполни 10 тренировок', 'xp': 25},
    '25_workouts': {'name': 'Постоянный', 'desc': 'Выполни 25 тренировок', 'xp': 50},
    '50_workouts': {'name': 'Преданный', 'desc': 'Выполни 50 тренировок', 'xp': 75},
    '100_workouts': {'name': 'Ветеран', 'desc': 'Выполни 100 тренировок', 'xp': 100},
    '200_workouts': {'name': 'Легенда', 'desc': 'Выполни 200 тренировок', 'xp': 200},
    '300_workouts': {'name': 'Железный', 'desc': 'Выполни 300 тренировок', 'xp': 200},
    '400_workouts': {'name': 'Неутомимый', 'desc': 'Выполни 400 тренировок', 'xp': 200},
    '500_workouts': {'name': 'Бессмертный', 'desc': 'Выполни 500 тренировок', 'xp': 250},
    '100_xp': {'name': 'Первые звёзды', 'desc': 'Набери 100 XP', 'xp': 10},
    '500_xp': {'name': 'Искатель', 'desc': 'Набери 500 XP', 'xp': 25},
    '1000_xp': {'name': 'Мастер', 'desc': 'Набери 1000 XP', 'xp': 50},
    '5000_xp': {'name': 'Герой', 'desc': 'Набери 5000 XP', 'xp': 100},
    '10000_xp': {'name': 'Атлет', 'desc': 'Набери 10000 XP', 'xp': 150},
    '50000_xp': {'name': 'Мастер силы', 'desc': 'Набери 50000 XP', 'xp': 200},
    'level_5': {'name': 'Прорыв', 'desc': 'Достигни 5 уровня', 'xp': 25},
    'level_10': {'name': 'Звезда', 'desc': 'Достигни 10 уровня', 'xp': 50},
    'level_20': {'name': 'Боец', 'desc': 'Достигни 20 уровня', 'xp': 75},
    'level_50': {'name': 'Чемпион', 'desc': 'Достигни 50 уровня', 'xp': 100},
    'level_100': {'name': 'Абсолют FITBRO', 'desc': 'Достигни 100 уровня', 'xp': 500},
    '7_days_streak': {'name': 'Железная воля', 'desc': 'Тренируйся 7 дней подряд', 'xp': 50},
    '30_days_active': {'name': 'Месяц в игре', 'desc': 'Будь активен 30 дней', 'xp': 100},
    '3_paid_refs': {'name': 'Вдохновитель', 'desc': 'Приведи 3 друзей с подпиской', 'xp': 200},
    '10_paid_refs': {'name': 'Миссионер', 'desc': 'Приведи 10 друзей с подпиской', 'xp': 500},
    '20_paid_refs': {'name': 'Лидер', 'desc': 'Приведи 20 друзей с подпиской', 'xp': 1000},
    '50_paid_refs': {'name': 'Наставник', 'desc': 'Приведи 50 друзей с подпиской', 'xp': 2000}
}

def check_achievements(user_id, user):
    unlocked = []
    achievements = user.get('achievements', [])
    trainings = user.get('trainings', 0)
    xp = user.get('xp', 0)
    level = user.get('level', 1)
    paid_refs = user.get('paid_referrals', 0)

    if trainings >= 1 and 'first_workout' not in achievements:
        achievements.append('first_workout')
        unlocked.append('first_workout')
    if trainings >= 10 and '10_workouts' not in achievements:
        achievements.append('10_workouts')
        unlocked.append('10_workouts')
    if trainings >= 25 and '25_workouts' not in achievements:
        achievements.append('25_workouts')
        unlocked.append('25_workouts')
    if trainings >= 50 and '50_workouts' not in achievements:
        achievements.append('50_workouts')
        unlocked.append('50_workouts')
    if trainings >= 100 and '100_workouts' not in achievements:
        achievements.append('100_workouts')
        unlocked.append('100_workouts')
    if trainings >= 200 and '200_workouts' not in achievements:
        achievements.append('200_workouts')
        unlocked.append('200_workouts')
    if trainings >= 300 and '300_workouts' not in achievements:
        achievements.append('300_workouts')
        unlocked.append('300_workouts')
    if trainings >= 400 and '400_workouts' not in achievements:
        achievements.append('400_workouts')
        unlocked.append('400_workouts')
    if trainings >= 500 and '500_workouts' not in achievements:
        achievements.append('500_workouts')
        unlocked.append('500_workouts')

    if xp >= 100 and '100_xp' not in achievements:
        achievements.append('100_xp')
        unlocked.append('100_xp')
    if xp >= 500 and '500_xp' not in achievements:
        achievements.append('500_xp')
        unlocked.append('500_xp')
    if xp >= 1000 and '1000_xp' not in achievements:
        achievements.append('1000_xp')
        unlocked.append('1000_xp')
    if xp >= 5000 and '5000_xp' not in achievements:
        achievements.append('5000_xp')
        unlocked.append('5000_xp')
    if xp >= 10000 and '10000_xp' not in achievements:
        achievements.append('10000_xp')
        unlocked.append('10000_xp')
    if xp >= 50000 and '50000_xp' not in achievements:
        achievements.append('50000_xp')
        unlocked.append('50000_xp')

    if level >= 5 and 'level_5' not in achievements:
        achievements.append('level_5')
        unlocked.append('level_5')
    if level >= 10 and 'level_10' not in achievements:
        achievements.append('level_10')
        unlocked.append('level_10')
    if level >= 20 and 'level_20' not in achievements:
        achievements.append('level_20')
        unlocked.append('level_20')
    if level >= 50 and 'level_50' not in achievements:
        achievements.append('level_50')
        unlocked.append('level_50')
    if level >= 100 and 'level_100' not in achievements:
        achievements.append('level_100')
        unlocked.append('level_100')

    if paid_refs >= 3 and '3_paid_refs' not in achievements:
        achievements.append('3_paid_refs')
        unlocked.append('3_paid_refs')
    if paid_refs >= 10 and '10_paid_refs' not in achievements:
        achievements.append('10_paid_refs')
        unlocked.append('10_paid_refs')
    if paid_refs >= 20 and '20_paid_refs' not in achievements:
        achievements.append('20_paid_refs')
        unlocked.append('20_paid_refs')
    if paid_refs >= 50 and '50_paid_refs' not in achievements:
        achievements.append('50_paid_refs')
        unlocked.append('50_paid_refs')

    if unlocked:
        user['achievements'] = achievements
        save_data(user_data)
    return unlocked

# ==================== КЛАВИАТУРЫ ====================
def get_main_keyboard():
    keyboard = [
        [KeyboardButton("🏋️ Тренировка"), KeyboardButton("🏃‍♂️ Пробежка")],
        [KeyboardButton("📊 Статистика"), KeyboardButton("🎮 Мой уровень")],
        [KeyboardButton("⚙️ Настроить нагрузку"), KeyboardButton("👑 Элита")],
        [KeyboardButton("🔗 Приведи друга"), KeyboardButton("🏅 Мои достижения")],
        [KeyboardButton("📤 Поделиться"), KeyboardButton("📢 Наш канал")],
        [KeyboardButton("ℹ️ Помощь")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_settings_keyboard():
    return ReplyKeyboardMarkup([
        ["➕ Добавить повторения", "➕ Добавить подходы"],
        ["➖ Уменьшить повторения", "➖ Уменьшить подходы"],
        ["➕ Увеличить дистанцию", "➖ Уменьшить дистанцию"],
        ["🕐 Напоминания", "👤 Изменить возраст"],
        ["📅 Режим тренировок"],
        ["⏰ Утренняя зарядка"],
        ["🔙 Назад в меню"]
    ], resize_keyboard=True)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    
    ref_code = None
    if context.args and context.args[0].startswith('ref_'):
        ref_code = context.args[0][4:]
        context.user_data['pending_ref'] = ref_code
    
    ensure_user(user_id)
    
    if context.user_data.get('pending_ref'):
        ref_code = context.user_data.pop('pending_ref')
        for uid, data in user_data.items():
            if data.get('ref_code') == ref_code:
                if not user_data[user_id].get('referred_by'):
                    user_data[user_id]['referred_by'] = uid
                    user_data[uid]['referrals'] = user_data[uid].get('referrals', 0) + 1
                    save_data(user_data)
                break
    
    name = user_data[user_id].get('name', '')
    if not name:
        await update.message.reply_text(
            random.choice([
                "Привет, атлет! Я — твой тренер в кармане. Как мне тебя называть? (Напиши своё имя)",
                "Привет, победитель! Я — твой личный тренер в кармане. Как мне тебя называть? (Напиши своё имя)",
                "Привет! Я — твой тренер в кармане. Готов начать? Как мне тебя называть? (Напиши своё имя)"
            ]),
            reply_markup=ReplyKeyboardMarkup([["Отмена"]], resize_keyboard=True)
        )
        return NAME
    else:
        if user_data[user_id].get('has_virtual_ring', False):
            await update.message.reply_text(
                f"С возвращением, {name}! 💍\n"
                "Ты — обладатель электронного перстня.\n"
                "Ты — часть элиты FITBRO!\n"
                "Выбери действие:",
                reply_markup=get_main_keyboard()
            )
        else:
            await update.message.reply_text(
                f"С возвращением, {name}! Выбери действие:",
                reply_markup=get_main_keyboard()
            )
        return ConversationHandler.END

async def set_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text
    if text == "Отмена":
        await update.message.reply_text("Хорошо, давай начнём заново. Напиши /start, когда будешь готов.", reply_markup=get_main_keyboard())
        return ConversationHandler.END
    user_data[user_id]['name'] = text
    user_data[user_id]['ref_code'] = str(user_id)
    save_data(user_data)
    await update.message.reply_text(
        "Отлично! Теперь скажи, какая у тебя главная цель?",
        reply_markup=ReplyKeyboardMarkup([
            ["🔥 Сжечь жир"], ["💪 Накачаться"], ["🍑 Ягодицы и ноги"], ["🏋️ Верх тела"], ["🧘 Общий тонус"]
        ], resize_keyboard=True)
    )
    return ASK_GOAL

async def set_goal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    goal_map = {
        "🔥 Сжечь жир": "fat_burn",
        "💪 Накачаться": "muscle_gain",
        "🍑 Ягодицы и ноги": "legs_glutes",
        "🏋️ Верх тела": "upper_body",
        "🧘 Общий тонус": "tonus"
    }
    user_data[user_id]['goal'] = goal_map.get(update.message.text, "tonus")
    save_data(user_data)
    await update.message.reply_text("Отлично! Теперь скажи, сколько тебе лет?", reply_markup=ReplyKeyboardMarkup([["До 40 лет"], ["40+ лет"]], resize_keyboard=True))
    return ASK_AGE

async def set_age(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text
    user_data[user_id]['age_group'] = 'young' if "До 40" in text else 'adult'
    save_data(user_data)
    await update.message.reply_text("Вы профессиональный спортсмен или активно занимаетесь спортом?", reply_markup=ReplyKeyboardMarkup([["Да"], ["Нет"]], resize_keyboard=True))
    return ASK_ATHLETE

async def set_athlete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    user_data[user_id]['is_athlete'] = update.message.text == "Да"
    save_data(user_data)
    await update.message.reply_text("И последнее, чтобы я обращался к тебе правильно, скажи, кто ты?", reply_markup=ReplyKeyboardMarkup([["👦 Парень"], ["👧 Девушка"]], resize_keyboard=True))
    return ASK_GENDER

async def set_gender(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text
    if "Парень" in text:
        user_data[user_id]['gender'] = 'male'
    elif "Девушка" in text:
        user_data[user_id]['gender'] = 'female'
    else:
        user_data[user_id]['gender'] = 'unknown'
    save_data(user_data)
    await update.message.reply_text("Укажи свой рост (в см). Это поможет мне подбирать безопасную нагрузку.", reply_markup=ReplyKeyboardMarkup([["Пропустить"]], resize_keyboard=True))
    return ASK_HEIGHT

async def set_height(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text
    if text == "Пропустить":
        user_data[user_id]['height'] = None
    else:
        try:
            user_data[user_id]['height'] = float(text.replace(',', '.'))
        except:
            await update.message.reply_text("Введите рост числом (например, 175). Попробуйте ещё раз.")
            return ASK_HEIGHT
    save_data(user_data)
    await update.message.reply_text("Укажи свой вес (в кг). Это обязательно для подбора нагрузки.", reply_markup=ReplyKeyboardMarkup([["Пропустить (не рекомендуется)"]], resize_keyboard=True))
    return ASK_WEIGHT

async def set_weight(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text
    if text == "Пропустить (не рекомендуется)":
        user_data[user_id]['weight'] = None
        user_data[user_id]['bmi'] = None
    else:
        try:
            weight = float(text.replace(',', '.'))
            user_data[user_id]['weight'] = weight
            height = user_data[user_id].get('height')
            if height and height > 0:
                user_data[user_id]['bmi'] = round(weight / ((height / 100) ** 2), 1)
            else:
                user_data[user_id]['bmi'] = None
            user_data[user_id]['last_weight_date'] = datetime.now().isoformat()
        except:
            await update.message.reply_text("Введите вес числом (например, 75.5). Попробуйте ещё раз.")
            return ASK_WEIGHT
    save_data(user_data)
    age = user_data[user_id].get('age_group', 'young')
    gender = user_data[user_id].get('gender', 'unknown')
    if gender == 'male' and age == 'young':
        greeting = random.choice(GREETINGS_YOUNG_MALE)
    elif gender == 'male' and age == 'adult':
        greeting = random.choice(GREETINGS_ADULT_MALE)
    elif gender == 'female' and age == 'young':
        greeting = random.choice(GREETINGS_YOUNG_FEMALE)
    elif gender == 'female' and age == 'adult':
        greeting = random.choice(GREETINGS_ADULT_FEMALE)
    else:
        greeting = "Привет! Я — ваш тренер в кармане. Буду подбирать упражнения, которые подходят именно вам. Готовы начать?"
    
    is_first_300 = len(user_data) <= 300
    if is_first_300:
        welcome_text = (
            f"{greeting}\n\n"
            "Добро пожаловать в FITBRO!\n"
            "Ты в числе первых 300 пользователей!\n"
            "Ты получаешь 30 дней бесплатного доступа. С 31-го дня подписка будет стоить 399 ₽/мес.\n\n"
            "Что тебя ждёт:\n"
            "🏅 100 уровней — расти от новичка до легенды.\n"
            "🎁 Ачивки (достижения за тренировки) — открывай новые награды, получай бонусные XP.\n"
            "💍 Электронный перстень за 50 уровень, а на 100 уровне — настоящий перстень!\n"
            "🔒 Доступ в закрытый Telegram-канал на 20 уровне.\n"
            "📊 Полная статистика — видишь свой прогресс за неделю и месяц.\n\n"
            "Наслаждайся ботом 30 дней, а потом реши — остаться с нами и продолжать путь к лучшей версии себя."
        )
    else:
        welcome_text = (
            f"{greeting}\n\n"
            "Добро пожаловать в FITBRO!\n"
            "Ты получаешь бесплатный доступ до 5 уровня включительно, чтобы попробовать бота.\n\n"
            "Что тебя ждёт:\n"
            "🏅 100 уровней — расти от новичка до легенды.\n"
            "🎁 Ачивки (достижения за тренировки) — открывай новые награды, получай бонусные XP.\n"
            "💍 Электронный перстень за 50 уровень, а на 100 уровне — настоящий перстень!\n"
            "🔒 Доступ в закрытый Telegram-канал на 20 уровне.\n"
            "📊 Полная статистика — видишь свой прогресс за неделю и месяц.\n\n"
            "После 5 уровня ты сможешь оформить подписку за 399 ₽/мес и продолжить свой путь.\n"
            "Никаких скрытых платежей, только уважение и результат."
        )
    await update.message.reply_text(welcome_text, reply_markup=get_main_keyboard())
    return ConversationHandler.END

async def change_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    ensure_user(user_id)
    await update.message.reply_text("Введи новое имя, которое хочешь использовать:", reply_markup=ReplyKeyboardMarkup([["Отмена"]], resize_keyboard=True))
    return CHANGE_NAME

async def set_new_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = update.message.text
    if text == "Отмена":
        await update.message.reply_text("Отмена. Имя осталось прежним.", reply_markup=get_main_keyboard())
        return ConversationHandler.END
    if user_id in user_data:
        user_data[user_id]['name'] = text
        save_data(user_data)
        await update.message.reply_text(f"✅ Имя изменено на «{text}»!", reply_markup=get_main_keyboard())
    else:
        await update.message.reply_text("Ошибка: пользователь не найден.")
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Хорошо, давай начнём заново. Напиши /start")
    return ConversationHandler.END

async def unknown_command(update:
Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "😊 Я пока не умею отвечать на такие сообщения. Пожалуйста, используй кнопки меню — они всегда под рукой!",
        reply_markup=get_main_keyboard()
    )

async def send_level_congrats(update: Update, user, level):
    age = user.get('age_group', 'young')
    gender = user.get('gender', 'unknown')
    
    if age == 'young':
        congrats_map = LEVEL_CONGRATS_YOUNG
        templates = CONGRATS_TEMPLATES_YOUNG
    else:
        congrats_map = LEVEL_CONGRATS_ADULT
        templates = CONGRATS_TEMPLATES_ADULT

    if level in congrats_map:
        text = congrats_map[level]
    else:
        title = LEVEL_TITLES.get(level, "атлет")
        template = random.choice(templates)
        text = template.format(title=title)

    if age == 'adult':
        text = make_respectful(text)

    if level == 50 and not user.get('has_virtual_ring', False):
        user['has_virtual_ring'] = True
        save_data(user_data)
        
        if age == 'young':
            ring_text = (
                "💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍\n"
                "🔥 ПОЗДРАВЛЯЮ! ТЫ ДОСТИГ 50 УРОВНЯ! 🔥\n"
                "💍 Ты получаешь электронный перстень!\n"
                "💍 Он будет гореть в твоём профиле как символ силы.\n"
                "💍 Ты — часть элиты FITBRO! 💪\n"
                "💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍"
            )
        else:
            ring_text = (
                "💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍\n"
                "🔥 ПОЗДРАВЛЯЮ! ВЫ ДОСТИГЛИ 50 УРОВНЯ! 🔥\n"
                "💍 Вы получаете электронный перстень!\n"
                "💍 Он будет отображаться в вашем профиле как символ силы и уважения.\n"
                "💍 Вы — часть элиты FITBRO! Мы гордимся вами!\n"
                "💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍💍"
            )
        await update.message.reply_text(ring_text)

    await update.message.reply_text(f"🎉 {text}")

def get_weekly_progress(user):
    trainings = user.get('trainings', 0)
    last_week = 0
    if 'weekly_trainings' in user:
        last_week = user['weekly_trainings']
    return trainings - last_week

async def handle_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    user = ensure_user(user_id)
    text = update.message.text
    goal = user.get('goal', 'tonus')
    gender = user.get('gender', 'unknown')
    age = user.get('age_group', 'young')
    is_athlete = user.get('is_athlete', False)
    bmi_category = get_bmi_category(user.get('bmi'), is_athlete)
    free_until = user.get('free_until')
    is_free = free_until and datetime.now() < datetime.fromisoformat(free_until)
    is_paid = user.get('is_paid', False)

    if context.user_data.get('expecting_age_change'):
        if text == "До 40 лет":
            user['age_group'] = 'young'
            save_data(user_data)
            await update.message.reply_text("✅ Возраст обновлён: до 40 лет.", reply_markup=get_main_keyboard())
        elif text == "40+ лет":
            user['age_group'] = 'adult'
            save_data(user_data)
            await update.message.reply_text("✅ Возраст обновлён: 40+ лет.", reply_markup=get_main_keyboard())
        elif text == "🔙 Назад в настройки":
            await update.message.reply_text("⚙️ Настройки:", reply_markup=get_settings_keyboard())
        else:
            await update.message.reply_text("Пожалуйста, выбери возраст с помощью копок.")
        context.user_data.pop('expecting_age_change', None)
        return

    if context.user_data.get('expecting_reminder_change'):
        if text == "✅ Включить напоминания":
            user['reminder_enabled'] = True
            save_data(user_data)
            await update.message.reply_text("✅ Напоминания включены!", reply_markup=get_main_keyboard())
        elif text == "❌ Выключить напоминания":
            user['reminder_enabled'] = False
            save_data(user_data)
            awaitupdate.message.reply_text("❌ Напоминания выключены.", reply_markup=get_main_keyboard())
        elif text == "🌅 Утро (8:00)":
            user['reminder_time'] = 'morning'
            save_data(user_data)
            await update.message.reply_text("✅ Время напоминания: утро (8:00)", reply_markup=get_main_keyboard())
        elif text == "☀️ День (13:00)":
            user['reminder_time'] = 'afternoon'
            save_data(user_data)
            await update.message.reply_text("✅ Время напоминания: день (13:00)", reply_markup=get_main_keyboard())
        elif text == "🌆 Вечер (18:00)":
            user['reminder_time'] = 'evening'
            save_data(user_data)
            await update.message.reply_text("✅ Время напоминания: вечер (18:00)", reply_markup=get_main_keyboard())
        elif text == "🔙 Назад в настройки":
            await update.message.reply_text("⚙️ Настройки:", reply_markup=get_settings_keyboard())
        else:
            await update.message.reply_text("Пожалуйста, выбери действие с помощью кнопок.")
        context.user_data.pop('expecting_reminder_change', None)
        return

    if context.user_data.get('expecting_schedule_change'):
        if text == "🔄 Классический (5/2)":
            user['training_schedule'] = 'classic'
            save_data(user_data)
            await update.message.reply_text("✅ Режим тренировок: Классический (5 дней тренировок, 2 дня отдыха)", reply_markup=get_main_keyboard())
        elif text == "🔄 Через день":
            user['training_schedule'] = 'every_other_day'
            save_data(user_data)
            await update.message.reply_text("✅ Режим тренировок: Через день", reply_markup=get_main_keyboard())
        elif text == "🔙 Назад в настройки":
            await update.message.reply_text("⚙️ Настройки:", reply_markup=get_settings_keyboard())
        else:
            await update.message.reply_text("Пожалуйста, выбери режим с помощью кнопок.")
        context.user_data.pop('expecting_schedule_change', None)
        return

    if context.user_data.get('expecting_warmup_change'):
        if text == "🌅 Включить зарядку":
            user['warmup_enabled'] = True
            save_data(user_data)
            await update.message.reply_text("✅ Утренняя зарядка включена!", reply_markup=get_main_keyboard())
        elif text == "🌙 Выключить зарядку":
            user['warmup_enabled'] = False
            save_data(user_data)
            await update.message.reply_text("❌ Утренняя зарядка выключена.", reply_markup=get_main_keyboard())
        elif text == "🕐 6:00":
            user['warmup_time'] = '6:00'
            save_data(user_data)
            await update.message.reply_text("✅ Время зарядки: 6:00", reply_markup=get_main_keyboard())
        elif text == "🕐 7:00":
            user['warmup_time'] = '7:00'
            save_data(user_data)
            await update.message.reply_text("✅ Время зарядки: 7:00", reply_markup=get_main_keyboard())
        elif text == "🕐 8:00":
            user['warmup_time'] = '8:00'
            save_data(user_data)
            await update.message.reply_text("✅ Время зарядки: 8:00", reply_markup=get_main_keyboard())
        elif text == "🕐 9:00":
            user['warmup_time'] = '9:00'
            save_data(user_data)
            await update.message.reply_text("✅ Время зарядки: 9:00", reply_markup=get_main_keyboard())
        elif text == "🔙 Назад в настройки":
            await update.message.reply_text("⚙️ Настройки:", reply_markup=get_settings_keyboard())
        else:
            await update.message.reply_text("Пожалуйста, выбери действие с помощью кнопок.")
        context.user_data.pop('expecting_warmup_change', None)
        return

    # ===== ПРОВЕРКА ДОСТУПА (подписка) =====
    if not can_user_train(user):
        await update.message.reply_text(
            "⏳ Твой пробный период закончился. Чтобы продолжать тренироваться, оформи подписку за 399 ₽/мес.\n\n"
            "Ты получишь: неограниченный доступ ко всемтренировкам, ачивкам, уровням и возможность получить настоящий перстень на 100 уровне.",
            reply_markup=get_main_keyboard()
        )
        return

    if text == "🏋️ Тренировка":
        if not can_train_today(user):
            await update.message.reply_text(
                "🧘 Сегодня день отдыха. Твои мышцы восстанавливаются.\nХочешь сделать лёгкую растяжку?",
                reply_markup=ReplyKeyboardMarkup([["✅ Да, хочу растяжку"], ["🔙 Назад в меню"]], resize_keyboard=True)
            )
            return
        
        today = datetime.now().strftime("%Y-%m-%d")
        if user.get('last_xp_date') != today:
            user['daily_trainings'] = 0
            user['daily_xp'] = 0
            user['last_xp_date'] = today
        
        if user.get('daily_trainings', 0) >= 2:
            await update.message.reply_text(
                "⏳ Ты сегодня уже сделал две тренировки. Отличная работа!\nОтдыхай — завтра будет новый день.",
                reply_markup=get_main_keyboard()
            )
            return

        warmup_message = "Если есть возможность – выйди на улицу и сделай лёгкую пробежку или быструю ходьбу 10–15 минут по самочувствию. Если нет – выполняй разминку на месте."
        await update.message.reply_text(warmup_message)
        warmup_exercises = get_warmup_exercises(goal, is_running=False)
        warmup_text = "🏋️ Разминка (6 упражнений):\n\n"
        for i, ex in enumerate(warmup_exercises, 1):
            warmup_text += f"{i}. {ex['name']}: {ex['desc']}\n\n"
        await update.message.reply_text(warmup_text)

        all_exercises = EXERCISES.copy()
        forced = []
        if goal == "fat_burn":
            cardio_ex = [ex for ex in all_exercises if ex['group'] == 'cardio']
            if cardio_ex:
                forced.append(random.choice(cardio_ex))
        elif goal == "legs_glutes":
            forced_names = ["Приседания", "Выпады", "Ягодичный мостик"]
            forced = [ex for ex in all_exercises if ex['name'] in forced_names]
            all_exercises = [ex for ex in all_exercises if ex not in forced]
        elif goal == "upper_body":
            forced_names = ["Отжимания", "Планка", "Тяга к поясу (с рюкзаком/бутылками)"]
            forced = [ex for ex in all_exercises if ex['name'] in forced_names]
            all_exercises = [ex for ex in all_exercises if ex not in forced]
        selected = random.sample(all_exercises, min(4, len(all_exercises)))
        if forced:
            selected = forced + selected[:4 - len(forced)]
        if bmi_category in ['overweight', 'obese']:
            for ex in selected:
                if ex['name'] in LOW_IMPACT_EXERCISES:
                    ex['name'] = LOW_IMPACT_EXERCISES[ex['name']]
                    ex['desc'] = LOW_IMPACT_DESC.get(ex['name'], ex['desc'])
                    ex['jumping'] = False
                if bmi_category == 'obese' and not ex['jumping'] and ex['sets'] > 1:
                    ex['reps'] = max(5, int(ex['reps'] * 0.8))
        extra_reps = user.get('extra_reps', 0)
        extra_sets = user.get('extra_sets', 0)
        plan = []
        for ex in selected:
            new_reps = ex['reps'] + extra_reps
            new_sets = ex['sets'] + extra_sets
            unit = "секунд" if ex['name'] == "Планка" else "раз"
            plan.append(f"🔥 {ex['name']}: {new_sets} подхода × {new_reps} {unit}\n📖 {ex['desc']}")
        await update.message.reply_text(
            f"🔥 Твоя тренировка на сегодня:\n\n" + "\n\n".join(plan) +
            "\n\nОтдых между упражнениями — 2–3 минуты. При необходимости — до 5 минут. Слушайте своё тело.\n\n"
            "Выполни все упражнения и нажми 'Готово'.",
            reply_markup=ReplyKeyboardMarkup([["✅ Готово"], ["🔙 Назад в меню"]], resize_keyboard=True)
        )
        if gender == 'male' and age == 'young':
            await update.message.reply_text(random.choice(MOTIVATIONS_YOUNG_MALE))
        elif gender == 'male' and age == 'adult':
            await update.message.reply_text(random.choice(MOTIVATIONS_ADULT_MALE))
        elif gender == 'female' and age == 'young':
            await update.message.reply_text(random.choice(MOTIVATIONS_YOUNG_FEMALE))
        elif gender == 'female' and age == 'adult':
            await update.message.reply_text(random.choice(MOTIVATIONS_ADULT_FEMALE))
        else:
            await update.message.reply_text(random.choice(MOTIVATIONS_UNKNOWN))

    elif text == "🏃‍♂️ Пробежка":
        if not can_train_today(user):
            await update.message.reply_text(
                "🧘 Сегодня день отдыха. Твои мышцы восстанавливаются.\nХочешь сделать лёгкую растяжку?",
                reply_markup=ReplyKeyboardMarkup([["✅ Да, хочу растяжку"], ["🔙 Назад в меню"]], resize_keyboard=True)
            )
            return
        
        today = datetime.now().strftime("%Y-%m-%d")
        if user.get('last_xp_date') != today:
            user['daily_trainings'] = 0
            user['daily_xp'] = 0
            user['last_xp_date'] = today
        
        if user.get('daily_trainings', 0) >= 2:
            await update.message.reply_text(
                "⏳ Ты сегодня уже сделал две тренировки. Отличная работа!\nОтдыхай — завтра будет новый день.",
                reply_markup=get_main_keyboard()
            )
            return

        warmup_text = "🏃‍♂️ Разминка перед пробежкой (акцент на ноги):\n\n"
        for i, ex in enumerate(RUNNING_WARMUP, 1):
            warmup_text += f"{i}. {ex['name']}: {ex['desc']}\n\n"
        await update.message.reply_text(warmup_text)

        dist = user.get('run_distance', 1.0)
        await update.message.reply_text(
            f"🏃‍♂️ Сегодня — пробежка. Беги в разговорном темпе (пульс до 140).\nТвоя дистанция: {dist} км\n"
            "Когда закончишь — нажми 'Готово'.",
            reply_markup=ReplyKeyboardMarkup([["✅ Готово"], ["🔙 Назад в меню"]], resize_keyboard=True)
        )

    elif text == "✅ Готово":
        if not can_train_today(user):
            await update.message.reply_text(
                "🧘 Сегодня день отдыха. Растяжка не даёт XP, но помогает восстановиться.\nВыполни упражнения и отдохни.",
                reply_markup=get_main_keyboard()
            )
            stretch = random.sample(STRETCHING, 3)
            stretch_text = "🧘 Растяжка для восстановления:\n\n"
            for s in stretch:
                stretch_text += f"• {s['name']}: {s['desc']}\n\n"
            await update.message.reply_text(stretch_text, reply_markup=get_main_keyboard())
            return
        
        today = datetime.now().strftime("%Y-%m-%d")
        if user.get('last_xp_date') != today:
            user['daily_trainings'] = 0
            user['daily_xp'] = 0
            user['last_xp_date'] = today
        if user.get('daily_trainings', 0) >= 2:
            await update.message.reply_text(
                "⏳ Ты сегодня уже сделал две тренировки. Отличная работа!\nОтдыхай — завтра будет новый день.",
                reply_markup=get_main_keyboard()
            )
            return

        level = user.get('level', 1)
        xp_gain = get_xp_for_training(level)
        
        old_level = user.get('level', 1)
        user['xp'] += xp_gain
        user['daily_trainings'] += 1
        user['daily_xp'] += xp_gain
        user['trainings'] += 1

        new_level = old_level
        next_xp = get_xp_for_level(old_level + 1)
        while user['xp'] >= next_xp:
            new_level = old_level + 1
            user['level'] = new_level
            old_level = new_level
            next_xp = get_xp_for_level(new_level + 1)

        if new_level != user.get('level', 1):
            await send_level_congrats(update, user, new_level)

        cycle_day = user.get('cycle_day', 1)
        if cycle_day == 7:
            user['cycle_day'] = 1
        else:
            user['cycle_day'] = cycle_day + 1
        user['last_training_date'] = today
        save_data(user_data)

        unlocked_achievements = check_achievements(user_id, user)
        for ach_id in unlocked_achievements:
            ach = ACHIEVEMENTS.get(ach_id)
            if ach:
                user['xp'] += ach['xp']
                await update.message.reply_text(f"🏅 Ачивка получена: {ach['name']}!\n+{ach['xp']} XP", reply_markup=get_main_keyboard())
        if unlocked_achievements:
            save_data(user_data)

        referred_by = user.get('referred_by')
        if referred_by and user.get('trainings') == 1:
            referrer = user_data.get(referred_by)
            if referrer:
                current_month = datetime.now().strftime("%Y-%m")
                if referrer.get('monthly_ref_month') != current_month:
                    referrer['monthly_ref_month'] = current_month
                    referrer['monthly_ref_count'] = 0
                if referrer.get('monthly_ref_count', 0) < 7:
                    referrer['xp'] = referrer.get('xp', 0) + 50
                    referrer['monthly_ref_count'] = referrer.get('monthly_ref_count', 0) + 1
                    save_data(user_data)
                    await update.message.reply_text("🎉 Твой друг получил +50 XP за то, что привёл тебя!", reply_markup=get_main_keyboard())
                else:
                    await update.message.reply_text("ℹ️ Твой друг уже получил бонусы за 7 рефералов в этом месяце.", reply_markup=get_main_keyboard())

        if age == 'adult':
            praise_text = random.choice(PRAISE_ADULT)
        else:
            praise_text = random.choice(PRAISE_YOUNG)

        await update.message.reply_text(
            f"🔥 Отличная работа! Ты получил +{xp_gain} XP.\n"
            f"Сегодня ты сделал {user['daily_trainings']} из 2 тренировок.\n"
            f"Теперь у тебя {user['xp']} XP.\n"
            f"🏅 Уровень: {user['level']}\n\n"
            f"{praise_text}",
            reply_markup=get_main_keyboard()
        )
        if random.random() < 0.1:
            if age == 'adult':
                await update.message.reply_text(random.choice(JOKES_ADULT), reply_markup=get_main_keyboard())
            else:
                await update.message.reply_text(random.choice(JOKES_YOUNG), reply_markup=get_main_keyboard())
        if random.random() < 0.2:
            if age == 'adult':
                await update.message.reply_text(random.choice(UNIVERSAL_ADULT), reply_markup=get_main_keyboard())
            else:
                await update.message.reply_text(random.choice(UNIVERSAL_YOUNG), reply_markup=get_main_keyboard())
        
        stretch = random.sample(STRETCHING, 3)
        stretch_text = "🧘 Теперь — растяжка для восстановления:\n\n"
        for s in stretch:
            stretch_text += f"• {s['name']}: {s['desc']}\n\n"
        await update.message.reply_text(stretch_text, reply_markup=get_main_keyboard())

    elif text == "✅ Да, хочу растяжку":
        stretch = random.sample(STRETCHING, 3)
        stretch_text = "🧘 Растяжка для восстановления:\n\n"
        for s in stretch:
            stretch_text += f"• {s['name']}: {s['desc']}\n\n"
        await update.message.reply_text(stretch_text, reply_markup=get_main_keyboard())

    elif text == "📊 Статистика":
        level = user.get('level', 1)
        next_xp = get_xp_for_level(level + 1)
        reminder_status = "включены" if user.get('reminder_enabled', False) else "выключены"
        reminder_time = {
            'morning': '🌅 утро (8:00)',
            'afternoon': '☀️ день (13:00)',
            'evening': '🌆 вечер (18:00)'
        }.get(user.get('reminder_time'), 'не выбрано')
        achievements = user.get('achievements', [])
        weekly_progress = get_weekly_progress(user)
        virtual_ring = user.get('has_virtual_ring', False)
        stats = (
            f"📊 Твоя статистика:\n"
            f"👤 Имя: {user.get('name', 'Не указано')}\n"
            f"🎯 Цель: {goal}\n"
            f"🏅 Уровень: {level}\n"
            f"⭐ XP: {user['xp']} / {next_xp}\n"
            f"🏋️ Тренировок: {user.get('trainings', 0)}\n"
            f"📈 Прогресс за неделю: {weekly_progress} тренировок\n"
            f"⚙️ Нагрузка: +{user.get('extra_reps', 0)} повторений, +{user.get('extra_sets', 0)} подходов\n"
            f"🏃 Дистанция: {user.get('run_distance', 1.0)} км\n"
            f"📅 Режим: {'Классический (5/2)' if user.get('training_schedule') == 'classic' else 'Через день'}\n"
            f"📅 День цикла: {user.get('cycle_day', 1)}/7\n"
            f"💍 Электронный перстень: {'🔥 АКТИВИРОВАН 🔥' if virtual_ring else '❌ Нет'}\n"
            f"⚖️ Вес: {user.get('weight', 'не указан')} кг (последнее обновление: {user.get('last_weight_date', 'никогда')})\n"
            f"📏 Рост: {user.get('height', 'не указан')} см\n"
            f"🕐 Напоминания: {reminder_status} ({reminder_time})\n"
            f"🏅 Ачивок получено: {len(achievements)}"
        )
        await update.message.reply_text(stats, reply_markup=get_main_keyboard())

    elif text == "🎮 Мой уровень":
        level = user.get('level', 1)
        title = LEVEL_TITLES.get(level, "атлет")
        next_xp = get_xp_for_level(level + 1)
        await update.message.reply_text(
            f"🎮 Твой уровень: {level} - {title}\n"
            f"⭐ XP: {user['xp']} / {next_xp}\n"
            f"Продолжай тренироваться, чтобы повышать уровень!",
            reply_markup=get_main_keyboard()
        )

    elif text == "⚙️ Настроить нагрузку":
        await update.message.reply_text(
            "⚙️ Настройки:\nВыбери, что хочешь изменить:",
            reply_markup=get_settings_keyboard()
        )

    elif text == "🕐 Напоминания":
        current_time = user.get('reminder_time')
        enabled = user.get('reminder_enabled', False)
        status = "включены" if enabled else "выключены"
        time_text = {
            'morning': '🌅 утро (8:00)',
            'afternoon': '☀️ день (13:00)',
            'evening': '🌆 вечер (18:00)'
        }.get(current_time, 'не выбрано')
        await update.message.reply_text(
            f"🕐 Напоминания: {status}\n⏰ Время: {time_text}\n\nВыбери действие:",
            reply_markup=ReplyKeyboardMarkup([
                ["✅ Включить напоминания"], ["❌ Выключить напоминания"],
                ["🌅 Утро (8:00)"], ["☀️ День (13:00)"], ["🌆 Вечер (18:00)"],
                ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
        context.user_data['expecting_reminder_change'] = True
        return

    elif text == "👤 Изменить возраст":
        await update.message.reply_text(
            "Выбери свой возраст:",
            reply_markup=ReplyKeyboardMarkup([
                ["До 40 лет"], ["40+ лет"], ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
        context.user_data['expecting_age_change'] = True
        return

    elif text == "📅 Режим тренировок":
        await update.message.reply_text(
            "Выбери режим тренировок:",
            reply_markup=ReplyKeyboardMarkup([
                ["🔄 Классический (5/2)"],
                ["🔄 Через день"],
                ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
        context.user_data['expecting_schedule_change'] = True
        return

    elif text == "⏰ Утренняя зарядка":
        status = "включена" if user.get('warmup_enabled', False) else "выключена"
        time = user.get('warmup_time', '8:00')
        await update.message.reply_text(
            f"⏰ Утренняя зарядка: {status}\n🕐 Время: {time}\n\n"
            "Выбери действие:",
            reply_markup=ReplyKeyboardMarkup([
                ["🌅 Включить зарядку"],
                ["🌙 Выключить зарядку"],
                ["🕐 6:00", "🕐 7:00"],
                ["🕐 8:00", "🕐 9:00"],
                ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
        context.user_data['expecting_warmup_change'] = True
        return

    elif text == "👑 Элита":
        sorted_users = sorted(
            [(uid, data.get('level', 0), data.get('has_virtual_ring', False)) for uid, data in user_data.items()],
            key=lambda x: x[1],
            reverse=True
        )[:10]
        
        elite_text = "👑 **ЭЛИТА FITBRO**\n\n"
        if user.get('has_virtual_ring', False):
            elite_text += "💍 Ты — обладатель электронного перстня! Ты — часть элиты!\n\n"
        else:
            elite_text += "💍 Достигни 50 уровня, чтобы получить электронный перстень и войти в элиту!\n\n"
        
        elite_text += "🏆 **Топ-10 пользователей:**\n"
        for i, (uid, level, has_ring) in enumerate(sorted_users, 1):
            name = user_data[uid].get('name', 'Неизвестный')
            ring_emoji = " 💍" if has_ring else ""
            elite_text += f"{i}. {name} — {level} уровень{ring_emoji}\n"
        
        current_level = user.get('level', 1)
        if current_level < 50:
            elite_text += f"\n📌 До 50 уровня осталось: {50 - current_level} уровней.\nТы получишь электронный перстень!"
        elif current_level < 100:
            elite_text += f"\n📌 До 100 уровня осталось: {100 - current_level} уровней.\nТы получишь настоящий перстень!"
        else:
            elite_text += "\n🔥 Ты — легенда! Ты достиг 100 уровня!"
        
        await update.message.reply_text(elite_text, reply_markup=get_main_keyboard())

    elif text == "🔗 Приведи друга":
        ref_code = user.get('ref_code', str(user_id))
        link = f"https://t.me/{(await context.bot.get_me()).username}?start=ref_{ref_code}"
        referrals = user.get('referrals', 0)
        paid_refs = user.get('paid_referrals', 0)
        free_months = user.get('free_months_earned', 0)
        await update.message.reply_text(
            f"🔗 Твоя реферальная ссылка:\n{link}\n\n"
            f"👥 Пришло по твоей ссылке: {referrals} человек\n"
            f"💳 Оформили подписку: {paid_refs} человек\n"
            f"🎁 Бесплатных месяцев заработано: {free_months}\n\n"
            "📌 За каждого нового друга, который выполнит первую тренировку, ты получаешь +50 XP (до 7 друзей в месяц).\n"
            "📌 За подписку друга ты получаешь +200 XP (до 7 друзей в месяц).\n"
            "📌 Бесплатный месяц за 3, 10, 20 и 50 платных друзей!",
            reply_markup=get_main_keyboard()
        )

    elif text == "🏅 Мои достижения":
        achievements = user.get('achievements', [])
        if achievements:
            text_achievements = "🏅 Твои достижения:\n\n"
            for ach_id in achievements:
                ach = ACHIEVEMENTS.get(ach_id)
                if ach:
                    text_achievements += f"• {ach['name']}: {ach['desc']} (+{ach['xp']} XP)\n"
            
            if user.get('has_virtual_ring', False):
                text_achievements += (
                    "\n🔥 **Специальная награда:**\n"
                    "💍 ЭЛЕКТРОННЫЙ ПЕРСТЕНЬ FITBRO\n"
                    "Получен за достижение 50 уровня.\n"
                    "Символ силы, дисциплины и уважения.\n"
                    "Ты — часть элиты FITBRO!"
                )
        else:
            text_achievements = "🏅 У тебя пока нет достижений. Тренируйся и открывай новые ачивки!"
        await update.message.reply_text(text_achievements, reply_markup=get_main_keyboard())

    elif text == "📤 Поделиться":
        level = user.get('level', 1)
        name = user.get('name', 'Пользователь')
        bot_username = (await context.bot.get_me()).username
        share_text = (
            f"🔥 Я достиг {level} уровня в FITBRO!\n"
            f"Начни тренироваться со мной: https://t.me/{bot_username}\n\n"
            "#FITBRO #тренировки #здоровье"
        )
        await update.message.reply_text(
            f"📤 Поделись своим прогрессом!\n\n"
            f"Скопируй этот текст и отправь в любую соцсеть или друзьям:\n\n"
            f"`{share_text}`",
            reply_markup=get_main_keyboard(),
            parse_mode='Markdown'
        )

    elif text == "📢 Наш канал":
        await update.message.reply_text(
            "📢 Канал FITBRO скоро появится!\n"
            "А пока подпишись на обновления в боте и следи за новостями.",
            reply_markup=get_main_keyboard()
        )

    elif text == "➕ Увеличить дистанцию":
        await update.message.reply_text(
            "На сколько увеличить дистанцию?",
            reply_markup=ReplyKeyboardMarkup([
                ["+0.5 км", "+1 км"], ["+2.5 км", "+5 км"], ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
        return
    elif text in ["+0.5 км", "+1 км", "+2.5 км", "+5 км"]:
        add = float(text.split()[0][1:]) if text.startswith("+") else 0
        user['run_distance'] = round(user.get('run_distance', 1.0) + add, 1)
        save_data(user_data)
        await update.message.reply_text(f"✅ Дистанция увеличена до {user['run_distance']} км.", reply_markup=get_main_keyboard())
    elif text == "➖ Уменьшить дистанцию":
        await update.message.reply_text(
            "На сколько уменьшить дистанцию?",
            reply_markup=ReplyKeyboardMarkup([
                ["-0.5 км", "-1 км"], ["-2.5 км", "-5 км"], ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
        return
    elif text in ["-0.5 км", "-1 км", "-2.5 км", "-5 км"]:
        decrease = float(text.split()[0][1:]) if text.startswith("-") else 0
        new_dist = round(user.get('run_distance', 1.0) - decrease, 1)
        user['run_distance'] = max(0.5, new_dist)
        save_data(user_data)
        await update.message.reply_text(f"✅ Дистанция уменьшена до {user['run_distance']} км.", reply_markup=get_main_keyboard())

    elif text == "➕ Добавить повторения":
        await update.message.reply_text(
            "На сколько повторений увеличить нагрузку?",
            reply_markup=ReplyKeyboardMarkup([
                ["+1 повторение", "+3 повторения"], ["+5 повторений", "+10 повторений"], ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
        return
    elif text in ["+1 повторение", "+3 повторения", "+5 повторений", "+10 повторений"]:
        add = int(text.split()[0][1:]) if text.startswith("+") else 0
        user['extra_reps'] = user.get('extra_reps', 0) + add
        save_data(user_data)
        await update.message.reply_text(f"✅ Нагрузка увеличена: теперь +{user['extra_reps']} повторений к каждому подходу.", reply_markup=get_main_keyboard())

    elif text == "➕ Добавить подходы":
        await update.message.reply_text(
            "На сколько подходов увеличить нагрузку?",
            reply_markup=ReplyKeyboardMarkup([
                ["+1 подход", "+2 подхода"], ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
    elif text in ["+1 подход", "+2 подхода"]:
        add = int(text.split()[0][1:])
        user['extra_sets'] = user.get('extra_sets', 0) + add
        save_data(user_data)
        await update.message.reply_text(f"✅ Нагрузка увеличена: теперь +{user['extra_sets']} подходов к каждому упражнению.", reply_markup=get_main_keyboard())

    elif text == "➖ Уменьшить повторения":
        await update.message.reply_text(
            "На сколько повторений уменьшить нагрузку?",
            reply_markup=ReplyKeyboardMarkup([
                ["-1 повторение", "-5 повторений"], ["-10 повторений"], ["🔙 Назад в настройки"]
            ], resize_keyboard=True)
        )
        return
    elif text in ["-1 повторение", "-5 повторений", "-10 повторений"]:
        decrease = int(text.split()[0][1:]) if text.startswith("-") else 0
        user['extra_reps'] = max(0, user.get('extra_reps', 0) - decrease)
        save_data(user_data)
        await update.message.reply_text(f"✅ Нагрузка уменьшена: теперь +{user['extra_reps']} повторений к каждому подходу.", reply_markup=get_main_keyboard())

    elif text == "➖ Уменьшить подходы":
        await update.message.reply_text(
            "На сколько подходов уменьшить нагрузку?",
            reply_markup=ReplyKeyboardMarkup([
                ["-1 подход"], ["🔙 Назадв настройки"]
            ], resize_keyboard=True)
        )
        return
    elif text == "-1 подход":
        user['extra_sets'] = max(0, user.get('extra_sets', 0) - 1)
        save_data(user_data)
        await update.message.reply_text(f"✅ Нагрузка уменьшена: теперь +{user['extra_sets']} подходов к каждому упражнению.", reply_markup=get_main_keyboard())

    elif text == "🔙 Назад в настройки":
        await update.message.reply_text("⚙️ Настройки:", reply_markup=get_settings_keyboard())

    elif text == "🔙 Назад в меню":
        await update.message.reply_text("Возвращаю в главное меню.", reply_markup=get_main_keyboard())

    elif text == "ℹ️ Помощь":
        await update.message.reply_text(
            "FITBRO — твой персональный тренер в кармане.\n"
            "Тренируйся, повышай уровень, следи за статистикой.\n"
            "Если есть вопросы — пиши @Gleb_0707",
            reply_markup=get_main_keyboard()
        )
    else:
        await update.message.reply_text(
            "😊 Я пока не умею отвечать на такие сообщения. Пожалуйста, используй кнопки меню — они всегда под рукой!",
            reply_markup=get_main_keyboard()
        )

async def weight_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    user = ensure_user(user_id)
    try:
        weight = float(context.args[0])
        user['weight'] = weight
        height = user.get('height')
        if height and height > 0:
            bmi = weight / ((height / 100) ** 2)
            user['bmi'] = round(bmi, 1)
        user['last_weight_date'] = datetime.now().isoformat()
        save_data(user_data)
        await update.message.reply_text(f"✅ Вес сохранён: {weight} кг.")
    except:
        await update.message.reply_text("Введите вес в формате: /weight 75.5")

async def height_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    user = ensure_user(user_id)
    try:
        height = float(context.args[0])
        user['height'] = height
        weight = user.get('weight')
        if weight and height > 0:
            bmi = weight / ((height / 100) ** 2)
            user['bmi'] = round(bmi, 1)
        save_data(user_data)
        await update.message.reply_text(f"✅ Рост сохранён: {height} см.")
    except:
        await update.message.reply_text("Введите рост в формате: /height 175")

async def send_morning_warmup(context: ContextTypes.DEFAULT_TYPE):
    data = load_data()
    now = datetime.now()
    current_time = now.strftime("%H:%M")
    
    if current_time not in ['06:00', '07:00', '08:00', '09:00']:
        return
    
    warmup_exercises = [
        {"name": "Наклоны головы", "desc": "Медленно наклоняй голову вперёд и назад, затем в стороны. 5 раз в каждую сторону."},
        {"name": "Вращение плечами", "desc": "Делай круговые движения плечами вперёд и назад. 10 раз."},
        {"name": "Наклоны корпуса", "desc": "Стоя, руки на поясе. Наклоняйся влево и вправо. 10 раз."},
        {"name": "Приседания", "desc": "Сделай 15 приседаний. Спина прямая, колени не выходят за носки."},
        {"name": "Подъёмы на носки", "desc": "Медленно поднимайся на носки и опускайся. 15 раз."},
        {"name": "Растяжка", "desc": "Потянись вверх, затем наклонись вперёд, стараясь достать до пола. Задержись на 10 секунд."}
    ]
    
    for user_id, user in data.items():
        if user.get('warmup_enabled', False) and user.get('warmup_time', '8:00') == current_time:
            last_training = user.get('last_training_date', '')
            if last_training == now.strftime("%Y-%m-%d"):
                continue
            
            try:
                text = "🌅 Доброе утро! Твоя утренняя зарядка готова:\n\n"
                for i, ex in enumerate(warmup_exercises, 1):
                    text += f"{i}. {ex['name']}: {ex['desc']}\n\n"
                text += "Выполни эти упражнения, чтобы проснуться и зарядиться энергией на весь день! 💪"
                
                await context.bot.send_message(
                    chat_id=int(user_id),
                    text=text,
                    reply_markup=ReplyKeyboardMarkup([["✅ Готово"], ["🔙 Назад в меню"]], resize_keyboard=True)
                )
            except:
                pass

async def send_reminders(context: ContextTypes.DEFAULT_TYPE):
    current_hour = datetime.now().hour
    if current_hour == 8:
        time_key = 'morning'
    elif current_hour == 13:
        time_key = 'afternoon'
    elif current_hour == 18:
        time_key = 'evening'
    else:
        return
    data = load_data()
    today = datetime.now().strftime("%Y-%m-%d")
    for user_id, user in data.items():
        if user.get('reminder_enabled', False) and user.get('reminder_time') == time_key:
            last_training = user.get('last_training_date', '')
            if last_training != today:
                try:
                    await context.bot.send_message(
                        chat_id=int(user_id),
                        text="🔔 Напоминание: пора тренироваться! 💪\n\nНажми /start или выбери действие в меню."
                    )
                except:
                    pass

async def send_subscription_reminders(context: ContextTypes.DEFAULT_TYPE):
    data = load_data()
    now = datetime.now()
    for user_id, user in data.items():
        free_until = user.get('free_until')
        if free_until:
            try:
                free_date = datetime.fromisoformat(free_until)
                days_left = (free_date - now).days
                if days_left == 5:
                    await context.bot.send_message(
                        chat_id=int(user_id),
                        text="⏳ Привет! Твой пробный период в FITBRO заканчивается через 5 дней.\n\n"
                             "Если тебе нравится бот, ты можешь оформить подписку за 399 ₽/мес и продолжать тренироваться без ограничений.\n"
                             "Если у тебя есть вопросы — напиши @Gleb_0707. Я всегда на связи! 💪"
                    )
            except:
                pass

def main():
    application = Application.builder().token(TOKEN).build()

    start_conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_name)],
            ASK_GOAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_goal)],
            ASK_AGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_age)],
            ASK_ATHLETE: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_athlete)],
            ASK_GENDER: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_gender)],
            ASK_HEIGHT: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_height)],
            ASK_WEIGHT: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_weight)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    application.add_handler(start_conv)

    change_name_conv = ConversationHandler(
        entry_points=[CommandHandler("change_name", change_name)],
        states={
            CHANGE_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_new_name)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    application.add_handler(change_name_conv)

    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_menu))
    application.add_handler(CommandHandler("weight", weight_command))
    application.add_handler(CommandHandler("height", height_command))
    application.add_handler(MessageHandler(filters.COMMAND, unknown_command))

    job_queue = application.job_queue
    if job_queue:
        job_queue.run_daily(send_morning_warmup, time=time(hour=6, minute=0), days=tuple(range(7)))
        job_queue.run_daily(send_morning_warmup, time=time(hour=7, minute=0), days=tuple(range(7)))
        job_queue.run_daily(send_morning_warmup, time=time(hour=8, minute=0), days=tuple(range(7)))
        job_queue.run_daily(send_morning_warmup, time=time(hour=9, minute=0), days=tuple(range(7)))
        
        job_queue.run_daily(send_reminders, time=time(hour=8, minute=0), days=tuple(range(7)))
        job_queue.run_daily(send_reminders, time=time(hour=13, minute=0), days=tuple(range(7)))
        job_queue.run_daily(send_reminders, time=time(hour=18, minute=0), days=tuple(range(7)))
        
        job_queue.run_daily(send_subscription_reminders, time=time(hour=10, minute=0), days=tuple(range(7)))

    print("🚀 Бот запущен и готов к работе! Нажми Ctrl+C для остановки.")
    application.run_polling()

if __name__ == "__main__":
    main()