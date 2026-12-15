"""Pure, dependency-free cleaning functions for Spanish citizen-request records.

Every function is deterministic and side-effect free so it can be unit-tested and
reused outside the ETL (for example inside the Colab/vLLM pipeline).

Conventions
-----------
* A function that cannot extract meaningful data returns ``None`` (stored as SQL ``NULL``).
* Accents, ``ñ``, digits and clinical/technical vocabulary are never altered.
"""
from __future__ import annotations

import html
import math
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional

# --------------------------------------------------------------------------- constants
PLACEHOLDERS = frozenset(
    {"n/a", "na", "n.a", "null", "none", "nan", "#n/a", "s/d", "sd", "-", "--", ".", "..."}
)
GENERIC_GEO = frozenset(
    {
        "sin comunidad",
        "sin sector",
        "sin parroquia",
        "sin municipio",
        "sin estado",
        "sin direccion",
        "no aplica",
        "no posee",
        "no especifica",
        "ninguno",
        "ninguna",
    }
)
NAME_PARTICLES = frozenset({"de", "del", "la", "las", "los", "y", "e"})
ADDRESS_SMALL_WORDS = frozenset({"de", "del", "la", "las", "los", "el", "y", "e", "en", "con", "a", "al"})
KNOWN_ACRONYMS = frozenset(
    {"CDI", "IVSS", "UCV", "UNEFA", "CNE", "RIF", "MBI", "UPEL", "CANTV", "PDVSA", "SAIME", "CICPC", "IPASME", "SENIAT"}
)

#: In mixed-case text, upper-case tokens up to this length (``URB``, ``CDI``) keep their casing.
MAX_PRESERVED_ACRONYM = 3
#: A free-text ``DIRECCION`` longer than this is a narrative, not an address: keep its casing.
ADDRESS_TITLE_MAX_LEN = 100
#: Cédula numeric part bounds (after dropping leading zeros).
CEDULA_MIN_DIGITS, CEDULA_MAX_DIGITS = 5, 10

# ---------------------------------------------------------------------------- helpers
_LETTER = r"[^\W\d_]"
_RE_EXCEL_ESCAPE = re.compile(r"_x[0-9A-Fa-f]{4}_")
_RE_HTML_ENTITY = re.compile(r"&(?:[A-Za-z]+|#\d+|#[xX][0-9A-Fa-f]+);")
# Separators that are not Unicode whitespace in Python but behave like spaces.
_RE_ODD_SPACES = re.compile(r"[\xa0\u1680\u2000-\u200a\u202f\u205f\u3000]")
# Control, zero-width, bidi, soft-hyphen, BOM and replacement characters: removed outright.
_RE_JUNK = re.compile(r"[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff\ufffd]")
_RE_WS = re.compile(r"\s+")
_RE_PROTECTED = re.compile(r"((?:https?://|www\.)\S+|\S+@\S+\.\S+)", re.IGNORECASE)
_RE_REPEAT_PUNCT = re.compile(r"([.,;:!?¡¿])\1+")
_RE_DOT_RUN_BEFORE_WORD = re.compile(r"\.{2,}(?=[^\W_])")
_RE_EXCL_THEN_DOT = re.compile(r"([!?])\.+")
_RE_SYMBOL_RUN = re.compile(r"[-_=*~#+|^]{2,}")
_RE_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?%)\]])")
_RE_SPACE_AFTER_OPEN = re.compile(r"([(\[¿¡])\s+")
_RE_SPACE_AFTER_COMMA = re.compile(rf"([,;:])(?={_LETTER})")
_RE_SPACE_AFTER_EXCL = re.compile(rf"(?<=\w)([!?])(?={_LETTER})")
_RE_SPACE_AFTER_DOT = re.compile(
    rf"(?<={_LETTER}{{2}})\.(?!(?:com|net|org|edu|gob|gov|ve|es|co|info|jpg|jpeg|png|pdf|docx?|xlsx?)\b)(?={_LETTER})"
)
_RE_EDGE_LEAD = re.compile(r"^[\s\-_.,;:!?|*~#]+")
_RE_EDGE_TRAIL = re.compile(r"[\s\-_,;:|*~#]+$")
_RE_MOJIBAKE = re.compile(r"[ÃÂ][\x80-\xbf¡-¿]")
_TYPO_TABLE = str.maketrans(
    {
        "“": '"', "”": '"', "„": '"', "«": '"', "»": '"',
        "‘": "'", "’": "'", "‚": "'", "′": "'",
        "–": "-", "—": "-", "―": "-", "−": "-",
        "…": "...",
    }
)


def _build_accent_table() -> dict[int, str]:
    table = {}
    for code in range(0xC0, 0x250):  # Latin-1 Supplement .. Latin Extended-B
        base = "".join(ch for ch in unicodedata.normalize("NFD", chr(code)) if unicodedata.category(ch) != "Mn")
        if base != chr(code) and base.isascii():
            table[code] = base
    return table


_ACCENT_TABLE = _build_accent_table()
_RE_COMBINING = re.compile(r"[\u0300-\u036f]")


def strip_accents(text: str) -> str:
    """Remove diacritics (``Ñandú`` -> ``Nandu``). Fast path for ASCII and Latin text."""
    if text.isascii():
        return text
    return _RE_COMBINING.sub("", text.translate(_ACCENT_TABLE))


def _to_text(value: Any) -> Optional[str]:
    """Coerce an Excel cell into ``str`` (``12.0`` -> ``"12"``); ``None``/NaN -> ``None``."""
    if value is None:
        return None
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    return str(value)


def raw_text(value: Any) -> Optional[str]:
    """Untouched textual copy of a cell for auditing (``None`` when blank)."""
    text = _to_text(value)
    return text if text is not None and text.strip() else None


_MAX_FILLER_LEN = 20  # longer strings can never equal a placeholder / generic filler


def _is_placeholder(text: str) -> bool:
    if len(text) > _MAX_FILLER_LEN:
        return False
    return strip_accents(text).lower().strip(" .") in PLACEHOLDERS or text.strip().lower() in PLACEHOLDERS


def _has_alnum(text: str) -> bool:
    return any(ch.isalnum() for ch in text)


def _fix_mojibake(text: str) -> str:
    if not _RE_MOJIBAKE.search(text):
        return text
    for codec in ("cp1252", "latin-1"):
        try:
            fixed = text.encode(codec).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        return fixed
    return text


def _basic_clean(value: Any) -> Optional[str]:
    """Encoding-level cleanup shared by every text field. Returns ``None`` for empty input."""
    text = _to_text(value)
    if text is None:
        return None
    text = _fix_mojibake(text)
    text = _RE_EXCEL_ESCAPE.sub(" ", text)
    if _RE_HTML_ENTITY.search(text):
        text = html.unescape(text)
    text = unicodedata.normalize("NFC", text)
    text = _RE_ODD_SPACES.sub(" ", text)
    text = _RE_WS.sub(" ", text)  # tabs, CR/LF, vertical tab... -> single space
    text = _RE_JUNK.sub("", text)
    text = _RE_WS.sub(" ", text).strip()
    return text or None


def _clean_inline(value: Any) -> Optional[str]:
    """Light cleanup (no punctuation rewriting) used by names, labels and geography."""
    text = _basic_clean(value)
    if text is None or not _has_alnum(text) or _is_placeholder(text):
        return None
    return text


# ----------------------------------------------------------------------------- casing
_STREET_WORDS = frozenset(
    {"calle", "avenida", "av", "vereda", "manzana", "torre", "bloque", "edificio", "edif", "sector",
     "casa", "local", "piso", "apto", "apartamento", "transversal", "callejon", "carrera", "etapa", "zona"}
)
_RE_PREV_WORD = re.compile(rf"({_LETTER}+)\W*$")


def _is_street_letter(text: str, start: int) -> bool:
    """``calle A`` / ``... torre A`` is a label, not the preposition ``a``."""
    after = text[start + 1:]
    if not after.strip():
        return True
    match = _RE_PREV_WORD.search(text[:start])
    return bool(match) and strip_accents(match.group(1).lower()) in _STREET_WORDS


def title_case_es(text: str, small_words: Iterable[str], preserve_acronyms: bool = False) -> str:
    """Title-case Spanish text keeping connectors lower-case and ``43A``-style tokens upper."""
    small = frozenset(small_words)
    mixed_case = not (text.isupper() or text.islower())

    def repl(match: re.Match) -> str:
        word, start = match.group(0), match.start()
        low = word.lower()
        if word.upper() in KNOWN_ACRONYMS:
            return word.upper()
        previous = text[start - 1] if start else ""
        if previous.isdigit() and len(word) == 1:
            return word.upper()
        is_first = not re.search(_LETTER, text[:start])
        if low == "a" and not is_first and _is_street_letter(text, start):
            return "A"
        if not is_first and low in small:
            return low
        if preserve_acronyms and mixed_case and word.isupper() and 2 <= len(word) <= MAX_PRESERVED_ACRONYM:
            return word
        return low.capitalize()

    return re.sub(rf"{_LETTER}+", repl, text)


# ------------------------------------------------------------------------ identifiers
def normalize_code(value: Any) -> Optional[str]:
    """``' st - 9984035 '`` -> ``'ST-9984035'`` (upper-case, no whitespace, ASCII hyphen)."""
    text = _clean_inline(value)
    if text is None:
        return None
    text = text.translate(_TYPO_TABLE)
    return _RE_WS.sub("", text).upper() or None


_RE_CEDULA_LABEL = re.compile(r"^(?:C\.?\s*I\.?|C[ÉE]DULA|RIF)(?=[\s:.\-\dVEJGPC]|$)")
_RE_CEDULA = re.compile(r"^([VEJGPC]?)(\d+)$")
_RE_DOUBLE_PREFIX = re.compile(r"^([VEJGPC])\1+(?=\d)")


def normalize_cedula(value: Any) -> Optional[str]:
    """Canonical ``<LETTER>-<number>`` (``V04549082`` -> ``V-4549082``) or ``None`` if invalid.

    A missing prefix is assumed to be ``V``. Leading zeros are dropped so both spellings of the
    same document collapse into one applicant.
    """
    text = _clean_inline(value)
    if text is None:
        return None
    text = _RE_CEDULA_LABEL.sub("", text.upper().strip())
    text = re.sub(r"[^A-Z0-9]", "", text)
    text = _RE_DOUBLE_PREFIX.sub(r"\1", text)
    match = _RE_CEDULA.match(text)
    if not match:
        return None
    prefix, digits = match.group(1) or "V", match.group(2).lstrip("0")
    if not (CEDULA_MIN_DIGITS <= len(digits) <= CEDULA_MAX_DIGITS):
        return None
    return f"{prefix}-{digits}"


def normalize_name(value: Any) -> Optional[str]:
    """Collapse spaces, drop stray symbols/digits and Title-Case keeping accents and ``ñ``."""
    text = _clean_inline(value)
    if text is None:
        return None
    text = re.sub(r"[\d_]", " ", re.sub(r"[^\w\s'’.\-]", " ", text)).replace("’", "'")
    text = re.sub(r"\s[.\-']+(?=\s|$)", " ", text)  # stray standalone dots/hyphens
    text = _RE_WS.sub(" ", text).strip(" .-'")
    if not text or not _has_alnum(text):
        return None
    return title_case_es(text, NAME_PARTICLES)


# --------------------------------------------------------------------------- phones
_RE_SCI = re.compile(r"^\d+(?:\.\d+)?[eE][+-]?\d+$")
_RE_FLOAT_ZERO = re.compile(r"^\d+\.0+$")
_RE_PHONE_SPLIT = re.compile(r"[/;,|\n]|\s+[yo]\s+")
_RE_VE_PHONE = re.compile(r"^58[24]\d{9}$")


def _phone_pieces(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return []
        try:
            number = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
        except InvalidOperation:
            return [str(value)]
        return [str(int(number))] if number == number.to_integral_value() else [str(value)]
    text = _basic_clean(value)
    if not text:
        return []
    if _RE_SCI.match(text):
        try:
            return [str(int(Decimal(text)))]
        except InvalidOperation:
            return [text]
    if _RE_FLOAT_ZERO.match(text):
        return [text.split(".")[0]]
    return [piece.strip() for piece in _RE_PHONE_SPLIT.split(text) if piece.strip()]


def _normalize_ve_phone(digits: str) -> Optional[str]:
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("580") and len(digits) == 13:
        digits = "58" + digits[3:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = "58" + digits[1:]
    elif len(digits) == 10 and digits[0] in "24":
        digits = "58" + digits
    if not _RE_VE_PHONE.match(digits) or len(set(digits[2:])) == 1:
        return None
    return digits


def extract_phones(value: Any) -> tuple[list[str], list[str]]:
    """Return ``(valid, invalid)`` phone numbers found in one cell.

    Valid numbers are Venezuelan, digits-only, with country code (``584124455564``). Handles
    ``float``/``int`` cells, ``'584124455564.0'``, scientific notation, punctuation and
    several numbers separated by ``/ ; , |``. Invalid pieces are returned verbatim for auditing.
    """
    valid: list[str] = []
    invalid: list[str] = []
    for piece in _phone_pieces(value):
        normalized = _normalize_ve_phone(re.sub(r"\D", "", piece))
        if normalized is None:
            invalid.append(piece)
        elif normalized not in valid:
            valid.append(normalized)
    return valid, invalid


def phone_local_format(number: str) -> str:
    """``584124455564`` -> ``0412-4455564`` (human readable)."""
    return f"0{number[2:5]}-{number[5:]}" if _RE_VE_PHONE.match(number) else number


# ---------------------------------------------------------------------------- dates
_EXCEL_EPOCH = datetime(1899, 12, 30)
_MAX_SERIAL = 2958465  # 9999-12-31
_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%Y/%m/%d",
    "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
    "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y",
    "%d.%m.%Y %H:%M:%S", "%d.%m.%Y",
    "%d/%m/%y %H:%M:%S", "%d/%m/%y %H:%M", "%d/%m/%y",
    "%Y%m%d",
)
_DATE_OUT = "%Y-%m-%d %H:%M:%S"


def _from_serial(serial: float) -> Optional[datetime]:
    if not 1 <= serial <= _MAX_SERIAL:
        return None
    return _EXCEL_EPOCH + timedelta(seconds=round(serial * 86400))


def parse_excel_date(value: Any) -> Optional[str]:
    """Excel serials, ``datetime`` objects and text dates (``dd/mm/yyyy`` first) -> ISO-8601."""
    result: Optional[datetime] = None
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, date):
        result = datetime.combine(value, time())
    elif isinstance(value, (int, float, Decimal)):
        result = None if isinstance(value, float) and not math.isfinite(value) else _from_serial(float(value))
    else:
        text = _basic_clean(value)
        if not text:
            return None
        if re.fullmatch(r"\d{1,6}(?:\.\d+)?", text):
            result = _from_serial(float(text))
        else:
            for fmt in _DATE_FORMATS:
                try:
                    result = datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue
            if result is None:
                try:
                    result = datetime.fromisoformat(text).replace(tzinfo=None)
                except ValueError:
                    result = None
    if result is None or not 1900 <= result.year <= 2100:
        return None
    return result.strftime(_DATE_OUT)


# ----------------------------------------------------------------------------- labels
def normalize_upper(value: Any) -> Optional[str]:
    """Status/category labels: trimmed, single-spaced, upper-case."""
    text = _clean_inline(value)
    return text.upper() if text else None


def _is_generic_geo(text: str) -> bool:
    return len(text) <= _MAX_FILLER_LEN and strip_accents(text).lower() in GENERIC_GEO


def normalize_geo(value: Any) -> Optional[str]:
    """Estado/municipio/parroquia/comunidad/sector: Title-Case, generic fillers become ``None``."""
    text = _clean_inline(value)
    if text is None or _is_generic_geo(text):
        return None
    return title_case_es(clean_free_text(text) or text, ADDRESS_SMALL_WORDS, preserve_acronyms=True)


def normalize_address(value: Any) -> Optional[str]:
    """``DIRECCION``: punctuation fixed; short addresses Title-Cased, narratives keep their casing."""
    text = clean_free_text(value)
    if text is None or _is_generic_geo(text):
        return None
    if len(text) <= ADDRESS_TITLE_MAX_LEN:
        return title_case_es(text, ADDRESS_SMALL_WORDS, preserve_acronyms=True)
    return text


# --------------------------------------------------------------------------- free text
def _fix_punctuation(segment: str) -> str:
    segment = _RE_DOT_RUN_BEFORE_WORD.sub(". ", segment)  # "1...tiras" -> "1. tiras"
    segment = _RE_SPACE_BEFORE_PUNCT.sub(r"\1", segment)
    segment = _RE_REPEAT_PUNCT.sub(r"\1", segment)  # after the line above: ", ," -> ",,"-> ","
    segment = _RE_EXCL_THEN_DOT.sub(r"\1", segment)
    segment = _RE_SYMBOL_RUN.sub(" ", segment)
    segment = _RE_SPACE_AFTER_OPEN.sub(r"\1", segment)
    segment = _RE_SPACE_AFTER_COMMA.sub(r"\1 ", segment)
    segment = _RE_SPACE_AFTER_EXCL.sub(r"\1 ", segment)
    segment = _RE_SPACE_AFTER_DOT.sub(". ", segment)
    return segment


def clean_free_text(value: Any) -> Optional[str]:
    """Readable, model-friendly text that keeps accents, ``ñ``, numbers and wording intact.

    Removes control/zero-width characters, Excel escapes (``_x000D_``), HTML entities and
    mojibake; normalizes to NFC; collapses whitespace and runs of symbols (``...``, ``!!!``,
    ``????``, ``-----``); and repairs spacing around punctuation. URLs and e-mails are left
    untouched. The original casing is preserved.
    """
    text = _basic_clean(value)
    if text is None:
        return None
    text = text.translate(_TYPO_TABLE)
    parts = _RE_PROTECTED.split(text)  # odd indexes are URLs / e-mails
    text = "".join(part if i % 2 else _fix_punctuation(part) for i, part in enumerate(parts))
    text = _RE_WS.sub(" ", text)
    text = _RE_EDGE_TRAIL.sub("", _RE_EDGE_LEAD.sub("", text)).strip()
    if not text or not _has_alnum(text) or _is_placeholder(text):
        return None
    return text


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", strip_accents(text).lower()).strip()


def build_model_text(asunto: Optional[str], descripcion: Optional[str]) -> Optional[str]:
    """Single labelled block consumed by the downstream LLM.

    ``Asunto`` is dropped when it adds nothing (equal to, or contained in, the description).
    """
    if asunto and descripcion:
        folded_a, folded_d = _fold(asunto), _fold(descripcion)
        if folded_a and folded_a in folded_d:
            asunto = None
        elif folded_d and folded_d in folded_a:
            descripcion = None
    lines = []
    if asunto:
        lines.append(f"Asunto: {asunto}")
    if descripcion:
        lines.append(f"Descripción: {descripcion}")
    return "\n".join(lines) or None


def build_location_text(
    direccion: Optional[str],
    parroquia: Optional[str],
    municipio: Optional[str],
    estado: Optional[str],
) -> Optional[str]:
    """One readable line, most specific first: ``Calle X, Parroquia P, Municipio M, Estado E``."""
    seen: set[str] = set()
    parts: list[str] = []
    for label, value in (
        ("", direccion), ("Parroquia ", parroquia), ("Municipio ", municipio), ("Estado ", estado),
    ):
        if not value:
            continue
        key = _fold(value)
        if key in seen:
            continue
        seen.add(key)
        parts.append(f"{label}{value}")
    return ", ".join(parts) or None
