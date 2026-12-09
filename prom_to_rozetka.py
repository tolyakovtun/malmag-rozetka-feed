import os
import re
import csv
import urllib.request
import xml.etree.ElementTree as ET
from xml.dom import minidom
from datetime import datetime

PROM_FEED_URL = (
    "https://malmag.com.ua/rozetka_feed.xml"
    "?rozetka_hash_tag=7cfe3b9d8541495bc16f29624da651f0"
    "&product_ids=&label_ids=147674573&languages=uk%2Cru&group_ids="
)

# Сопоставление категорий Prom.ua -> Rozetka (названия на украинском)
# Примечание: при необходимости добавьте атрибут rz_id из вашего кабинета Rozetka (Управління товарами -> Довідники)
CATEGORY_MAP = {
    "380230": {"name": "Чохли для мобільних телефонів", "rz_id": ""},
    "63719": {"name": "Кабелі синхронізації", "rz_id": ""},
    "63715": {"name": "Навушники", "rz_id": ""},
    "15010102": {"name": "Підігрівачі та стерилізатори", "rz_id": ""},
    "15010107": {"name": "Аксесуари для годування", "rz_id": ""},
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

YES_NO_MAP = {
    "да": "Так",
    "нет": "Ні",
}

# Удаление эмодзи и непечатных символов, запрещенных в XML/Rozetka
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
    # Удаляем недопустимые управляющие ASCII-символы (кроме \t, \n, \r)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return text.strip()


def clean_title_punctuation(title: str) -> str:
    """Убирает лишние знаки препинания по правилам модерации Rozetka."""
    title = title.replace("—", " ").replace("–", " ")
    title = re.sub(r"\s*,\s*", " ", title)
    title = re.sub(r"\s+", " ", title).strip()
    return title


def extract_phone_model(name_ua: str, params_dict: dict) -> tuple[str, str]:
    """Определяет совместимый бренд и модель смартфона для чехлов."""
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
    """
    Возвращает:
    (name_ua, vendor, article, list_of_(param_name, param_value))
    """
    oid = offer.attrib.get("id", "").strip()
    cid = offer.findtext("categoryId", "").strip()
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

    # 1. Чехлы для телефонов (380230)
    if cid == "380230":
        compat_brand, compat_model = extract_phone_model(orig_name_ua, raw_params)
        # Samsung/Apple у полі vendor для неоригінальних чохлів — стоп-бренд на Rozetka
        if not vendor or vendor.lower() in {"samsung", "apple"}:
            vendor = "Без бренду"

        mat_raw = raw_params.get("Материал", "Искусственная кожа")
        mat_uk = MATERIAL_RU_TO_UK.get(mat_raw.lower(), mat_raw)

        has_magsafe = "MagSafe" in orig_name_ua or raw_params.get("Поддержка MagSafe", "").lower() == "да"
        has_wireless = raw_params.get("Совместимость с беспроводной зарядкой", "").lower() == "да"

        # Формула Rozetka: Тип товару [Бренд] Модель Колір Характеристики (Артикул)
        # Важно: "з екошкіри" вместо "Шкіряний", чтобы совпадало с "Штучна шкіра" на модерации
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

    # 2. Кабели синхронизации (63719)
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

    # 3. Наушники (63715)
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

    # 4. Подогреватели и стерилизаторы (15010102)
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

    # 5. Детская посуда / аксессуары для кормления (15010107)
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

    return title_ua, vendor, article, new_params


def convert_feed(input_xml_path: str, output_xml_path: str, output_csv_path: str):
    tree = ET.parse(input_xml_path)
    src_root = tree.getroot()
    src_shop = src_root.find("shop")

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    dst_root = ET.Element("yml_catalog", {"date": now_str})
    dst_shop = ET.SubElement(dst_root, "shop")

    ET.SubElement(dst_shop, "name").text = clean_text(src_shop.findtext("name") or "MalMag")
    ET.SubElement(dst_shop, "company").text = clean_text(src_shop.findtext("company") or "MalMag")
    ET.SubElement(dst_shop, "url").text = clean_text(src_shop.findtext("url") or "https://malmag.com.ua/")

    # Валюты (только UAH rate=1 или скопированные корректные)
    dst_currencies = ET.SubElement(dst_shop, "currencies")
    ET.SubElement(dst_currencies, "currency", {"id": "UAH", "rate": "1"})

    # Только используемые категории
    src_offers = src_shop.findall("./offers/offer")
    used_cat_ids = sorted({o.findtext("categoryId", "").strip() for o in src_offers if o.findtext("categoryId")})

    dst_categories = ET.SubElement(dst_shop, "categories")
    for cid in used_cat_ids:
        cat_info = CATEGORY_MAP.get(cid)
        cat_attrs = {"id": cid}
        if cat_info:
            if cat_info.get("rz_id"):
                cat_attrs["rz_id"] = cat_info["rz_id"]
            cat_name = cat_info["name"]
        else:
            cat_name = cid
        ET.SubElement(dst_categories, "category", cat_attrs).text = cat_name

    dst_offers = ET.SubElement(dst_shop, "offers")

    csv_rows = []
    seen_titles = set()

    for src_offer in src_offers:
        oid = re.sub(r"[^A-Za-z0-9_-]", "", src_offer.attrib.get("id", ""))
        avail = src_offer.attrib.get("available", "true")
        cid = src_offer.findtext("categoryId", "").strip()
        price = src_offer.findtext("price", "0").strip()
        old_price = src_offer.findtext("oldprice") or src_offer.findtext("price_old")
        currency = src_offer.findtext("currencyId", "UAH").strip()
        url = src_offer.findtext("url")

        title_ua, vendor, article, new_params = build_rozetka_title_and_params(src_offer)

        # Гарантия уникальности названия в прайс-листе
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

        # Фотографии (от 1 до 15, только HTTPS)
        for pic in src_offer.findall("picture")[:15]:
            purl = (pic.text or "").strip()
            if purl.startswith("http://"):
                purl = "https://" + purl[7:]
            if purl:
                ET.SubElement(dst_offer, "picture").text = purl

        ET.SubElement(dst_offer, "vendor").text = vendor
        ET.SubElement(dst_offer, "article").text = article
        # Обязательный тег остатка для Rozetka
        stock_qty = src_offer.findtext("stock_quantity") or src_offer.findtext("quantity_in_stock")
        if not stock_qty:
            stock_qty = "10" if avail == "true" else "0"
        ET.SubElement(dst_offer, "stock_quantity").text = str(stock_qty)
        ET.SubElement(dst_offer, "state").text = "new"

        ET.SubElement(dst_offer, "name").text = title_ua
        ET.SubElement(dst_offer, "name_ua").text = title_ua

        desc_ua = clean_text(src_offer.findtext("description_ua") or src_offer.findtext("description") or "")
        desc_ru = clean_text(src_offer.findtext("description") or desc_ua)
        ET.SubElement(dst_offer, "description").text = f"__CDATA_START__{desc_ru}__CDATA_END__"
        ET.SubElement(dst_offer, "description_ua").text = f"__CDATA_START__{desc_ua}__CDATA_END__"

        for pname, pval in new_params:
            p_el = ET.SubElement(dst_offer, "param", {"name": pname})
            p_el.text = pval[:500]

        csv_rows.append({
            "ID": oid,
            "Категорія (Rozetka)": CATEGORY_MAP.get(cid, {}).get("name", cid),
            "Стара назва (Prom)": clean_text(src_offer.findtext("name_ua") or src_offer.findtext("name") or ""),
            "Нова назва (Rozetka SEO)": title_ua,
            "Vendor": vendor,
            "Артикул": article,
            "Ціна (UAH)": price,
            "Залишок": stock_qty,
            "Характеристики (Rozetka)": " | ".join(f"{k}: {v}" for k, v in new_params),
        })

    # Форматирование красивого UTF-8 XML с CDATA
    rough_xml = ET.tostring(dst_root, encoding="utf-8")
    reparsed = minidom.parseString(rough_xml)
    pretty_xml = reparsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    pretty_xml = pretty_xml.replace("__CDATA_START__", "<![CDATA[").replace("__CDATA_END__", "]]>")

    with open(output_xml_path, "w", encoding="utf-8") as f:
        f.write(pretty_xml)

    with open(output_csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(csv_rows)

    print(f"Готово! Обработано товаров: {len(csv_rows)}")
    print(f"XML сохранён: {output_xml_path}")
    print(f"Таблица проверки сохранена: {output_csv_path}")


if __name__ == "__main__":
    os.makedirs("artifacts/file_generation/ttl=63d/intermediate", exist_ok=True)
    os.makedirs("artifacts/file_generation/ttl=63d/output", exist_ok=True)
    local_prom = "artifacts/file_generation/ttl=63d/intermediate/prom_feed.xml"

    # Если локальный файл отсутствует, скачиваем свежий фид с Prom.ua
    if not os.path.exists(local_prom):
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
