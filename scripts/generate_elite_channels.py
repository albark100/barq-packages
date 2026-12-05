#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Al-Barq Elite Channels Generator (v5.0 — Tailored Per-Category Engine + 7 Categories)
-------------------------------------------------------------------------------------
Runs automatically via GitHub Actions every 24 hours inside `albark100/barq-packages`.

Tailored Strategy Per Category (Right Tool for Each Category — Zero Blind Generalization):
1. 🧸 أطفال وأناشيد عربية (Max 50):
   - Smart YouTube Engine (Live first, else top 3 long continuous compilations 20-180m, oEmbed verified)
     for 20 iconic Arabic Kids/Nasheed channels + Arabic M3U8 + Global HD cap (15).
2. 📰 أخبار عربية معروفة (Max 50 — LIVE ONLY):
   - Arabic M3U8 (Free-TV + iptv-org) + Live YouTube (/live + yt-dlp LIVE-ONLY search fallback,
     strictly rejects recorded videos!) + Global HD News M3U8 top-up.
3. 📖 القرآن والدينية (Max 50 — 100% Islamic Only):
   - Arabic Islamic M3U8 + Makkah/Madinah/Islamic Live YouTube + Smart Continuous Quran Engine
     (Live or long 30m+ recitations for famous reciters, oEmbed verified) + Strictly Islamic Phase B.
4. ⚽ رياضية مفتوحة (Max 50 — LIVE ONLY):
   - Arabic Sports M3U8 + Live-Only open sports YouTube + Global HD Sports M3U8 top-up.
5. 🎬 أفلام ومسلسلات ومنوعات (Max 50 — LIVE M3U8 ONLY):
   - Arabic Movies/Series/Entertainment M3U8 + Global HD Movies/Series/Entertainment M3U8 top-up.
6. 🔬 وثائقيات وثقافة (Max 50):
   - Arabic Documentary M3U8 + Smart YouTube Documentary Engine (Live first, else full Arabic
     documentaries >= 25m, oEmbed verified) for 10 Arabic doc hubs + Global HD Doc top-up (cap 25).
7. 🌍 قنوات متنوعة كثيرة (Max 150 — High-Volume Live M3U8):
   - Remaining verified live Arabic channels (general, cooking, lifestyle, music, regional) first,
     plus Free-TV Global HD Elite & diverse iptv-org live categories (cooking, travel, comedy,
     music, classic, general) organized into clean sub-groups.
"""

import concurrent.futures
import datetime
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# ======================================================================
# CONFIGURATION
# ======================================================================
DEFAULT_MAX_PER_CATEGORY = 50
MAX_PER_CATEGORY_BY_CAT = {
    "kids": 50,
    "news": 50,
    "religious": 50,
    "sports": 50,
    "movies": 50,
    "documentary": 50,
    "variety": 150,   # High-volume diverse channels category!
}
FILL_WITH_GLOBAL_TO_REACH_MAX = True
MAX_GLOBAL_FILLER_BY_CAT = {
    "kids": 15,         # Keep Arabic Kids & Nasheed dominant at the top
    "religious": 20,    # Strictly Islamic-only even in Phase B
    "documentary": 25,  # Keep Arabic Documentaries prominent
    "variety": 130,     # High-volume global HD + cooking/travel/music/general
}
MAX_SERVERS_PER_CHANNEL = 3
M3U_FETCH_TIMEOUT = 18
STREAM_CHECK_TIMEOUT = 7
YOUTUBE_CHECK_TIMEOUT = 11
OEMBED_TIMEOUT = 7
MAX_WORKERS = 40

ROOT_DIR = Path(__file__).resolve().parent.parent
CHANNELS_JSON_PATH = ROOT_DIR / "channels.json"
CUSTOM_JSON_PATH = ROOT_DIR / "custom_channels.json"
HAS_YTDLP = shutil.which("yt-dlp") is not None

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

CATEGORIES_META = [
    ("kids", "🧸 أطفال وأناشيد عربية"),
    ("news", "📰 أخبار عربية معروفة"),
    ("religious", "📖 القرآن والدينية"),
    ("sports", "⚽ رياضية مفتوحة"),
    ("movies", "🎬 أفلام ومسلسلات ومنوعات"),
    ("documentary", "🔬 وثائقيات وثقافة"),
    ("variety", "🌍 قنوات متنوعة كثيرة"),
]

# Phase A: Arabic & Arab-country M3U sources
ARAB_M3U_SOURCES = [
    ("free_tv_ar_news", "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_zz_news_ar.m3u8", 350, "news"),
    ("iptv_org_arab_reg", "https://iptv-org.github.io/iptv/regions/arab.m3u", 15, None),
    ("iptv_org_ara", "https://iptv-org.github.io/iptv/languages/ara.m3u", 5, None),
    ("iptv_org_ye", "https://iptv-org.github.io/iptv/countries/ye.m3u", 50, None),
    ("iptv_org_sa", "https://iptv-org.github.io/iptv/countries/sa.m3u", 25, None),
    ("iptv_org_eg", "https://iptv-org.github.io/iptv/countries/eg.m3u", 25, None),
    ("iptv_org_ae", "https://iptv-org.github.io/iptv/countries/ae.m3u", 25, None),
    ("iptv_org_qa", "https://iptv-org.github.io/iptv/countries/qa.m3u", 25, None),
    ("iptv_org_kw", "https://iptv-org.github.io/iptv/countries/kw.m3u", 20, None),
    ("iptv_org_jo", "https://iptv-org.github.io/iptv/countries/jo.m3u", 20, None),
    ("iptv_org_om", "https://iptv-org.github.io/iptv/countries/om.m3u", 20, None),
    ("iptv_org_bh", "https://iptv-org.github.io/iptv/countries/bh.m3u", 15, None),
    ("iptv_org_ma", "https://iptv-org.github.io/iptv/countries/ma.m3u", 15, None),
    ("iptv_org_iq", "https://iptv-org.github.io/iptv/countries/iq.m3u", 15, None),
    ("iptv_org_lb", "https://iptv-org.github.io/iptv/countries/lb.m3u", 15, None),
    ("iptv_org_sy", "https://iptv-org.github.io/iptv/countries/sy.m3u", 15, None),
    ("iptv_org_ps", "https://iptv-org.github.io/iptv/countries/ps.m3u", 15, None),
    ("iptv_org_tn", "https://iptv-org.github.io/iptv/countries/tn.m3u", 12, None),
    ("iptv_org_dz", "https://iptv-org.github.io/iptv/countries/dz.m3u", 12, None),
    ("iptv_org_ly", "https://iptv-org.github.io/iptv/countries/ly.m3u", 10, None),
    ("iptv_org_sd", "https://iptv-org.github.io/iptv/countries/sd.m3u", 10, None),
]

# Phase B: Global category M3U feeds: (name, url, bonus, custom_subgroup_label)
GLOBAL_CATEGORY_SOURCES = {
    "kids": [
        ("iptv_cat_kids", "https://iptv-org.github.io/iptv/categories/kids.m3u", 0, "عالمي HD"),
        ("iptv_cat_anim", "https://iptv-org.github.io/iptv/categories/animation.m3u", 10, "عالمي HD"),
    ],
    "news": [
        ("free_tv_global_news", "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8", 60, "عالمي HD"),
        ("iptv_cat_news", "https://iptv-org.github.io/iptv/categories/news.m3u", 0, "عالمي HD"),
    ],
    "religious": [
        ("iptv_cat_rel_islamic", "https://iptv-org.github.io/iptv/categories/religious.m3u", 0, "قرآن وإسلاميات"),
    ],
    "sports": [
        ("iptv_cat_sports", "https://iptv-org.github.io/iptv/categories/sports.m3u", 0, "عالمي HD"),
    ],
    "movies": [
        ("iptv_cat_movies", "https://iptv-org.github.io/iptv/categories/movies.m3u", 15, "عالمي HD"),
        ("iptv_cat_series", "https://iptv-org.github.io/iptv/categories/series.m3u", 10, "عالمي HD"),
        ("iptv_cat_ent", "https://iptv-org.github.io/iptv/categories/entertainment.m3u", 0, "عالمي HD"),
    ],
    "documentary": [
        ("iptv_cat_doc", "https://iptv-org.github.io/iptv/categories/documentary.m3u", 20, "عالمي HD"),
        ("iptv_cat_sci", "https://iptv-org.github.io/iptv/categories/science.m3u", 10, "عالمي HD"),
        ("iptv_cat_edu", "https://iptv-org.github.io/iptv/categories/education.m3u", 5, "عالمي HD"),
    ],
    "variety": [
        ("free_tv_elite", "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8", 90, "نخبة HD عالمية"),
        ("iptv_cat_cooking", "https://iptv-org.github.io/iptv/categories/cooking.m3u", 35, "طبخ وسفر"),
        ("iptv_cat_travel", "https://iptv-org.github.io/iptv/categories/travel.m3u", 30, "طبخ وسفر"),
        ("iptv_cat_lifestyle", "https://iptv-org.github.io/iptv/categories/lifestyle.m3u", 25, "منوعات عالمية"),
        ("iptv_cat_comedy", "https://iptv-org.github.io/iptv/categories/comedy.m3u", 25, "ترفيه وكوميديا"),
        ("iptv_cat_classic", "https://iptv-org.github.io/iptv/categories/classic.m3u", 20, "كلاسيك"),
        ("iptv_cat_music", "https://iptv-org.github.io/iptv/categories/music.m3u", 15, "موسيقى"),
        ("iptv_cat_general", "https://iptv-org.github.io/iptv/categories/general.m3u", 10, "قنوات عامة"),
    ],
}

ISLAMIC_ONLY_RE = re.compile(
    r"quran|quraan|coran|kuran|قرآن|قران|إسلام|اسلام|islam|sunnah|sunna|سنة|السنة|مكة|makkah|mecca|"
    r"المدينة|madinah|medina|iqraa|اقرأ|اقرا|resalah|رسالة|الرسالة|majd|المجد|rahma|الرحمة|nada|الندى|"
    r"zad|زاد|huda|الهدى|afasy|العفاسي|irth|الإرث|peace\s*tv|eman|الإيمان|assadissa|السادسة|دعوة|حديث|فقه|شرعي|أزهر|azhar",
    re.IGNORECASE,
)

NON_ISLAMIC_BLOCK_RE = re.compile(
    r"sat-?7|aghapy|\bctv\b|mesat|noursat|tele\s*lumiere|charity\s*tv|mariam\s*tv|coptic|jesus|christ|church|"
    r"al\s*karma|alkarma|alfady|al\s*hayat\s*tv|vatican|ewtn|tbn|god\s*tv|gospel|bible|catholic|orthodox",
    re.IGNORECASE,
)

SMART_YOUTUBE_CATALOG = [
    # --- 1. KIDS & ARABIC NASHEED (Live first + Long Continuous Compilations 20-180m) ---
    ("kids", "toyor_al_janah", "طيور الجنة", "أناشيد", 1000, False, 1200, [
        "طيور الجنة بث مباشر",
        "اناشيد طيور الجنة ساعة كاملة متواصلة",
        "اغاني طيور الجنة القديمة بدون توقف",
    ]),
    ("kids", "toyor_baby", "طيور بيبي", "أناشيد", 995, False, 1200, [
        "طيور بيبي بث مباشر",
        "اناشيد طيور بيبي ساعة كاملة متواصلة",
        "طيور بيبي اغاني اطفال ساعة",
    ]),
    ("kids", "karameesh", "كراميش", "أناشيد", 990, False, 1200, [
        "قناة كراميش بث مباشر",
        "اناشيد كراميش ساعة كاملة متواصلة",
        "كراميش اغاني اطفال بدون توقف",
    ]),
    ("kids", "wanasah", "وناسة أطفال", "أناشيد", 985, False, 1200, [
        "قناة وناسة بيبي بث مباشر",
        "اغاني وناسة للاطفال ساعة كاملة لولو",
        "وناسة بيبي اغاني اطفال متواصلة",
    ]),
    ("kids", "spacetoon", "سبيستون", "كرتون", 980, False, 1200, [
        "سبيستون بث مباشر",
        "اغاني سبيستون القديمة ساعة كاملة",
        "كرتون سبيستون حلقات متواصلة",
    ]),
    ("kids", "majid", "قناة ماجد", "كرتون", 975, False, 1200, [
        "قناة ماجد بث مباشر",
        "كرتون قناة ماجد حلقات كاملة متواصلة",
        "كسلان قناة ماجد حلقات متواصلة",
    ]),
    ("kids", "cn_arabic", "كرتون نتورك بالعربية", "كرتون", 970, False, 1200, [
        "كرتون نتورك بالعربية بث مباشر",
        "كرتون نتورك بالعربية حلقات كاملة ساعة",
        "غامبول بالعربي حلقات متواصلة ساعة",
    ]),
    ("kids", "kooky", "كوكي كيدز", "أناشيد", 960, False, 1200, [
        "قناة كوكي اناشيد اطفال ساعة كاملة",
        "كوكي كيدز اغاني اطفال متواصلة",
    ]),
    ("kids", "marah_tv", "قناة مرح للأطفال", "أناشيد", 955, False, 1200, [
        "قناة مرح اناشيد اطفال ساعة كاملة",
        "مرح تي في اغاني اطفال متواصلة",
    ]),
    ("kids", "semsem", "قناة سمسم", "أناشيد", 950, False, 900, [
        "اناشيد قناة سمسم بدون ايقاع ساعة",
        "قناة سمسم للاطفال اناشيد متواصلة",
    ]),
    ("kids", "osratouna", "أسرتنا للأطفال", "أناشيد", 945, False, 900, [
        "قناة اسرتنا اناشيد اطفال ساعة كاملة",
        "اسرتنا تي في تعليم الاطفال ساعة",
    ]),
    ("kids", "babybus_ar", "بيبي باص بالعربي", "كرتون", 940, False, 1200, [
        "بيبي باص بالعربي بث مباشر",
        "بيبي باص بالعربي ساعة كاملة متواصلة",
    ]),
    ("kids", "adam_mishmish", "آدم ومشمش للأطفال", "أناشيد", 935, False, 900, [
        "ادم ومشمش اغاني اطفال ساعة كاملة",
        "ادم ومشمش تعليم الحروف والارقام ساعة",
    ]),
    ("kids", "little_angel_ar", "ملاكي الصغير بالعربي", "أناشيد", 930, False, 1200, [
        "ملاكي الصغير بالعربي بث مباشر",
        "ملاكي الصغير بالعربي اغاني اطفال ساعة كاملة",
    ]),
    ("kids", "masha_ar", "ماشا والدب بالعربي", "كرتون", 925, False, 1200, [
        "ماشا والدب بالعربي بث مباشر",
        "ماشا والدب بالعربي حلقات كاملة متواصلة ساعة",
    ]),
    ("kids", "tom_jerry_ar", "توم وجيري كلاسيك", "كرتون", 920, False, 1200, [
        "توم وجيري حلقات كاملة متواصلة ساعة",
        "توم وجيري كرتون قديم متواصل",
    ]),
    ("kids", "siraj_edu", "سراج التعليمي للأطفال", "كرتون", 915, False, 600, [
        "سراج للاطفال حلقات كاملة متواصلة",
        "سراج تعليم الحروف العربية للاطفال",
    ]),
    ("kids", "taha", "قناة طه للأطفال", "كرتون", 910, False, 600, [
        "قناة طه للاطفال اناشيد متواصلة",
        "اناشيد قناة طه للاطفال",
    ]),
    ("kids", "hodhod", "قناة هدهد للأطفال", "كرتون", 905, False, 600, [
        "قناة هدهد للاطفال اناشيد",
        "اناشيد قناة هدهد اطفال",
    ]),
    ("kids", "atfal_w_mawaheb", "أطفال ومواهب", "أناشيد", 900, False, 600, [
        "قناة اطفال ومواهب اناشيد متواصلة",
        "اناشيد اطفال ومواهب كاملة",
    ]),

    # --- 2. QURAN & ISLAMIC CONTINUOUS RECITATIONS (Live first + Long >= 30m Recitations) ---
    ("religious", "makkah_quran", "القرآن الكريم (مكة المكرمة)", "قرآن كريم", 1000, False, 1800, [
        "قناة القرآن الكريم بث مباشر مكة المكرمة",
        "Makkah Live Quran TV",
    ]),
    ("religious", "madinah_sunnah", "السنة النبوية (المدينة المنورة)", "قرآن كريم", 990, False, 1800, [
        "قناة السنة النبوية بث مباشر المدينة المنورة",
        "Madinah Live Sunnah TV",
    ]),
    ("religious", "reciter_alafasy", "تلاوات مشاري العفاسي", "تلاوات متواصلة", 955, False, 1800, [
        "مشاري العفاسي القران الكريم كامل بث مباشر",
        "تلاوة هادئة مشاري العفاسي ساعات متواصلة",
    ]),
    ("religious", "reciter_muaiqly", "تلاوات ماهر المعيقلي", "تلاوات متواصلة", 950, False, 1800, [
        "ماهر المعيقلي القران الكريم بث مباشر",
        "تلاوة خاشعة ماهر المعيقلي ساعات كاملة",
    ]),
    ("religious", "reciter_sudais", "تلاوات عبدالرحمن السديس", "تلاوات متواصلة", 945, False, 1800, [
        "عبدالرحمن السديس قران كريم ساعات متواصلة",
        "تلاوة عبدالرحمن السديس سورة البقرة كاملة",
    ]),
    ("religious", "reciter_dosari", "تلاوات ياسر الدوسري", "تلاوات متواصلة", 940, False, 1800, [
        "ياسر الدوسري بث مباشر القران الكريم",
        "تلاوة خاشعة ياسر الدوسري ساعات متواصلة",
    ]),
    ("religious", "reciter_minshawi", "تلاوات محمد صديق المنشاوي", "تلاوات متواصلة", 935, False, 1800, [
        "محمد صديق المنشاوي القران الكريم بث مباشر",
        "تلاوات نادرة المنشاوي ساعات متواصلة",
    ]),
    ("religious", "reciter_abdulbasit", "تلاوات عبدالباسط عبدالصمد", "تلاوات متواصلة", 930, False, 1800, [
        "عبدالباسط عبدالصمد تجويد بث مباشر",
        "تلاوات عبدالباسط عبدالصمد ساعات كاملة",
    ]),
    ("religious", "reciter_qatami", "تلاوات ناصر القطامي", "تلاوات متواصلة", 925, False, 1800, [
        "ناصر القطامي تلاوة هادئة ساعات متواصلة",
        "ناصر القطامي القران الكريم كامل",
    ]),
    ("religious", "reciter_fares", "تلاوات فارس عباد", "تلاوات متواصلة", 920, False, 1800, [
        "فارس عباد القران الكريم ساعات متواصلة",
        "سورة البقرة والكهف فارس عباد كاملة",
    ]),
    ("religious", "ruqyah_sharia", "الرقية الشرعية المتواصلة", "قرآن كريم", 915, False, 1800, [
        "الرقية الشرعية كاملة متواصلة ساعات",
        "الرقية الشرعية بث مباشر",
    ]),
    ("religious", "reciter_husary", "تلاوات محمود خليل الحصري", "تلاوات متواصلة", 910, False, 1800, [
        "محمود خليل الحصري المصحف المرتل ساعات",
        "محمود خليل الحصري بث مباشر القران الكريم",
    ]),

    # --- 3. ARABIC DOCUMENTARIES (Live first + Full Arabic Documentaries >= 25m) ---
    ("documentary", "aljazeera_doc", "الجزيرة الوثائقية", "وثائقيات", 1000, False, 1500, [
        "الجزيرة الوثائقية بث مباشر",
        "فيلم وثائقي كامل الجزيرة الوثائقية",
    ]),
    ("documentary", "asharq_doc", "الشرق الوثائقية", "وثائقيات", 985, False, 1500, [
        "الشرق الوثائقية بث مباشر",
        "الشرق الوثائقية فيلم وثائقي كامل",
    ]),
    ("documentary", "natgeo_ad", "ناشيونال جيوغرافيك أبوظبي", "وثائقيات", 975, False, 1500, [
        "ناشيونال جيوغرافيك ابوظبي وثائقي كامل",
        "ناشيونال جيوغرافيك الحياة البرية كامل مدبلج",
    ]),
    ("documentary", "dw_doc_ar", "DW وثائقية عربية", "وثائقيات", 965, False, 1500, [
        "DW عربية وثائقي كامل",
        "وثائقيات DW بالعربية كاملة",
    ]),
    ("documentary", "alaraby_2", "العربي 2 (ثقافة ووثائقي)", "ثقافة", 960, False, 1500, [
        "التلفزيون العربي 2 بث مباشر",
        "العربي 2 وثائقي كامل",
    ]),
    ("documentary", "bbc_doc_ar", "وثائقيات BBC عربي", "وثائقيات", 955, False, 1500, [
        "بي بي سي عربي وثائقي كامل",
        "BBC Arabic documentary full",
    ]),
    ("documentary", "doc_wildlife_ar", "وثائقيات الطبيعة والحيوان", "وثائقيات", 945, False, 1500, [
        "فيلم وثائقي عن الحيوانات المفترسة والطبيعة كامل عربي",
        "وثائقي عالم الحيوان والحياة البرية كامل مدبلج",
    ]),
    ("documentary", "doc_space_ar", "وثائقيات الفضاء والعلوم", "علوم وثقافة", 940, False, 1500, [
        "فيلم وثائقي عن الفضاء والكون كامل مدبلج عربي",
        "وثائقي اسرار الكون والفضاء كامل",
    ]),
    ("documentary", "doc_history_ar", "وثائقيات التاريخ والحضارات", "تاريخ وثقافة", 935, False, 1500, [
        "فيلم وثائقي تاريخي كامل الحضارات القديمة عربي",
        "وثائقي التاريخ الاسلامي والاندلس كامل",
    ]),
    ("documentary", "doc_oceans_ar", "وثائقيات أعماق البحار والمحيطات", "وثائقيات", 930, False, 1500, [
        "فيلم وثائقي اعماق المحيطات والبحار كامل عربي",
        "وثائقي اسرار البحار والمحيطات كامل مدبلج",
    ]),
]

LIVE_ONLY_YT_SEARCH_FALLBACKS = [
    ("news", "aljazeera", "الجزيرة", "أخبار عربية", 1000, ["الجزيرة بث مباشر الان"]),
    ("news", "aljazeera_mubasher", "الجزيرة مباشر", "أخبار عربية", 980, ["الجزيرة مباشر بث مباشر"]),
    ("news", "alarabiya", "العربية", "أخبار عربية", 975, ["قناة العربية بث مباشر"]),
    ("news", "alhadath", "الحدث", "أخبار عربية", 970, ["قناة الحدث بث مباشر"]),
    ("news", "sky_news_arabia", "سكاي نيوز عربية", "أخبار عربية", 960, ["سكاي نيوز عربية بث مباشر"]),
    ("news", "asharq_news", "الشرق للأخبار", "أخبار عربية", 950, ["الشرق للاخبار بث مباشر"]),
    ("news", "alaraby_tv", "التلفزيون العربي", "أخبار عربية", 940, ["التلفزيون العربي بث مباشر"]),
    ("news", "yemen_shabab", "يمن شباب", "أخبار يمنية", 935, ["قناة يمن شباب بث مباشر"]),
    ("news", "belqees", "قناة بلقيس", "أخبار يمنية", 930, ["قناة بلقيس بث مباشر"]),
    ("news", "almahriah", "قناة المهرية", "أخبار يمنية", 925, ["قناة المهرية بث مباشر"]),
    ("news", "suhail", "قناة سهيل", "أخبار يمنية", 920, ["قناة سهيل بث مباشر"]),
    ("news", "bbc_arabic", "BBC عربي", "أخبار عالمية", 900, ["بي بي سي عربي بث مباشر"]),
    ("news", "france24_ar", "فرانس 24 عربي", "أخبار عالمية", 890, ["فرانس 24 عربي بث مباشر"]),
    ("news", "dw_arabic", "DW عربية", "أخبار عالمية", 880, ["DW عربية بث مباشر"]),
    ("news", "trt_arabi", "TRT عربي", "أخبار عالمية", 870, ["TRT عربي بث مباشر"]),
    ("news", "alghad", "قناة الغد", "أخبار عربية", 850, ["قناة الغد بث مباشر"]),
    ("news", "almashhad", "قناة المشهد", "أخبار عربية", 840, ["قناة المشهد بث مباشر"]),
    ("news", "alqahera_news", "القاهرة الإخبارية", "أخبار عربية", 815, ["القاهرة الاخبارية بث مباشر"]),
    ("sports", "bein_news", "beIN Sports الإخبارية", "رياضة عربية", 1000, ["beIN SPORTS الاخبارية بث مباشر"]),
    ("sports", "alkass_1", "الكأس الرياضية", "رياضة عربية", 970, ["قنوات الكاس الرياضية بث مباشر"]),
]

ELITE_ROSTER = {
    "kids": [
        ("spacetoon", "سبيستون", "كرتون", 980, r"spacetoon|سبيس\s*تون|سبيستون"),
        ("toyor_al_janah", "طيور الجنة", "أناشيد", 1000, r"toyor\s*al\s*jan+ah|toyor\s*aljan+ah|طيور\s*الجنة|طيور\s*الجنه"),
        ("toyor_baby", "طيور بيبي", "أناشيد", 995, r"toyor\s*baby|طيور\s*بيبي"),
        ("majid", "قناة ماجد", "كرتون", 975, r"\bmajid\b|ماجد"),
        ("cn_arabic", "كرتون نتورك بالعربية", "كرتون", 970, r"cartoon\s*network\s*arab|cn\s*arab|كرتون\s*نتورك"),
        ("karameesh", "كراميش", "أناشيد", 990, r"karameesh|كراميش"),
        ("wanasah", "وناسة أطفال", "أناشيد", 985, r"wanasah|وناسة|وناسه"),
        ("mbc3", "MBC 3", "كرتون", 965, r"\bmbc\s*3\b"),
        ("kooky", "كوكي كيدز", "أناشيد", 960, r"\bkooky\b|كوكي"),
        ("taha", "قناة طه للأطفال", "كرتون", 910, r"\btaha\b|قناة\s*طه"),
        ("baraem", "براعم", "كرتون", 912, r"baraem|براعم"),
        ("jeem", "تلفزيون جيم", "كرتون", 908, r"\bjeem\b|قناة\s*جيم|تلفزيون\s*جيم"),
        ("semsem", "قناة سمسم", "أناشيد", 950, r"semsem|سمسم"),
        ("mickey", "ميكي كيدز", "كرتون", 895, r"mickey|ميكي"),
        ("marah_tv", "قناة مرح للأطفال", "أناشيد", 955, r"marah\s*tv|قناة\s*مرح"),
        ("osratouna", "أسرتنا للأطفال", "أناشيد", 945, r"osratouna|أسرتنا"),
        ("sana_kids", "سنا للأطفال", "أناشيد", 890, r"sana\s*tv|سنا\s*للأطفال"),
        ("atfal_w_mawaheb", "أطفال ومواهب", "أناشيد", 900, r"atfal|أطفال\s*ومواهب"),
        ("modesh", "مدهش كيدز", "كرتون", 885, r"modesh|مدهش"),
        ("hodhod", "قناة هدهد للأطفال", "كرتون", 905, r"hodhod|هدهد"),
    ],
    "news": [
        ("aljazeera", "الجزيرة", "أخبار عربية", 1000, r"(?:al\s*jazeera(?:\s*arabic)?|الجزيرة)(?!.*(?:doc|mubasher|english|balkans|وثائق|مباشر))"),
        ("aljazeera_mubasher", "الجزيرة مباشر", "أخبار عربية", 980, r"jazeera\s*mubasher|الجزيرة\s*مباشر"),
        ("alarabiya", "العربية", "أخبار عربية", 975, r"(?:al\s*arabiya|العربية)(?!.*(?:hadath|business|fm|الحدث))"),
        ("alhadath", "الحدث", "أخبار عربية", 970, r"al\s*hadath|الحدث"),
        ("sky_news_arabia", "سكاي نيوز عربية", "أخبار عربية", 960, r"sky\s*news\s*arab|سكاي\s*نيوز"),
        ("asharq_news", "الشرق للأخبار", "أخبار عربية", 950, r"asharq(?:\s*news)?(?!.*doc)|الشرق\s*للأخبار"),
        ("alaraby_tv", "التلفزيون العربي", "أخبار عربية", 940, r"(?:al\s*araby(?:\s*tv)?|التلفزيون\s*العربي)(?!\s*2)"),
        ("yemen_shabab", "يمن شباب", "أخبار يمنية", 935, r"yemen\s*shabab|يمن\s*شباب"),
        ("belqees", "قناة بلقيس", "أخبار يمنية", 930, r"belqees|بلقيس"),
        ("almahriah", "قناة المهرية", "أخبار يمنية", 925, r"mahriah|المهرية|المهريه"),
        ("suhail", "قناة سهيل", "أخبار يمنية", 920, r"suhail|سهيل"),
        ("aljumhuriya", "قناة الجمهورية", "أخبار يمنية", 915, r"jumhuriya|الجمهورية"),
        ("alikhbariya", "الإخبارية السعودية", "أخبار عربية", 910, r"ekhbariya|ikhbariya|الإخبارية|الاخبارية"),
        ("bbc_arabic", "BBC عربي", "أخبار عالمية", 900, r"bbc.*arab|بي\s*بي\s*سي"),
        ("france24_ar", "فرانس 24 عربي", "أخبار عالمية", 890, r"france\s*24.*arab|فرانس\s*24"),
        ("dw_arabic", "DW عربية", "أخبار عالمية", 880, r"\bdw\b.*arab|دويتشه"),
        ("trt_arabi", "TRT عربي", "أخبار عالمية", 870, r"trt\s*arab|تي\s*آر\s*تي\s*عربي"),
        ("rt_arabic", "RT عربي", "أخبار عالمية", 860, r"\brt\b.*arab|روسيا\s*اليوم"),
        ("alghad", "قناة الغد", "أخبار عربية", 850, r"al\s*ghad|قناة\s*الغد"),
        ("almashhad", "قناة المشهد", "أخبار عربية", 840, r"al\s*mashhad|المشهد"),
        ("almamlaka", "قناة المملكة", "أخبار عربية", 830, r"al\s*mamlaka|المملكة"),
        ("extra_news", "إكسترا نيوز", "أخبار عربية", 820, r"extra\s*news|إكسترا\s*نيوز"),
        ("alqahera_news", "القاهرة الإخبارية", "أخبار عربية", 815, r"qahera\s*news|القاهرة\s*الإخبارية"),
        ("almayadeen", "الميادين", "أخبار عربية", 810, r"mayadeen|الميادين"),
        ("cnbc_arabia", "CNBC عربية", "أخبار عربية", 805, r"cnbc\s*arab"),
        ("alhurra", "قناة الحرة", "أخبار عربية", 800, r"al\s*hurra|الحرة"),
        ("syria_tv", "تلفزيون سوريا", "أخبار عربية", 795, r"syria\s*tv|تلفزيون\s*سوريا"),
    ],
    "religious": [
        ("makkah_quran", "القرآن الكريم (مكة المكرمة)", "قرآن كريم", 1000, r"makkah|mecca|saudi.*quran|quran\s*tv|القرآن\s*الكريم|قرآن\s*مكة"),
        ("madinah_sunnah", "السنة النبوية (المدينة المنورة)", "قرآن كريم", 990, r"madinah|medina|sunnah|السنة\s*النبوية|السنه\s*النبويه"),
        ("almajd_quran", "المجد للقرآن الكريم", "قرآن كريم", 960, r"majd.*quran|المجد\s*للقرآن"),
        ("almajd_hadith", "المجد للحديث النبوي", "قنوات دينية", 940, r"majd.*hadith|المجد\s*للحديث"),
        ("almajd_tv", "قناة المجد الفضائية", "قنوات دينية", 930, r"\bal\s*majd\b(?!.*(?:quran|hadith))|قناة\s*المجد"),
        ("iqraa", "قناة اقرأ", "قنوات دينية", 920, r"iqraa|اقرأ|اقرا"),
        ("alresalah", "قناة الرسالة", "قنوات دينية", 910, r"resalah|رسالة|الرسالة"),
        ("sharjah_quran", "الشارقة للقرآن", "قرآن كريم", 900, r"sharjah.*quran|الشارقة\s*للقرآن"),
        ("alirth", "الإرث النبوي", "قنوات دينية", 890, r"irth|الإرث\s*النبوي"),
        ("alrahma", "قناة الرحمة", "قنوات دينية", 880, r"rahma|الرحمة"),
        ("alnada", "قناة الندى", "قنوات دينية", 870, r"al\s*nada|الندى"),
        ("alnas", "قناة الناس", "قنوات دينية", 860, r"al\s*nas|قناة\s*الناس"),
        ("assadissa", "السادسة للقرآن الكريم", "قرآن كريم", 850, r"assadissa|السادسة"),
        ("quran_alg", "القرآن الكريم الجزائرية", "قرآن كريم", 840, r"coran|القرآن.*الجزائر"),
        ("alafasy", "قناة العفاسي", "قرآن كريم", 830, r"afasy|العفاسي"),
        ("huda_tv", "قناة الهدى", "قنوات دينية", 820, r"huda\s*tv|الهدى"),
        ("zad_tv", "قناة زاد العلمية", "قنوات دينية", 810, r"\bzad\b|قناة\s*زاد"),
        ("aleman", "قناة الإيمان", "قنوات دينية", 800, r"eman|الإيمان"),
        ("peace_tv", "Peace TV الإسلامية", "قنوات دينية", 795, r"peace\s*tv"),
        ("misk_quran", "تلاوات القرآن الكريم", "قرآن كريم", 790, r"quran|قرآن|قران"),
    ],
    "sports": [
        ("bein_news", "beIN Sports الإخبارية", "رياضة عربية", 1000, r"bein.*news|بي\s*ان.*الإخبارية"),
        ("bein_xtra", "beIN Sports المفتوحة", "رياضة عربية", 990, r"bein.*(?:fta|open|xtra)|بي\s*ان.*المفتوحة"),
        ("alkass_1", "الكأس 1 الرياضية", "رياضة عربية", 970, r"(?:al\s*kass|الكأس|الكاس)\s*(?:one|1)\b"),
        ("alkass_2", "الكأس 2 الرياضية", "رياضة عربية", 960, r"(?:al\s*kass|الكأس|الكاس)\s*(?:two|2)\b"),
        ("alkass_3", "الكأس 3 الرياضية", "رياضة عربية", 950, r"(?:al\s*kass|الكأس|الكاس)\s*(?:three|3)\b"),
        ("alkass_4", "الكأس 4 الرياضية", "رياضة عربية", 940, r"(?:al\s*kass|الكأس|الكاس)\s*(?:four|4)\b"),
        ("ad_sports_1", "أبوظبي الرياضية 1", "رياضة عربية", 930, r"(?:abu\s*dhabi|ad)\s*sport(?:s)?\s*1|أبوظبي\s*الرياضية\s*1"),
        ("ad_sports_2", "أبوظبي الرياضية 2", "رياضة عربية", 920, r"(?:abu\s*dhabi|ad)\s*sport(?:s)?\s*2|أبوظبي\s*الرياضية\s*2"),
        ("dubai_sports_1", "دبي الرياضية 1", "رياضة عربية", 910, r"dubai\s*sport(?:s)?(?:\s*1)?\b(?!\s*[23])|دبي\s*الرياضية(?:\s*1)?"),
        ("dubai_sports_2", "دبي الرياضية 2", "رياضة عربية", 900, r"dubai\s*sport(?:s)?\s*2|دبي\s*الرياضية\s*2"),
        ("dubai_sports_3", "دبي الرياضية 3", "رياضة عربية", 890, r"dubai\s*sport(?:s)?\s*3|دبي\s*الرياضية\s*3"),
        ("ksa_sports_1", "السعودية الرياضية 1", "رياضة عربية", 885, r"(?:ksa|saudi)\s*sport(?:s)?\s*1|الرياضية\s*السعودية\s*1"),
        ("ksa_sports_2", "السعودية الرياضية 2", "رياضة عربية", 880, r"(?:ksa|saudi)\s*sport(?:s)?\s*2|الرياضية\s*السعودية\s*2"),
        ("sharjah_sports", "الشارقة الرياضية", "رياضة عربية", 870, r"sharjah\s*sport|الشارقة\s*الرياضية"),
        ("ontime_1", "أون تايم سبورتس 1", "رياضة عربية", 865, r"on\s*time\s*sport(?:s)?(?:\s*1)?|أون\s*تايم\s*سبورت"),
        ("ontime_2", "أون تايم سبورتس 2", "رياضة عربية", 860, r"on\s*time\s*sport(?:s)?\s*2|أون\s*تايم\s*سبورت.*2"),
        ("arryadia", "المغربية الرياضية", "رياضة عربية", 850, r"arryadia|الرياضية\s*المغربية"),
        ("kuwait_sports", "الكويت الرياضية", "رياضة عربية", 845, r"kuwait\s*sport|ktv\s*sport|الكويت\s*الرياضية"),
        ("oman_sports", "عمان الرياضية", "رياضة عربية", 840, r"oman\s*sport|عمان\s*الرياضية"),
        ("bahrain_sports", "البحرين الرياضية", "رياضة عربية", 830, r"bahrain\s*sport|البحرين\s*الرياضية"),
        ("jordan_sports", "الأردن الرياضية", "رياضة عربية", 820, r"jordan\s*sport|الأردن\s*الرياضية"),
        ("iraq_sports", "العراقية الرياضية", "رياضة عربية", 810, r"iraq.*sport|العراقية\s*الرياضية"),
        ("yemen_sports", "اليمن الرياضية", "رياضة عربية", 805, r"yemen.*sport|اليمن\s*الرياضية"),
        ("dubai_racing", "دبي ريسينج", "رياضة عربية", 795, r"dubai\s*racing"),
        ("yas_sports", "قناة ياس الرياضية", "رياضة عربية", 790, r"\byas\b|قناة\s*ياس"),
        ("al_ahly_tv", "قناة النادي الأهلي", "رياضة عربية", 785, r"al\s*ahly|الأهلي"),
        ("zamalek_tv", "قناة الزمالك", "رياضة عربية", 780, r"zamalek|الزمالك"),
    ],
    "movies": [
        ("mbc_1", "MBC 1", "منوعات عربية", 1000, r"\bmbc\s*1\b"),
        ("mbc_2", "MBC 2", "أفلام أجنبي", 990, r"\bmbc\s*2\b"),
        ("mbc_4", "MBC 4", "مسلسلات", 980, r"\bmbc\s*4\b"),
        ("mbc_action", "MBC Action", "أفلام أجنبي", 975, r"mbc\s*action"),
        ("mbc_max", "MBC Max", "أفلام أجنبي", 970, r"mbc\s*max"),
        ("mbc_drama", "MBC دراما", "مسلسلات", 965, r"mbc\s*drama"),
        ("mbc_masr", "MBC مصر", "منوعات عربية", 960, r"mbc\s*masr|mbc\s*egypt"),
        ("mbc_bollywood", "MBC بوليوود", "أفلام هندي", 955, r"mbc\s*bollywood"),
        ("rotana_cinema", "روتانا سينما", "أفلام عربي", 950, r"rotana\s*cinema|روتانا\s*سينما"),
        ("rotana_drama", "روتانا دراما", "مسلسلات", 940, r"rotana\s*drama|روتانا\s*دراما"),
        ("rotana_classic", "روتانا كلاسيك", "أفلام عربي", 930, r"rotana\s*classic|روتانا\s*كلاسيك"),
        ("rotana_khalijiah", "روتانا خليجية", "منوعات عربية", 925, r"rotana\s*khalij|روتانا\s*خليجية"),
        ("alsaeedah", "قناة السعيدة", "قنوات يمنية", 920, r"saeedah|السعيدة|السعيده"),
        ("dubai_tv", "تلفزيون دبي", "منوعات عربية", 910, r"dubai\s*tv|تلفزيون\s*دبي"),
        ("dubai_one", "Dubai One", "أفلام أجنبي", 905, r"dubai\s*one"),
        ("sama_dubai", "سما دبي", "منوعات عربية", 900, r"sama\s*dubai|سما\s*دبي"),
        ("abu_dhabi_tv", "تلفزيون أبوظبي", "منوعات عربية", 895, r"abu\s*dhabi\s*tv|تلفزيون\s*أبوظبي"),
        ("alemarat", "قناة الإمارات", "منوعات عربية", 890, r"al\s*emarat|emarat\s*tv|الإمارات"),
        ("roya_tv", "قناة رؤيا", "منوعات عربية", 885, r"\broya\b|رؤيا"),
        ("sharjah_tv", "تلفزيون الشارقة", "منوعات عربية", 880, r"sharjah\s*tv|تلفزيون\s*الشارقة"),
        ("qatar_tv", "تلفزيون قطر", "منوعات عربية", 870, r"qatar\s*tv|تلفزيون\s*قطر"),
        ("cbc_egypt", "CBC دراما / عامة", "مسلسلات", 865, r"\bcbc\b"),
        ("alnahar", "قناة النهار", "منوعات عربية", 860, r"al\s*nahar|النهار"),
        ("sada_elbalad", "صدى البلد", "منوعات عربية", 855, r"sada\s*el\s*balad|صدى\s*البلد"),
        ("dmc", "قناة DMC", "مسلسلات", 850, r"\bdmc\b"),
        ("kuwait_tv", "تلفزيون الكويت", "منوعات عربية", 840, r"ktv\s*1|kuwait\s*tv|تلفزيون\s*الكويت"),
        ("oman_tv", "تلفزيون عمان", "منوعات عربية", 830, r"oman\s*tv|تلفزيون\s*عمان"),
        ("yemen_tv", "الفضائية اليمنية", "قنوات يمنية", 825, r"yemen\s*tv|الفضائية\s*اليمنية|اليمن\s*الفضائية"),
        ("aden_tv", "قناة عدن", "قنوات يمنية", 820, r"aden\s*tv|قناة\s*عدن"),
        ("lbc_tv", "قناة LBC", "منوعات عربية", 815, r"\blbc\b|lbci"),
        ("mtv_lebanon", "MTV لبنان", "منوعات عربية", 810, r"mtv\s*lebanon"),
        ("aljadeed", "قناة الجديد", "منوعات عربية", 805, r"al\s*jadeed|الجديد"),
        ("samira_tv", "سميرة TV", "منوعات عربية", 800, r"samira\s*tv"),
        ("syria_drama", "سوريا دراما", "مسلسلات", 795, r"syria\s*drama|سوريا\s*دراما"),
        ("nile_cinema", "نايل سينما", "أفلام عربي", 790, r"nile\s*cinema|نايل\s*سينما"),
        ("nile_drama", "نايل دراما", "مسلسلات", 785, r"nile\s*drama|نايل\s*دراما"),
    ],
    "documentary": [
        ("aljazeera_doc", "الجزيرة الوثائقية", "وثائقيات", 1000, r"jazeera\s*doc|الجزيرة\s*الوثائقية"),
        ("asharq_doc", "الشرق الوثائقية", "وثائقيات", 980, r"asharq\s*doc|الشرق\s*الوثائقية"),
        ("natgeo_ad", "ناشيونال جيوغرافيك أبوظبي", "وثائقيات", 970, r"nat(?:ional)?\s*geo.*(?:abu|arab|ad)|ناشيونال\s*جيوغرافيك"),
        ("alaraby_2", "العربي 2 (ثقافة ووثائقي)", "ثقافة", 960, r"al\s*araby\s*2|العربي\s*2"),
        ("alwathaeqya", "الوثائقية المصرية", "وثائقيات", 950, r"wathaeqya|الوثائقية"),
        ("asharq_discovery", "الشرق ديسكفري", "وثائقيات", 940, r"asharq\s*discovery|الشرق\s*ديسكفري"),
        ("saudi_cultural", "الثقافية السعودية", "ثقافة", 920, r"saudi.*cultur|الثقافية\s*السعودية"),
        ("om_cultural", "عمان الثقافية", "ثقافة", 910, r"oman.*cultur|عمان\s*الثقافية"),
        ("kuwait_ethraa", "إثراء الكويتية", "ثقافة", 900, r"ethraa|إثراء|اثراء"),
        ("almajd_doc", "المجد الوثائقية", "وثائقيات", 890, r"majd.*doc|المجد\s*الوثائقية"),
        ("almajd_science", "المجد العلمية", "تعليم وثقافة", 880, r"majd.*(?:sci|elm)|المجد\s*العلمية"),
        ("quest_ar", "كويست عربية", "وثائقيات", 870, r"quest\s*arab|كويست"),
        ("nile_culture", "النيل الثقافية", "ثقافة", 860, r"nile\s*cultur|النيل\s*الثقافية"),
        ("alsharqiya_doc", "وثائقيات عربية", "وثائقيات", 850, r"documentar|وثائق"),
    ],
    "variety": [
        ("fatafeat", "قناة فتافيت (طبخ)", "منوعات عربية", 950, r"fatafeat|فتافيت"),
        ("cbc_sofra", "CBC سفرة (طبخ)", "منوعات عربية", 940, r"cbc\s*sofra|سفرة"),
        ("pnc_food", "PNC Food (طبخ)", "منوعات عربية", 930, r"pnc\s*food|فود"),
        ("rotana_music", "روتانا موسيقى", "منوعات عربية", 920, r"rotana\s*music|روتانا\s*موسيقى"),
        ("wanasah_music", "قناة وناسة موسيقى", "منوعات عربية", 910, r"wanasah\s*music"),
    ],
}

YOUTUBE_LIVE_SEEDS = [
    ("news", "aljazeera", "الجزيرة", "أخبار عربية", 1000, ["https://www.youtube.com/@aljazeera/live"]),
    ("news", "aljazeera_mubasher", "الجزيرة مباشر", "أخبار عربية", 980, ["https://www.youtube.com/@AlJazeeraMubasher/live"]),
    ("news", "alarabiya", "العربية", "أخبار عربية", 975, ["https://www.youtube.com/@AlArabiya/live"]),
    ("news", "alhadath", "الحدث", "أخبار عربية", 970, ["https://www.youtube.com/@AlHadath/live"]),
    ("news", "sky_news_arabia", "سكاي نيوز عربية", "أخبار عربية", 960, ["https://www.youtube.com/@skynewsarabia/live"]),
    ("news", "asharq_news", "الشرق للأخبار", "أخبار عربية", 950, ["https://www.youtube.com/@asharqnews/live"]),
    ("news", "alaraby_tv", "التلفزيون العربي", "أخبار عربية", 940, ["https://www.youtube.com/@AlarabyTv_News/live"]),
    ("news", "yemen_shabab", "يمن شباب", "أخبار يمنية", 935, ["https://www.youtube.com/@YemenShababTV/live"]),
    ("news", "belqees", "قناة بلقيس", "أخبار يمنية", 930, ["https://www.youtube.com/@BelqeesTV/live"]),
    ("news", "almahriah", "قناة المهرية", "أخبار يمنية", 925, ["https://www.youtube.com/@AlmahriahTV/live"]),
    ("news", "suhail", "قناة سهيل", "أخبار يمنية", 920, ["https://www.youtube.com/@SuhailChannel/live"]),
    ("news", "aljumhuriya", "قناة الجمهورية", "أخبار يمنية", 915, ["https://www.youtube.com/@AlJumhuriyaTV/live"]),
    ("news", "bbc_arabic", "BBC عربي", "أخبار عالمية", 900, ["https://www.youtube.com/@BBCNewsArabic/live"]),
    ("news", "france24_ar", "فرانس 24 عربي", "أخبار عالمية", 890, ["https://www.youtube.com/@FRANCE24Arabic/live"]),
    ("news", "dw_arabic", "DW عربية", "أخبار عالمية", 880, ["https://www.youtube.com/@DWArabic/live"]),
    ("news", "trt_arabi", "TRT عربي", "أخبار عالمية", 870, ["https://www.youtube.com/@TRTArabi/live"]),
    ("news", "alghad", "قناة الغد", "أخبار عربية", 850, ["https://www.youtube.com/@AlghadTV/live"]),
    ("news", "almashhad", "قناة المشهد", "أخبار عربية", 840, ["https://www.youtube.com/@almashhadmedia/live"]),
    ("news", "alqahera_news", "القاهرة الإخبارية", "أخبار عربية", 815, ["https://www.youtube.com/@AlQaheraNewsTV/live"]),
    ("news", "syria_tv", "تلفزيون سوريا", "أخبار عربية", 795, ["https://www.youtube.com/@SyriaTelevision/live"]),
    ("religious", "makkah_quran", "القرآن الكريم (مكة المكرمة)", "قرآن كريم", 1000, [
        "https://www.youtube.com/@MakkahLive/live",
        "https://www.youtube.com/@SaudiQuranTv/live",
    ]),
    ("religious", "madinah_sunnah", "السنة النبوية (المدينة المنورة)", "قرآن كريم", 990, [
        "https://www.youtube.com/@MadinahLive/live",
        "https://www.youtube.com/@SaudiSunnahTv/live",
    ]),
    ("religious", "almajd_quran", "المجد للقرآن الكريم", "قرآن كريم", 960, ["https://www.youtube.com/@AlmajdQuran/live"]),
    ("religious", "iqraa", "قناة اقرأ", "قنوات دينية", 920, ["https://www.youtube.com/@IqraaTV/live"]),
    ("religious", "alresalah", "قناة الرسالة", "قنوات دينية", 910, ["https://www.youtube.com/@AlResalah/live"]),
    ("religious", "zad_tv", "قناة زاد العلمية", "قنوات دينية", 810, ["https://www.youtube.com/@ZadTVchannel/live"]),
    ("religious", "huda_tv", "قناة الهدى", "قنوات دينية", 820, ["https://www.youtube.com/@HudaTV/live"]),
    ("religious", "alnada", "قناة الندى", "قنوات دينية", 870, ["https://www.youtube.com/@AlnadaTV/live"]),
    ("sports", "bein_news", "beIN Sports الإخبارية", "رياضة عربية", 1000, ["https://www.youtube.com/@beINSPORTS/live"]),
    ("sports", "alkass_1", "الكأس الرياضية", "رياضة عربية", 970, ["https://www.youtube.com/@AlkassTV/live"]),
    ("documentary", "aljazeera_doc", "الجزيرة الوثائقية", "وثائقيات", 1000, ["https://www.youtube.com/@AlJazeeraDocumentary/live"]),
    ("documentary", "asharq_doc", "الشرق الوثائقية", "وثائقيات", 980, ["https://www.youtube.com/@AsharqDocumentary/live"]),
    ("documentary", "alaraby_2", "العربي 2 (ثقافة ووثائقي)", "ثقافة", 960, ["https://www.youtube.com/@Alaraby2TV/live"]),
    ("documentary", "dw_doc_ar", "DW وثائقية عربية", "وثائقيات", 930, ["https://www.youtube.com/@DWDocumentaryArabic/live"]),
]

COMPILED_ROSTER = {}
for cat_k, items in ELITE_ROSTER.items():
    COMPILED_ROSTER[cat_k] = [
        (ck, disp, grp, prio, re.compile(pat, re.IGNORECASE))
        for (ck, disp, grp, prio, pat) in items
    ]

GROUP_RE = re.compile(r'group-title="([^"]*)"', re.IGNORECASE)
LOGO_RE = re.compile(r'tvg-logo="([^"]*)"', re.IGNORECASE)
RES_RE = re.compile(r'\((\d{3,4})p\)', re.IGNORECASE)
BRACKET_RE = re.compile(r'\s*\[[^\]]*\]')

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

OEMBED_BASE = "https://www.youtube.com/oembed"
YT_SEARCH_BASE = "https://www.youtube.com/results"


def http_get_text(url, timeout=10, headers=None, max_bytes=262144):
    hdrs = {"User-Agent": BROWSER_UA, "Accept": "*/*"}
    if headers:
        hdrs.update({k: v for k, v in headers.items() if v})
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        status = getattr(resp, "status", 200)
        final_url = resp.geturl()
        ctype = (resp.headers.get("Content-Type") or "").lower()
        data = resp.read(max_bytes)
        text = data.decode("utf-8", errors="ignore")
        return status, final_url, ctype, text


def clean_channel_name(raw_name):
    s = BRACKET_RE.sub("", raw_name or "")
    s = RES_RE.sub("", s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s or raw_name.strip()


def normalize_key(name):
    s = clean_channel_name(name).lower()
    s = re.sub(r'[^\u0600-\u06FFa-z0-9]+', '', s)
    return s


def parse_duration_text(txt):
    if not txt:
        return 0
    parts = [p for p in re.findall(r'\d+', str(txt))]
    if not parts:
        return 0
    try:
        nums = [int(p) for p in parts]
        if len(nums) == 3:
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
        if len(nums) == 2:
            return nums[0] * 60 + nums[1]
        if len(nums) == 1:
            return nums[0]
    except Exception:
        pass
    return 0


def check_youtube_oembed_embeddable(video_id):
    if not video_id or not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        return False
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    url = f"{OEMBED_BASE}?url={urllib.parse.quote(watch_url, safe='')}&format=json"
    try:
        st, _, _, txt = http_get_text(url, timeout=OEMBED_TIMEOUT, max_bytes=16384)
        return st == 200 and '"title"' in txt
    except Exception:
        return False


def _extract_yt_initial_data_json(html):
    for marker in ("var ytInitialData = ", 'window["ytInitialData"] = ', "ytInitialData = "):
        idx = html.find(marker)
        if idx == -1:
            continue
        start = html.find("{", idx)
        if start == -1:
            continue
        try:
            obj, _ = json.JSONDecoder().raw_decode(html, start)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def _collect_video_renderers(node, out_list):
    if isinstance(node, dict):
        vr = node.get("videoRenderer")
        if isinstance(vr, dict) and vr.get("videoId"):
            vid = str(vr.get("videoId", "")).strip()
            title_runs = (vr.get("title") or {}).get("runs") or []
            title = "".join(str(r.get("text", "")) for r in title_runs) or str((vr.get("title") or {}).get("simpleText", ""))
            len_txt = str((vr.get("lengthText") or {}).get("simpleText", ""))
            dur_sec = parse_duration_text(len_txt)

            is_live = False
            for b in (vr.get("badges") or []):
                lbl = str((b.get("metadataBadgeRenderer") or {}).get("label", "")).upper()
                style = str((b.get("metadataBadgeRenderer") or {}).get("style", "")).upper()
                if "LIVE" in lbl or "LIVE" in style or "مباشر" in lbl:
                    is_live = True
            for ov in (vr.get("thumbnailOverlays") or []):
                st = str((ov.get("thumbnailOverlayTimeStatusRenderer") or {}).get("style", "")).upper()
                if st == "LIVE":
                    is_live = True

            out_list.append({
                "id": vid,
                "title": title,
                "duration": dur_sec,
                "is_live": is_live,
            })
            return
        for v in node.values():
            _collect_video_renderers(v, out_list)
    elif isinstance(node, list):
        for item in node:
            _collect_video_renderers(item, out_list)


def search_youtube_videos(query, limit=8):
    if HAS_YTDLP:
        try:
            cmd = [
                "yt-dlp",
                "--flat-playlist",
                "--dump-json",
                "--no-warnings",
                "--ignore-errors",
                "--socket-timeout", "10",
                f"ytsearch{limit}:{query}",
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=22,
                encoding="utf-8",
                errors="ignore",
            )
            results = []
            for ln in (proc.stdout or "").splitlines():
                ln = ln.strip()
                if not ln.startswith("{"):
                    continue
                try:
                    d = json.loads(ln)
                except Exception:
                    continue
                vid = str(d.get("id", "")).strip()
                if not re.fullmatch(r'[A-Za-z0-9_-]{11}', vid):
                    continue
                live_st = str(d.get("live_status", "") or "").lower()
                is_live = (live_st == "is_live") or bool(d.get("is_live"))
                dur = d.get("duration")
                dur_sec = int(dur) if isinstance(dur, (int, float)) and dur > 0 else 0
                results.append({
                    "id": vid,
                    "title": str(d.get("title", "") or ""),
                    "duration": dur_sec,
                    "is_live": is_live,
                })
            if results:
                return results
        except Exception:
            pass

    try:
        url = f"{YT_SEARCH_BASE}?search_query={urllib.parse.quote(query)}&hl=ar"
        hdrs = {
            "User-Agent": BROWSER_UA,
            "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
            "Cookie": "CONSENT=YES+cb.20240101-01-p0.en+FX+111",
        }
        st, _, _, html = http_get_text(url, timeout=YOUTUBE_CHECK_TIMEOUT, headers=hdrs, max_bytes=2 * 1024 * 1024)
        if 200 <= st < 400:
            data = _extract_yt_initial_data_json(html)
            if data:
                found = []
                _collect_video_renderers(data, found)
                return found[:limit]
    except Exception:
        pass
    return []


def resolve_smart_youtube_channel(cat_k, ckey, disp, sub_grp, prio, live_only, min_dur_sec, queries):
    pool_by_id = {}

    for q_idx, q in enumerate(queries):
        hits = search_youtube_videos(q, limit=8)
        for h in hits:
            vid = h["id"]
            if not vid:
                continue
            dur = h["duration"]
            is_live = h["is_live"]

            if live_only and not is_live:
                continue
            if not is_live and 0 < dur < 180:
                continue

            if is_live:
                score = 2000
            elif dur >= max(min_dur_sec, 1800) and dur <= 36000:
                score = 1500 + min(dur // 60, 240)
            elif dur >= min_dur_sec:
                score = 1250 + min(dur // 60, 180)
            elif dur >= 480:
                score = 750 + (dur // 60)
            else:
                score = 300

            score -= q_idx * 15
            prev = pool_by_id.get(vid)
            if not prev or score > prev["score"]:
                pool_by_id[vid] = {
                    "id": vid,
                    "title": h["title"],
                    "duration": dur,
                    "is_live": is_live,
                    "score": score,
                }

        strong = [x for x in pool_by_id.values() if x["score"] >= 1200]
        if (live_only and len(strong) >= 2) or (not live_only and len(strong) >= 5):
            break

    ranked = sorted(pool_by_id.values(), key=lambda x: -x["score"])
    verified_servers = []
    pack_num = 1
    max_srvs = 1 if live_only else MAX_SERVERS_PER_CHANNEL

    for cand in ranked[:10]:
        if len(verified_servers) >= max_srvs:
            break
        if not check_youtube_oembed_embeddable(cand["id"]):
            continue
        if cand["is_live"]:
            lbl = "يوتيوب مباشر" if live_only else "بث مباشر"
        else:
            mins = cand["duration"] // 60
            prefix = "وثائقي" if cat_k == "documentary" else ("تلاوة" if cat_k == "religious" else "باقة")
            lbl = f"{prefix} {pack_num} ({mins} د)" if mins >= 10 else f"{prefix} {pack_num}"
            pack_num += 1
        verified_servers.append({
            "label": lbl,
            "url": f"https://www.youtube.com/watch?v={cand['id']}",
            "type": "youtube",
        })

    return cat_k, ckey, disp, sub_grp, prio, verified_servers


def parse_m3u(raw_text, source_bonus=0, forced_category=None):
    entries = []
    cur_name = ""
    cur_group = ""
    cur_logo = ""
    cur_ref = ""
    cur_ua = ""

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            gm = GROUP_RE.search(line)
            lm = LOGO_RE.search(line)
            cur_group = gm.group(1).strip() if gm else ""
            cur_logo = lm.group(1).strip() if lm else ""
            comma_idx = line.rfind(",")
            cur_name = line[comma_idx + 1:].strip() if comma_idx != -1 else ""
        elif line.startswith("#EXTVLCOPT:http-user-agent="):
            cur_ua = line.split("=", 1)[1].strip()
        elif line.startswith("#EXTVLCOPT:http-referrer="):
            cur_ref = line.split("=", 1)[1].strip()
        elif line.startswith("#"):
            continue
        elif line.lower().startswith(("http://", "https://")):
            if cur_name:
                low_name = cur_name.lower()
                if "[not 24/7]" in low_name:
                    cur_name = cur_group = cur_logo = cur_ref = cur_ua = ""
                    continue
                is_geoblocked = "[geo-blocked]" in low_name
                res_m = RES_RE.search(cur_name)
                res_val = int(res_m.group(1)) if res_m else 0
                entries.append({
                    "raw_name": cur_name,
                    "clean_name": clean_channel_name(cur_name),
                    "raw_group": cur_group,
                    "logo": cur_logo,
                    "url": line,
                    "referer": cur_ref,
                    "user_agent": cur_ua,
                    "res": res_val,
                    "is_geoblocked": is_geoblocked,
                    "source_bonus": source_bonus,
                    "forced_category": forced_category,
                })
            cur_name = cur_group = cur_logo = cur_ref = cur_ua = ""
    return entries


def classify_arab_entry(entry):
    name = entry["clean_name"]
    raw_grp = (entry["raw_group"] or "").lower()
    forced = entry["forced_category"]

    search_cats = [forced] if forced else [k for k, _ in CATEGORIES_META]
    for cat_k in search_cats:
        for (ck, disp, grp, prio, pat) in COMPILED_ROSTER.get(cat_k, []):
            if pat.search(name):
                return (cat_k, ck, disp, grp, prio + entry["source_bonus"], True)

    if entry.get("is_geoblocked"):
        return None

    gtags = [t.strip() for t in raw_grp.split(";") if t.strip()]
    g_joined = " ".join(gtags)

    def has_any(words):
        return any(w in g_joined or w in name.lower() for w in words)

    if forced == "news":
        return ("news", normalize_key(name), name, "أخبار عربية", 450 + entry["source_bonus"], False)

    if has_any(["kids", "animation", "cartoon", "أطفال", "اطفال", "كرتون", "أناشيد"]):
        return ("kids", normalize_key(name), name, "أطفال وكرتون", 320 + entry["source_bonus"], False)
    if has_any(["religious", "islamic", "quran", "ديني", "إسلامي", "قرآن"]):
        if NON_ISLAMIC_BLOCK_RE.search(name):
            return None
        return ("religious", normalize_key(name), name, "قنوات دينية", 320 + entry["source_bonus"], False)
    if has_any(["sport", "رياض"]):
        return ("sports", normalize_key(name), name, "رياضة عربية", 320 + entry["source_bonus"], False)
    if has_any(["documentary", "culture", "education", "science", "وثائق", "ثقاف", "تعليم"]):
        return ("documentary", normalize_key(name), name, "وثائقيات وثقافة", 320 + entry["source_bonus"], False)
    if has_any(["news", "أخبار", "اخبار"]):
        return ("news", normalize_key(name), name, "أخبار عربية", 320 + entry["source_bonus"], False)
    if has_any(["movie", "series", "drama", "cinema", "أفلام", "مسلسلات", "دراما"]):
        return ("movies", normalize_key(name), name, "أفلام ومسلسلات", 300 + entry["source_bonus"], False)
    if has_any(["entertainment", "منوعات"]):
        return ("movies", normalize_key(name), name, "منوعات عربية", 285 + entry["source_bonus"], False)

    if NON_ISLAMIC_BLOCK_RE.search(name):
        return None
    return ("variety", normalize_key(name), name, "منوعات عربية", 310 + entry["source_bonus"], False)


def verify_m3u8_stream(url, referer="", user_agent="", allow_retry=True):
    hdrs = {}
    if user_agent:
        hdrs["User-Agent"] = user_agent
    if referer:
        hdrs["Referer"] = referer

    attempts = 2 if allow_retry else 1
    for attempt in range(attempts):
        t0 = time.monotonic()
        try:
            status, final_url, ctype, text = http_get_text(
                url, timeout=STREAM_CHECK_TIMEOUT, headers=hdrs, max_bytes=65536
            )
            if status == 403:
                return "GEO_403", 9999, 0
            if status < 200 or status >= 400:
                return "FAIL", 9999, 0

            is_m3u = "#EXTM3U" in text[:1024]
            is_media = any(m in ctype for m in ("mpegurl", "video/", "octet-stream", "mp2t"))
            if not is_m3u and not is_media:
                return "FAIL", 9999, 0

            detected_res = 0
            if is_m3u:
                for m in re.finditer(r'RESOLUTION=\d+x(\d+)', text):
                    h = int(m.group(1))
                    if h > detected_res:
                        detected_res = h

                if "#EXT-X-STREAM-INF" in text:
                    variant_url = None
                    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                    for idx, ln in enumerate(lines):
                        if ln.startswith("#EXT-X-STREAM-INF") and idx + 1 < len(lines):
                            nxt = lines[idx + 1]
                            if not nxt.startswith("#"):
                                variant_url = urllib.parse.urljoin(final_url, nxt)
                                break
                    if variant_url:
                        st2, _, ctype2, text2 = http_get_text(
                            variant_url, timeout=STREAM_CHECK_TIMEOUT, headers=hdrs, max_bytes=32768
                        )
                        if st2 == 403:
                            return "GEO_403", 9999, 0
                        if st2 < 200 or st2 >= 400:
                            return "FAIL", 9999, 0
                        if "#EXTM3U" not in text2[:1024] and "mpegurl" not in ctype2:
                            return "FAIL", 9999, 0
                elif "#EXTINF" not in text and "#EXT-X-TARGETDURATION" not in text:
                    return "FAIL", 9999, 0

            latency = int((time.monotonic() - t0) * 1000)
            return "OK", latency, detected_res
        except urllib.error.HTTPError as he:
            if he.code == 403:
                return "GEO_403", 9999, 0
            return "FAIL", 9999, 0
        except Exception:
            if attempt + 1 < attempts:
                time.sleep(0.35)
                continue
            return "FAIL", 9999, 0
    return "FAIL", 9999, 0


def verify_youtube_live_candidates(yt_urls):
    saw_bot_block = False
    hdrs = {
        "User-Agent": BROWSER_UA,
        "Accept-Language": "en-US,en;q=0.9",
        "Cookie": "CONSENT=YES+cb.20240101-01-p0.en+FX+111",
    }

    for yt_url in yt_urls:
        try:
            status, final_url, _, html = http_get_text(
                yt_url, timeout=YOUTUBE_CHECK_TIMEOUT, headers=hdrs, max_bytes=3 * 1024 * 1024
            )
            if status == 429 or "consent.youtube.com" in final_url:
                saw_bot_block = True
                continue
            if status < 200 or status >= 400:
                continue

            is_valid_yt_page = ("ytInitialPlayerResponse" in html) or ("ytInitialData" in html)
            if not is_valid_yt_page:
                saw_bot_block = True
                continue

            has_live = (
                '"isLive":true' in html
                or '"isLiveNow":true' in html
                or '"isLiveContent":true' in html
            )
            if not has_live:
                continue

            vid = None
            m_canon = re.search(
                r'rel="canonical"\s+href="https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})"',
                html,
            )
            if m_canon:
                vid = m_canon.group(1)
            else:
                m_vd = re.search(
                    r'"videoDetails"\s*:\s*\{\s*"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"',
                    html,
                )
                if m_vd:
                    vid = m_vd.group(1)
                else:
                    m_url = re.search(r'[?&]v=([A-Za-z0-9_-]{11})', final_url)
                    if m_url:
                        vid = m_url.group(1)

            if vid and check_youtube_oembed_embeddable(vid):
                return "LIVE", f"https://www.youtube.com/watch?v={vid}"
            if not vid:
                return "LIVE", yt_url
        except urllib.error.HTTPError as he:
            if he.code in (429, 403):
                saw_bot_block = True
        except Exception:
            saw_bot_block = True

    if saw_bot_block and yt_urls:
        return "BLOCKED_FALLBACK", yt_urls[0]
    return "OFFLINE", None


def load_json_safe(path):
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def main():
    t_start = time.monotonic()
    print("=" * 76)
    print(f"  Al-Barq Elite Channels Builder v5.0 (7 Categories | yt-dlp={'YES' if HAS_YTDLP else 'NO'})")
    print("=" * 76)

    existing_cfg = load_json_safe(CHANNELS_JSON_PATH)
    custom_cfg = load_json_safe(CUSTOM_JSON_PATH)

    matches = custom_cfg.get("matches") or existing_cfg.get("matches") or []
    pinned_by_cat = custom_cfg.get("pinned_channels") or {}

    # ------------------------------------------------------------------
    # PHASE A1: TAILORED SMART YOUTUBE ENGINE (Kids + Quran + Docs ONLY!)
    # ------------------------------------------------------------------
    print(f"[*] Phase A1: Resolving {len(SMART_YOUTUBE_CATALOG)} tailored Arabic channels (Kids / Quran / Docs)...")
    smart_yt_by_cat = {k: {} for k, _ in CATEGORIES_META}

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = [
            ex.submit(resolve_smart_youtube_channel, cat_k, ckey, disp, grp, prio, live_only, min_dur, qs)
            for (cat_k, ckey, disp, grp, prio, live_only, min_dur, qs) in SMART_YOUTUBE_CATALOG
        ]
        for fut in concurrent.futures.as_completed(futs):
            cat_k, ckey, disp, grp, prio, srvs = fut.result()
            if srvs:
                smart_yt_by_cat[cat_k][ckey] = (disp, grp, prio, srvs)
                lbls = " | ".join(s["label"] for s in srvs)
                print(f"  [SMART-{cat_k.upper()}] {disp}: {len(srvs)} [{lbls}]")

    # ------------------------------------------------------------------
    # PHASE A2: ARABIC M3U SOURCES + DIRECT /LIVE YOUTUBE CHECKS
    # ------------------------------------------------------------------
    all_arab_entries = []
    print(f"[*] Phase A2: Fetching {len(ARAB_M3U_SOURCES)} Arab M3U sources...")

    def _fetch_m3u(src):
        sname, surl, bonus, forced = src
        try:
            st, _, _, txt = http_get_text(surl, timeout=M3U_FETCH_TIMEOUT, max_bytes=5 * 1024 * 1024)
            if 200 <= st < 400 and "#EXTM3U" in txt[:2048]:
                return sname, parse_m3u(txt, source_bonus=bonus, forced_category=forced), None
            return sname, [], f"HTTP {st}"
        except Exception as e:
            return sname, [], str(e)

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        for sname, parsed, err in ex.map(_fetch_m3u, ARAB_M3U_SOURCES):
            if err:
                print(f"  [!] {sname}: FAILED ({err})")
            else:
                all_arab_entries.extend(parsed)

    print(f"  [+] Loaded {len(all_arab_entries)} raw Arab M3U entries")

    candidates = {k: {} for k, _ in CATEGORIES_META}
    seen_urls_global = set()

    for entry in all_arab_entries:
        url = entry["url"]
        if url in seen_urls_global:
            continue
        cls = classify_arab_entry(entry)
        if not cls:
            continue
        seen_urls_global.add(url)
        cat_k, ckey, disp, sub_grp, prio, is_elite = cls
        if not ckey:
            continue

        bucket = candidates[cat_k].get(ckey)
        if not bucket:
            bucket = {
                "cat_key": cat_k,
                "ckey": ckey,
                "name": disp,
                "group": sub_grp,
                "priority": prio,
                "is_elite": is_elite,
                "logo": entry["logo"],
                "raw_servers": [],
            }
            candidates[cat_k][ckey] = bucket
        else:
            if prio > bucket["priority"]:
                bucket["priority"] = prio
                bucket["name"] = disp
                bucket["group"] = sub_grp
            bucket["is_elite"] = bucket["is_elite"] or is_elite
            if not bucket["logo"] and entry["logo"]:
                bucket["logo"] = entry["logo"]

        if len(bucket["raw_servers"]) < 4:
            bucket["raw_servers"].append({
                "url": url,
                "referer": entry["referer"],
                "user_agent": entry["user_agent"],
                "res": entry["res"],
                "is_geoblocked": entry["is_geoblocked"],
                "source_bonus": entry["source_bonus"],
            })

    to_check_arab = []
    for cat_k, _ in CATEGORIES_META:
        cap_check = 180 if cat_k == "variety" else 140
        ranked = sorted(
            candidates[cat_k].values(),
            key=lambda x: (-x["priority"], -max((s["res"] for s in x["raw_servers"]), default=0), x["name"]),
        )[:cap_check]
        for ch in ranked:
            for srv in ch["raw_servers"]:
                to_check_arab.append((ch, srv))

    print(f"[*] Live-checking {len(to_check_arab)} Arab M3U8 streams + {len(YOUTUBE_LIVE_SEEDS)} YouTube /live channels...")

    verified_servers = {}
    geo403_servers = {}
    yt_verified = {}

    def _check_arab_stream(pair):
        ch, srv = pair
        st, lat, det_res = verify_m3u8_stream(
            srv["url"], srv["referer"], srv["user_agent"], allow_retry=ch["is_elite"]
        )
        return ch, srv, st, lat, max(srv["res"], det_res)

    def _check_yt_task(seed):
        cat_k, ckey, disp, grp, prio, yt_urls = seed
        st, resolved_url = verify_youtube_live_candidates(yt_urls)
        return cat_k, ckey, disp, grp, prio, st, resolved_url

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        m3u_futs = [ex.submit(_check_arab_stream, p) for p in to_check_arab]
        yt_futs = [ex.submit(_check_yt_task, s) for s in YOUTUBE_LIVE_SEEDS]

        for fut in concurrent.futures.as_completed(m3u_futs):
            ch, srv, st, lat, eff_res = fut.result()
            key = (ch["cat_key"], ch["ckey"])
            if st == "OK":
                verified_servers.setdefault(key, []).append({
                    "url": srv["url"],
                    "referer": srv["referer"],
                    "user_agent": srv["user_agent"],
                    "res": eff_res,
                    "latency": lat,
                    "source_bonus": srv["source_bonus"],
                    "type": "auto",
                })
            elif st == "GEO_403" and ch["is_elite"]:
                geo403_servers.setdefault(key, []).append({
                    "url": srv["url"],
                    "referer": srv["referer"],
                    "user_agent": srv["user_agent"],
                    "res": eff_res,
                    "latency": 3000,
                    "source_bonus": srv["source_bonus"],
                    "type": "auto",
                })

        for fut in concurrent.futures.as_completed(yt_futs):
            cat_k, ckey, disp, grp, prio, st, resolved_url = fut.result()
            if st in ("LIVE", "BLOCKED_FALLBACK") and resolved_url:
                yt_verified[(cat_k, ckey)] = (disp, grp, prio, resolved_url, st)

    # ------------------------------------------------------------------
    # PHASE A3: LIVE-ONLY SMART YOUTUBE FALLBACK FOR MISSING NEWS & SPORTS
    # ------------------------------------------------------------------
    missing_live_only = [
        item for item in LIVE_ONLY_YT_SEARCH_FALLBACKS
        if (item[0], item[1]) not in verified_servers and (item[0], item[1]) not in yt_verified
    ]
    if missing_live_only:
        print(f"[*] Phase A3: LIVE-ONLY YouTube search for {len(missing_live_only)} missing News/Sports channels...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            futs = [
                ex.submit(resolve_smart_youtube_channel, cat_k, ckey, disp, grp, prio, True, 0, qs)
                for (cat_k, ckey, disp, grp, prio, qs) in missing_live_only
            ]
            for fut in concurrent.futures.as_completed(futs):
                cat_k, ckey, disp, grp, prio, srvs = fut.result()
                if srvs:
                    smart_yt_by_cat[cat_k][ckey] = (disp, grp, prio, srvs)
                    print(f"  [LIVE-ONLY OK] {disp}: {srvs[0]['url']}")

    built_by_cat = {}
    used_names_by_cat = {}
    all_used_names_first_six = set()

    for cat_k, cat_display in CATEGORIES_META:
        max_cap = MAX_PER_CATEGORY_BY_CAT.get(cat_k, DEFAULT_MAX_PER_CATEGORY)
        built = []
        used_names = set()

        for custom_ch in (pinned_by_cat.get(cat_k) or pinned_by_cat.get(cat_display) or []):
            cname = str(custom_ch.get("name", "")).strip()
            if not cname:
                continue
            built.append(custom_ch)
            used_names.add(normalize_key(cname))

        merged_map = {}

        for (ck_cat, ckey), srvs in verified_servers.items():
            if ck_cat != cat_k:
                continue
            ch_meta = candidates[cat_k][ckey]
            srvs_sorted = sorted(srvs, key=lambda s: (-s["source_bonus"], -s["res"], s["latency"]))
            srv_objs = []
            for idx, s in enumerate(srvs_sorted[:MAX_SERVERS_PER_CHANNEL]):
                lbl = f"HD {s['res']}p" if s["res"] >= 720 else (f"{s['res']}p" if s["res"] > 0 else ("البث الرئيسي" if idx == 0 else f"سيرفر {idx + 1}"))
                obj = {"label": lbl, "url": s["url"], "type": "auto"}
                if s["referer"]:
                    obj["referer"] = s["referer"]
                if s["user_agent"]:
                    obj["user_agent"] = s["user_agent"]
                srv_objs.append(obj)

            merged_map[ckey] = {
                "name": ch_meta["name"],
                "group": ch_meta["group"],
                "logo": ch_meta["logo"],
                "priority": ch_meta["priority"],
                "tier": 1,
                "best_latency": srvs_sorted[0]["latency"],
                "servers": srv_objs,
            }

        for ckey, (disp, grp, prio, srvs) in smart_yt_by_cat[cat_k].items():
            if ckey in merged_map:
                combined = merged_map[ckey]["servers"] + srvs
                merged_map[ckey]["servers"] = combined[:MAX_SERVERS_PER_CHANNEL]
                merged_map[ckey]["priority"] = max(merged_map[ckey]["priority"], prio)
                merged_map[ckey]["name"] = disp
                merged_map[ckey]["group"] = grp
            else:
                merged_map[ckey] = {
                    "name": disp,
                    "group": grp,
                    "logo": "",
                    "priority": prio,
                    "tier": 1,
                    "best_latency": 200,
                    "servers": srvs[:MAX_SERVERS_PER_CHANNEL],
                }

        for (ck_cat, ckey), (disp, grp, prio, yt_url, yt_state) in yt_verified.items():
            if ck_cat != cat_k:
                continue
            yt_srv = {"label": "يوتيوب مباشر", "url": yt_url, "type": "youtube"}
            if ckey in merged_map:
                existing_urls = {s["url"] for s in merged_map[ckey]["servers"]}
                if yt_url not in existing_urls:
                    if len(merged_map[ckey]["servers"]) < MAX_SERVERS_PER_CHANNEL:
                        merged_map[ckey]["servers"].append(yt_srv)
                    else:
                        merged_map[ckey]["servers"][-1] = yt_srv
            else:
                merged_map[ckey] = {
                    "name": disp,
                    "group": grp,
                    "logo": "",
                    "priority": prio,
                    "tier": 1 if yt_state == "LIVE" else 2,
                    "best_latency": 500,
                    "servers": [yt_srv],
                }

        for (ck_cat, ckey), srvs in geo403_servers.items():
            if ck_cat != cat_k or ckey in merged_map:
                continue
            ch_meta = candidates[cat_k][ckey]
            srvs_sorted = sorted(srvs, key=lambda s: (-s["source_bonus"], -s["res"]))
            s = srvs_sorted[0]
            obj = {"label": "بث عربي", "url": s["url"], "type": "auto"}
            if s["referer"]:
                obj["referer"] = s["referer"]
            if s["user_agent"]:
                obj["user_agent"] = s["user_agent"]
            merged_map[ckey] = {
                "name": ch_meta["name"],
                "group": ch_meta["group"],
                "logo": ch_meta["logo"],
                "priority": ch_meta["priority"],
                "tier": 3,
                "best_latency": 3000,
                "servers": [obj],
            }

        ranked_arab = sorted(
            merged_map.values(),
            key=lambda x: (x["tier"], -x["priority"], x["best_latency"], x["name"]),
        )
        for ch in ranked_arab:
            if len(built) >= max_cap:
                break
            nk = normalize_key(ch["name"])
            if nk in used_names:
                continue
            if cat_k == "variety" and nk in all_used_names_first_six:
                continue
            used_names.add(nk)
            if cat_k != "variety":
                all_used_names_first_six.add(nk)
            ch_out = {"name": ch["name"], "group": ch["group"], "servers": ch["servers"]}
            if ch["logo"]:
                ch_out["logo"] = ch["logo"]
            built.append(ch_out)

        built_by_cat[cat_k] = built
        used_names_by_cat[cat_k] = used_names
        print(f"  [ARAB READY] {cat_display}: {len(built)} / {max_cap}")

    # ------------------------------------------------------------------
    # PHASE B: CONTROLLED GLOBAL HD FILLER + HIGH-VOLUME VARIETY CATEGORY
    # ------------------------------------------------------------------
    if FILL_WITH_GLOBAL_TO_REACH_MAX:
        deficient_cats = [
            cat_k for cat_k, _ in CATEGORIES_META
            if len(built_by_cat[cat_k]) < MAX_PER_CATEGORY_BY_CAT.get(cat_k, DEFAULT_MAX_PER_CATEGORY)
            and GLOBAL_CATEGORY_SOURCES.get(cat_k)
        ]
        if deficient_cats:
            print(f"[*] Phase B: Fetching & verifying Global HD feeds for {len(deficient_cats)} categories...")
            downloaded_global = {}
            all_global_urls = {}
            for cat_k in deficient_cats:
                for sname, surl, _, _ in GLOBAL_CATEGORY_SOURCES[cat_k]:
                    all_global_urls[surl] = sname

            def _dl_global(item):
                surl, sname = item
                try:
                    st, _, _, txt = http_get_text(surl, timeout=M3U_FETCH_TIMEOUT, max_bytes=6 * 1024 * 1024)
                    if 200 <= st < 400 and "#EXTM3U" in txt[:2048]:
                        return surl, txt
                except Exception as e:
                    print(f"  [!] Global {sname}: FAILED ({e})")
                return surl, ""

            with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
                for surl, txt in ex.map(_dl_global, all_global_urls.items()):
                    if txt:
                        downloaded_global[surl] = txt

            global_tasks = []
            for cat_k in deficient_cats:
                max_cap = MAX_PER_CATEGORY_BY_CAT.get(cat_k, DEFAULT_MAX_PER_CATEGORY)
                cat_max_global = MAX_GLOBAL_FILLER_BY_CAT.get(cat_k, max_cap)
                need = min(max_cap - len(built_by_cat[cat_k]), cat_max_global)
                if need <= 0:
                    continue

                raw_pool = []
                for sname, surl, bonus, sub_lbl in GLOBAL_CATEGORY_SOURCES[cat_k]:
                    txt = downloaded_global.get(surl, "")
                    if not txt:
                        continue
                    for e in parse_m3u(txt, source_bonus=bonus, forced_category=cat_k):
                        e["global_sub_lbl"] = sub_lbl
                        raw_pool.append(e)

                filtered_global = []
                seen_global_nk = set(used_names_by_cat[cat_k])
                if cat_k == "variety":
                    seen_global_nk |= all_used_names_first_six

                for e in raw_pool:
                    if e["is_geoblocked"] or e["url"] in seen_urls_global:
                        continue
                    if cat_k == "religious":
                        if NON_ISLAMIC_BLOCK_RE.search(e["clean_name"]) or not ISLAMIC_ONLY_RE.search(e["clean_name"]):
                            continue
                    if cat_k == "news" and e["source_bonus"] >= 60 and "news" not in (e["raw_group"] or "").lower() and "news" not in e["clean_name"].lower():
                        continue
                    if cat_k == "variety" and NON_ISLAMIC_BLOCK_RE.search(e["clean_name"]):
                        continue
                    nk = normalize_key(e["clean_name"])
                    if not nk or nk in seen_global_nk:
                        continue
                    seen_global_nk.add(nk)
                    seen_urls_global.add(e["url"])
                    filtered_global.append(e)

                filtered_global.sort(key=lambda x: (-x["source_bonus"], -x["res"], x["clean_name"]))
                check_cap = 260 if cat_k == "variety" else 110
                check_limit = min(check_cap, max(need * 2, 45))
                for e in filtered_global[:check_limit]:
                    global_tasks.append((cat_k, e))

            print(f"  [*] Live-checking {len(global_tasks)} global candidate streams...")
            global_ok = {k: [] for k in deficient_cats}

            def _check_global(pair):
                ck, e = pair
                st, lat, det_res = verify_m3u8_stream(e["url"], e["referer"], e["user_agent"], allow_retry=False)
                return ck, e, st, lat, max(e["res"], det_res)

            with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                for ck, e, st, lat, eff_res in ex.map(_check_global, global_tasks):
                    if st == "OK":
                        global_ok[ck].append((e, lat, eff_res))

            for cat_k in deficient_cats:
                max_cap = MAX_PER_CATEGORY_BY_CAT.get(cat_k, DEFAULT_MAX_PER_CATEGORY)
                cat_max_global = MAX_GLOBAL_FILLER_BY_CAT.get(cat_k, max_cap)
                ok_list = sorted(global_ok[cat_k], key=lambda t: (-t[0]["source_bonus"], -t[2], t[1]))
                added_g = 0
                for e, lat, eff_res in ok_list:
                    if len(built_by_cat[cat_k]) >= max_cap or added_g >= cat_max_global:
                        break
                    nk = normalize_key(e["clean_name"])
                    if nk in used_names_by_cat[cat_k]:
                        continue
                    used_names_by_cat[cat_k].add(nk)
                    lbl = f"HD {eff_res}p" if eff_res >= 720 else (f"{eff_res}p" if eff_res > 0 else "بث مباشر")
                    srv_obj = {"label": lbl, "url": e["url"], "type": "auto"}
                    if e["referer"]:
                        srv_obj["referer"] = e["referer"]
                    if e["user_agent"]:
                        srv_obj["user_agent"] = e["user_agent"]
                    ch_out = {
                        "name": e["clean_name"],
                        "group": e.get("global_sub_lbl") or "عالمي HD",
                        "servers": [srv_obj],
                    }
                    if e["logo"]:
                        ch_out["logo"] = e["logo"]
                    built_by_cat[cat_k].append(ch_out)
                    added_g += 1
                print(f"  [+] Phase B added {added_g} verified live channels to {cat_k} -> total {len(built_by_cat[cat_k])}")

    prev_cats_by_name = {
        c.get("category", ""): c for c in (existing_cfg.get("categories") or []) if isinstance(c, dict)
    }

    final_categories = []
    total_channels = 0

    for cat_k, cat_display in CATEGORIES_META:
        chs = built_by_cat[cat_k]
        if not chs and cat_display in prev_cats_by_name:
            prev_cat = prev_cats_by_name[cat_display]
            print(f"  [!] {cat_display}: 0 channels -> keeping previous snapshot!")
            final_categories.append(prev_cat)
            total_channels += len(prev_cat.get("channels") or [])
        else:
            print(f"  [FINAL] {cat_display}: {len(chs)} verified channels")
            final_categories.append({
                "category": cat_display,
                "channels": chs,
            })
            total_channels += len(chs)

    if total_channels == 0:
        print("[ERROR] 0 total channels. Aborting overwrite!")
        sys.exit(1)

    output = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "matches": matches,
        "categories": final_categories,
    }

    CHANNELS_JSON_PATH.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    elapsed = time.monotonic() - t_start
    print("-" * 76)
    print(f"[DONE] Saved {CHANNELS_JSON_PATH.name} with {total_channels} verified channels across {len(final_categories)} categories in {elapsed:.1f}s.")


if __name__ == "__main__":
    main()
