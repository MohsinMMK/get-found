"""Dates and sums of money as people write them, so that they can be compared with the markup (standard library only)."""
from __future__ import annotations

import datetime as dt
import functools
import re

from _common import parse_date, today, words

_NAMES = (  # January to December in the languages the checks know, short forms included
    "january jan januar jänner janvier janv enero gennaio gen januari janeiro stycznia leden ledna tammikuuta",
    "february feb februar février févr febrero febbraio febbr februari fevereiro fev lutego února helmikuuta",
    "march mar märz mrz mars marzo maart mrt março marca března maaliskuuta marts",
    "april apr avril avr abril aprile abr kwietnia dubna huhtikuuta",
    "may mai mayo maggio mag mei maio maja května toukokuuta maj",
    "june jun juni juin junio giugno giu junho czerwca června kesäkuuta",
    "july jul juli juillet juil julio luglio lug julho lipca července heinäkuuta",
    "august aug août aout agosto ago augustus augusti sierpnia srpna elokuuta",
    "september sept sep septembre septiembre settembre sett setembro set września září syyskuuta",
    "october oct oktober okt octobre octubre ottobre ott outubro out października října lokakuuta",
    "november nov novembre noviembre novembro listopada listopadu marraskuuta",
    "december dec dezember dez décembre déc diciembre dic dicembre dezembro grudnia prosince joulukuuta desember")
MONTHS = {m: i + 1 for i, ms in enumerate(_NAMES) for m in ms.split()}
_M = "|".join(sorted(MONTHS, key=len, reverse=True))
# without a year next to it, "set 4" or "out 20" is no date
CLEAR_MONTHS = {m: n for m, n in MONTHS.items() if len(m) > 3 or m in "jan feb mar apr may jun jul aug sep oct nov dec mai mei maj okt dez".split()}
CLEAR = "|".join(sorted(CLEAR_MONTHS, key=len, reverse=True))
_FULL = re.compile(rf"\b(?P<d1>\d{{1,2}})(?:st|nd|rd|th|er|\.|º|°)?\s*(?:of |de |di )?(?P<m1>{_M})\b\.?,?\s*(?:de |del )?(?P<y1>(?:19|20)\d\d)\b|\b(?P<m2>{_M})\b\.?\s*(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y2>(?:19|20)\d\d)\b"
                   r"|\b(?P<iso>(?:19|20)\d\d-\d\d-\d\d)\b|\b(?P<d3>\d{1,2})\.\s?(?P<m3>\d{1,2})\.\s?(?P<y3>(?:19|20)\d\d)\b", re.I)
# words after which a page gives the day it was put up or changed
_LABEL = re.compile(r"\b(?:published|updated|posted|reviewed|revised|modified|written|(?:put|placed|went|gone|been) (?:up|online|live)|online since|first (?:appeared|printed|put)|last change[ds]?|"
                    r"veröffentlicht|aktualisiert|erschienen|geschrieben|online seit|stand|publiée?|mise? (?:en ligne|à jour)|modifiée?|rédigée?|publicado|actualizado|escrito|pubblicato|aggiornato|scritto|gepubliceerd|geplaatst|bijgewerkt|"
                    r"publicerad|uppdaterad|publiceret|opdateret|publisert|oppdatert|atualizado|opublikowano|zaktualizowano|publikováno|aktualizováno|julkaistu|päivitetty)\b[^\d.!?]{0,14}$", re.I)
MONEY = {
    "GBP": (r"£", r"pounds?|quid|sterling|GBP|pfund|livres|libras|sterline|pond"), "EUR": (r"€", r"euros?|eur|EUR|euroa"), "USD": (r"\$", r"dollars?|bucks|USD|dólares|dollari"),
    "CAD": (r"\$", r"dollars?|CAD"), "AUD": (r"\$", r"dollars?|AUD"), "NZD": (r"\$", r"dollars?|NZD"), "INR": (r"₹", r"rupees?|INR|Rs"), "JPY": (r"[¥円]", r"yen|JPY"), "CHF": (r"", r"francs?|franken|CHF|Fr"),
    "SEK": (r"", r"kronor|kr|SEK"), "NOK": (r"", r"kroner|kr|NOK"), "DKK": (r"", r"kroner|kr|DKK"), "PLN": (r"zł", r"zł|złotych|zlotys?|PLN"),
}
_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_WORD = "|".join([*_UNITS, *_TENS, "hundred", "thousand", "a"])
_WRITTEN = re.compile(rf"\b((?:{_WORD})(?:(?:[ -]| and )(?:{_WORD}))*)[ -](pounds?|euros?|dollars?|rupees?|francs?)\b", re.I)
_HEAVY = re.compile(r"\b(?:weigh\w*|weight|heavy|heavier|load|loads|hold|holds|carr(?:y|ies)|lift\w*|pull|force|pressure|capacity|up to|takes?)\b[^.!?£€$]{0,30}$", re.I)


def dates_in(text: str) -> list[tuple[int, int, dt.date]]:
    """(start, end, day) of every date in the text that has a day, a month and a year."""
    out = []
    for m in _FULL.finditer(text):
        g = m.groupdict()
        try:
            if g["iso"]:
                day = parse_date(g["iso"]).date()
            elif g["y3"]:
                day = dt.date(int(g["y3"]), int(g["m3"]), int(g["d3"]))
            else:
                n = "1" if g["y1"] else "2"
                day = dt.date(int(g["y" + n]), MONTHS[g["m" + n].lower()], int(g["d" + n]))
        except (ValueError, AttributeError):
            continue
        out.append((m.start(), m.end(), day))
    return out


def own_dates(text: str, parts: list[str], html: str, writers: list[str]) -> set:
    """The days a visitor reads as this page's own: after a word such as 'published', in the <time> of its head, or in a short line that names the writer or stands right below the heading."""
    out = {d for a, _, d in dates_in(text) if _LABEL.search(text[max(0, a - 40):a])}
    if not out:
        head = re.split(r"<h2\b", re.split(r"</h1>", html, maxsplit=1, flags=re.I)[-1][:60_000], maxsplit=1, flags=re.I)[0]
        marked = [re.sub(r"<[^>]+>", " ", x) for x in re.findall(r"<time\b[^>]*>(.*?)</time>", head, re.I | re.S)]
        found = [d for x in marked for _, _, d in dates_in(x)]
        out = set(found) if 0 < len(marked) <= 2 else set()
    if not out:
        for i, part in enumerate(parts):
            found, n = dates_in(part), len(words(part))
            if len(found) == 1 and (n <= 20 and any(w and w in part for w in writers) or i <= 3 and n <= 6):
                out.add(found[0][2])
    return {d for d in out if d <= today() + dt.timedelta(days=1)}


def in_figures(written: str) -> int:
    """'a hundred and twenty-five' → 125"""
    total = part = 0
    for w in re.split(r"[\s-]+", written.lower()):
        if w == "hundred":
            part = (part or 1) * 100
        elif w == "thousand":
            total, part = total + (part or 1) * 1000, 0
        else:
            part += _UNITS.get(w, 0) + _TENS.get(w, 0)
    return total + part


@functools.lru_cache(maxsize=16)
def written_sums(text: str) -> frozenset:
    """Sums written out in English, as figures: 'thirty-six pounds' → '36'."""
    return frozenset(str(n) for m in _WRITTEN.finditer(text) if (n := in_figures(m.group(1))) and not _HEAVY.search(text[max(0, m.start() - 40):m.start()]))


def shows_price(text: str, currency: str) -> bool:
    """Does the text name any sum of money? currency: the code from the markup, for units that are also weights."""
    if re.search(r"[$€£¥₹]\s?\d|\d\s?(?:[$€£¥₹]|USD|EUR|GBP|INR|kr|zł)", text):
        return True
    said = MONEY.get(str(currency).upper(), ("", ""))[1]
    for m in re.finditer(rf"\d(?:,-)? ?(?:{said})\b", text) if said else ():
        if not _HEAVY.search(text[max(0, m.start() - 40):m.start()]):
            return True
    return bool(written_sums(text)) and str(currency).upper() in ("GBP", "EUR", "USD", "CAD", "AUD", "NZD", "INR", "CHF")
