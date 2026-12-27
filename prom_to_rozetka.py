import base64
import csv
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from xml.dom import minidom

PROM_FEED_URL = os.environ.get(
    "PROM_FEED_URL",
    "https://malmag.com.ua/rozetka_feed.xml"
    "?rozetka_hash_tag=7cfe3b9d8541495bc16f29624da651f0"
    "&product_ids=&label_ids=147674573&languages=uk%2Cru&group_ids=",
)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_TEXT_MODEL = os.environ.get("GEMINI_TEXT_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-lite-image").strip()
GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "tolyakovtun/malmag-rozetka-feed").strip()
AI_CACHE_FILE = "ai_cache.json"
IMAGES_DIR = "images"
MAX_AI_ITEMS_PER_RUN = int(os.environ.get("MAX_AI_ITEMS_PER_RUN", "10"))

CATEGORY_MAP = {
    "380230": {"name": "Чохли для мобільних телефонів", "rz_id": "146229"},
    "63719": {"name": "Кабелі синхронізації", "rz_id": ""},
    "63715": {"name": "Навушники", "rz_id": "80027"},
    "5090319": {"name": "Зарядні пристрої для смартфонів і планшетів", "rz_id": "146341"},
    "15010102": {"name": "Підігрівачі та стерилізатори", "rz_id": ""},
    "15010107": {"name": "Аксесуари для годування", "rz_id": ""},
    "15010105": {"name": "Пустушки та прорізувачі", "rz_id": ""},
    "15010508": {"name": "Радіоняні та відеоняні", "rz_id": "146154"},
    "150402": {"name": "Лампочки", "rz_id": ""},
    "15040609": {"name": "Нічники", "rz_id": ""},
    "390201": {"name": "Патрони для ламп", "rz_id": ""},
    "39050509": {"name": "Настільні лампи", "rz_id": ""},
    "623": {"name": "Пульти дистанційного керування", "rz_id": ""},
    "153503": {"name": "Аксесуари для розумного дому", "rz_id": ""},
    "15350502": {"name": "Розумні замки", "rz_id": ""},
    "14190901": {"name": "Корпуси та бокси для автоматики", "rz_id": ""},
    "162516": {"name": "Термометри медичні", "rz_id": ""},
    "64404": {"name": "Аксесуари та запчастини для пилососів", "rz_id": ""},
    "15230433": {"name": "Точилки для ножів", "rz_id": ""},
    "152411": {"name": "Чоловічі сумки", "rz_id": ""},
    "6300420": {"name": "Вакуумні пакувальники", "rz_id": ""},
    "71802": {"name": "Аксесуари для ігрових приставок", "rz_id": ""},
}

# Додаткові параметри для товарів, у яких на Prom.ua не заповнено мінімум 3 характеристики
DEFAULT_PARAMS_BY_ID: dict[str, list[tuple[str, str]]] = {
    "1484224116": [
        ("Тип", "Пульт дистанційного керування"),
        ("Призначення", "Для розумного дому"),
        ("Бездротовий зв'язок", "RF 433 МГц"),
        ("Кількість кнопок", "4"),
        ("Колір", "Чорний"),
    ],
    "1539279981": [
        ("Тип", "Електропривод кульового крана"),
        ("Інтерфейс підключення", "Wi-Fi"),
        ("Керування", "Через додаток (Tuya Smart / Smart Life)"),
        ("Призначення", "Для захисту від протікання води"),
        ("Колір", "Білий"),
    ],
    "3254793430": [
        ("Тип", "Термометр електронний"),
        ("Область вимірювання температури", "Тіло"),
        ("Тип дисплея", "Цифровий (РК)"),
        ("Додаткові функції", "Звуковий сигнал"),
        ("Колір", "Білий"),
    ],
    "1485963223": [
        ("Особливості", "З датчиком руху"),
        ("Тип монтажу", "Вкручується у патрон E27"),
        ("Напруга живлення", "220 В"),
    ],
    "1546135889": [
        ("Тип", "Герметичний бокс"),
        ("Колір", "Сірий"),
        ("Призначення", "Для розумного дому"),
    ],
    "1696354779": [
        ("Тип", "Біометричний замок-ручка"),
        ("Спосіб відкриття", "Відбиток пальця, код, ключ, додаток"),
        ("Керування", "Tuya Smart"),
    ],
    "1936273468": [
        ("Сумісність", "Xiaomi Lydsto R1"),
        ("Призначення", "Для робота-пилососа"),
        ("Колір", "Чорний"),
    ],
    "1936282095": [
        ("Сумісність", "Xiaomi Lydsto R1 / R1A / R1 Pro"),
        ("Колір", "Чорний"),
    ],
    "3243208439": [
        ("Тип аксесуара", "Комплект фільтрів та щіток"),
        ("Сумісність", "Xiaomi Lydsto R1"),
    ],
    "3254767315": [
        ("Сумісність", "Sony PlayStation 5 (PS5)"),
        ("Кількість контролерів", "2"),
        ("Колір", "Чорно-білий"),
    ],
}

COLOR_RU_TO_UK = {
    "черный": "Чорний",
    "чёрный": "Чорний",
    "синий": "Синій",
    "зеленый": "Зелений",
    "зелёный": "Зелений",
    "темно-зеленый": "Темно-зелений",
    "серый": "Сірий",
    "белый": "Білий",
    "белые": "Білий",
    "золотистый": "Золотистий",
}

MATERIAL_RU_TO_UK = {
    "искусственная кожа": "Штучна шкіра",
    "силикон": "Силікон",
    "медь": "Мідь",
}

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002600-\U000027BF"
    "\U0001FA00-\U0001FAFF"
    "]+",
    flags=re.UNICODE,
)


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = EMOJI_RE.sub("", text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return text.strip()


def clean_title_punctuation(title: str) -> str:
    title = title.replace("—", " ").replace("–", " ")
    title = re.sub(r"\s*,\s*", " ", title)
    title = re.sub(r"\s+", " ", title).strip()
    return title


ALLOWED_ROZETKA_TAGS = {"p", "br", "b", "strong", "ul", "ol", "li", "table", "tbody", "tr", "td", "th", "span"}


def sanitize_rozetka_html(html_text: str) -> str:
    """Готує HTML-опис під вимоги Rozetka: тільки дозволені теги без <div>/<h2> і порожніх абзаців."""
    if not html_text:
        return ""
    text = clean_text(html_text)
    text = re.sub(r"<h[1-6][^>]*>(.*?)</h[1-6]>", r"<p><strong>\1</strong></p>", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<(/?)em\b[^>]*>", r"<\1strong>", text, flags=re.IGNORECASE)
    text = re.sub(r"<hr\s*/?>", "<br>", text, flags=re.IGNORECASE)
    # Залишаємо лише дозволені Rozetka теги та прибираємо з них атрибути
    def _clean_tag(m):
        slash, tag = m.group(1), m.group(2).lower()
        if tag in ALLOWED_ROZETKA_TAGS:
            return f"<{slash}{tag}>"
        return ""
    text = re.sub(r"<(/?)([a-zA-Z0-9]+)\b[^>]*>", _clean_tag, text)
    text = re.sub(r"<p>\s*(?:&nbsp;|<br\s*/?>)*\s*</p>", "", text, flags=re.IGNORECASE)
    text = text.replace("]]>", "")
    return text.strip()



def resolve_category_id(offer: ET.Element) -> str:
    """Розділяє змішані категорії Prom за кінцевими категоріями Rozetka."""
    cid = offer.findtext("categoryId", "").strip()
    name_low = clean_text(offer.findtext("name_ua") or offer.findtext("name") or "").lower()
    # У категорії зарядних пристроїв (5090319) не можна змішувати кабелі з адаптерами/зарядками
    if cid == "5090319":
        if "кабель" in name_low and "адаптер" not in name_low and "зарядний пристрій" not in name_low and "зарядное устройство" not in name_low:
            return "63719"
    # Нічник із категорії настільних ламп (39050509) виносимо до нічників, якщо це саме нічник без "настільна лампа"
    if cid == "39050509" and "нічник" in name_low and "лампа" not in name_low:
        return "15040609"
    return cid


def fix_singular_title(title: str) -> str:
    """Виправляє типові слова у множині для карток на 1 одиницю товару."""
    if not title:
        return title
    low = title.lower()
    if any(w in low for w in ("лампа", "нічник")):
        title = re.sub(r"Різнокольорові", "Різнокольорова", title)
        title = re.sub(r"різнокольорові", "різнокольорова", title)
    return title


def extract_phone_model(name_ua: str, params_dict: dict) -> tuple[str, str]:
    m = re.search(r"(Samsung Galaxy [A-Za-z0-9 +]+?)(?:\s+з\s+|\s+-\s+|\s*$)", name_ua)
    if m:
        return "Samsung", m.group(1).strip()
    m = re.search(r"(Apple iPhone [A-Za-z0-9 +]+?)(?:\s+з\s+|\s+-\s+|\s*$)", name_ua)
    if m:
        return "Apple", m.group(1).strip()
    brand = params_dict.get("Совместимость с", "")
    model = params_dict.get("Модель телефона") or params_dict.get("Модели телефона") or ""
    return brand, model


def build_rozetka_title_and_params(offer: ET.Element) -> tuple[str, str, str, list[tuple[str, str]]]:
    oid = offer.attrib.get("id", "").strip()
    cid = resolve_category_id(offer)
    orig_name_ua = clean_text(offer.findtext("name_ua") or offer.findtext("name") or "")
    vendor = clean_text(offer.findtext("vendor") or "")
    article = clean_text(offer.findtext("article") or "")

    raw_params = {}
    for p in offer.findall("param"):
        pname = (p.attrib.get("name") or "").strip()
        pval = clean_text(p.text or "")
        if pname and pval:
            raw_params[pname] = pval

    color_raw = raw_params.get("Цвет") or raw_params.get("Цвет корпуса") or ""
    color_uk = COLOR_RU_TO_UK.get(color_raw.lower(), color_raw)

    if not article:
        article = f"MM-{oid}"

    new_params: list[tuple[str, str]] = []

    if cid == "380230":
        compat_brand, compat_model = extract_phone_model(orig_name_ua, raw_params)
        # Samsung/Apple у полі vendor для неоригінальних чохлів — стоп-бренд на Rozetka
        if not vendor or vendor.lower() in {"samsung", "apple"}:
            vendor = "Без бренду"

        mat_raw = raw_params.get("Материал", "Искусственная кожа")
        mat_uk = MATERIAL_RU_TO_UK.get(mat_raw.lower(), mat_raw)

        has_magsafe = "MagSafe" in orig_name_ua or raw_params.get("Поддержка MagSafe", "").lower() == "да"
        has_wireless = raw_params.get("Совместимость с беспроводной зарядкой", "").lower() == "да"

        parts = ["Чохол-накладка з екошкіри", f"для {compat_model}"]
        if has_magsafe:
            parts.append("з MagSafe")
        if color_uk:
            parts.append(color_uk)
        title_ua = clean_title_punctuation(" ".join(parts)) + f" ({article})"

        if compat_brand:
            new_params.append(("Сумісний бренд", compat_brand))
        if compat_model:
            new_params.append(("Сумісна модель", compat_model))
        new_params.append(("Форм-фактор", "Накладка"))
        new_params.append(("Матеріал", mat_uk))
        if color_uk:
            new_params.append(("Колір", color_uk))

        features = []
        if has_magsafe:
            features.append("З MagSafe")
            features.append("Магнітний")
        if has_wireless:
            features.append("Підтримка бездротової зарядки")
        if features:
            new_params.append(("Особливості", ", ".join(features)))
        new_params.append(("Країна-виробник товару", "Китай"))

    elif cid == "63719":
        if not vendor:
            vendor = "Без бренду"
        length = raw_params.get("Длина кабеля", "1.5")
        if length and not length.endswith("м"):
            length = f"{length} м"
        power = raw_params.get("Потужність (Вт)", "240")
        if power and "Вт" not in power:
            power = f"{power} Вт"

        if "4 в 1" in orig_name_ua or "4 в 1" in (offer.findtext("name") or ""):
            conn_label = "USB + Type-C на Type-C + Lightning"
            title_core = f"Кабель зарядний 4 в 1 {conn_label} {power} {length}"
        elif "Type-C на Type-C" in orig_name_ua:
            conn_label = "Type-C - Type-C"
            title_core = f"Кабель {conn_label} {power} PD 3.1 {length}"
        else:
            conn_label = "USB - Type-C"
            title_core = f"Кабель {conn_label} {power} PD 3.1 {length}"

        if color_uk:
            title_core += f" {color_uk}"
        title_ua = clean_title_punctuation(title_core) + f" ({article})"

        new_params.append(("Тип", "Кабель"))
        new_params.append(("Тип роз'єму", conn_label))
        new_params.append(("Довжина кабелю", length))
        new_params.append(("Потужність", power))
        if color_uk:
            new_params.append(("Колір", color_uk))
        mat_raw = raw_params.get("Материал", "")
        if mat_raw:
            new_params.append(("Матеріал", MATERIAL_RU_TO_UK.get(mat_raw.lower(), mat_raw)))

    elif cid == "63715":
        if not vendor:
            vendor = "Без бренду"
        title_ua = f"Бездротові навушники A9 Pro Bluetooth ANC ENC з сенсорним екраном {color_uk or 'Білі'} ({article})"
        title_ua = clean_title_punctuation(title_ua.replace(f" ({article})", "")) + f" ({article})"

        new_params = [
            ("Тип навушників", "Вакуумні"),
            ("Тип підключення", "Бездротові"),
            ("Інтерфейс під'єднання", "Bluetooth"),
            ("Колір", color_uk or "Білий"),
            ("Наявність активного шумозаглушення", "З активним шумозаглушенням"),
            ("Мікрофон", "Вбудований"),
            ("Матеріал амбушур", "Силікон"),
            ("Діапазон частот навушників", "20 - 20000 Гц"),
            ("Чутливість навушників", "105 дБ"),
            ("Опір навушників", "32 Ом"),
            ("Час автономної роботи", "до 5 год"),
            ("Радіус дії", "10 м"),
            ("Особливості", "Вологозахист, сенсорний екран на кейсі"),
        ]

    elif cid == "15010102":
        if not vendor:
            vendor = "Без бренду"
        title_ua = f"Підігрівач дитячих пляшечок портативний бездротовий USB 2000 мА·год {color_uk or 'Білий'} ({article})"
        new_params = [
            ("Тип", "Підігрівач для пляшечок"),
            ("Кількість пляшечок", "1"),
            ("Час розігріву", "25 хв"),
            ("Функції", "Підтримка температури, LED-дисплей"),
            ("Живлення", "Акумулятор 2000 мА·год / USB"),
            ("Колір", color_uk or "Білий"),
        ]

    elif cid == "15010107":
        if not vendor:
            vendor = "Philips AVENT"
        title_ua = f"Змінна силіконова трубочка {vendor} з насадкою та грузиком для поїльника 200/300 мл ({article})"
        new_params = [
            ("Тип", "Трубочка для поїльника"),
            ("Матеріал", "Силікон"),
            ("Сумісність", "Philips Avent 200 мл / 300 мл"),
            ("Особливості", "З насадкою та грузиком, у футлярі"),
            ("Колір", "Прозорий"),
        ]

    else:
        if not vendor:
            vendor = "Без бренду"
        title_ua = clean_title_punctuation(orig_name_ua) + f" ({article})"
        for k, v in raw_params.items():
            if k != "Состояние":
                new_params.append((k, v))

    # Додаємо обов'язкові характеристики для товарів, у яких на Prom їх не вистачало
    if oid in DEFAULT_PARAMS_BY_ID:
        existing_keys = {k.strip().lower() for k, _ in new_params}
        for dk, dv in DEFAULT_PARAMS_BY_ID[oid]:
            if dk.strip().lower() not in existing_keys:
                new_params.append((dk, dv))

    title_ua = fix_singular_title(title_ua)
    return title_ua, vendor, article, new_params


def format_http_error(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        try:
            body = e.read().decode("utf-8", errors="replace").strip()
            return f"HTTP {e.code}: {body[:300]}"
        except Exception:
            return f"HTTP {e.code}: {e.reason}"
    return str(e)


def call_gemini_text(orig_name: str, orig_desc: str, base_params: list[tuple[str, str]], article: str) -> dict | None:
    if not GEMINI_API_KEY:
        return None
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_TEXT_MODEL}:generateContent?key={GEMINI_API_KEY}"
    params_str = ", ".join(f"{k}: {v}" for k, v in base_params)
    prompt = (
        "Ти SEO-спеціаліст маркетплейсу Rozetka.com.ua. "
        "Створи для товару українською мовою:\n"
        "1) title_ua — за формулою: Тип товару Бренд Модель Колір Ключова характеристика (Артикул). "
        "Без рекламних слів (акція, хіт, супер, у подарунок), без ком і тире (крім дефіса в моделі/кольорі), "
        f"до 110 символів, слова в ОДНИНІ для товару на 1 шт. (наприклад: «Різнокольорова», а не «Різнокольорові»), "f"в кінці обов'язково ({article}).\n"
        "2) description_ua — структурований HTML-опис, який легко швидко просканувати очима. "
        "Використовуй ТІЛЬКИ теги <p>, <strong>, <ul>, <li>, <br> (без <div>, <h2>, <h3>, без емодзі, без посилань). "
        "Структура: 1) короткий вступний абзац <p> (1-2 речення); "
        "2) <p><strong>Основні переваги:</strong></p> та список <ul> із 3-5 пунктів <li><strong>Перевага:</strong> пояснення</li>; "
        "3) <p><strong>Характеристики:</strong></p> та короткий список <ul> ключових параметрів.\n\n"
        f"Назва Prom: {orig_name}\n"
        f"Характеристики: {params_str}\n"
        f"Опис Prom: {orig_desc[:1500]}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "title_ua": {"type": "STRING"},
                    "description_ua": {"type": "STRING"},
                },
                "required": ["title_ua", "description_ua"],
            },
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            txt = res["candidates"][0]["content"]["parts"][0]["text"]
            data = json.loads(txt)
            data["title_ua"] = clean_title_punctuation(data["title_ua"])
            data["description_ua"] = clean_text(data["description_ua"])
            return data
    except Exception as e:
        print(f"Gemini text warning ({GEMINI_TEXT_MODEL}): {format_http_error(e)}")
        return None


def call_gemini_infographic(first_pic_url: str, title_ua: str, base_params: list[tuple[str, str]], out_path: str) -> tuple[bool, bool]:
    """Генерує 2-ге фото з інфографікою (1-ше головне фото лишається чистим під модерацію Rozetka).
    Повертає (success, rate_limited_or_zero_quota)."""
    if not GEMINI_API_KEY or not first_pic_url:
        return False, False
    try:
        img_req = urllib.request.Request(
            first_pic_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; Google-Agent; +https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"},
        )
        with urllib.request.urlopen(img_req, timeout=20) as r:
            img_b64 = base64.b64encode(r.read()).decode("ascii")
            mime = r.headers.get("Content-Type", "image/jpeg").split(";")[0]
    except Exception as e:
        print(f"Image download warning ({first_pic_url}): {e}")
        return False, False

    highlights = ", ".join(f"{k}: {v}" for k, v in base_params[:4])
    prompt = (
        f"Create a clean, modern 1:1 square e-commerce infographic image in Ukrainian for the product: '{title_ua}'. "
        f"Keep the exact product from the reference photo crisp and central on a clean light studio background. "
        f"Add 3 minimalist, high-contrast Ukrainian callout badges/icons highlighting: {highlights}. "
        f"Do not add price tags, watermarks, phone numbers, or promotional stickers."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_IMAGE_MODEL}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inlineData": {"mimeType": mime, "data": img_b64}},
            ]
        }],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            for part in res["candidates"][0]["content"]["parts"]:
                if "inlineData" in part:
                    os.makedirs(os.path.dirname(out_path), exist_ok=True)
                    with open(out_path, "wb") as f:
                        f.write(base64.b64decode(part["inlineData"]["data"]))
                    return True, False
    except urllib.error.HTTPError as e:
        print(f"Gemini image warning ({GEMINI_IMAGE_MODEL}): {format_http_error(e)}")
        if e.code == 429:
            return False, True
    except Exception as e:
        print(f"Gemini image warning ({GEMINI_IMAGE_MODEL}): {e}")
    return False, False


def load_ai_cache() -> dict:
    if os.path.exists(AI_CACHE_FILE):
        try:
            with open(AI_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_ai_cache(cache: dict) -> None:
    with open(AI_CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def convert_feed(input_xml_path: str, output_xml_path: str, output_csv_path: str):
    tree = ET.parse(input_xml_path)
    src_root = tree.getroot()
    src_shop = src_root.find("shop")

    ai_cache = load_ai_cache()
    ai_processed_now = 0
    images_disabled_for_run = False

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    dst_root = ET.Element("yml_catalog", {"date": now_str})
    dst_shop = ET.SubElement(dst_root, "shop")

    ET.SubElement(dst_shop, "name").text = clean_text(src_shop.findtext("name") or "MalMag")
    ET.SubElement(dst_shop, "company").text = clean_text(src_shop.findtext("company") or "MalMag")
    ET.SubElement(dst_shop, "url").text = clean_text(src_shop.findtext("url") or "https://malmag.com.ua/")

    dst_currencies = ET.SubElement(dst_shop, "currencies")
    ET.SubElement(dst_currencies, "currency", {"id": "UAH", "rate": "1"})

    src_offers = src_shop.findall("./offers/offer")
    used_cat_ids = sorted({resolve_category_id(o) for o in src_offers if resolve_category_id(o)})

    src_cat_names = {
        c.attrib.get("id", "").strip(): clean_text(c.text or "")
        for c in src_shop.findall("./categories/category")
        if c.attrib.get("id")
    }

    dst_categories = ET.SubElement(dst_shop, "categories")
    for cid in used_cat_ids:
        cat_info = CATEGORY_MAP.get(cid)
        cat_attrs = {"id": cid}
        if cat_info:
            if cat_info.get("rz_id"):
                cat_attrs["rz_id"] = cat_info["rz_id"]
            cat_name = cat_info["name"]
        else:
            cat_name = src_cat_names.get(cid) or cid
        ET.SubElement(dst_categories, "category", cat_attrs).text = cat_name

    dst_offers = ET.SubElement(dst_shop, "offers")

    csv_rows = []
    seen_titles = set()
    cdata_map: dict[str, str] = {}

    for src_offer in src_offers:
        oid = re.sub(r"[^A-Za-z0-9_-]", "", src_offer.attrib.get("id", ""))
        avail = src_offer.attrib.get("available", "true")
        cid = resolve_category_id(src_offer)
        price = src_offer.findtext("price", "0").strip()
        old_price = src_offer.findtext("oldprice") or src_offer.findtext("price_old")
        currency = src_offer.findtext("currencyId", "UAH").strip()
        url = src_offer.findtext("url")

        title_ua, vendor, article, new_params = build_rozetka_title_and_params(src_offer)
        desc_ua = clean_text(src_offer.findtext("description_ua") or src_offer.findtext("description") or "")

        orig_pics = []
        for pic in src_offer.findall("picture"):
            purl = (pic.text or "").strip()
            if purl.startswith("http://"):
                purl = "https://" + purl[7:]
            if purl:
                orig_pics.append(purl)

        # AI-оптимізація тексту + генерація інфографіки (2-ге фото, 1-ше лишається чистим!)
        cached = ai_cache.get(oid)
        if GEMINI_API_KEY and ai_processed_now < MAX_AI_ITEMS_PER_RUN:
            need_text = not cached or not cached.get("title_ua")
            need_img = (not cached or not cached.get("infographic")) and bool(orig_pics) and not images_disabled_for_run

            if need_text or need_img:
                ai_text = call_gemini_text(title_ua, desc_ua, new_params, article) if need_text else None
                info_path = os.path.join(IMAGES_DIR, f"{oid}_info.png")
                has_info_img = False
                if need_img:
                    has_info_img, hit_429 = call_gemini_infographic(orig_pics[0], (ai_text or {}).get("title_ua") or title_ua, new_params, info_path)
                    if hit_429:
                        images_disabled_for_run = True
                        print("Gemini image 429 (ймовірно не підключений білінг для генерації фото) — пропускаємо решту зображень у цьому запуску.")

                if ai_text or has_info_img:
                    new_entry = dict(cached or {})
                    if ai_text:
                        new_entry["title_ua"] = ai_text["title_ua"]
                        new_entry["description_ua"] = ai_text["description_ua"]
                    else:
                        new_entry.setdefault("title_ua", title_ua)
                        new_entry.setdefault("description_ua", desc_ua)
                    if has_info_img:
                        new_entry["infographic"] = info_path
                    else:
                        new_entry.setdefault("infographic", "")
                    ai_cache[oid] = new_entry
                    cached = new_entry
                    ai_processed_now += 1

        if cached:
            title_ua = fix_singular_title(cached.get("title_ua") or title_ua)
            desc_ua = cached.get("description_ua") or desc_ua

        if title_ua in seen_titles:
            title_ua = f"{title_ua} {oid}"
        seen_titles.add(title_ua)

        dst_offer = ET.SubElement(dst_offers, "offer", {"id": oid, "available": avail})
        if url:
            ET.SubElement(dst_offer, "url").text = url.strip()
        ET.SubElement(dst_offer, "price").text = price
        if old_price and float(old_price.replace(",", ".")) > float(price.replace(",", ".")):
            ET.SubElement(dst_offer, "price_old").text = old_price.strip()
        ET.SubElement(dst_offer, "currencyId").text = currency
        ET.SubElement(dst_offer, "categoryId").text = cid

        # Порядок фото: 1-ше — чисте з Prom (вимога Rozetka), 2-ге — інфографіка, далі інші з Prom
        final_pics = []
        if orig_pics:
            final_pics.append(orig_pics[0])
        info_file = (cached or {}).get("infographic", "")
        if info_file and os.path.exists(info_file):
            final_pics.append(f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/main/{info_file}")
        final_pics.extend(orig_pics[1:])
        for purl in final_pics[:15]:
            ET.SubElement(dst_offer, "picture").text = purl

        ET.SubElement(dst_offer, "vendor").text = vendor
        ET.SubElement(dst_offer, "article").text = article
        stock_qty = src_offer.findtext("stock_quantity") or src_offer.findtext("quantity_in_stock")
        if not stock_qty:
            stock_qty = "10" if avail == "true" else "0"
        ET.SubElement(dst_offer, "stock_quantity").text = str(stock_qty)
        ET.SubElement(dst_offer, "state").text = "new"

        ET.SubElement(dst_offer, "name").text = title_ua
        ET.SubElement(dst_offer, "name_ua").text = title_ua

        desc_ua_clean = sanitize_rozetka_html(desc_ua)
        desc_ru_clean = sanitize_rozetka_html(src_offer.findtext("description") or desc_ua_clean)
        tok_ru = f"__CDATA_RU_{oid}__"
        tok_ua = f"__CDATA_UA_{oid}__"
        cdata_map[tok_ru] = f"<![CDATA[{desc_ru_clean}]]>"
        cdata_map[tok_ua] = f"<![CDATA[{desc_ua_clean}]]>"
        ET.SubElement(dst_offer, "description").text = tok_ru
        ET.SubElement(dst_offer, "description_ua").text = tok_ua

        for pname, pval in new_params:
            p_el = ET.SubElement(dst_offer, "param", {"name": pname})
            p_el.text = pval[:500]

        csv_rows.append({
            "ID": oid,
            "Категорія (Rozetka)": CATEGORY_MAP.get(cid, {}).get("name") or src_cat_names.get(cid) or cid,
            "Стара назва (Prom)": clean_text(src_offer.findtext("name_ua") or src_offer.findtext("name") or ""),
            "Нова назва (Rozetka SEO)": title_ua,
            "Vendor": vendor,
            "Артикул": article,
            "Ціна (UAH)": price,
            "Залишок": stock_qty,
            "Характеристики (Rozetka)": " | ".join(f"{k}: {v}" for k, v in new_params),
        })

    if ai_processed_now > 0:
        save_ai_cache(ai_cache)

    rough_xml = ET.tostring(dst_root, encoding="utf-8")
    reparsed = minidom.parseString(rough_xml)
    pretty_xml = reparsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    for tok, cdata_val in cdata_map.items():
        pretty_xml = pretty_xml.replace(tok, cdata_val)

    with open(output_xml_path, "w", encoding="utf-8") as f:
        f.write(pretty_xml)

    if output_csv_path and csv_rows:
        with open(output_csv_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()), delimiter=";")
            writer.writeheader()
            writer.writerows(csv_rows)

    print(f"Готово! Обработано товаров: {len(csv_rows)} (AI нових: {ai_processed_now})")


if __name__ == "__main__":
    os.makedirs("artifacts/file_generation/ttl=63d/intermediate", exist_ok=True)
    os.makedirs("artifacts/file_generation/ttl=63d/output", exist_ok=True)
    local_prom = "artifacts/file_generation/ttl=63d/intermediate/prom_feed.xml"

    req = urllib.request.Request(
        PROM_FEED_URL,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; Google-Agent; +https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        with open(local_prom, "wb") as f:
            f.write(resp.read())

    convert_feed(
        local_prom,
        "artifacts/file_generation/ttl=63d/output/malmag_rozetka_ready.xml",
        "artifacts/file_generation/ttl=63d/output/rozetka_titles_and_mapping.csv",
    )
