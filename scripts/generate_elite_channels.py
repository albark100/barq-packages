#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Al-Barq Elite Channels Generator (v5.5 — Keep-Alive Encrypted/omxx + Pos-6 Display + Host Inventory)
----------------------------------------------------------------------------------------------------
Runs automatically via GitHub Actions every 6 hours inside `albark100/barq-packages`.

Key Upgrades in v5.5 (100% compatible with Al-Barq Android App v7.25+ / v7.28+):
0. v5.5 Upgrades (builds on v5.4):
   - Persistent Keep-Alive Protection for `omxx.net` (root domain + all subdomains like `edge01/edge02.cdn.omxx.net`)
     and Encrypted Bouquets (`beIN`, `OSN`, `SSC`, `ART`, `StarzPlay`, `Shahid`, `AD Sports Premium`, `MBC+`):
     * New channels MUST still pass a real live check at least once before entering `channels.json`.
     * Once live, keep-alive channels are never auto-deleted or quarantined on GitHub check hiccups, while
       automatically refreshing links whenever live checks succeed.
     * Manual `blocked_hosts` in `custom_channels.json` ALWAYS overrides keep-alive and purges the host immediately.
   - Capacity Reservation First -> Position-6 Display Ordering (across ALL categories):
     * Slots within `max_cap` are reserved strictly in order: Pinned -> Elite -> Encrypted -> Arabic Other -> Filler,
       so Pinned and Elite channels are never displaced.
     * Display layout per category: First 5 Elite -> Encrypted bouquets (starting at pos 6) -> Manual `pinned_channels`
       -> Remaining Elite -> Other Arabic -> Global Filler.
     * Channels already inside `ELITE_ROSTER` (e.g. `MBC Max`, `MBC+ دراما`, free `beIN News/FTA`) remain naturally in Elite.
   - Full Host Inventory in `channel_health.json` (`schema: 4`):
     * `keep_alive_active_hosts`: all hosts/IPs serving protected keep-alive & encrypted channels.
     * `active_hosts_summary`: all active hosts/IPs across `channels.json` sorted by channel count for easy `blocked_hosts` control.

Previous v5.2 Features:
1. Strict Church / Christian / Missionary Purge (Name + Domain filter) across Kids, Religious & Variety.
2. Fixed 5 Misclassified News Streams (Al-Arabiya vs DW, Sky News Horizontal vs Vertical, Asharq News vs
   Discovery, Alaraby TV vs Alaraby 2, Alghad vs Alghadeer).
3. Zero-Duplicate Smart YouTube Engine: Global video_id reservation across channels + Anti-Spam +
   Title/Uploader relevance scoring + @handle/live resilient backup server.
4. Safe Deep HLS Verification: Rejects unsupported DRM (SAMPLE-AES / Widevine / PlayReady), performs a
   lightweight Range-free first-segment probe, and strips broken SSAI macro params ([APP_NAME] etc.).
5. Resilience for Single-Host / omxx.net Channels:
   - Mandatory Host Diversity across the 3 server slots (official/ABR hosts first, distinct backup hosts).
   - Unlocks Phase A3 (YouTube Live) & Phase B (Multi-Quality / Alternate-Host Backup Enrichment) across
     ALL 7 categories — even full 50/50 or 150/150 categories.
   - Supports `extra_servers` in `custom_channels.json` to inject backup servers directly into any channel.
6. Channel Health Memory (`channel_health.json`) + Domain Outage Guard + Order Lock:
   - Prevents sudden mass deletion if a major host (e.g. edge01.cdn.omxx.net) hiccups during a run.
   - 1-run (6-hour) per-channel grace window before dropping temporarily failing channels.
   - Order Lock preserves exact existing channel order from `channels.json` so channels never jump around.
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
    "sports": 70,
    "movies": 70,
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
SEGMENT_PROBE_TIMEOUT = 5
YOUTUBE_CHECK_TIMEOUT = 11
OEMBED_TIMEOUT = 7
MAX_WORKERS = 40

# Resilience, Quarantine & Health Memory Configuration
GRACE_MAX_FAILS = 1               # Survive 1 failed 6-hour run (6h); drop on 2nd consecutive failure
DOMAIN_OUTAGE_MIN_CHANNELS = 5    # Trigger domain outage guard for hosts with >= 5 previously healthy channels
DOMAIN_OUTAGE_FAIL_RATIO = 0.60   # If >= 60% of a host's channels fail simultaneously, treat as temp outage
DOMAIN_OUTAGE_MAX_RUNS = 2        # Max consecutive runs (12h) to preserve a failing host before purging & quarantining
QUARANTINE_PROBE_INTERVAL_HOURS = 12  # Re-probe quarantined hosts every 12 hours
QUARANTINE_PROBE_RUNS = 2             # Re-probe every 2nd 6-hour run (= 12h); return on first success
QUARANTINE_PROBE_SAMPLES = 3          # Lightweight sample URLs checked per quarantined host during probe
QUARANTINE_MAX_AGE_DAYS = 60          # Drop stale quarantine entries with no samples after 60 days
ENABLE_ORDER_LOCK = True          # Preserve relative channel ordering within each priority tier

# Optional manual host blocklist (empty by default; customizable via custom_channels.json `blocked_hosts` / `allow_hosts`)
# NOTE: Manual `blocked_hosts` ALWAYS overrides `DEFAULT_KEEP_ALIVE_HOSTS` and encrypted keep-alive protection!
DEFAULT_BLOCKED_HOSTS = set()
ACTIVE_BLOCKED_HOSTS = set(DEFAULT_BLOCKED_HOSTS)
ACTIVE_QUARANTINED_HOSTS = set()

# Persistent keep-alive root domains (matches root + all subdomains e.g. edge01/edge02.cdn.omxx.net)
DEFAULT_KEEP_ALIVE_HOSTS = {"omxx.net"}
ACTIVE_KEEP_ALIVE_HOSTS = set(DEFAULT_KEEP_ALIVE_HOSTS)
ENCRYPTED_DISPLAY_START_INDEX = 5  # First 5 channels are Elite; non-Elite encrypted bouquets start at position 6

ROOT_DIR = Path(__file__).resolve().parent.parent
CHANNELS_JSON_PATH = ROOT_DIR / "channels.json"
CUSTOM_JSON_PATH = ROOT_DIR / "custom_channels.json"
HEALTH_JSON_PATH = ROOT_DIR / "channel_health.json"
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
DISPLAY_TO_CAT_KEY = {disp: ck for ck, disp in CATEGORIES_META}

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
    r"quran|quraan|coran|kuran|قرآن|قران|إسلام|اسلام|islam|muslim|sunnah|sunna|sonnah|سنة|السنة|مكة|makkah|mecca|"
    r"المدينة|madinah|medina|iqraa|اقرأ|اقرا|resalah|risala|رسالة|الرسالة|(?<!almagd)majd|المجد|rahma|الرحمة|nada|الندى|"
    r"zad|زاد|huda|الهدى|afasy|العفاسي|irth|الإرث|peace\s*tv|eman|الإيمان|assadissa|السادسة|دعوة|حديث|فقه|شرعي|أزهر|azhar|"
    r"alfath|الفتح|alistiqama|الاستقامة|alnas|الناس|sharjah.*quran|الشارقة\s*للقرآن",
    re.IGNORECASE,
)

# Comprehensive Church / Christian / Missionary / Non-Islamic filter (Name + Domain)
# Note: Carefully avoids matching Algerian `El Hayat TV` while blocking `Al Hayat TV`.
NON_ISLAMIC_BLOCK_RE = re.compile(
    r"sat-?\s*7|aghapy|\bctv\b|mesat|noursat|nour\s*el\s*shabeb|nour\s*mariam|nour\s*al\s*sharq|\bnour\s*tv\b|"
    r"tele\s*lumiere|charity\s*tv|mariam\s*tv|coptic|jesus|christ|church|god\s*stands|koogi\s*tv|"
    r"al\s*karma|alkarma|alfady|al\s*hayat\s*tv|vatican|ewtn|\btbn\b|god\s*tv|gospel|bible|catholic|orthodox|"
    r"\b3abn\b|\babnsat\b|\babn\s*africa\b|hope\s*channel|\bsbn\s*tv\b|sonlife|daystar|angel\s*tv|"
    r"ishtar\s*tv|\bdg\s*:\s*(?:tv|radio)\b|3\.16\s*channel|miracle\s*tv|el\s*shaddai|"
    r"al\s*horreya|alhorreya|al\s*kalema|alkalema|love\s*world|loveworld|faith\s*africa|mission\s*asia|"
    r"\bmta\s*3\b|\bmta3\b|ahmadiyya|almagd\s*tv|kingdom\s*sat|al\s*malakoot|evangelical|trinity\s*broadcast|"
    r"الكلمة|الحرية\s*(?:تي\s*في|tv)|الملكوت|الكرمة|أغابي|مي\s*سات|نورسات|سات\s*7",
    re.IGNORECASE,
)

NON_ISLAMIC_DOMAIN_RE = re.compile(
    r"dg\.church|godstands\.tv|abnvideos\.com|3abn\.|sardius\.media|sat7|nour\d+satlive|"
    r"elfaro4|koogi\.tv|ishtartv\.com|316hls\.|angelafrica|angeltv|tbn\.org|ewtn\.com|"
    r"alhorreya\.tv|buximedia\.com/coa/alkalema|lwarabic|faithnow|missionasia|mta3alarabia|almagd\.tv",
    re.IGNORECASE,
)

# Global Adult / XXX filter (applies across ALL categories including variety)
ADULT_BLOCK_RE = re.compile(
    r"\b(?:xxx|adult|porn|porno|erotic|erotica|hentai|nsfw|playboy|hustler|brazzers|penthouse|"
    r"redlight|dorcel|vivid|sex\s*tv|sextv|18\+|\+18)\b|إباحي|اباحي|للكبار\s*فقط",
    re.IGNORECASE,
)

# Specialized category purity filters (keep Shop / Radio / Music out of specialized categories)
SPECIALIZED_CATEGORIES = {"kids", "news", "religious", "sports", "movies", "documentary"}
SPECIALIZED_LEAK_GROUP_RE = re.compile(
    r"\b(?:shop|shopping|teleshop|radio|music|adult|xxx)\b|تسوق|تسوّق|مبيعات|راديو|إذاعة|اذاعة|موسيقى|موسيقي|أغاني|اغاني|طرب",
    re.IGNORECASE,
)
SPECIALIZED_LEAK_NAME_RE = re.compile(
    r"\b(?:shop|shopping|teleshop|home\s*shopping|qvc|hsn|radio|music|vevo|karaoke)\b|"
    r"تسوق|تسوّق|مبيعات|راديو|إذاعة|اذاعة|موسيقى|موسيقي|أغاني|اغاني|طرب",
    re.IGNORECASE,
)
ARAB_SPORTS_MATCH_RE = re.compile(
    r"\bsport(?:s)?\b|سبورت|رياضة|رياضه|رياضي|الرياضية|الرياضيه",
    re.IGNORECASE,
)

# Sub-group labels used by Phase B global filler channels (lowest priority tier)
GLOBAL_FILLER_GROUPS = {
    "عالمي HD",
    "نخبة HD عالمية",
    "طبخ وسفر",
    "منوعات عالمية",
    "ترفيه وكوميديا",
    "كلاسيك",
    "موسيقى",
    "قنوات عامة",
    "قرآن وإسلاميات",
}

# Encrypted / Premium Arabic bouquets (keep-alive after passing live check once + displayed starting at pos 6)
FREE_BEIN_RE = re.compile(
    r"(?:bein|بي\s*[أاإآ]?ن).*(?:news|fta|open|xtra|الإخبارية|الاخبارية|المفتوحة|المفتوحه)",
    re.IGNORECASE,
)
ENCRYPTED_BOUQUET_RE = re.compile(
    r"\bbein\b|بي\s*[أاإآ]?ن\s*(?:سبورت|موفيز|دراما|سيريز|أفلام|افلام|بوكس)|"
    r"\bosn\b|أو\s*إس\s*إن|او\s*اس\s*ان|"
    r"\bssc\b(?:\s*(?:sport|sports|extra|news|\d))?|قنوات\s*ssc|"
    r"\bart\s*(?:aflam|cinema|hekayat|movies|أفلام|افلام|حكايات|سينما)\b|"
    r"starz\s*play|ستارز\s*بلاي|"
    r"\bshahid\b|شاهد\s*(?:vip|أفلام|افلام|مسلسلات|مباشر)|"
    r"(?:abu\s*dhabi|ad)\s*sport(?:s)?\s*premium|أبوظبي\s*الرياضية\s*(?:بريميوم|آسيا)|"
    r"\bmbc\s*(?:\+|plus)\b|mbc\+",
    re.IGNORECASE,
)

# High-trust official/CDN hosts prioritized over single-bitrate non-official aggregators
OFFICIAL_CDN_HINTS = (
    "edgenextcdn.net",
    "akamaized.net",
    "getaj.net",
    "alarabiya.net",
    "skynewsarabia.com",
    "asharq.com",
    "kwikmotion.com",
    "spacetoongo.com",
    "france24.com",
    "mangomolo.com",
    "mgmlcdn.com",
    "ercdn.net",
    "itworkscdn.net",
    "fasttvcdn.com",
    "hibridcdn.net",
    "vidgyor.com",
    "youtube.com",
)

# Exclude mismatched URLs from specific elite channel keys
URL_EXCLUDE_BY_CKEY = {
    "alarabiya": ("dwamdstream", "dwstream", "dw.com", "skynewsarabia", "/sna.m3u8"),
    "asharq_news": ("asharqdiscovery", "asharqdoc", "asharqdocumentary"),
    "alaraby_tv": ("alaraby2",),
    "alghad": ("alghadeer",),
}

# Anti-spam filter for YouTube Smart Search
YT_SPAM_RE = re.compile(
    r"ببجي|pubg|ماين\s*كرافت|minecraft|فري\s*فاير|free\s*fire|روبلوكس|roblox|"
    r"ردة\s*فعل|reaction|مقلب|مقالب|prank|تحدي\s*الاكل|#shorts|\bshorts\b|تيك\s*توك|tiktok",
    re.IGNORECASE,
)

# Unsupported DRM markers in HLS playlists
UNSUPPORTED_DRM_RE = re.compile(
    r"METHOD=SAMPLE-AES|widevine|playready|fairplay|com\.apple\.streamingkeydelivery|urn:uuid:edef8ba9",
    re.IGNORECASE,
)

# Expired token query parameters (distinguish real geo-block from dead token on HTTP 403)
TEMP_TOKEN_PARAM_RE = re.compile(
    r"(?:^|[?&])(?:token|expires|exp|hdnea|wmsauthsign|signature|sig|auth_key|st|e)=",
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
    ("sports", "alkass_1", "الكأس 1 الرياضية", "رياضة عربية", 970, ["قنوات الكاس الرياضية بث مباشر"]),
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
        ("alarabiya", "العربية", "أخبار عربية", 975, r"^(?!.*\bdw\b)(?!.*دويتشه)(?!.*sky)(?!.*سكاي)(?!.*\bbbc\b)(?!.*\bcnn\b)(?!.*france)(?!.*فرانس)(?!.*trt)(?!.*cnbc)(?:.*(?:al\s*arabiya|العربية))(?!.*(?:hadath|business|fm|الحدث))"),
        ("alhadath", "الحدث", "أخبار عربية", 970, r"al\s*hadath|الحدث"),
        ("sky_news_arabia", "سكاي نيوز عربية", "أخبار عربية", 960, r"sky\s*news\s*arab|سكاي\s*نيوز"),
        ("asharq_news", "الشرق للأخبار", "أخبار عربية", 950, r"asharq(?:\s*news)?(?!.*(?:doc|discovery|وثائق|ديسكفري))|الشرق\s*للأخبار"),
        ("alaraby_tv", "التلفزيون العربي", "أخبار عربية", 940, r"(?:al\s*araby(?:\s*tv)?|التلفزيون\s*العربي)(?!.*(?:\b2\b|٢))"),
        ("yemen_shabab", "يمن شباب", "أخبار يمنية", 935, r"yemen\s*shabab|يمن\s*شباب"),
        ("belqees", "قناة بلقيس", "أخبار يمنية", 930, r"belqees|بلقيس"),
        ("almahriah", "قناة المهرية", "أخبار يمنية", 925, r"mahriah|المهرية|المهريه"),
        ("suhail", "قناة سهيل", "أخبار يمنية", 920, r"suhail|سهيل"),
        ("aljumhuriya", "قناة الجمهورية", "أخبار يمنية", 915, r"jumhuriya|الجمهورية"),
        ("alikhbariya", "الإخبارية السعودية", "أخبار عربية", 910, r"ekhbariya|ikhbariya|الإخبارية|الاخبارية"),
        ("bbc_arabic", "BBC عربي", "أخبار عالمية", 900, r"bbc.*arab|بي\s*بي\s*سي"),
        ("france24_ar", "فرانس 24 عربي", "أخبار عالمية", 890, r"france\s*24.*arab|فرانس\s*24"),
        ("dw_arabic", "DW عربية", "أخبار عالمية", 880, r"\bdw\b.*(?:arab|عربي|العربي)|دويتشه"),
        ("trt_arabi", "TRT عربي", "أخبار عالمية", 870, r"trt\s*arab|تي\s*آر\s*تي\s*عربي"),
        ("rt_arabic", "RT عربي", "أخبار عالمية", 860, r"\brt\b.*arab|روسيا\s*اليوم"),
        ("alghad", "قناة الغد", "أخبار عربية", 850, r"\bal\s*ghad\b(?!eer)|قناة\s*الغد(?!ير)"),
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
        ("thmanyah_1", "ثمانية 1 (الدوري السعودي)", "دوري روشن", 985, r"thman(?:yah|ya|iya)\s*1\b|ثمانية\s*1|ثمانيه\s*1"),
        ("thmanyah_2", "ثمانية 2 (الدوري السعودي)", "دوري روشن", 980, r"thman(?:yah|ya|iya)\s*2\b|ثمانية\s*2|ثمانيه\s*2"),
        ("thmanyah_3", "ثمانية 3 (الدوري السعودي)", "دوري روشن", 975, r"thman(?:yah|ya|iya)\s*3\b|ثمانية\s*3|ثمانيه\s*3"),
        ("alkass_1", "الكأس 1 الرياضية", "رياضة عربية", 970, r"(?:al\s*kass|الكأس|الكاس)\s*(?:one|1)\b"),
        ("alkass_2", "الكأس 2 الرياضية", "رياضة عربية", 960, r"(?:al\s*kass|الكأس|الكاس)\s*(?:two|2)\b"),
        ("alkass_3", "الكأس 3 الرياضية", "رياضة عربية", 950, r"(?:al\s*kass|الكأس|الكاس)\s*(?:three|3)\b"),
        ("alkass_4", "الكأس 4 الرياضية", "رياضة عربية", 940, r"(?:al\s*kass|الكأس|الكاس)\s*(?:four|4)\b"),
        ("ad_sports_1", "أبوظبي الرياضية 1", "رياضة عربية", 930, r"(?:abu\s*dhabi|ad)\s*sport(?:s)?\s*1|أبوظبي\s*الرياضية\s*1"),
        ("ad_sports_2", "أبوظبي الرياضية 2", "رياضة عربية", 920, r"(?:abu\s*dhabi|ad)\s*sport(?:s)?\s*2|أبوظبي\s*الرياضية\s*2"),
        ("dubai_sports_1", "دبي الرياضية 1", "رياضة عربية", 910, r"dubai\s*sport(?:s)?(?:\s*1)?\b(?!\s*[23])|دبي\s*الرياضية(?:\s*1)?"),
        ("dubai_sports_2", "دبي الرياضية 2", "رياضة عربية", 900, r"dubai\s*sport(?:s)?\s*2|دبي\s*الرياضية\s*2"),
        ("dubai_sports_3", "دبي الرياضية 3", "رياضة عربية", 890, r"dubai\s*sport(?:s)?\s*3|دبي\s*الرياضية\s*3"),
        ("ksa_sports_1", "السعودية الرياضية 1", "رياضة عربية", 885, r"(?:ksa|saudi)\s*sport(?:s)?\s*1|(?:الرياضية\s*السعودية|السعودية\s*الرياضية)\s*1"),
        ("ksa_sports_2", "السعودية الرياضية 2", "رياضة عربية", 880, r"(?:ksa|saudi)\s*sport(?:s)?\s*2|(?:الرياضية\s*السعودية|السعودية\s*الرياضية)\s*2"),
        ("ksa_sports_3", "السعودية الرياضية 3", "رياضة عربية", 878, r"(?:ksa|saudi)\s*sport(?:s)?\s*3|(?:الرياضية\s*السعودية|السعودية\s*الرياضية)\s*3"),
        ("ksa_sports_4", "السعودية الرياضية 4", "رياضة عربية", 876, r"(?:ksa|saudi)\s*sport(?:s)?\s*4|(?:الرياضية\s*السعودية|السعودية\s*الرياضية)\s*4"),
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
        ("mbc_5", "MBC 5", "منوعات عربية", 978, r"\bmbc\s*5\b"),
        ("mbc_action", "MBC Action", "أفلام أجنبي", 975, r"mbc\s*action"),
        ("mbc_max", "MBC Max", "أفلام أجنبي", 970, r"mbc\s*max"),
        ("mbc_plus_drama", "MBC+ دراما", "مسلسلات", 967, r"mbc\s*(?:\+\s*drama|drama\s*\+|plus\s*drama)|mbc\+.*دراما"),
        ("mbc_drama", "MBC دراما", "مسلسلات", 965, r"mbc\s*drama(?!\s*(?:\+|plus))"),
        ("mbc_masr", "MBC مصر", "منوعات عربية", 960, r"(?:mbc\s*(?:masr|egypt)|mbc\s*مصر)(?!\s*2\b)"),
        ("mbc_masr_2", "MBC مصر 2", "منوعات عربية", 958, r"mbc\s*(?:masr|egypt)\s*2\b|mbc\s*مصر\s*2"),
        ("mbc_iraq", "MBC العراق", "منوعات عربية", 956, r"mbc\s*iraq|mbc\s*العراق"),
        ("mbc_bollywood", "MBC بوليوود", "أفلام هندي", 955, r"mbc\s*bollywood"),
        ("rotana_cinema", "روتانا سينما", "أفلام عربي", 950, r"rotana\s*cinema|روتانا\s*سينما"),
        ("rotana_aflam", "روتانا أفلام", "أفلام عربي", 945, r"rotana\s*aflam|روتانا\s*أفلام|روتانا\s*افلام"),
        ("rotana_drama", "روتانا دراما", "مسلسلات", 940, r"rotana\s*drama|روتانا\s*دراما"),
        ("rotana_comedy", "روتانا كوميدي", "أفلام عربي", 935, r"rotana\s*comedy|روتانا\s*كوميدي"),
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
    ("sports", "alkass_1", "الكأس 1 الرياضية", "رياضة عربية", 970, ["https://www.youtube.com/@AlkassTV/live"]),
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


def http_get_raw(url, timeout=10, headers=None, max_bytes=262144):
    hdrs = {"User-Agent": BROWSER_UA, "Accept": "*/*"}
    if headers:
        hdrs.update({k: v for k, v in headers.items() if v})
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        status = getattr(resp, "status", 200)
        final_url = resp.geturl()
        ctype = (resp.headers.get("Content-Type") or "").lower()
        data = resp.read(max_bytes)
        return status, final_url, ctype, data


def http_get_text(url, timeout=10, headers=None, max_bytes=262144):
    status, final_url, ctype, data = http_get_raw(
        url, timeout=timeout, headers=headers, max_bytes=max_bytes
    )
    text = data.decode("utf-8", errors="ignore")
    return status, final_url, ctype, text


def extract_host(url):
    try:
        return (urllib.parse.urlparse(url or "").netloc or "").lower().strip()
    except Exception:
        return ""


def is_official_cdn_host(url):
    h = extract_host(url)
    return any(tok in h for tok in OFFICIAL_CDN_HINTS)


def _extract_host_only(url_or_host):
    s = str(url_or_host or "").strip().lower()
    if not s:
        return ""
    if "://" in s:
        h = extract_host(s)
    else:
        h = s.split("/", 1)[0]
    return h.split(":", 1)[0].strip()


def is_blocked_host(url_or_host):
    host_only = _extract_host_only(url_or_host)
    if not host_only:
        return False
    for bh in ACTIVE_BLOCKED_HOSTS:
        b = _extract_host_only(bh)
        if not b:
            continue
        if host_only == b or host_only.endswith("." + b):
            return True
    return False


def is_keep_alive_host(url_or_host):
    host_only = _extract_host_only(url_or_host)
    if not host_only:
        return False
    # Manual blocked_hosts ALWAYS overrides keep-alive protection!
    if is_blocked_host(host_only):
        return False
    for kh in ACTIVE_KEEP_ALIVE_HOSTS:
        k = _extract_host_only(kh)
        if not k:
            continue
        if host_only == k or host_only.endswith("." + k):
            return True
    return False


def is_encrypted_channel_name(name):
    s = str(name or "").strip()
    if not s:
        return False
    if FREE_BEIN_RE.search(s):
        return False
    return bool(ENCRYPTED_BOUQUET_RE.search(s))


def is_channel_keep_alive(ch_obj, cat_k=None):
    if not isinstance(ch_obj, dict):
        return False
    if is_channel_obj_blocked(ch_obj, cat_k=cat_k):
        return False
    srvs = ch_obj.get("servers") or []
    if srvs and all(is_blocked_host(str(s.get("url", ""))) for s in srvs):
        return False
    if is_encrypted_channel_name(ch_obj.get("name", "")):
        return True
    for s in srvs:
        if is_keep_alive_host(str(s.get("url", ""))):
            return True
    return False


def is_quarantined_host(url):
    h = extract_host(url)
    if not h or not ACTIVE_QUARANTINED_HOSTS:
        return False
    return h in ACTIVE_QUARANTINED_HOSTS


def is_blocked_adult(name="", raw_group="", url=""):
    if name and ADULT_BLOCK_RE.search(name):
        return True
    if raw_group and ADULT_BLOCK_RE.search(raw_group):
        return True
    if url and ADULT_BLOCK_RE.search(url):
        return True
    return False


def is_category_leak(cat_k, name="", raw_group="", url="", is_elite=False):
    if is_blocked_adult(name, raw_group, url):
        return True
    if is_elite:
        return False
    if cat_k in SPECIALIZED_CATEGORIES:
        if raw_group and SPECIALIZED_LEAK_GROUP_RE.search(raw_group):
            return True
        if name and SPECIALIZED_LEAK_NAME_RE.search(name):
            return True
    return False


def is_blocked_non_islamic(name, url=""):
    if NON_ISLAMIC_BLOCK_RE.search(name or ""):
        return True
    if url and NON_ISLAMIC_DOMAIN_RE.search(url):
        return True
    return False


def is_channel_obj_blocked(ch_obj, cat_k=None):
    if not isinstance(ch_obj, dict):
        return False
    name = str(ch_obj.get("name", ""))
    grp = str(ch_obj.get("group", ""))
    if is_blocked_non_islamic(name) or is_blocked_adult(name, grp):
        return True
    srvs = ch_obj.get("servers") or []
    if srvs and all(is_blocked_host(str(s.get("url", ""))) for s in srvs):
        return True
    for s in srvs:
        su = str(s.get("url", ""))
        if is_blocked_non_islamic("", su) or is_blocked_adult("", "", su):
            return True
    if cat_k and cat_k in SPECIALIZED_CATEGORIES:
        nk = normalize_key(name)
        is_elite = nk in get_elite_nks_by_cat().get(cat_k, set())
        if is_category_leak(cat_k, name=name, raw_group=grp, is_elite=is_elite):
            return True
    return False


_ELITE_NKS_CACHE = None


def get_elite_nks_by_cat():
    global _ELITE_NKS_CACHE
    if _ELITE_NKS_CACHE is not None:
        return _ELITE_NKS_CACHE
    out = {k: set() for k, _ in CATEGORIES_META}
    for cat_k, items in ELITE_ROSTER.items():
        for (_, disp, _, _, _) in items:
            nk = normalize_key(disp)
            if nk:
                out.setdefault(cat_k, set()).add(nk)
    for (cat_k, _, disp, _, _, _, _, _) in SMART_YOUTUBE_CATALOG:
        nk = normalize_key(disp)
        if nk:
            out.setdefault(cat_k, set()).add(nk)
    for (cat_k, _, disp, _, _, _) in YOUTUBE_LIVE_SEEDS:
        nk = normalize_key(disp)
        if nk:
            out.setdefault(cat_k, set()).add(nk)
    _ELITE_NKS_CACHE = out
    return out


def clean_ssai_url(url):
    """Strip broken literal SSAI ad-macro query parameters (e.g. [APP_NAME], [DEVICE_ID])."""
    if not url or "?" not in url:
        return url
    has_macros = ("[" in url and "]" in url) or ("GitHubAction" in url)
    if not has_macros:
        return url
    try:
        parsed = urllib.parse.urlparse(url)
        pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        kept = []
        for k, v in pairs:
            kl = k.lower()
            if kl.startswith("ads.") and (
                ("[" in v and "]" in v)
                or v == ""
                or "githubaction" in v.lower()
                or "pythonscript" in v.lower()
            ):
                continue
            kept.append((k, v))
        new_query = urllib.parse.urlencode(kept, doseq=True)
        cleaned = urllib.parse.urlunparse((
            parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment
        ))
        return cleaned
    except Exception:
        return url


def clean_channel_name(raw_name):
    s = BRACKET_RE.sub("", raw_name or "")
    s = RES_RE.sub("", s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s or (raw_name or "").strip()


def normalize_key(name):
    s = clean_channel_name(name).lower()
    s = re.sub(r'[^\u0600-\u06FFa-z0-9]+', '', s)
    return s


def norm_ar_match(text):
    s = str(text or "").lower()
    s = re.sub(r'[\u064B-\u065F\u0670\u0640]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ة', 'ه').replace('ى', 'ي')
    s = re.sub(r'[^\u0600-\u06FFa-z0-9\s]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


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
            owner_runs = (vr.get("ownerText") or vr.get("longBylineText") or {}).get("runs") or []
            uploader = "".join(str(r.get("text", "")) for r in owner_runs)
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
                "uploader": uploader,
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
                uploader = str(d.get("channel") or d.get("uploader") or "")
                results.append({
                    "id": vid,
                    "title": str(d.get("title", "") or ""),
                    "uploader": uploader,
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


_YT_STOP_WORDS = {
    "قناه", "قناة", "للاطفال", "اطفال", "بالعربي", "بالعربيه", "عربي", "عربيه",
    "تلاوات", "وثائقيات", "وثائقي", "ثقافه", "ووثائقي", "المتواصله", "كلاسيك",
    "التعليمي", "الرياضيه", "الاخباريه", "مباشر", "بث", "tv", "channel", "arabic",
}


def _extract_relevance_tokens(disp):
    norm = norm_ar_match(disp)
    toks = [t for t in norm.split() if len(t) >= 2 and t not in _YT_STOP_WORDS]
    return toks[:5]


def _score_yt_relevance(disp, title, uploader):
    toks = _extract_relevance_tokens(disp)
    if not toks:
        return 0
    blob = f"{norm_ar_match(title)} {norm_ar_match(uploader)}"
    up_norm = norm_ar_match(uploader)
    hits = sum(1 for t in toks if t in blob)
    up_hits = sum(1 for t in toks if t in up_norm)
    if hits == 0:
        return -450
    ratio = hits / len(toks)
    bonus = int(ratio * 260) + (180 if up_hits > 0 else 0)
    return bonus


def fetch_smart_youtube_candidates(cat_k, ckey, disp, sub_grp, prio, live_only, min_dur_sec, queries):
    """Fetch & rank candidate YouTube videos for a channel (without final global dedup yet)."""
    pool_by_id = {}

    for q_idx, q in enumerate(queries):
        hits = search_youtube_videos(q, limit=8)
        for h in hits:
            vid = h["id"]
            if not vid:
                continue
            title = h.get("title", "")
            uploader = h.get("uploader", "")
            if YT_SPAM_RE.search(title):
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

            score += _score_yt_relevance(disp, title, uploader)
            score -= q_idx * 15
            prev = pool_by_id.get(vid)
            if not prev or score > prev["score"]:
                pool_by_id[vid] = {
                    "id": vid,
                    "title": title,
                    "uploader": uploader,
                    "duration": dur,
                    "is_live": is_live,
                    "score": score,
                }

        strong = [x for x in pool_by_id.values() if x["score"] >= 1200]
        if (live_only and len(strong) >= 2) or (not live_only and len(strong) >= 6):
            break

    ranked = sorted(pool_by_id.values(), key=lambda x: -x["score"])[:14]
    return cat_k, ckey, disp, sub_grp, prio, live_only, ranked


def assign_unique_smart_youtube_servers(candidate_rows, global_used_yt_ids):
    """Assign oEmbed-verified YouTube videos in priority order with zero cross-channel duplicates."""
    ordered = sorted(candidate_rows, key=lambda r: (-r[4], r[0], r[1]))
    results = []

    for cat_k, ckey, disp, sub_grp, prio, live_only, ranked in ordered:
        verified_servers = []
        pack_num = 1
        max_srvs = 1 if live_only else MAX_SERVERS_PER_CHANNEL

        for cand in ranked:
            if len(verified_servers) >= max_srvs:
                break
            vid = cand["id"]
            if vid in global_used_yt_ids:
                continue
            if not check_youtube_oembed_embeddable(vid):
                continue
            global_used_yt_ids.add(vid)
            if cand["is_live"]:
                lbl = "يوتيوب مباشر" if live_only else "بث مباشر"
            else:
                mins = cand["duration"] // 60
                prefix = "وثائقي" if cat_k == "documentary" else ("تلاوة" if cat_k == "religious" else "باقة")
                lbl = f"{prefix} {pack_num} ({mins} د)" if mins >= 10 else f"{prefix} {pack_num}"
                pack_num += 1
            verified_servers.append({
                "label": lbl,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "type": "youtube",
            })

        results.append((cat_k, ckey, disp, sub_grp, prio, verified_servers))
    return results


def split_m3u_url_and_headers(raw_url, cur_ref="", cur_ua="", cur_headers=None):
    headers = dict(cur_headers or {})
    ref = cur_ref
    ua = cur_ua
    clean_url = raw_url.strip()
    if "|" in clean_url:
        base_part, opt_part = clean_url.split("|", 1)
        clean_url = base_part.strip()
        for pair in opt_part.split("&"):
            if "=" not in pair:
                continue
            k, v = pair.split("=", 1)
            k_clean = urllib.parse.unquote(k.strip())
            v_clean = urllib.parse.unquote(v.strip())
            if not k_clean or not v_clean:
                continue
            kl = k_clean.lower()
            if kl in ("user-agent", "user_agent", "ua"):
                ua = v_clean
            elif kl in ("referer", "referrer"):
                ref = v_clean
            else:
                headers[k_clean] = v_clean
    return clean_url, ref, ua, headers


def parse_m3u(raw_text, source_bonus=0, forced_category=None):
    entries = []
    cur_name = ""
    cur_group = ""
    cur_logo = ""
    cur_ref = ""
    cur_ua = ""
    cur_headers = {}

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
        elif line.startswith("#EXTVLCOPT:http-origin="):
            org = line.split("=", 1)[1].strip()
            if org:
                cur_headers["Origin"] = org
        elif line.startswith("#"):
            continue
        elif line.lower().startswith(("http://", "https://")):
            if cur_name:
                low_name = cur_name.lower()
                if "[not 24/7]" in low_name:
                    cur_name = cur_group = cur_logo = cur_ref = cur_ua = ""
                    cur_headers = {}
                    continue
                stream_url, eff_ref, eff_ua, eff_headers = split_m3u_url_and_headers(
                    line, cur_ref, cur_ua, cur_headers
                )
                if is_blocked_host(stream_url):
                    cur_name = cur_group = cur_logo = cur_ref = cur_ua = ""
                    cur_headers = {}
                    continue
                is_geoblocked = "[geo-blocked]" in low_name
                res_m = RES_RE.search(cur_name)
                res_val = int(res_m.group(1)) if res_m else 0
                entries.append({
                    "raw_name": cur_name,
                    "clean_name": clean_channel_name(cur_name),
                    "raw_group": cur_group,
                    "logo": cur_logo,
                    "url": stream_url,
                    "referer": eff_ref,
                    "user_agent": eff_ua,
                    "headers": eff_headers,
                    "res": res_val,
                    "is_geoblocked": is_geoblocked,
                    "source_bonus": source_bonus,
                    "forced_category": forced_category,
                })
            cur_name = cur_group = cur_logo = cur_ref = cur_ua = ""
            cur_headers = {}
    return entries


def classify_arab_entry(entry):
    name = entry["clean_name"]
    url = entry.get("url", "")
    url_low = url.lower()
    raw_grp = (entry["raw_group"] or "").lower()
    forced = entry["forced_category"]

    # Purge blocked hosts, Adult/XXX & Christian / Church / Missionary channels globally before classification
    if is_blocked_host(url) or is_blocked_non_islamic(name, url) or is_blocked_adult(name, raw_grp, url):
        return None

    search_cats = [forced] if forced else [k for k, _ in CATEGORIES_META]
    for cat_k in search_cats:
        for (ck, disp, grp, prio, pat) in COMPILED_ROSTER.get(cat_k, []):
            if pat.search(name):
                excl = URL_EXCLUDE_BY_CKEY.get(ck)
                if excl and any(tok in url_low for tok in excl):
                    continue
                return (cat_k, ck, disp, grp, prio + entry["source_bonus"], True)

    if entry.get("is_geoblocked"):
        return None

    gtags = [t.strip() for t in raw_grp.split(";") if t.strip()]
    g_joined = " ".join(gtags)

    def has_any(words):
        return any(w in g_joined or w in name.lower() for w in words)

    is_enc = is_encrypted_channel_name(name)
    enc_boost = 220 if is_enc else 0

    def _emit_if_pure(cat_k, sub_grp, prio_base):
        if is_category_leak(cat_k, name=name, raw_group=raw_grp, url=url, is_elite=False):
            return None
        return (cat_k, normalize_key(name), name, sub_grp, prio_base + enc_boost + entry["source_bonus"], False)

    if forced == "news":
        return _emit_if_pure("news", "أخبار عربية", 450)
    if forced and forced in MAX_PER_CATEGORY_BY_CAT:
        if forced == "religious" and not ISLAMIC_ONLY_RE.search(name):
            return None
        default_sub = {
            "kids": "أطفال وكرتون",
            "religious": "قنوات دينية",
            "sports": "رياضة عربية",
            "movies": "أفلام ومسلسلات",
            "documentary": "وثائقيات وثقافة",
            "variety": "منوعات عربية",
        }.get(forced, "منوعات عربية")
        return _emit_if_pure(forced, default_sub, 360)

    if has_any(["kids", "animation", "cartoon", "أطفال", "اطفال", "كرتون", "أناشيد"]):
        return _emit_if_pure("kids", "أطفال وكرتون", 320)
    if has_any(["religious", "islamic", "quran", "ديني", "إسلامي", "قرآن"]):
        if not ISLAMIC_ONLY_RE.search(name):
            return None
        return _emit_if_pure("religious", "قنوات دينية", 320)
    if ARAB_SPORTS_MATCH_RE.search(g_joined) or ARAB_SPORTS_MATCH_RE.search(name) or re.search(r"\bssc\b", name, re.IGNORECASE):
        return _emit_if_pure("sports", "رياضة عربية", 320)
    if has_any(["documentary", "culture", "education", "science", "وثائق", "ثقاف", "تعليم"]):
        return _emit_if_pure("documentary", "وثائقيات وثقافة", 320)
    if has_any(["news", "أخبار", "اخبار"]):
        return _emit_if_pure("news", "أخبار عربية", 320)
    if has_any(["movie", "series", "drama", "cinema", "box office", "أفلام", "مسلسلات", "دراما"]):
        return _emit_if_pure("movies", "أفلام ومسلسلات", 300)
    if is_enc and re.search(r"\b(?:osn|art|shahid|starz\s*play|mbc\s*(?:\+|plus)|bein)\b|شاهد|ستارز\s*بلاي", name, re.IGNORECASE):
        return _emit_if_pure("movies", "أفلام ومسلسلات", 300)
    if has_any(["entertainment", "منوعات"]):
        return _emit_if_pure("movies", "منوعات عربية", 285)

    return ("variety", normalize_key(name), name, "منوعات عربية", 310 + enc_boost + entry["source_bonus"], False)


def inspect_hls_master(text, url=""):
    """Inspect an #EXTM3U playlist to detect ABR multi-quality tracks, vertical streams, and DRM."""
    heights = set()
    bandwidths = set()
    stream_inf_count = 0
    portrait_tracks = 0
    landscape_tracks = 0
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]

    has_drm = bool(UNSUPPORTED_DRM_RE.search(text or ""))

    for idx, ln in enumerate(lines):
        if ln.startswith("#EXT-X-STREAM-INF"):
            has_uri = (idx + 1 < len(lines)) and not lines[idx + 1].startswith("#")
            if has_uri:
                stream_inf_count += 1
            m_res = re.search(r'RESOLUTION=(\d+)x(\d+)', ln, re.IGNORECASE)
            if m_res:
                w = int(m_res.group(1))
                h = int(m_res.group(2))
                if h > 0:
                    heights.add(h)
                if h > w:
                    portrait_tracks += 1
                elif w > h:
                    landscape_tracks += 1
            m_bw = re.search(r'BANDWIDTH=(\d+)', ln, re.IGNORECASE)
            if m_bw:
                bw = int(m_bw.group(1))
                if bw > 0:
                    bandwidths.add(bw)

    sorted_heights = sorted(heights)
    if len(sorted_heights) >= 2:
        variant_count = len(sorted_heights)
    elif stream_inf_count >= 2:
        variant_count = stream_inf_count
    elif len(bandwidths) >= 2:
        variant_count = len(bandwidths)
    else:
        variant_count = 1

    url_low = (url or "").lower()
    is_vertical = (
        "vertical-stream" in url_low
        or "c-vertical-channel" in url_low
        or (portrait_tracks > 0 and landscape_tracks == 0)
    )

    return {
        "is_abr": variant_count > 1,
        "variant_count": variant_count,
        "min_res": sorted_heights[0] if sorted_heights else 0,
        "max_res": sorted_heights[-1] if sorted_heights else 0,
        "heights": sorted_heights,
        "is_vertical": is_vertical,
        "has_drm": has_drm,
    }


def _extract_first_media_segment_url(playlist_text, base_url):
    lines = [ln.strip() for ln in (playlist_text or "").splitlines() if ln.strip()]
    expect_seg = False
    for ln in lines:
        if ln.startswith("#EXTINF"):
            expect_seg = True
            continue
        if expect_seg and not ln.startswith("#"):
            return urllib.parse.urljoin(base_url, ln)
    return None


def probe_media_segment_safe(seg_url, headers):
    """Verified lightweight probe of the first media segment (2 attempts; fails on dead/unresponsive hosts)."""
    if not seg_url:
        return "OK"
    for attempt in range(2):
        try:
            st, _, ctype, data = http_get_raw(
                seg_url, timeout=SEGMENT_PROBE_TIMEOUT, headers=headers, max_bytes=2048
            )
            if st == 403:
                return "GEO_403"
            if st in (401, 404, 410) or st < 200:
                return "FAIL"
            if st >= 500:
                if attempt == 0:
                    time.sleep(0.3)
                    continue
                return "FAIL"
            head = data[:256].lstrip().lower()
            if "text/html" in ctype or head.startswith((b"<!doctype html", b"<html")):
                return "FAIL"
            return "OK" if len(data) > 0 else "FAIL"
        except urllib.error.HTTPError as he:
            if he.code == 403:
                return "GEO_403"
            if he.code in (401, 404, 410):
                return "FAIL"
            if attempt == 0 and he.code >= 500:
                time.sleep(0.3)
                continue
            return "FAIL"
        except Exception:
            if attempt == 0:
                time.sleep(0.3)
                continue
            return "FAIL"
    return "FAIL"


def generate_abr_parent_candidates(url):
    """Return up to 2 surgical parent ABR master URLs for locked single-bitrate HLS streams."""
    parsed = urllib.parse.urlparse(url)
    path = parsed.path or ""
    if not path or ".m3u8" not in path.lower():
        return []

    base_prefix = f"{parsed.scheme}://{parsed.netloc}"
    query = f"?{parsed.query}" if parsed.query else ""
    candidates = []

    def add(new_path, keep_query=False):
        if new_path and new_path != path:
            if not new_path.startswith("/"):
                new_path = "/" + new_path
            u = base_prefix + new_path + (query if keep_query else "")
            if u != url and u not in candidates:
                candidates.append(u)

    if re.search(r'/chunklist[^/]*\.m3u8$', path, re.IGNORECASE):
        parent_dir = path.rsplit('/', 1)[0]
        add(f"{parent_dir}/playlist.m3u8", keep_query=True)
        add(f"{parent_dir}/master.m3u8", keep_query=True)

    if re.search(r'/(?:master|playlist|index)_\d+p?\.m3u8$', path, re.IGNORECASE):
        parent_dir, fname = path.rsplit('/', 1)
        stem = re.sub(r'_\d+p?\.m3u8$', '.m3u8', fname, flags=re.IGNORECASE)
        add(f"{parent_dir}/{stem}", keep_query=True)
        add(f"{parent_dir}/master.m3u8", keep_query=True)

    m_avc = re.match(r'^(.*/[^/]+?)-avc1_[^/]+\.m3u8$', path, re.IGNORECASE)
    if m_avc:
        add(f"{m_avc.group(1)}.m3u8", keep_query=True)

    m_res_dir = re.match(
        r'^(.*)/(?:(?:240p|360p|480p|540p|576p|720p|1080p|fhd|hd|sd)(?:-[a-z0-9]+)?)/([^/]+\.m3u8)$',
        path,
        re.IGNORECASE,
    )
    if m_res_dir:
        up_dir = m_res_dir.group(1)
        add(f"{up_dir}/playlist.m3u8")
        add(f"{up_dir}/master.m3u8")

    m_sub_chunks = re.match(
        r'^(.+?)/([^/]+)_(?:240p|360p|480p|576p|720p|1080p)/(chunks|chunklist|playlist|index)\.m3u8$',
        path,
        re.IGNORECASE,
    )
    if m_sub_chunks:
        up_dir, folder_stem, fname_stem = m_sub_chunks.group(1), m_sub_chunks.group(2), m_sub_chunks.group(3)
        if fname_stem.lower() in ("chunks", "chunklist"):
            add(f"{up_dir}/playlist.m3u8")
            add(f"{up_dir}/master.m3u8")
        else:
            add(f"{up_dir}/{folder_stem}/playlist.m3u8")
            add(f"{up_dir}/{folder_stem}/master.m3u8")

    if re.search(r'/0?\d\.m3u8$', path, re.IGNORECASE):
        parent_dir = path.rsplit('/', 1)[0]
        add(f"{parent_dir}/index.m3u8")
        add(f"{parent_dir}/master.m3u8")

    m_f_res = re.match(r'^(.*/[^/]+?)_(?:1080p|720p|576p|480p|360p)\.m3u8$', path, re.IGNORECASE)
    if m_f_res:
        parent_dir = path.rsplit('/', 1)[0]
        add(f"{m_f_res.group(1)}.m3u8")
        add(f"{parent_dir}/playlist.m3u8")
    elif re.search(r'/ts:fhd\.m3u8$', path, re.IGNORECASE):
        parent_dir = path.rsplit('/', 1)[0]
        add(f"{parent_dir}/playlist.m3u8")
        add(f"{parent_dir}/master.m3u8")

    return candidates[:2]


def is_likely_abr_url(url):
    u = (url or "").lower()
    return any(tok in u for tok in (".smil/", "smil:", "master.m3u8", "_abr", "/abr/", "playlist.m3u8", "playlist_dvr.m3u8"))


def pick_raw_candidates_diverse(raw_servers, max_check=6):
    """Select diverse raw server candidates (distinct hosts + ABR-like + lower-res + HD) before checking."""
    if len(raw_servers) <= max_check:
        return list(raw_servers)

    picked = []
    picked_urls = set()
    picked_hosts = set()

    def _add(item, require_new_host=False):
        if not item or item["url"] in picked_urls or len(picked) >= max_check:
            return False
        h = extract_host(item["url"])
        if require_new_host and h and h in picked_hosts:
            return False
        picked.append(item)
        picked_urls.add(item["url"])
        if h:
            picked_hosts.add(h)
        return True

    # 1. Best official/ABR-like candidate
    abr_like = sorted(
        [s for s in raw_servers if is_likely_abr_url(s["url"]) or is_official_cdn_host(s["url"])],
        key=lambda s: (not is_official_cdn_host(s["url"]), -s["source_bonus"], -s["res"]),
    )
    if abr_like:
        _add(abr_like[0])

    # 2. Best light/low-res candidate (<= 576p) from a distinct host first
    low_res = sorted(
        [s for s in raw_servers if 0 < s["res"] <= 576],
        key=lambda s: (not is_official_cdn_host(s["url"]), -s["source_bonus"], -s["res"]),
    )
    for s in low_res:
        if _add(s, require_new_host=True):
            break

    # 3. Distinct-host sweep so alternate servers are ALWAYS tested before repeating one host
    by_quality = sorted(
        raw_servers,
        key=lambda s: (not is_official_cdn_host(s["url"]), not is_likely_abr_url(s["url"]), -s["source_bonus"], -s["res"]),
    )
    for s in by_quality:
        _add(s, require_new_host=True)
        if len(picked) >= max_check:
            break

    # 4. Fill remaining slots if fewer distinct hosts exist
    for s in by_quality:
        _add(s, require_new_host=False)
        if len(picked) >= max_check:
            break

    return picked


def select_diverse_servers(srvs, max_count=MAX_SERVERS_PER_CHANNEL):
    """Pick up to max_count verified servers prioritizing:
    1) Horizontal (non-vertical) Multi-quality ABR first,
    2) Distinct hostnames (so server 2 & 3 are real backups if host 1 is overloaded),
    3) Light / lower-resolution stream for weak internet (<= 576p or lower res),
    4) Highest HD (1080p) preserved so HD is never lost.
    """
    dedup = {}
    for s in srvs:
        u = s["url"]
        prev = dedup.get(u)
        score_cur = (
            not s.get("is_vertical", False),
            s.get("is_abr", False),
            is_official_cdn_host(u),
            s.get("variant_count", 1),
            s.get("res", 0),
            -s.get("latency", 9999),
        )
        if not prev:
            dedup[u] = s
        else:
            pu = prev["url"]
            score_prev = (
                not prev.get("is_vertical", False),
                prev.get("is_abr", False),
                is_official_cdn_host(pu),
                prev.get("variant_count", 1),
                prev.get("res", 0),
                -prev.get("latency", 9999),
            )
            if score_cur > score_prev:
                dedup[u] = s

    pool = list(dedup.values())
    if not pool:
        return []

    # If at least one non-vertical stream exists, exclude vertical streams from primary selection
    has_horizontal = any(not s.get("is_vertical", False) for s in pool)
    if has_horizontal:
        pool = [s for s in pool if not s.get("is_vertical", False)]

    chosen = []
    chosen_urls = set()
    chosen_hosts = set()

    def _add(item, prefer_new_host=False):
        if not item or item["url"] in chosen_urls or len(chosen) >= max_count:
            return False
        h = extract_host(item["url"])
        if prefer_new_host and h and h in chosen_hosts:
            return False
        chosen.append(item)
        chosen_urls.add(item["url"])
        if h:
            chosen_hosts.add(h)
        return True

    # Slot 1: Best multi-quality ABR stream first (prefer official CDNs & wider quality range)
    abr_pool = sorted(
        [s for s in pool if s.get("is_abr")],
        key=lambda s: (
            not is_official_cdn_host(s["url"]),
            -s.get("variant_count", 1),
            s.get("min_res", 9999) if s.get("min_res", 0) > 0 else 9999,
            -s.get("source_bonus", 0),
            -s.get("res", 0),
            s.get("latency", 9999),
        ),
    )
    if abr_pool:
        _add(abr_pool[0])

    # Slot 2: Best distinct-host backup (prefer ABR or light/<=720p stream for weak internet)
    backup_pool = sorted(
        [s for s in pool if s["url"] not in chosen_urls],
        key=lambda s: (
            not s.get("is_abr", False),
            not is_official_cdn_host(s["url"]),
            0 if (0 < s.get("res", 0) <= 720) else 1,
            -s.get("source_bonus", 0),
            s.get("latency", 9999),
        ),
    )
    for s in backup_pool:
        if _add(s, prefer_new_host=True):
            break

    # Slot 3: Ensure highest HD (e.g., 1080p) is preserved (distinct host first, then any host)
    has_max_hd = any(s.get("res", 0) >= 1080 for s in chosen)
    if not has_max_hd:
        hd_pool = sorted(
            [s for s in pool if s["url"] not in chosen_urls and s.get("res", 0) >= 1080],
            key=lambda s: (
                not s.get("is_abr", False),
                not is_official_cdn_host(s["url"]),
                -s.get("source_bonus", 0),
                -s.get("res", 0),
                s.get("latency", 9999),
            ),
        )
        added_hd = False
        for s in hd_pool:
            if _add(s, prefer_new_host=True):
                added_hd = True
                break
        if not added_hd and hd_pool:
            _add(hd_pool[0], prefer_new_host=False)

    # Fill any remaining slots: distinct hosts first, then same host only if distinct hosts exhausted
    rem_pool = sorted(
        [s for s in pool if s["url"] not in chosen_urls],
        key=lambda s: (
            not s.get("is_abr", False),
            not is_official_cdn_host(s["url"]),
            -s.get("variant_count", 1),
            -s.get("source_bonus", 0),
            -s.get("res", 0),
            s.get("latency", 9999),
        ),
    )
    for s in rem_pool:
        _add(s, prefer_new_host=True)
        if len(chosen) >= max_count:
            break
    if len(chosen) < max_count:
        for s in rem_pool:
            _add(s, prefer_new_host=False)
            if len(chosen) >= max_count:
                break

    # Final display order: Horizontal ABR first, then light (<= 576p) / 720p, then fixed 1080p
    def _order_key(s):
        if s.get("is_vertical"):
            rank = 9
        elif s.get("is_abr"):
            rank = 0
        elif 0 < s.get("res", 0) <= 576:
            rank = 1
        elif 576 < s.get("res", 0) < 1080:
            rank = 2
        elif s.get("res", 0) >= 1080:
            rank = 3
        else:
            rank = 4
        return (
            rank,
            not is_official_cdn_host(s["url"]),
            -s.get("variant_count", 1),
            -s.get("source_bonus", 0),
            s.get("latency", 9999),
        )

    chosen.sort(key=_order_key)
    return chosen


def format_stream_label(s, idx=0):
    """Build accurate, concise quality-aware Arabic button labels."""
    is_abr = bool(s.get("is_abr"))
    vcount = int(s.get("variant_count", 1) or 1)
    min_r = int(s.get("min_res", 0) or 0)
    max_r = int(s.get("res", 0) or 0)

    if is_abr and vcount > 1:
        if min_r > 0 and max_r > 0 and min_r != max_r:
            return f"متعدد ({min_r}-{max_r}p)"
        return f"متعدد ({vcount} جودات)"

    if max_r >= 1080:
        return f"{max_r}p ثابت"
    if max_r >= 720:
        return f"HD {max_r}p"
    if max_r > 0:
        return f"{max_r}p خفيف"
    return "البث الرئيسي" if idx == 0 else f"سيرفر {idx + 1}"


def deduplicate_server_labels(server_objs):
    """Prevent identical duplicate button labels on the same channel."""
    counts = {}
    for srv in server_objs:
        base = str(srv.get("label", "")).strip() or "سيرفر"
        counts[base] = counts.get(base, 0) + 1

    seen = {}
    for srv in server_objs:
        base = str(srv.get("label", "")).strip() or "سيرفر"
        if counts[base] > 1:
            n = seen.get(base, 0) + 1
            seen[base] = n
            if n > 1:
                srv["label"] = f"{base} ({n})"
    return server_objs


def build_server_obj(s, idx=0):
    obj = {"label": format_stream_label(s, idx), "url": s["url"], "type": "auto"}
    if s.get("referer"):
        obj["referer"] = s["referer"]
    if s.get("user_agent"):
        obj["user_agent"] = s["user_agent"]
    if isinstance(s.get("headers"), dict) and s["headers"]:
        obj["headers"] = {str(k): str(v) for k, v in s["headers"].items() if str(k).strip() and str(v).strip()}
    return obj


def _empty_qinfo(url):
    return {
        "is_abr": False,
        "variant_count": 1,
        "min_res": 0,
        "max_res": 0,
        "is_vertical": False,
        "url": url,
        "unlocked_from": None,
        "orig_res": 0,
    }


def verify_m3u8_stream(url, referer="", user_agent="", allow_retry=True, try_unlock_abr=True, extra_headers=None):
    if is_blocked_host(url):
        return "FAIL", 9999, _empty_qinfo(url)
    # Clean broken literal SSAI macro URLs first; fall back to raw URL if cleaned fails
    cleaned_url = clean_ssai_url(url)
    if cleaned_url != url:
        st_c, lat_c, q_c = verify_m3u8_stream(
            cleaned_url,
            referer=referer,
            user_agent=user_agent,
            allow_retry=False,
            try_unlock_abr=try_unlock_abr,
            extra_headers=extra_headers,
        )
        if st_c == "OK":
            return st_c, lat_c, q_c

    hdrs = {}
    if isinstance(extra_headers, dict):
        hdrs.update({str(k): str(v) for k, v in extra_headers.items() if str(k).strip() and str(v).strip()})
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
                return "GEO_403", 9999, _empty_qinfo(url)
            if status < 200 or status >= 400:
                return "FAIL", 9999, _empty_qinfo(url)

            is_m3u = "#EXTM3U" in text[:1024]
            is_media = any(m in ctype for m in ("mpegurl", "video/", "octet-stream", "mp2t"))
            if not is_m3u and not is_media:
                return "FAIL", 9999, _empty_qinfo(url)

            qinfo = _empty_qinfo(url)
            if is_m3u:
                insp = inspect_hls_master(text, url=final_url or url)
                if insp["has_drm"]:
                    return "DRM", 9999, _empty_qinfo(url)
                qinfo["is_abr"] = insp["is_abr"]
                qinfo["variant_count"] = insp["variant_count"]
                qinfo["min_res"] = insp["min_res"]
                qinfo["max_res"] = insp["max_res"]
                qinfo["is_vertical"] = insp["is_vertical"]

                media_playlist_text = text
                media_playlist_url = final_url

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
                        st2, final_url2, ctype2, text2 = http_get_text(
                            variant_url, timeout=STREAM_CHECK_TIMEOUT, headers=hdrs, max_bytes=32768
                        )
                        if st2 == 403:
                            return "GEO_403", 9999, _empty_qinfo(url)
                        if st2 < 200 or st2 >= 400:
                            return "FAIL", 9999, _empty_qinfo(url)
                        if "#EXTM3U" not in text2[:1024] and "mpegurl" not in ctype2:
                            return "FAIL", 9999, _empty_qinfo(url)
                        if UNSUPPORTED_DRM_RE.search(text2):
                            return "DRM", 9999, _empty_qinfo(url)
                        media_playlist_text = text2
                        media_playlist_url = final_url2
                elif "#EXTINF" not in text and "#EXT-X-TARGETDURATION" not in text:
                    return "FAIL", 9999, _empty_qinfo(url)

                # Safe lightweight probe of first media segment
                first_seg = _extract_first_media_segment_url(media_playlist_text, media_playlist_url)
                if first_seg:
                    seg_st = probe_media_segment_safe(first_seg, hdrs)
                    if seg_st != "OK":
                        return seg_st, 9999, _empty_qinfo(url)

            latency = int((time.monotonic() - t0) * 1000)

            # Smart Enhancement #1: If stream is single-bitrate, try surgical parent ABR master unlock
            if try_unlock_abr and not qinfo["is_abr"]:
                for parent_url in generate_abr_parent_candidates(url):
                    st_p, lat_p, q_p = verify_m3u8_stream(
                        parent_url,
                        referer=referer,
                        user_agent=user_agent,
                        allow_retry=False,
                        try_unlock_abr=False,
                    )
                    if st_p == "OK" and q_p.get("is_abr") and not q_p.get("is_vertical"):
                        q_p["unlocked_from"] = url
                        q_p["orig_res"] = qinfo["max_res"]
                        return "OK", lat_p, q_p

            return "OK", latency, qinfo
        except urllib.error.HTTPError as he:
            if he.code == 403:
                return "GEO_403", 9999, _empty_qinfo(url)
            return "FAIL", 9999, _empty_qinfo(url)
        except Exception:
            if attempt + 1 < attempts:
                time.sleep(0.35)
                continue
            return "FAIL", 9999, _empty_qinfo(url)
    return "FAIL", 9999, _empty_qinfo(url)


def verify_youtube_live_candidates(yt_urls):
    """Verify @handle/live URLs and return (status, primary_url, handle_backup_url)."""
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
                return "LIVE", f"https://www.youtube.com/watch?v={vid}", yt_url
            if not vid:
                return "LIVE", yt_url, None
        except urllib.error.HTTPError as he:
            if he.code in (429, 403):
                saw_bot_block = True
        except Exception:
            saw_bot_block = True

    if saw_bot_block and yt_urls:
        return "BLOCKED_FALLBACK", yt_urls[0], None
    return "OFFLINE", None, None


def load_json_safe(path):
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def apply_extra_servers_from_custom(built_by_cat, extra_servers_cfg):
    """Inject manual backup/primary servers from custom_channels.json without duplicating or moving channels."""
    if not isinstance(extra_servers_cfg, dict) or not extra_servers_cfg:
        return 0

    lookup = {}
    for raw_k, srv_list in extra_servers_cfg.items():
        if not isinstance(srv_list, list) or not srv_list:
            continue
        nk = normalize_key(raw_k)
        if nk:
            lookup[nk] = srv_list
        lookup[str(raw_k).strip().lower()] = srv_list

    injected = 0
    for cat_k, ch_list in built_by_cat.items():
        for ch_obj in ch_list:
            nk = normalize_key(ch_obj.get("name", ""))
            raw_low = str(ch_obj.get("name", "")).strip().lower()
            extras = lookup.get(nk) or lookup.get(raw_low)
            if not extras:
                continue
            cur_srvs = list(ch_obj.get("servers") or [])
            existing_urls = {str(s.get("url", "")).strip() for s in cur_srvs}
            for ex_s in extras:
                if not isinstance(ex_s, dict):
                    continue
                ex_url = str(ex_s.get("url", "")).strip()
                if not ex_url or ex_url in existing_urls:
                    continue
                srv_clean = {
                    "label": str(ex_s.get("label", "سيرفر إضافي")).strip() or "سيرفر إضافي",
                    "url": ex_url,
                    "type": str(ex_s.get("type", "auto")).strip() or "auto",
                }
                if ex_s.get("referer"):
                    srv_clean["referer"] = str(ex_s["referer"]).strip()
                if ex_s.get("user_agent"):
                    srv_clean["user_agent"] = str(ex_s["user_agent"]).strip()
                if isinstance(ex_s.get("headers"), dict) and ex_s["headers"]:
                    srv_clean["headers"] = {
                        str(k).strip(): str(v).strip()
                        for k, v in ex_s["headers"].items()
                        if str(k).strip() and str(v).strip()
                    }
                pos = str(ex_s.get("position", "last")).strip().lower()
                if pos == "first":
                    cur_srvs.insert(0, srv_clean)
                else:
                    cur_srvs.append(srv_clean)
                existing_urls.add(ex_url)
                injected += 1
            deduplicate_server_labels(cur_srvs)
            ch_obj["servers"] = cur_srvs[:max(MAX_SERVERS_PER_CHANNEL, 4)]
    return injected



def _parse_utc_timestamp(ts_str):
    if not ts_str:
        return None
    try:
        return datetime.datetime.strptime(str(ts_str).strip(), "%Y-%m-%d %H:%M UTC").replace(
            tzinfo=datetime.timezone.utc
        )
    except Exception:
        return None


def load_extra_m3u_sources(custom_cfg, existing_urls=None):
    """Load optional user-provided M3U sources from custom_channels.json (`extra_m3u_sources`)
    and environment variable / GitHub Secret (`EXTRA_M3U_URLS`). Completely idle when empty."""
    seen = set(existing_urls or ())
    extra = []
    valid_cats = set(MAX_PER_CATEGORY_BY_CAT.keys())

    def _resolve_cat(val):
        s = str(val or "").strip()
        if not s:
            return None
        if s.lower() in valid_cats:
            return s.lower()
        return DISPLAY_TO_CAT_KEY.get(s)

    # 1. From custom_channels.json -> extra_m3u_sources
    raw_list = (custom_cfg.get("extra_m3u_sources") or []) if isinstance(custom_cfg, dict) else []
    for idx, item in enumerate(raw_list, 1):
        if isinstance(item, str):
            u = item.strip()
            if u.lower().startswith(("http://", "https://")) and u not in seen:
                seen.add(u)
                extra.append((f"custom_m3u_{idx}", u, 40, None))
        elif isinstance(item, dict):
            u = str(item.get("url", "")).strip()
            if not u.lower().startswith(("http://", "https://")) or u in seen:
                continue
            seen.add(u)
            sname = str(item.get("name", f"custom_m3u_{idx}")).strip() or f"custom_m3u_{idx}"
            try:
                bonus = int(item.get("bonus", 40))
            except Exception:
                bonus = 40
            forced = _resolve_cat(item.get("category"))
            extra.append((sname, u, bonus, forced))

    # 2. From environment variable / GitHub Secret -> EXTRA_M3U_URLS
    env_raw = str(os.environ.get("EXTRA_M3U_URLS", "") or "").strip()
    if env_raw:
        tokens = [t.strip() for t in re.split(r"[\r\n,;]+", env_raw) if t.strip()]
        for idx, tok in enumerate(tokens, 1):
            forced = None
            u = tok
            if "|" in tok and not tok.lower().startswith(("http://", "https://")):
                prefix, rest = tok.split("|", 1)
                maybe_cat = _resolve_cat(prefix)
                if maybe_cat and rest.strip().lower().startswith(("http://", "https://")):
                    forced = maybe_cat
                    u = rest.strip()
            if u.lower().startswith(("http://", "https://")) and u not in seen:
                seen.add(u)
                extra.append((f"secret_m3u_{idx}", u, 45, forced))

    return extra


def probe_quarantined_hosts(prev_quarantined, fresh_samples_by_host, now_dt=None, probe_fn=None):
    """Probe quarantined hosts every 12 hours using up to 3 sample URLs; restore on first success!
    Returns (still_quarantined_map, recovered_hosts_set, probe_stats).
    """
    if not isinstance(prev_quarantined, dict) or not prev_quarantined:
        return {}, set(), {"probed": 0, "recovered": 0, "still_down": 0, "waiting": 0}

    now_dt = now_dt or datetime.datetime.now(datetime.timezone.utc)
    now_utc = now_dt.strftime("%Y-%m-%d %H:%M UTC")
    verifier = probe_fn or (
        lambda s: verify_m3u8_stream(
            s["url"],
            referer=s.get("referer", ""),
            user_agent=s.get("user_agent", ""),
            allow_retry=False,
            try_unlock_abr=False,
            extra_headers=s.get("headers"),
        )[0]
    )

    still_quarantined = {}
    recovered_hosts = set()
    stats = {"probed": 0, "recovered": 0, "still_down": 0, "waiting": 0}
    due_hosts = []

    for host, qrec in prev_quarantined.items():
        h = str(host or "").strip().lower()
        if not h or not isinstance(qrec, dict):
            continue
        # Manual blocklist supersedes automatic quarantine probing
        if is_blocked_host(h):
            continue
        # Keep-alive hosts are never quarantined; release them immediately for normal live checking
        if is_keep_alive_host(h):
            recovered_hosts.add(h)
            stats["recovered"] += 1
            print(f"  [KEEP-ALIVE-RELEASE] Host '{h}' released from quarantine (keep-alive host).")
            continue

        fresh_list = list((fresh_samples_by_host or {}).get(h) or [])
        stored_urls = [str(u).strip() for u in (qrec.get("sample_urls") or []) if str(u).strip()]

        # Build merged sample list (fresh M3U samples first, then stored samples)
        merged_samples = []
        seen_u = set()
        for fs in fresh_list:
            u = str(fs.get("url", "")).strip()
            if u and u not in seen_u:
                seen_u.add(u)
                merged_samples.append({
                    "url": u,
                    "referer": fs.get("referer", ""),
                    "user_agent": fs.get("user_agent", ""),
                    "headers": fs.get("headers") or {},
                })
                if len(merged_samples) >= QUARANTINE_PROBE_SAMPLES:
                    break
        if len(merged_samples) < QUARANTINE_PROBE_SAMPLES:
            for su in stored_urls:
                if su not in seen_u:
                    seen_u.add(su)
                    merged_samples.append({"url": su, "referer": "", "user_agent": "", "headers": {}})
                    if len(merged_samples) >= QUARANTINE_PROBE_SAMPLES:
                        break

        q_dt = _parse_utc_timestamp(qrec.get("quarantined_at"))
        if not merged_samples:
            if q_dt and (now_dt - q_dt).days >= QUARANTINE_MAX_AGE_DAYS:
                continue
            still_quarantined[h] = dict(qrec)
            stats["waiting"] += 1
            continue

        runs_since = int(qrec.get("runs_since_probe", 0) or 0) + 1
        last_dt = _parse_utc_timestamp(qrec.get("last_probe_at") or qrec.get("quarantined_at"))
        elapsed_hours = ((now_dt - last_dt).total_seconds() / 3600.0) if last_dt else 999.0
        is_due = (runs_since >= QUARANTINE_PROBE_RUNS) or (elapsed_hours >= (QUARANTINE_PROBE_INTERVAL_HOURS - 0.5))

        if not is_due:
            rec_copy = dict(qrec)
            rec_copy["runs_since_probe"] = runs_since
            rec_copy["sample_urls"] = [s["url"] for s in merged_samples[:QUARANTINE_PROBE_SAMPLES]]
            still_quarantined[h] = rec_copy
            stats["waiting"] += 1
            print(
                f"  [QUARANTINE-WAIT] Host '{h}' stays quarantined "
                f"(run {runs_since}/{QUARANTINE_PROBE_RUNS} before next 12h probe)."
            )
        else:
            due_hosts.append((h, qrec, merged_samples))

    if due_hosts:
        print(f"[*] Probing {len(due_hosts)} quarantined host(s) (12h cycle, return on first success)...")

        def _probe_one_host(item):
            h, qrec, samples = item
            for s in samples:
                try:
                    st = verifier(s)
                except Exception:
                    st = "FAIL"
                if st == "OK":
                    return h, qrec, samples, True
            return h, qrec, samples, False

        with concurrent.futures.ThreadPoolExecutor(max_workers=min(12, len(due_hosts))) as ex:
            for h, qrec, samples, is_ok in ex.map(_probe_one_host, due_hosts):
                stats["probed"] += 1
                if is_ok:
                    recovered_hosts.add(h)
                    stats["recovered"] += 1
                    print(f"  [QUARANTINE-RECOVERED] Host '{h}' passed 12h probe -> restoring immediately!")
                else:
                    stats["still_down"] += 1
                    still_quarantined[h] = {
                        "quarantined_at": qrec.get("quarantined_at") or now_utc,
                        "last_probe_at": now_utc,
                        "runs_since_probe": 0,
                        "probe_fails": int(qrec.get("probe_fails", 0) or 0) + 1,
                        "sample_urls": [s["url"] for s in samples[:QUARANTINE_PROBE_SAMPLES]],
                    }
                    print(f"  [QUARANTINE-STILL-DOWN] Host '{h}' failed 12h probe -> staying quarantined for next 12h.")

    return still_quarantined, recovered_hosts, stats


def _channel_priority_tier(cat_k, nk, ch_obj, pinned_nks, phase_b_nks):
    """Return strict reservation tier for Phase C capacity allocation:
    0 = Manual pinned channels (`pinned_channels`)
    1 = Protected Elite Arabic Roster + Smart YouTube + YouTube Live Seeds
        (Note: Encrypted/omxx channels already in Elite stay naturally in Tier 1!)
    2 = Non-Elite Encrypted Bouquets (beIN / OSN / SSC / ART / StarzPlay / Shahid / AD Premium / MBC+)
    3 = Other Arabic Phase A channels (including non-encrypted omxx.net channels)
    4 = Global Filler channels from Phase B (lowest priority, displaced first)
    """
    if nk in pinned_nks:
        return 0
    if nk in get_elite_nks_by_cat().get(cat_k, set()):
        return 1
    if is_encrypted_channel_name(ch_obj.get("name", "")):
        return 2
    if nk in phase_b_nks:
        return 4
    grp = str(ch_obj.get("group", "") or "").strip()
    if grp in GLOBAL_FILLER_GROUPS:
        return 4
    return 3


def build_active_hosts_inventory(final_categories):
    """Build clear host/IP inventories across final channels.json for easy manual `blocked_hosts` control.
    Returns (keep_alive_active_hosts_dict, active_hosts_summary_dict).
    """
    all_hosts = {}
    ka_hosts = {}

    for cat in (final_categories or []):
        if not isinstance(cat, dict):
            continue
        cat_disp = str(cat.get("category", ""))
        cat_k = DISPLAY_TO_CAT_KEY.get(cat_disp) or cat_disp
        for ch in (cat.get("channels") or []):
            if not isinstance(ch, dict):
                continue
            ch_name = str(ch.get("name", "")).strip()
            ch_is_enc = is_encrypted_channel_name(ch_name)
            seen_h_in_ch = set()
            for s in (ch.get("servers") or []):
                u = str(s.get("url", "")).strip()
                h = extract_host(u)
                if not h or "youtube.com" in h or "youtu.be" in h:
                    continue
                if h in seen_h_in_ch:
                    continue
                seen_h_in_ch.add(h)
                h_is_ka = is_keep_alive_host(h)

                rec = all_hosts.setdefault(h, {
                    "channels_count": 0,
                    "keep_alive": False,
                    "categories": set(),
                    "sample_channels": [],
                })
                rec["channels_count"] += 1
                rec["keep_alive"] = rec["keep_alive"] or h_is_ka or ch_is_enc
                rec["categories"].add(cat_k)
                if ch_name and ch_name not in rec["sample_channels"] and len(rec["sample_channels"]) < 8:
                    rec["sample_channels"].append(ch_name)

                if h_is_ka or ch_is_enc:
                    krec = ka_hosts.setdefault(h, {
                        "channels_count": 0,
                        "keep_alive_by_host": h_is_ka,
                        "categories": set(),
                        "sample_channels": [],
                    })
                    krec["channels_count"] += 1
                    krec["keep_alive_by_host"] = krec["keep_alive_by_host"] or h_is_ka
                    krec["categories"].add(cat_k)
                    if ch_name and ch_name not in krec["sample_channels"] and len(krec["sample_channels"]) < 10:
                        krec["sample_channels"].append(ch_name)

    def _finalize(raw_map):
        ordered = {}
        for h, data in sorted(raw_map.items(), key=lambda kv: (-kv[1]["channels_count"], kv[0])):
            d = dict(data)
            d["categories"] = sorted(d["categories"])
            ordered[h] = d
        return ordered

    return _finalize(ka_hosts), _finalize(all_hosts)


def apply_resilience_and_order_lock(
    built_by_cat,
    existing_cfg,
    health_cfg,
    pinned_by_cat,
    phase_b_nks_by_cat=None,
    still_quarantined_hosts=None,
    recovered_hosts=None,
):
    """Apply Persistent Keep-Alive (omxx.net + subdomains + encrypted bouquets, overridable via blocked_hosts),
    Capped Domain Outage Guard (12h -> Quarantine for normal hosts), Per-Channel Grace Window (6h),
    Strict Capacity Reservation (Pinned & Elite first -> Encrypted -> Arabic Other -> Filler),
    and Position-6 Display Ordering (First 5 Elite -> Encrypted -> Pinned -> Remaining Elite -> Other -> Filler).
    Returns (final_built_by_cat, updated_health_cfg, stats_dict).
    """
    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    prev_health_channels = (health_cfg.get("channels") or {}) if isinstance(health_cfg, dict) else {}
    prev_host_outage_runs = dict((health_cfg.get("host_outage_runs") or {}) if isinstance(health_cfg, dict) else {})
    if isinstance(health_cfg, dict):
        for old_h in (health_cfg.get("outage_hosts") or []):
            if old_h and old_h not in prev_host_outage_runs:
                prev_host_outage_runs[old_h] = 1

    phase_b_nks_by_cat = phase_b_nks_by_cat or {}
    recovered_hosts = set(recovered_hosts or ())
    if still_quarantined_hosts is None:
        updated_quarantined_hosts = dict((health_cfg.get("quarantined_hosts") or {}) if isinstance(health_cfg, dict) else {})
    else:
        updated_quarantined_hosts = dict(still_quarantined_hosts)

    # Recovered & keep-alive hosts never stay in quarantine or stale outage counters
    for rh in recovered_hosts:
        prev_host_outage_runs.pop(rh, None)
        updated_quarantined_hosts.pop(rh, None)
    for qh in list(updated_quarantined_hosts.keys()):
        if is_keep_alive_host(qh) or is_blocked_host(qh):
            updated_quarantined_hosts.pop(qh, None)

    # 1. Extract previous non-blocked, non-quarantined channels & their exact positions per category
    prev_cats_channels = {k: [] for k, _ in CATEGORIES_META}
    prev_order_by_cat = {k: {} for k, _ in CATEGORIES_META}
    prev_host_channels = {}
    prev_host_sample_urls = {}

    for prev_cat in (existing_cfg.get("categories") or []):
        if not isinstance(prev_cat, dict):
            continue
        cat_disp = str(prev_cat.get("category", ""))
        cat_k = DISPLAY_TO_CAT_KEY.get(cat_disp)
        if not cat_k:
            continue
        pos = 0
        for ch in (prev_cat.get("channels") or []):
            if not isinstance(ch, dict) or not ch.get("name"):
                continue
            if is_channel_obj_blocked(ch, cat_k=cat_k):
                continue
            # Also skip previously leaked non-Islamic channels in Religious category
            if cat_k == "religious" and not ISLAMIC_ONLY_RE.search(str(ch.get("name", ""))):
                grp_s = str(ch.get("group", ""))
                if "قرآن" not in grp_s and "تلاوات" not in grp_s:
                    continue
            # Filter out servers pointing to blocked or actively quarantined hosts
            clean_srvs = [
                s for s in (ch.get("servers") or [])
                if not is_blocked_host(str(s.get("url", ""))) and not is_quarantined_host(str(s.get("url", "")))
            ]
            if not clean_srvs:
                continue
            ch_clean = dict(ch)
            ch_clean["servers"] = clean_srvs
            nk = normalize_key(ch_clean["name"])
            if not nk or nk in prev_order_by_cat[cat_k]:
                continue
            prev_order_by_cat[cat_k][nk] = pos
            prev_cats_channels[cat_k].append(ch_clean)
            pos += 1
            first_url = (clean_srvs[0]).get("url", "")
            h = extract_host(first_url)
            if h and "youtube.com" not in h:
                prev_host_channels.setdefault(h, []).append((cat_k, nk))
                slist = prev_host_sample_urls.setdefault(h, [])
                if first_url and first_url not in slist and len(slist) < QUARANTINE_PROBE_SAMPLES:
                    slist.append(first_url)

    # 2. Detect live channels by (cat_k, nk) and check for sudden mass domain outage
    #    Keep-alive hosts (e.g. omxx.net & subdomains) are NEVER expired or quarantined automatically!
    live_nks_by_cat = {
        cat_k: {normalize_key(ch["name"]) for ch in chs if ch.get("name")}
        for cat_k, chs in built_by_cat.items()
    }

    outage_hosts = set()
    expired_outage_hosts = set()
    new_host_outage_runs = {}
    newly_quarantined_hosts = []

    for h, prev_list in prev_host_channels.items():
        if is_keep_alive_host(h):
            continue
        if len(prev_list) < DOMAIN_OUTAGE_MIN_CHANNELS:
            continue
        survived = sum(1 for (ck, nk) in prev_list if nk in live_nks_by_cat.get(ck, set()))
        fail_ratio = 1.0 - (survived / len(prev_list))
        if fail_ratio >= DOMAIN_OUTAGE_FAIL_RATIO:
            cur_runs = int(prev_host_outage_runs.get(h, 0) or 0) + 1
            if cur_runs <= DOMAIN_OUTAGE_MAX_RUNS:
                outage_hosts.add(h)
                new_host_outage_runs[h] = cur_runs
                print(
                    f"  [OUTAGE-GUARD {cur_runs}/{DOMAIN_OUTAGE_MAX_RUNS}] Host '{h}' dropped "
                    f"{len(prev_list) - survived}/{len(prev_list)} channels ({fail_ratio * 100:.0f}%) "
                    f"-> preserving snapshot for 12h grace window."
                )
            else:
                expired_outage_hosts.add(h)
                newly_quarantined_hosts.append(h)
                updated_quarantined_hosts[h] = {
                    "quarantined_at": now_utc,
                    "last_probe_at": now_utc,
                    "runs_since_probe": 0,
                    "probe_fails": 0,
                    "sample_urls": prev_host_sample_urls.get(h, [])[:QUARANTINE_PROBE_SAMPLES],
                }
                print(
                    f"  [OUTAGE-EXPIRED -> QUARANTINE] Host '{h}' failed for {cur_runs} consecutive runs (> 12h) "
                    f"-> purging dead channels & quarantining host (next auto-probe in 12h)."
                )

    # 3. Restore protected channels (Keep-Alive -> 12h Outage Guard -> 6h Per-Channel Grace),
    #    reserve slots within `max_cap` strictly by tier (Pinned -> Elite -> Encrypted -> Arabic Other -> Filler),
    #    then assemble display order: First 5 Elite -> Encrypted (pos 6+) -> Pinned -> Remaining Elite -> Other -> Filler.
    final_by_cat = {}
    new_health_channels = {}
    stats = {
        "keep_alive_restored": 0,
        "outage_restored": 0,
        "outage_expired": 0,
        "grace_restored": 0,
        "order_locked_cats": 0,
        "outage_hosts": sorted(outage_hosts),
        "expired_outage_hosts": sorted(expired_outage_hosts),
        "newly_quarantined_hosts": sorted(newly_quarantined_hosts),
        "quarantined_total": len(updated_quarantined_hosts),
    }

    for cat_k, cat_display in CATEGORIES_META:
        max_cap = MAX_PER_CATEGORY_BY_CAT.get(cat_k, DEFAULT_MAX_PER_CATEGORY)
        pinned_nks = {
            normalize_key(str(c.get("name", "")))
            for c in (pinned_by_cat.get(cat_k) or pinned_by_cat.get(cat_display) or [])
            if isinstance(c, dict) and c.get("name")
        }
        phase_b_nks = set(phase_b_nks_by_cat.get(cat_k) or ())

        cur_by_nk = {}
        cur_order = []
        for ch in built_by_cat.get(cat_k, []):
            nk = normalize_key(ch.get("name", ""))
            if not nk or nk in cur_by_nk:
                continue
            # Keep manually pinned channels untouched; filter everything else
            if nk not in pinned_nks and is_channel_obj_blocked(ch, cat_k=cat_k):
                continue
            cur_by_nk[nk] = ch
            cur_order.append(nk)

        # Record live verified channels in health state (reset consecutive_fails to 0)
        for nk, ch in cur_by_nk.items():
            hkey = f"{cat_k}:{nk}"
            prev_rec = prev_health_channels.get(hkey) or {}
            new_health_channels[hkey] = {
                "last_ok": now_utc,
                "consecutive_fails": 0,
                "streak": int(prev_rec.get("streak", 0) or 0) + 1,
                "host": extract_host(((ch.get("servers") or [{}])[0]).get("url", "")),
            }

        # Check previously healthy non-blocked channels that went missing in this run
        restored_by_nk = {}
        keep_alive_restored_nks = set()
        for prev_ch in prev_cats_channels[cat_k]:
            nk = normalize_key(prev_ch["name"])
            if nk in cur_by_nk:
                continue
            hkey = f"{cat_k}:{nk}"
            prev_rec = prev_health_channels.get(hkey) or {}
            prev_fails = int(prev_rec.get("consecutive_fails", 0) or 0)
            first_url = ((prev_ch.get("servers") or [{}])[0]).get("url", "")
            host = extract_host(first_url)

            if is_channel_keep_alive(prev_ch, cat_k=cat_k):
                # Persistent keep-alive (omxx.net + subdomains + encrypted bouquets):
                # preserved until manually blocked via `blocked_hosts` in custom_channels.json!
                restored_by_nk[nk] = prev_ch
                keep_alive_restored_nks.add(nk)
                stats["keep_alive_restored"] += 1
                new_health_channels[hkey] = {
                    "last_ok": prev_rec.get("last_ok") or now_utc,
                    "consecutive_fails": prev_fails + 1,
                    "streak": int(prev_rec.get("streak", 1) or 1),
                    "host": host,
                    "guard": "keep_alive",
                }
            elif host and (host in expired_outage_hosts or host in updated_quarantined_hosts):
                # Host stayed dead past 12h or is quarantined -> purge immediately without extra grace
                stats["outage_expired"] += 1
                continue
            elif host and host in outage_hosts:
                restored_by_nk[nk] = prev_ch
                stats["outage_restored"] += 1
                new_health_channels[hkey] = {
                    "last_ok": prev_rec.get("last_ok") or now_utc,
                    "consecutive_fails": prev_fails,
                    "outage_runs": new_host_outage_runs.get(host, 1),
                    "streak": int(prev_rec.get("streak", 1) or 1),
                    "host": host,
                    "guard": "domain_outage",
                }
            elif prev_fails < GRACE_MAX_FAILS:
                restored_by_nk[nk] = prev_ch
                stats["grace_restored"] += 1
                new_health_channels[hkey] = {
                    "last_ok": prev_rec.get("last_ok") or now_utc,
                    "consecutive_fails": prev_fails + 1,
                    "streak": 0,
                    "host": host,
                    "guard": "grace",
                }
            else:
                # 2nd consecutive failure -> officially dropped
                pass

        combined_by_nk = {}
        combined_by_nk.update(cur_by_nk)
        combined_by_nk.update(restored_by_nk)

        tier_by_nk = {
            nk: _channel_priority_tier(cat_k, nk, ch, pinned_nks, phase_b_nks)
            for nk, ch in combined_by_nk.items()
        }

        selected_by_tier = {0: [], 1: [], 2: [], 3: [], 4: []}
        total_selected = 0
        seen_final = set()
        use_lock = ENABLE_ORDER_LOCK and bool(prev_order_by_cat[cat_k])
        if use_lock:
            stats["order_locked_cats"] += 1

        # STEP A: Reserve capacity strictly by tier (0 Pinned -> 1 Elite -> 2 Encrypted -> 3 Arabic -> 4 Filler)
        for tier_val in (0, 1, 2, 3, 4):
            if total_selected >= max_cap:
                break
            if tier_val == 0:
                # Manual pinned channels always keep exact pinned_channels order
                for nk in cur_order:
                    if total_selected >= max_cap:
                        break
                    if tier_by_nk.get(nk) == 0 and nk not in seen_final:
                        selected_by_tier[0].append(combined_by_nk[nk])
                        seen_final.add(nk)
                        total_selected += 1
                continue

            if use_lock:
                # 1) Keep existing channels in this tier in previous relative order (live, keep_alive & outage-guarded)
                for prev_ch in prev_cats_channels[cat_k]:
                    if total_selected >= max_cap:
                        break
                    nk = normalize_key(prev_ch["name"])
                    if tier_by_nk.get(nk) == tier_val and nk in combined_by_nk and nk not in seen_final:
                        if (
                            nk in cur_by_nk
                            or nk in keep_alive_restored_nks
                            or extract_host(((combined_by_nk[nk].get("servers") or [{}])[0]).get("url", "")) in outage_hosts
                        ):
                            selected_by_tier[tier_val].append(combined_by_nk[nk])
                            seen_final.add(nk)
                            total_selected += 1
                # 2) Immediately add newly arriving / returning live channels in this tier
                for nk in cur_order:
                    if total_selected >= max_cap:
                        break
                    if tier_by_nk.get(nk) == tier_val and nk in combined_by_nk and nk not in seen_final:
                        selected_by_tier[tier_val].append(combined_by_nk[nk])
                        seen_final.add(nk)
                        total_selected += 1
                # 3) Finally include single-channel grace-restored channels of this tier if slots remain
                for prev_ch in prev_cats_channels[cat_k]:
                    if total_selected >= max_cap:
                        break
                    nk = normalize_key(prev_ch["name"])
                    if tier_by_nk.get(nk) == tier_val and nk in combined_by_nk and nk not in seen_final:
                        selected_by_tier[tier_val].append(combined_by_nk[nk])
                        seen_final.add(nk)
                        total_selected += 1
            else:
                for nk in cur_order:
                    if total_selected >= max_cap:
                        break
                    if tier_by_nk.get(nk) == tier_val and nk in combined_by_nk and nk not in seen_final:
                        selected_by_tier[tier_val].append(combined_by_nk[nk])
                        seen_final.add(nk)
                        total_selected += 1
                for nk in restored_by_nk:
                    if total_selected >= max_cap:
                        break
                    if tier_by_nk.get(nk) == tier_val and nk in combined_by_nk and nk not in seen_final:
                        selected_by_tier[tier_val].append(combined_by_nk[nk])
                        seen_final.add(nk)
                        total_selected += 1

        # STEP B: Display Ordering across ALL categories:
        #   First 5 Elite -> Encrypted Bouquets (pos 6+) -> Manual Pinned -> Remaining Elite -> Arabic Other -> Filler
        elite_head = selected_by_tier[1][:ENCRYPTED_DISPLAY_START_INDEX]
        elite_tail = selected_by_tier[1][ENCRYPTED_DISPLAY_START_INDEX:]
        ordered_final = (
            elite_head
            + selected_by_tier[2]
            + selected_by_tier[0]
            + elite_tail
            + selected_by_tier[3]
            + selected_by_tier[4]
        )
        final_by_cat[cat_k] = ordered_final[:max_cap]

    updated_health = {
        "schema": 4,
        "updated_at": now_utc,
        "keep_alive_hosts_config": sorted(ACTIVE_KEEP_ALIVE_HOSTS),
        "blocked_hosts_config": sorted(ACTIVE_BLOCKED_HOSTS),
        "outage_hosts": stats["outage_hosts"],
        "host_outage_runs": new_host_outage_runs,
        "expired_outage_hosts": stats["expired_outage_hosts"],
        "quarantined_hosts": updated_quarantined_hosts,
        "keep_alive_active_hosts": {},
        "active_hosts_summary": {},
        "channels": new_health_channels,
    }
    return final_by_cat, updated_health, stats


def main():
    t_start = time.monotonic()
    print("=" * 76)
    print(f"  Al-Barq Elite Channels Builder v5.5 (Keep-Alive omxx/Encrypted + Pos-6 + Host Log | yt-dlp={'YES' if HAS_YTDLP else 'NO'})")
    print("=" * 76)

    existing_cfg = load_json_safe(CHANNELS_JSON_PATH)
    custom_cfg = load_json_safe(CUSTOM_JSON_PATH)
    health_cfg = load_json_safe(HEALTH_JSON_PATH)

    # Configure optional manual host blocklist & keep-alive root domains (`blocked_hosts` ALWAYS wins!)
    ACTIVE_BLOCKED_HOSTS.clear()
    ACTIVE_BLOCKED_HOSTS.update(DEFAULT_BLOCKED_HOSTS)
    ACTIVE_KEEP_ALIVE_HOSTS.clear()
    ACTIVE_KEEP_ALIVE_HOSTS.update(DEFAULT_KEEP_ALIVE_HOSTS)
    ACTIVE_QUARANTINED_HOSTS.clear()
    for kh in (custom_cfg.get("keep_alive_hosts") or []):
        k = _extract_host_only(kh)
        if k:
            ACTIVE_KEEP_ALIVE_HOSTS.add(k)
    for bh in (custom_cfg.get("blocked_hosts") or []):
        b = _extract_host_only(bh)
        if b:
            ACTIVE_BLOCKED_HOSTS.add(b)
    for ah in (custom_cfg.get("allow_hosts") or []):
        a = _extract_host_only(ah)
        if a:
            ACTIVE_BLOCKED_HOSTS.discard(a)
    if ACTIVE_KEEP_ALIVE_HOSTS:
        print(f"  [*] Active keep-alive hosts (root + subdomains): {', '.join(sorted(ACTIVE_KEEP_ALIVE_HOSTS))}")
    if ACTIVE_BLOCKED_HOSTS:
        print(f"  [*] Active manual blocked hosts (overrides keep-alive): {', '.join(sorted(ACTIVE_BLOCKED_HOSTS))}")

    matches = custom_cfg.get("matches") or existing_cfg.get("matches") or []
    pinned_by_cat = custom_cfg.get("pinned_channels") or {}
    extra_servers_cfg = custom_cfg.get("extra_servers") or {}

    global_used_yt_ids = set()

    # ------------------------------------------------------------------
    # PHASE A1: TAILORED SMART YOUTUBE ENGINE (Kids + Quran + Docs ONLY!)
    #           Zero cross-channel duplicates + anti-spam + relevance
    # ------------------------------------------------------------------
    print(f"[*] Phase A1: Resolving {len(SMART_YOUTUBE_CATALOG)} tailored Arabic channels (Kids / Quran / Docs)...")
    smart_yt_by_cat = {k: {} for k, _ in CATEGORIES_META}
    a1_candidates = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = [
            ex.submit(fetch_smart_youtube_candidates, cat_k, ckey, disp, grp, prio, live_only, min_dur, qs)
            for (cat_k, ckey, disp, grp, prio, live_only, min_dur, qs) in SMART_YOUTUBE_CATALOG
        ]
        for fut in concurrent.futures.as_completed(futs):
            a1_candidates.append(fut.result())

    for cat_k, ckey, disp, grp, prio, srvs in assign_unique_smart_youtube_servers(a1_candidates, global_used_yt_ids):
        if srvs:
            smart_yt_by_cat[cat_k][ckey] = (disp, grp, prio, srvs)
            lbls = " | ".join(s["label"] for s in srvs)
            print(f"  [SMART-{cat_k.upper()}] {disp}: {len(srvs)} [{lbls}]")

    # ------------------------------------------------------------------
    # PHASE A2: ARABIC M3U SOURCES (+ OPTIONAL EXTRA M3U HOOK) + 12h QUARANTINE PROBE
    # ------------------------------------------------------------------
    extra_m3u_list = load_extra_m3u_sources(custom_cfg, existing_urls=[s[1] for s in ARAB_M3U_SOURCES])
    active_arab_sources = list(ARAB_M3U_SOURCES) + extra_m3u_list
    if extra_m3u_list:
        print(f"  [*] Loaded {len(extra_m3u_list)} extra M3U source(s) from custom_channels.json / EXTRA_M3U_URLS")

    all_arab_entries = []
    print(f"[*] Phase A2: Fetching {len(active_arab_sources)} Arab M3U sources...")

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
        for sname, parsed, err in ex.map(_fetch_m3u, active_arab_sources):
            if err:
                print(f"  [!] {sname}: FAILED ({err})")
            else:
                all_arab_entries.extend(parsed)

    print(f"  [+] Loaded {len(all_arab_entries)} raw Arab M3U entries")

    # Probe quarantined hosts on 12h cycle before bulk stream checks (restore on first success!)
    prev_quarantined_cfg = (health_cfg.get("quarantined_hosts") or {}) if isinstance(health_cfg, dict) else {}
    fresh_q_samples = {}
    if prev_quarantined_cfg:
        for entry in all_arab_entries:
            h = extract_host(entry.get("url", ""))
            if h and h in prev_quarantined_cfg:
                slist = fresh_q_samples.setdefault(h, [])
                if len(slist) < QUARANTINE_PROBE_SAMPLES:
                    slist.append(entry)

    still_quarantined_map, recovered_hosts_set, q_probe_stats = probe_quarantined_hosts(
        prev_quarantined_cfg, fresh_q_samples
    )
    ACTIVE_QUARANTINED_HOSTS.clear()
    ACTIVE_QUARANTINED_HOSTS.update(still_quarantined_map.keys())

    candidates = {k: {} for k, _ in CATEGORIES_META}
    seen_urls_global = set()

    for entry in all_arab_entries:
        url = entry["url"]
        if url in seen_urls_global or is_quarantined_host(url):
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

        if len(bucket["raw_servers"]) < 14:
            bucket["raw_servers"].append({
                "url": url,
                "referer": entry["referer"],
                "user_agent": entry["user_agent"],
                "headers": entry.get("headers") or {},
                "res": entry["res"],
                "is_geoblocked": entry["is_geoblocked"],
                "source_bonus": entry["source_bonus"],
            })

    to_check_arab = []
    for cat_k, _ in CATEGORIES_META:
        cap_check = 190 if cat_k == "variety" else 150
        ranked = sorted(
            candidates[cat_k].values(),
            key=lambda x: (-x["priority"], -max((s["res"] for s in x["raw_servers"]), default=0), x["name"]),
        )[:cap_check]
        for ch in ranked:
            for srv in pick_raw_candidates_diverse(ch["raw_servers"], max_check=6):
                to_check_arab.append((ch, srv))

    print(f"[*] Live-checking {len(to_check_arab)} Arab M3U8 streams + {len(YOUTUBE_LIVE_SEEDS)} YouTube /live channels...")

    verified_servers = {}
    geo403_servers = {}
    yt_verified = {}

    abr_unlocked_count = 0
    drm_rejected_count = 0

    def _check_arab_stream(pair):
        ch, srv = pair
        st, lat, qinfo = verify_m3u8_stream(
            srv["url"], srv["referer"], srv["user_agent"],
            allow_retry=(ch["is_elite"] or is_encrypted_channel_name(ch["name"])),
            try_unlock_abr=True, extra_headers=srv.get("headers")
        )
        eff_res = max(srv["res"], qinfo.get("max_res", 0))
        return ch, srv, st, lat, eff_res, qinfo

    def _check_yt_task(seed):
        cat_k, ckey, disp, grp, prio, yt_urls = seed
        st, resolved_url, handle_url = verify_youtube_live_candidates(yt_urls)
        return cat_k, ckey, disp, grp, prio, st, resolved_url, handle_url

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        m3u_futs = [ex.submit(_check_arab_stream, p) for p in to_check_arab]
        yt_futs = [ex.submit(_check_yt_task, s) for s in YOUTUBE_LIVE_SEEDS]

        for fut in concurrent.futures.as_completed(m3u_futs):
            ch, srv, st, lat, eff_res, qinfo = fut.result()
            key = (ch["cat_key"], ch["ckey"])
            if st == "DRM":
                drm_rejected_count += 1
            elif st == "OK":
                unlocked_from = qinfo.get("unlocked_from")
                if unlocked_from:
                    abr_unlocked_count += 1
                verified_servers.setdefault(key, []).append({
                    "url": qinfo.get("url") or srv["url"],
                    "referer": srv["referer"],
                    "user_agent": srv["user_agent"],
                    "headers": srv.get("headers") or {},
                    "res": qinfo.get("max_res") or eff_res,
                    "min_res": qinfo.get("min_res", 0),
                    "variant_count": qinfo.get("variant_count", 1),
                    "is_abr": bool(qinfo.get("is_abr", False)),
                    "is_vertical": bool(qinfo.get("is_vertical", False)),
                    "latency": lat,
                    "source_bonus": srv["source_bonus"],
                    "type": "auto",
                })
                orig_eff_res = max(srv["res"], qinfo.get("orig_res", 0))
                if unlocked_from and orig_eff_res > (qinfo.get("max_res") or 0):
                    verified_servers[key].append({
                        "url": unlocked_from,
                        "referer": srv["referer"],
                        "user_agent": srv["user_agent"],
                        "res": orig_eff_res,
                        "min_res": orig_eff_res,
                        "variant_count": 1,
                        "is_abr": False,
                        "is_vertical": False,
                        "latency": lat + 50,
                        "source_bonus": srv["source_bonus"],
                        "type": "auto",
                    })
            elif st == "GEO_403" and ch["is_elite"]:
                # Preserve GEO_403 ONLY for trusted official CDN hosts without temporary tokens
                if is_official_cdn_host(srv["url"]) and not TEMP_TOKEN_PARAM_RE.search(srv["url"]):
                    geo403_servers.setdefault(key, []).append({
                        "url": srv["url"],
                        "referer": srv["referer"],
                        "user_agent": srv["user_agent"],
                        "headers": srv.get("headers") or {},
                        "res": eff_res,
                        "min_res": 0,
                        "variant_count": 1,
                        "is_abr": False,
                        "is_vertical": False,
                        "latency": 3000,
                        "source_bonus": srv["source_bonus"],
                        "type": "auto",
                    })

        for fut in concurrent.futures.as_completed(yt_futs):
            cat_k, ckey, disp, grp, prio, st, resolved_url, handle_url = fut.result()
            if st in ("LIVE", "BLOCKED_FALLBACK") and resolved_url:
                yt_verified[(cat_k, ckey)] = (disp, grp, prio, resolved_url, handle_url, st)
                m_vid = re.search(r'[?&]v=([A-Za-z0-9_-]{11})', resolved_url)
                if m_vid:
                    global_used_yt_ids.add(m_vid.group(1))

    # ------------------------------------------------------------------
    # PHASE A3: LIVE-ONLY SMART YOUTUBE FALLBACK FOR MISSING OR FIXED-ONLY NEWS & SPORTS
    #           (Ensures beIN Sports News & Alkass 1 get adaptive YouTube Live backups!)
    # ------------------------------------------------------------------
    def _needs_yt_live_backup(cat_k, ckey):
        if (cat_k, ckey) in yt_verified:
            return False
        srvs = verified_servers.get((cat_k, ckey)) or []
        if not srvs:
            return True
        has_abr = any(s.get("is_abr") for s in srvs)
        return not has_abr

    missing_live_only = [
        item for item in LIVE_ONLY_YT_SEARCH_FALLBACKS
        if _needs_yt_live_backup(item[0], item[1])
    ]
    if missing_live_only:
        print(f"[*] Phase A3: LIVE-ONLY YouTube search for {len(missing_live_only)} News/Sports channels needing live/ABR backup...")
        a3_candidates = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            futs = [
                ex.submit(fetch_smart_youtube_candidates, cat_k, ckey, disp, grp, prio, True, 0, qs)
                for (cat_k, ckey, disp, grp, prio, qs) in missing_live_only
            ]
            for fut in concurrent.futures.as_completed(futs):
                a3_candidates.append(fut.result())

        for cat_k, ckey, disp, grp, prio, srvs in assign_unique_smart_youtube_servers(a3_candidates, global_used_yt_ids):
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
            srvs_selected = select_diverse_servers(srvs, max_count=MAX_SERVERS_PER_CHANNEL)
            srv_objs = [build_server_obj(s, idx) for idx, s in enumerate(srvs_selected)]
            deduplicate_server_labels(srv_objs)

            merged_map[ckey] = {
                "name": ch_meta["name"],
                "group": ch_meta["group"],
                "logo": ch_meta["logo"],
                "priority": ch_meta["priority"],
                "tier": 1,
                "best_latency": srvs_selected[0]["latency"],
                "servers": srv_objs,
                "_has_abr": any(s.get("is_abr") for s in srvs_selected),
            }

        for ckey, (disp, grp, prio, srvs) in smart_yt_by_cat[cat_k].items():
            if ckey in merged_map:
                existing_srvs = merged_map[ckey]["servers"]
                existing_urls = {s["url"] for s in existing_srvs}
                fresh_yt = [s for s in srvs if s["url"] not in existing_urls]
                if fresh_yt and len(existing_srvs) >= MAX_SERVERS_PER_CHANNEL and not merged_map[ckey].get("_has_abr"):
                    combined = existing_srvs[:MAX_SERVERS_PER_CHANNEL - 1] + [fresh_yt[0]]
                else:
                    combined = existing_srvs + fresh_yt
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

        for (ck_cat, ckey), (disp, grp, prio, yt_url, handle_url, yt_state) in yt_verified.items():
            if ck_cat != cat_k:
                continue
            yt_srvs_to_add = [{"label": "يوتيوب مباشر", "url": yt_url, "type": "youtube"}]
            if handle_url and handle_url != yt_url:
                yt_srvs_to_add.append({"label": "بث القناة الحي", "url": handle_url, "type": "youtube"})

            if ckey in merged_map:
                existing_urls = {s["url"] for s in merged_map[ckey]["servers"]}
                for y_srv in yt_srvs_to_add:
                    if y_srv["url"] in existing_urls:
                        continue
                    if len(merged_map[ckey]["servers"]) < MAX_SERVERS_PER_CHANNEL:
                        merged_map[ckey]["servers"].append(y_srv)
                        existing_urls.add(y_srv["url"])
                    elif y_srv["label"] == "يوتيوب مباشر" and not any(s.get("type") == "youtube" for s in merged_map[ckey]["servers"]):
                        merged_map[ckey]["servers"][-1] = y_srv
                        existing_urls.add(y_srv["url"])
            else:
                merged_map[ckey] = {
                    "name": disp,
                    "group": grp,
                    "logo": "",
                    "priority": prio,
                    "tier": 1 if yt_state == "LIVE" else 2,
                    "best_latency": 500,
                    "servers": yt_srvs_to_add[:MAX_SERVERS_PER_CHANNEL],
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
            deduplicate_server_labels(ch["servers"])
            ch_out = {"name": ch["name"], "group": ch["group"], "servers": ch["servers"]}
            if ch["logo"]:
                ch_out["logo"] = ch["logo"]
            built.append(ch_out)

        built_by_cat[cat_k] = built
        used_names_by_cat[cat_k] = used_names
        print(f"  [ARAB READY] {cat_display}: {len(built)} / {max_cap}")

    # ------------------------------------------------------------------
    # PHASE B: CONTROLLED GLOBAL HD FILLER + ALL-CATEGORY BACKUP ENRICHMENT
    #          Enriches single-host / non-ABR channels (incl. omxx.net) across ALL 7 categories!
    # ------------------------------------------------------------------
    phase_b_nks_by_cat = {k: set() for k, _ in CATEGORIES_META}
    if FILL_WITH_GLOBAL_TO_REACH_MAX:
        deficient_cats = [
            cat_k for cat_k, _ in CATEGORIES_META
            if len(built_by_cat[cat_k]) < MAX_PER_CATEGORY_BY_CAT.get(cat_k, DEFAULT_MAX_PER_CATEGORY)
            and GLOBAL_CATEGORY_SOURCES.get(cat_k)
        ]

        # Build lookup across ALL 7 categories for Phase A channels that still need an ABR/alternate-host backup
        phase_a_lookup = {}
        cats_needing_enrich = set()
        for cat_k, ch_list in built_by_cat.items():
            if not GLOBAL_CATEGORY_SOURCES.get(cat_k):
                continue
            for ch_obj in ch_list:
                nk_a = normalize_key(ch_obj["name"])
                srvs_a = ch_obj.get("servers") or []
                hosts_a = {extract_host(s.get("url", "")) for s in srvs_a if s.get("url")}
                has_multi_or_yt = any(
                    s.get("type") == "youtube" or "متعدد" in (s.get("label") or "") or "خفيف" in (s.get("label") or "")
                    for s in srvs_a
                )
                needs_backup = (not has_multi_or_yt) or (len(hosts_a) <= 1 and len(srvs_a) < MAX_SERVERS_PER_CHANNEL)
                if nk_a and needs_backup and len(srvs_a) < MAX_SERVERS_PER_CHANNEL:
                    phase_a_lookup[(cat_k, nk_a)] = ch_obj
                    cats_needing_enrich.add(cat_k)

        active_phase_b_cats = [
            cat_k for cat_k, _ in CATEGORIES_META
            if (cat_k in deficient_cats or cat_k in cats_needing_enrich) and GLOBAL_CATEGORY_SOURCES.get(cat_k)
        ]

        if active_phase_b_cats:
            print(
                f"[*] Phase B: Fetching Global feeds for {len(active_phase_b_cats)} categories "
                f"({len(deficient_cats)} need filler | {len(phase_a_lookup)} channels eligible for backup enrichment)..."
            )
            downloaded_global = {}
            all_global_urls = {}
            for cat_k in active_phase_b_cats:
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
            enrich_tasks = []
            enrich_seen_keys = {}

            for cat_k in active_phase_b_cats:
                max_cap = MAX_PER_CATEGORY_BY_CAT.get(cat_k, DEFAULT_MAX_PER_CATEGORY)
                cat_max_global = MAX_GLOBAL_FILLER_BY_CAT.get(cat_k, max_cap)
                need = min(max_cap - len(built_by_cat[cat_k]), cat_max_global) if cat_k in deficient_cats else 0

                raw_pool = []
                for sname, surl, bonus, sub_lbl in GLOBAL_CATEGORY_SOURCES[cat_k]:
                    txt = downloaded_global.get(surl, "")
                    if not txt:
                        continue
                    for e in parse_m3u(txt, source_bonus=bonus, forced_category=cat_k):
                        e["global_sub_lbl"] = sub_lbl
                        raw_pool.append(e)

                global_buckets = {}
                existing_nk = set(used_names_by_cat[cat_k])
                if cat_k == "variety":
                    existing_nk |= all_used_names_first_six

                for e in raw_pool:
                    if e["is_geoblocked"] or e["url"] in seen_urls_global or is_quarantined_host(e["url"]):
                        continue
                    if is_blocked_non_islamic(e["clean_name"], e["url"]):
                        continue
                    if is_category_leak(cat_k, name=e["clean_name"], raw_group=e.get("raw_group", ""), url=e["url"], is_elite=False):
                        continue
                    if cat_k == "religious" and not ISLAMIC_ONLY_RE.search(e["clean_name"]):
                        continue
                    if cat_k == "news" and e["source_bonus"] >= 60 and "news" not in (e["raw_group"] or "").lower() and "news" not in e["clean_name"].lower():
                        continue

                    nk = normalize_key(e["clean_name"])
                    if not nk:
                        continue

                    # Enrich existing Phase A channels with alternate-host / ABR / lighter backup servers
                    if nk in existing_nk:
                        ch_target = phase_a_lookup.get((cat_k, nk))
                        if ch_target and len(enrich_tasks) < 90:
                            existing_hosts = {extract_host(s.get("url", "")) for s in ch_target.get("servers") or []}
                            cand_host = extract_host(e["url"])
                            is_new_host = bool(cand_host and cand_host not in existing_hosts)
                            cnt_e = enrich_seen_keys.get((cat_k, nk), 0)
                            if cnt_e < 2 and (is_new_host or is_likely_abr_url(e["url"]) or (0 < e["res"] <= 720)):
                                seen_urls_global.add(e["url"])
                                enrich_seen_keys[(cat_k, nk)] = cnt_e + 1
                                enrich_tasks.append((cat_k, nk, e))
                        continue

                    if need <= 0:
                        continue

                    seen_urls_global.add(e["url"])
                    gb = global_buckets.get(nk)
                    if not gb:
                        gb = {
                            "nk": nk,
                            "clean_name": e["clean_name"],
                            "global_sub_lbl": e.get("global_sub_lbl") or "عالمي HD",
                            "logo": e["logo"],
                            "source_bonus": e["source_bonus"],
                            "max_res": e["res"],
                            "raw_servers": [],
                        }
                        global_buckets[nk] = gb
                    else:
                        if e["source_bonus"] > gb["source_bonus"]:
                            gb["source_bonus"] = e["source_bonus"]
                            gb["global_sub_lbl"] = e.get("global_sub_lbl") or gb["global_sub_lbl"]
                        if e["res"] > gb["max_res"]:
                            gb["max_res"] = e["res"]
                        if not gb["logo"] and e["logo"]:
                            gb["logo"] = e["logo"]

                    if len(gb["raw_servers"]) < 6:
                        gb["raw_servers"].append(e)

                if need > 0:
                    ranked_global = sorted(
                        global_buckets.values(),
                        key=lambda x: (-x["source_bonus"], -x["max_res"], x["clean_name"]),
                    )
                    check_cap = 260 if cat_k == "variety" else (150 if max_cap >= 70 else 110)
                    check_limit = min(check_cap, max(need * 2, 45))
                    for gb in ranked_global[:check_limit]:
                        for e in pick_raw_candidates_diverse(gb["raw_servers"], max_check=3):
                            global_tasks.append((cat_k, gb, e))

            print(f"  [*] Live-checking {len(global_tasks)} global candidate streams (+ {len(enrich_tasks)} multi-quality/host backups)...")
            global_ok = {k: {} for k in deficient_cats}

            def _check_global(pair):
                ck, gb, e = pair
                st, lat, qinfo = verify_m3u8_stream(
                    e["url"], e["referer"], e["user_agent"],
                    allow_retry=False, try_unlock_abr=True, extra_headers=e.get("headers")
                )
                eff_res = max(e["res"], qinfo.get("max_res", 0))
                return ck, gb, e, st, lat, eff_res, qinfo

            def _check_enrich(triple):
                ck, nk, e = triple
                st, lat, qinfo = verify_m3u8_stream(
                    e["url"], e["referer"], e["user_agent"],
                    allow_retry=False, try_unlock_abr=True, extra_headers=e.get("headers")
                )
                eff_res = max(e["res"], qinfo.get("max_res", 0))
                return ck, nk, e, st, lat, eff_res, qinfo

            enriched_count = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                g_futs = [ex.submit(_check_global, p) for p in global_tasks]
                e_futs = [ex.submit(_check_enrich, t) for t in enrich_tasks]

                for fut in concurrent.futures.as_completed(g_futs):
                    ck, gb, e, st, lat, eff_res, qinfo = fut.result()
                    if st == "DRM":
                        drm_rejected_count += 1
                    elif st == "OK":
                        unlocked_from = qinfo.get("unlocked_from")
                        if unlocked_from:
                            abr_unlocked_count += 1
                        bucket_ok = global_ok[ck].setdefault(gb["nk"], {"meta": gb, "servers": []})
                        bucket_ok["servers"].append({
                            "url": qinfo.get("url") or e["url"],
                            "referer": e["referer"],
                            "user_agent": e["user_agent"],
                            "headers": e.get("headers") or {},
                            "res": qinfo.get("max_res") or eff_res,
                            "min_res": qinfo.get("min_res", 0),
                            "variant_count": qinfo.get("variant_count", 1),
                            "is_abr": bool(qinfo.get("is_abr", False)),
                            "is_vertical": bool(qinfo.get("is_vertical", False)),
                            "latency": lat,
                            "source_bonus": e["source_bonus"],
                            "type": "auto",
                        })
                        orig_eff_res = max(e["res"], qinfo.get("orig_res", 0))
                        if unlocked_from and orig_eff_res > (qinfo.get("max_res") or 0):
                            bucket_ok["servers"].append({
                                "url": unlocked_from,
                                "referer": e["referer"],
                                "user_agent": e["user_agent"],
                                "res": orig_eff_res,
                                "min_res": orig_eff_res,
                                "variant_count": 1,
                                "is_abr": False,
                                "is_vertical": False,
                                "latency": lat + 50,
                                "source_bonus": e["source_bonus"],
                                "type": "auto",
                            })

                for fut in concurrent.futures.as_completed(e_futs):
                    ck, nk, e, st, lat, eff_res, qinfo = fut.result()
                    if st != "OK":
                        continue
                    is_abr = bool(qinfo.get("is_abr", False))
                    final_res = qinfo.get("max_res") or eff_res
                    ch_target = phase_a_lookup.get((ck, nk))
                    if not ch_target or len(ch_target["servers"]) >= MAX_SERVERS_PER_CHANNEL:
                        continue
                    new_url = qinfo.get("url") or e["url"]
                    if any(s["url"] == new_url for s in ch_target["servers"]):
                        continue
                    existing_hosts = {extract_host(s.get("url", "")) for s in ch_target["servers"]}
                    is_new_host = bool(extract_host(new_url) and extract_host(new_url) not in existing_hosts)
                    if not is_abr and not is_new_host and not (0 < final_res <= 720):
                        continue
                    if qinfo.get("unlocked_from"):
                        abr_unlocked_count += 1
                    srv_meta = {
                        "url": new_url,
                        "referer": e["referer"],
                        "user_agent": e["user_agent"],
                        "headers": e.get("headers") or {},
                        "res": final_res,
                        "min_res": qinfo.get("min_res", 0),
                        "variant_count": qinfo.get("variant_count", 1),
                        "is_abr": is_abr,
                        "latency": lat,
                        "source_bonus": e["source_bonus"],
                    }
                    new_obj = build_server_obj(srv_meta, len(ch_target["servers"]))
                    if is_abr:
                        ch_target["servers"].insert(0, new_obj)
                    else:
                        ch_target["servers"].append(new_obj)
                    deduplicate_server_labels(ch_target["servers"])
                    enriched_count += 1

            if enriched_count:
                print(f"  [+] Enriched {enriched_count} Phase A channels with multi-quality / alternate-host backups")

            for cat_k in deficient_cats:
                max_cap = MAX_PER_CATEGORY_BY_CAT.get(cat_k, DEFAULT_MAX_PER_CATEGORY)
                cat_max_global = MAX_GLOBAL_FILLER_BY_CAT.get(cat_k, max_cap)

                ok_buckets = []
                for nk, bdata in global_ok[cat_k].items():
                    srvs_sel = select_diverse_servers(bdata["servers"], max_count=MAX_SERVERS_PER_CHANNEL)
                    if not srvs_sel:
                        continue
                    best_bonus = max(s["source_bonus"] for s in srvs_sel)
                    best_res = max(s["res"] for s in srvs_sel)
                    has_abr = any(s.get("is_abr") for s in srvs_sel)
                    best_lat = srvs_sel[0]["latency"]
                    ok_buckets.append((bdata["meta"], srvs_sel, best_bonus, best_res, has_abr, best_lat))

                ok_buckets.sort(key=lambda t: (-t[2], -t[3], not t[4], t[5]))
                added_g = 0
                for gb, srvs_sel, _, _, _, _ in ok_buckets:
                    if len(built_by_cat[cat_k]) >= max_cap or added_g >= cat_max_global:
                        break
                    nk = gb["nk"]
                    if nk in used_names_by_cat[cat_k]:
                        continue
                    used_names_by_cat[cat_k].add(nk)
                    phase_b_nks_by_cat[cat_k].add(nk)
                    srv_objs = [build_server_obj(s, idx) for idx, s in enumerate(srvs_sel)]
                    deduplicate_server_labels(srv_objs)
                    ch_out = {
                        "name": gb["clean_name"],
                        "group": gb["global_sub_lbl"],
                        "servers": srv_objs,
                    }
                    if gb["logo"]:
                        ch_out["logo"] = gb["logo"]
                    built_by_cat[cat_k].append(ch_out)
                    added_g += 1
                print(f"  [+] Phase B added {added_g} verified live channels to {cat_k} -> total {len(built_by_cat[cat_k])}")

    # ------------------------------------------------------------------
    # PHASE C: 12h OUTAGE GUARD -> QUARANTINE + TIERED PRIORITY DISPLACEMENT + EXTRA SERVERS
    # ------------------------------------------------------------------
    built_by_cat, updated_health, res_stats = apply_resilience_and_order_lock(
        built_by_cat,
        existing_cfg,
        health_cfg,
        pinned_by_cat,
        phase_b_nks_by_cat=phase_b_nks_by_cat,
        still_quarantined_hosts=still_quarantined_map,
        recovered_hosts=recovered_hosts_set,
    )

    injected_extra = apply_extra_servers_from_custom(built_by_cat, extra_servers_cfg)
    if injected_extra:
        print(f"  [+] Injected {injected_extra} custom backup server(s) from custom_channels.json")

    prev_cats_by_name = {
        c.get("category", ""): c for c in (existing_cfg.get("categories") or []) if isinstance(c, dict)
    }

    final_categories = []
    total_channels = 0

    for cat_k, cat_display in CATEGORIES_META:
        chs = built_by_cat[cat_k]
        if not chs and cat_display in prev_cats_by_name:
            prev_cat = prev_cats_by_name[cat_display]
            clean_prev = [c for c in (prev_cat.get("channels") or []) if not is_channel_obj_blocked(c, cat_k=cat_k)]
            print(f"  [!] {cat_display}: 0 channels -> keeping previous snapshot ({len(clean_prev)})!")
            final_categories.append({
                "category": cat_display,
                "channels": clean_prev,
            })
            total_channels += len(clean_prev)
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

    # Populate full host/IP inventories in channel_health.json for easy manual `blocked_hosts` management
    ka_hosts_inv, all_hosts_inv = build_active_hosts_inventory(final_categories)
    updated_health["keep_alive_active_hosts"] = ka_hosts_inv
    updated_health["active_hosts_summary"] = all_hosts_inv

    output = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "matches": matches,
        "categories": final_categories,
    }

    CHANNELS_JSON_PATH.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    HEALTH_JSON_PATH.write_text(
        json.dumps(updated_health, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    elapsed = time.monotonic() - t_start
    print("-" * 76)
    multi_q_channels = sum(
        1
        for cat in final_categories
        for ch in cat.get("channels", [])
        if any(
            s.get("type") == "youtube" or "متعدد" in (s.get("label") or "") or "خفيف" in (s.get("label") or "")
            for s in ch.get("servers", [])
        ) or len(ch.get("servers", [])) > 1
    )
    print(
        f"[v5.5 STATS] ABR Unlocked: {abr_unlocked_count} | DRM Rejected: {drm_rejected_count} | "
        f"Keep-Alive Saved: {res_stats['keep_alive_restored']} | Outage Saved: {res_stats['outage_restored']} | "
        f"Outage Expired: {res_stats['outage_expired']} | Quarantined Hosts: {res_stats['quarantined_total']} "
        f"(Probed: {q_probe_stats['probed']}, Recovered: {q_probe_stats['recovered']}) | "
        f"Grace Saved: {res_stats['grace_restored']} | Active Hosts Logged: {len(all_hosts_inv)} "
        f"(Keep-Alive/Encrypted: {len(ka_hosts_inv)}) | Order-Locked Cats: {res_stats['order_locked_cats']}/7"
    )
    print(f"[ABR-STATS] Multi-quality / weak-net friendly channels: {multi_q_channels} / {total_channels}")
    print(f"[DONE] Saved {CHANNELS_JSON_PATH.name} + {HEALTH_JSON_PATH.name} ({total_channels} channels across {len(final_categories)} categories) in {elapsed:.1f}s.")


if __name__ == "__main__":
    main()
