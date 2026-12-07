import json
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from craft_value import ATTRIBUTES, ES, REFERENCES, RESISTS, BuildReference


INDEX = "https://mobalytics.gg/poe-2/builds"
BASELINE_PATCH = "0.5.5"
PATCHES = {"forbidden rites": "0.5.5", "runes of aldur": "0.5.5", "conquerors of wraeclast": "1.0"}
PATCH = re.compile(r"\b(?:\d+\.\d+)(?:\.\d+)?\b")
GUIDE_PATH = re.compile(r"/poe-2/(?:profile/[\w-]+/)?builds/[\w-]+/?", re.ASCII)
SLOTS = {
    "rings?": "Ring", "amulets?": "Amulet", "body armou?r|chest(?: piece)?": "Body Armour",
    "helmets?|helms?": "Helmet", "gloves?": "Gloves", "boots?": "Boots", "belts?": "Belt",
    "staff|staves": "Staff", "wands?": "Wand", "foci|focus": "Focus",
    "shields?": "Shield", "bows?": "Bow", "talismans?": "Talisman", "quivers?": "Quiver",
}
SLOT = re.compile(r"^[^\w]*(?P<slot>" + "|".join(SLOTS) + r")\b\s*(?:[:/–—-]|$)", re.I)
VOCABULARY = {phrase for ref in REFERENCES for phrases in ref.slots.values() for phrase in phrases}
VOCABULARY.update(("attack speed", "increased physical damage", "increased chaos damage", "level of all minion skills",
                   "level of all chaos spell skills", "maximum mana", "to accuracy rating", "movement speed"))
ALIASES = {
    "resistances": RESISTS, "attributes": ATTRIBUTES, "flat phys": ("physical damage to attacks",),
    "flat physical damage": ("physical damage to attacks",), "high es": ES, "energy shield prefixes": ES,
    "maximum es": ("maximum energy shield",), "spell dmg": ("increased spell damage",),
    "level of chaos skills": ("level of all chaos spell skills",),
}


class GuideHTML(HTMLParser):
    BLOCKS = {"title", "h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "strong", "b"}

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.anchors = []
        self.blocks = []
        self.stack = []
        self.hidden = set()
        self.title = ""
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style"}:
            self.hidden.add(tag)
        if self.hidden:
            return
        if tag == "meta" and attrs.get("property") == "og:title":
            self.title = attrs.get("content", "")
        if tag in self.BLOCKS or tag == "a":
            self.stack.append((tag, attrs.get("href", ""), []))

    def handle_data(self, data):
        if not self.hidden:
            for _, _, pieces in self.stack:
                pieces.append(data)

    def handle_endtag(self, tag):
        if tag in self.hidden:
            self.hidden.remove(tag)
            return
        if self.hidden:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            kind, href, pieces = self.stack[index]
            if kind == tag:
                self.stack.pop(index)
                text = " ".join(" ".join(pieces).split())
                if text and tag == "a":
                    self.anchors.append((href, text))
                elif text:
                    self.blocks.append((tag, text))
                break


def patch_for_league(league):
    name = league.casefold()
    return next((patch for key, patch in PATCHES.items() if key in name), "")


def has_patch(text, patch):
    return any(value == patch or value.startswith(patch + ".") for value in PATCH.findall(text))


def guide_catalog(html, patch):
    found = {}
    for href, label in GuideHTML(html).anchors:
        url = urlsplit(urljoin(INDEX, href))
        if url.scheme == "https" and url.netloc == "mobalytics.gg" and GUIDE_PATH.fullmatch(url.path):
            versions = PATCH.findall(label)
            if versions and not has_patch(label, patch):
                continue
            found.setdefault(url._replace(query="", fragment="").geturl(),
                             (label, not has_patch(label, patch), "end game" not in label.casefold()))
    return [(label, url) for url, (label, _, _) in sorted(found.items(), key=lambda entry: entry[1][1:])]


def guide_urls(html, patch):
    return [url for _, url in guide_catalog(html, patch)]


def parse_guide(html, url, patch):
    doc = GuideHTML(html)
    title = next((text for tag, text in doc.blocks if tag == "h1"), doc.title)
    if not title or not has_patch(f"{title} {doc.title}", patch):
        return None
    return guide_reference(title, doc.blocks, url)


def guide_reference(title, blocks, url):
    slots, current = {}, None
    for tag, text in blocks:
        if tag in {"strong", "b", "title"}:
            continue
        matched = SLOT.match(text)
        if matched:
            name = matched["slot"].casefold()
            current = next(slot for key, slot in SLOTS.items() if re.fullmatch(key, name))
        elif tag.startswith("h"):
            current = None
        if current:
            lowered = text.casefold()
            phrases = {phrase for phrase in VOCABULARY if phrase in lowered}
            for alias, terms in ALIASES.items():
                if alias in lowered:
                    phrases.update(terms)
            if phrases:
                slots.setdefault(current, set()).update(phrases)
    if not slots:
        return None
    return BuildReference(title, url, {slot: tuple(sorted(phrases)) for slot, phrases in slots.items()})


class MobalyticsRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination = urlsplit(newurl)
        if destination.scheme != "https" or destination.netloc != "mobalytics.gg":
            raise ValueError("Mobalytics перенаправил запрос за пределы своего сайта.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def public_html(url):
    request = Request(url, headers={"User-Agent": "PoE2-Market-Scanner/1.0", "Accept": "text/html"})
    with build_opener(MobalyticsRedirect()).open(request, timeout=6) as response:
        return response.read(4_000_000).decode("utf-8", errors="replace")


class GuideAccessDenied(ValueError):
    pass


def read_mobalytics(url, read):
    try:
        return read(url)
    except HTTPError as exc:
        if exc.code == 403:
            raise GuideAccessDenied("Mobalytics отклонил запрос калькулятора (HTTP 403).") from exc
        raise ValueError(f"Mobalytics ответил ошибкой HTTP {exc.code}.") from exc
    except OSError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, PermissionError):
            message = "Среда, в которой запущен калькулятор, запретила сетевое подключение к Mobalytics."
        elif isinstance(reason, socket.gaierror):
            message = "Калькулятор не смог разрешить сетевой адрес Mobalytics."
        elif isinstance(reason, TimeoutError):
            message = "Mobalytics не ответил за отведённое время."
        else:
            message = "Калькулятору не удалось установить подключение к Mobalytics."
        raise ValueError(message) from exc


def search_guides(db, league, patch, query, read=public_html):
    words = re.findall(r"\w+", query.casefold())
    if not words:
        raise ValueError("Введи название гайда, билд или имя автора, если оно есть в названии.")
    saved_patch, _, references = saved_guides(db, league, patch)
    candidates = [(ref.name, ref.url) for ref in references] if saved_patch == patch else []
    warning = ""
    try:
        candidates.extend(guide_catalog(read_mobalytics(INDEX, read), patch))
    except ValueError as exc:
        warning = str(exc)
    matches = {}
    for title, url in candidates:
        if all(word in title.casefold() for word in words):
            matches.setdefault(url.rstrip("/"), title)
    phrase = " ".join(words)
    return [(title, url) for url, title in sorted(matches.items(),
             key=lambda entry: (phrase not in entry[1].casefold(), entry[1].casefold()))][:10], warning


def refresh_guides(db, league, patch, read=public_html):
    urls = guide_urls(read_mobalytics(INDEX, read), patch)
    if patch == BASELINE_PATCH:
        urls = list(dict.fromkeys([*urls[:5], *(reference.url for reference in REFERENCES), *urls[5:]]))

    def load(url):
        try:
            return parse_guide(read(url), url, patch)
        except (OSError, ValueError):
            return None

    with ThreadPoolExecutor(max_workers=3) as executor:
        references = [result for result in executor.map(load, urls[:9]) if result]
    if not references:
        raise ValueError("Не нашлось гайдов с распознанными свойствами и указанным патчем.")
    save_guides(db, league, patch, references)
    return references


def mobalytics_guide_url(address):
    url = urlsplit(address.strip())
    if url.scheme != "https" or url.netloc != "mobalytics.gg" or not GUIDE_PATH.fullmatch(url.path):
        raise ValueError("Укажи HTTPS-ссылку на конкретный гайд PoE 2 на Mobalytics.")
    return url._replace(fragment="")


def add_guide_by_url(db, league, patch, address, read=public_html):
    url = mobalytics_guide_url(address)
    html = read_mobalytics(url.geturl(), read)
    reference = parse_guide(html, url._replace(query="").geturl(), patch)
    if reference is None:
        raise ValueError(f"В гайде не удалось подтвердить патч {patch} или распознать свойства экипировки.")
    add_guide(db, league, patch, reference)
    return reference


def add_guide_from_text(db, league, patch, address, text):
    url = mobalytics_guide_url(address)._replace(query="").geturl()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not has_patch(lines[0], patch):
        raise ValueError(f"В первой строке вставь название гайда с патчем {patch}.")
    reference = guide_reference(lines[0], (("p", line) for line in lines[1:]), url)
    if reference is None:
        raise ValueError("Скопируй рекомендации по экипировке вместе с названиями слотов, например Rings или Amulet.")
    add_guide(db, league, patch, reference)
    return reference


def add_guide(db, league, patch, reference):
    saved_patch, _, previous = saved_guides(db, league, patch)
    combined = {reference.url: reference for reference in previous} if saved_patch == patch else {}
    combined[reference.url] = reference
    save_guides(db, league, patch, combined.values())


def save_guides(db, league, patch, references):
    with db:
        db.execute("""INSERT INTO craft_guide_sets (league, patch, updated, guides) VALUES (?, ?, ?, ?)
                      ON CONFLICT(league, patch) DO UPDATE SET updated=excluded.updated, guides=excluded.guides""",
                   (league, patch, int(time.time()), json.dumps([asdict(ref) for ref in references], ensure_ascii=False)))


def saved_guides(db, league, patch):
    row = db.execute("SELECT patch, updated, guides FROM craft_guide_sets WHERE league=? AND patch=?",
                     (league, patch)).fetchone()
    if row is None:
        row = db.execute("SELECT patch, updated, guides FROM craft_guide_sets WHERE league=? ORDER BY updated DESC LIMIT 1",
                         (league,)).fetchone()
    if row is None:
        return BASELINE_PATCH, None, REFERENCES
    version, updated, payload = row
    references = tuple(BuildReference(**entry) for entry in json.loads(payload))
    return version, updated, references
