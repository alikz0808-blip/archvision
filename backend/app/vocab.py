"""Словарь атрибутов: ключи, подписи, допустимые значения. Один источник правды для backend и UI."""

STRUCTURAL_SYSTEMS = {
    "masonry_unreinforced": "Неармированная кладка (кирпич/камень)",
    "masonry_confined": "Кладка с ж/б обрамлением",
    "rc_frame": "Ж/б каркас",
    "rc_wall": "Монолитные ж/б стены",
    "precast_panel": "Крупнопанельная (сборный ж/б)",
    "steel_frame": "Стальной каркас",
    "timber": "Деревянная конструкция",
    "adobe": "Саман / глинобит",
    "hybrid_masonry_rc": "Каменная кладка + железобетон",
    "rc_shell": "Ж/б оболочки",
    "unknown": "Не определено",
}
PLAN_SHAPES = {
    "rectangular": "Прямоугольный", "L": "Г-образный", "T": "Т-образный", "U": "П-образный",
    "irregular": "Сложный / нерегулярный", "unknown": "Не определено",
}
FACADE_MATERIALS = {
    "brick": "Кирпич", "concrete": "Бетон / ж/б панели", "glass": "Стекло", "stone": "Камень",
    "plaster": "Штукатурка", "metal": "Металл", "wood": "Дерево", "unknown": "Не определено",
}
BUILDING_TYPES = {
    "residential_multi": "Многоквартирный жилой", "residential_single": "Частный дом",
    "school": "Школа", "hospital": "Медицинское", "office": "Офисное", "commercial": "Торговое",
    "industrial": "Промышленное", "religious": "Культовое", "public": "Общественное", "other": "Другое",
}

ATTRIBUTES = {
    # key: (label, kind, enum or None, weight in overall confidence)
    "structural_system": ("Несущая система", "category", STRUCTURAL_SYSTEMS, 0.25),
    "floors": ("Этажность", "number", None, 0.15),
    "year_built": ("Год постройки", "number", None, 0.15),
    "plan_shape": ("Форма плана", "category", PLAN_SHAPES, 0.25),
    "location": ("Геопривязка", "category", None, 0.20),
    "building_type": ("Тип здания", "category", BUILDING_TYPES, 0.0),
    "facade_material": ("Материал фасада", "category", FACADE_MATERIALS, 0.0),
    "soft_storey": ("Гибкий первый этаж", "category", {"yes": "Да", "no": "Нет", "unknown": "Не определено"}, 0.0),
    "style": ("Стиль / эпоха", "text", None, 0.0),
    "address": ("Адрес", "text", None, 0.0),
    "name": ("Наименование", "text", None, 0.0),
    "architect": ("Архитектор", "text", None, 0.0),
    "heritage": ("Охранный статус", "text", None, 0.0),
    "seismic_intensity": ("Сейсмичность площадки, баллы", "number", None, 0.0),
    "height_m": ("Высота, м", "number", None, 0.0),
    "materials": ("Материалы", "text", None, 0.0),
    "footprint_area_m2": ("Площадь пятна застройки, м²", "number", None, 0.0),
}

# Допуск для числовых атрибутов: разброс больше допуска → штраф к достоверности
NUMERIC_TOLERANCE = {"floors": 1.0, "year_built": 5.0, "seismic_intensity": 1.0, "height_m": 3.0,
                     "footprint_area_m2": 200.0}

# Веса надёжности источников r_s (раздел 3.3). Администратор меняет их в таблице sources.
SOURCE_DEFAULTS = {
    "exif": ("EXIF GPS", 0.9),
    "user_location": ("Точка, указанная пользователем", 0.8),
    "vision": ("Claude Vision (M1)", 0.5),
    "osm": ("OpenStreetMap", 0.6),
    "nominatim": ("Nominatim (OSM)", 0.6),
    "wikidata": ("Wikidata", 0.8),
    "registry": ("Реестр", 0.8),
    "seismic_map": ("Карта сейсмичности", 0.9),
    "seismic_demo": ("Демо-таблица сейсмичности", 0.5),
    "reconstruction": ("Реконструкция M4", 0.35),
    "user_asserted": ("Утверждение пользователя", 0.6),
    "engineer_verified": ("Подтверждено инженером", 0.95),
    "curated": ("Редакционная справка GASA Vision", 0.7),
    "ml_model": ("Обученная модель ArchVision", 0.55),
}

ROLE_LABELS = {"student": "Студент", "architect": "Архитектор", "editor": "Редактор", "admin": "Администратор"}
