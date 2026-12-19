"""Technical PT-BR/EN/IT phonetic normalization for MMS-300M alignment."""

from __future__ import annotations

import re
import unicodedata

_PT_DIGITS = (
    "zero",
    "um",
    "dois",
    "tres",
    "quatro",
    "cinco",
    "seis",
    "sete",
    "oito",
    "nove",
    "dez",
    "onze",
    "doze",
    "treze",
    "quatorze",
    "quinze",
    "dezesseis",
    "dezessete",
    "dezoito",
    "dezenove",
)
_PT_TENS = {
    2: "vinte",
    3: "trinta",
    4: "quarenta",
    5: "cinquenta",
    6: "sessenta",
    7: "setenta",
    8: "oitenta",
    9: "noventa",
}
_PT_HUNDREDS = {
    1: "cento",
    2: "duzentos",
    3: "trezentos",
    4: "quatrocentos",
    5: "quinhentos",
    6: "seiscentos",
    7: "setecentos",
    8: "oitocentos",
    9: "novecentos",
}

_EN_DIGITS = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_EN_TENS = {
    2: "twenty",
    3: "thirty",
    4: "forty",
    5: "fifty",
    6: "sixty",
    7: "seventy",
    8: "eighty",
    9: "ninety",
}

_IT_DIGITS = (
    "zero",
    "uno",
    "due",
    "tre",
    "quattro",
    "cinque",
    "sei",
    "sette",
    "otto",
    "nove",
    "dieci",
    "undici",
    "dodici",
    "tredici",
    "quattordici",
    "quindici",
    "sedici",
    "diciassette",
    "diciotto",
    "diciannove",
)
_IT_TENS = {
    2: "venti",
    3: "trenta",
    4: "quaranta",
    5: "cinquanta",
    6: "sessanta",
    7: "settanta",
    8: "ottanta",
    9: "novanta",
}

_LETTER_NAMES_PT = {
    "a": "a",
    "b": "be",
    "c": "ce",
    "d": "de",
    "e": "e",
    "f": "efe",
    "g": "ge",
    "h": "aga",
    "i": "i",
    "j": "jota",
    "k": "ca",
    "l": "ele",
    "m": "eme",
    "n": "ene",
    "o": "o",
    "p": "pe",
    "q": "que",
    "r": "erre",
    "s": "esse",
    "t": "te",
    "u": "u",
    "v": "ve",
    "w": "dabliu",
    "x": "xis",
    "y": "ipsilon",
    "z": "ze",
}
_ACRONYMS = {
    "MCP": "eme ce pe",
    "API": "a pe i",
    "LLM": "ele ele eme",
    "OBS": "o be esse",
    "SQL": "esse que ele",
    "CPU": "ce pe u",
    "GPU": "ge pe u",
    "CLI": "ce ele i",
    "SDK": "esse de ca",
    "FPS": "efe pe esse",
    "CSV": "ce esse ve",
    "PDF": "pe de efe",
    "HTML": "aga te eme ele",
    "CSS": "ce esse esse",
    "IA": "i a",
    "AI": "ei ai",
    "URL": "u erre ele",
    "VRAM": "ve ram",
    "JSON": "djeison",
    "CUDA": "cuda",
    "NLE": "ene ele e",
    "XML": "xis eme ele",
    "MP4": "eme pe quatro",
    "WAV": "dabliu a ve",
}

_AMOUNT_PATTERN = (
    r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d+|\d+\.\d+|\d+)"
)
_MONEY_BRL_RE = re.compile(rf"R\$\s*({_AMOUNT_PATTERN})", re.IGNORECASE)
_MONEY_EUR_RE = re.compile(rf"€\s*({_AMOUNT_PATTERN})")
_MONEY_USD_RE = re.compile(rf"\$\s*({_AMOUNT_PATTERN})")
_PERCENT_RE = re.compile(rf"({_AMOUNT_PATTERN})\s*%")
_VERSION_RE = re.compile(r"\b[vV](\d+(?:\.\d+)+)\b")
_THOUSANDS_RE = re.compile(r"\b\d{1,3}(?:\.\d{3})+\b")
_COMMA_DECIMAL_RE = re.compile(r"(?<![\w.,])(\d+),(\d+)(?![\w.,])")
_DECIMAL_RE = re.compile(r"(?<![\w.])(\d+\.\d+)(?![\w.])")
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,}[0-9]*\b")
_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ]+(?:'[A-Za-zÀ-ÿ]+)*|[0-9]+")
_PERCENT_LABELS = {
    "pt": "por cento",
    "en": "percent",
    "it": "per cento",
}
_CURRENCY_LABELS = {
    "brl": {"pt": "reais", "en": "reais", "it": "reais"},
    "eur": {"pt": "euros", "en": "euros", "it": "euro"},
    "usd": {"pt": "dolares", "en": "dollars", "it": "dollari"},
}


def _below_1000_pt(value: int) -> str:
    if value < 20:
        return _PT_DIGITS[value]
    if value < 100:
        ten, unit = divmod(value, 10)
        if unit == 0:
            return _PT_TENS[ten]
        return f"{_PT_TENS[ten]} e {_PT_DIGITS[unit]}"
    hundred, remainder = divmod(value, 100)
    if hundred == 1:
        if remainder == 0:
            return "cem"
        return f"cento e {_below_1000_pt(remainder)}"
    prefix = _PT_HUNDREDS[hundred]
    if remainder == 0:
        return prefix
    return f"{prefix} e {_below_1000_pt(remainder)}"


def _number_pt(value: int) -> str:
    if value < 1000:
        return _below_1000_pt(value)
    thousands, remainder = divmod(value, 1000)
    prefix = "mil" if thousands == 1 else f"{_below_1000_pt(thousands)} mil"
    if remainder == 0:
        return prefix
    separator = " e " if remainder < 100 or remainder % 100 == 0 else " "
    return f"{prefix}{separator}{_below_1000_pt(remainder)}"


def _below_1000_en(value: int) -> str:
    if value < 20:
        return _EN_DIGITS[value]
    if value < 100:
        ten, unit = divmod(value, 10)
        if unit == 0:
            return _EN_TENS[ten]
        return f"{_EN_TENS[ten]} {_EN_DIGITS[unit]}"
    hundred, remainder = divmod(value, 100)
    prefix = f"{_EN_DIGITS[hundred]} hundred"
    if remainder == 0:
        return prefix
    return f"{prefix} {_below_1000_en(remainder)}"


def _number_en(value: int) -> str:
    if value < 1000:
        return _below_1000_en(value)
    thousands, remainder = divmod(value, 1000)
    prefix = (
        "one thousand"
        if thousands == 1
        else f"{_below_1000_en(thousands)} thousand"
    )
    if remainder == 0:
        return prefix
    return f"{prefix} {_below_1000_en(remainder)}"


def _below_1000_it(value: int) -> str:
    if value < 20:
        return _IT_DIGITS[value]
    if value < 100:
        ten, unit = divmod(value, 10)
        prefix = _IT_TENS[ten]
        if unit == 0:
            return prefix
        if unit in (1, 8):
            prefix = prefix[:-1]
        return prefix + _IT_DIGITS[unit]
    hundred, remainder = divmod(value, 100)
    prefix = "cento" if hundred == 1 else _IT_DIGITS[hundred] + "cento"
    if remainder == 0:
        return prefix
    return prefix + _below_1000_it(remainder)


def _number_it(value: int) -> str:
    if value < 1000:
        return _below_1000_it(value)
    thousands, remainder = divmod(value, 1000)
    prefix = "mille" if thousands == 1 else f"{_below_1000_it(thousands)}mila"
    if remainder == 0:
        return prefix
    return prefix + _below_1000_it(remainder)


def _language_code(language: str) -> str:
    code = (language or "pt").strip().lower()[:2]
    return code if code in {"pt", "en", "it"} else "pt"


def _number_words(value: int, language: str) -> str:
    code = _language_code(language)
    if code == "en":
        return _number_en(value)
    if code == "it":
        return _number_it(value)
    return _number_pt(value)


def _single_digit_word(digit: str, language: str) -> str:
    return _number_words(int(digit), language)


def _integer_words(raw: str, language: str) -> str:
    code = _language_code(language)
    digits = raw.strip() or "0"
    if len(digits) > 4 or int(digits) > 9999:
        return " ".join(_single_digit_word(character, code) for character in digits)
    return _number_words(int(digits), code)


def _decimal_parts_words(
    whole_raw: str,
    fraction_raw: str,
    language: str,
    *,
    comma: bool = False,
) -> str:
    code = _language_code(language)
    whole_words = _integer_words(whole_raw, code)
    fraction_words = " ".join(
        _single_digit_word(character, code) for character in fraction_raw
    )
    if code == "en":
        separator = "point"
    elif comma:
        separator = "virgula"
    else:
        separator = "ponto" if code == "pt" else "punto"
    return f"{whole_words} {separator} {fraction_words}"


def _decimal_words(raw: str, language: str) -> str:
    whole, fraction = raw.split(".", 1)
    return _decimal_parts_words(whole, fraction, language)


def _amount_words(raw: str, language: str) -> str:
    code = _language_code(language)
    text = raw.strip()
    if "," in text:
        whole_raw, fraction = text.split(",", 1)
        if code in {"pt", "it"} and re.fullmatch(
            r"\d{1,3}(?:\.\d{3})+", whole_raw
        ):
            whole_raw = whole_raw.replace(".", "")
        return _decimal_parts_words(whole_raw, fraction, code, comma=True)
    if code in {"pt", "it"} and re.fullmatch(
        r"\d{1,3}(?:\.\d{3})+", text
    ):
        return _integer_words(text.replace(".", ""), code)
    if "." in text:
        whole_raw, fraction = text.split(".", 1)
        return _decimal_parts_words(whole_raw, fraction, code)
    return _integer_words(text, code)


def _replace_currency(text: str, language: str) -> str:
    code = _language_code(language)
    replacements = (
        (_MONEY_BRL_RE, "brl"),
        (_MONEY_EUR_RE, "eur"),
        (_MONEY_USD_RE, "usd"),
    )
    for pattern, kind in replacements:
        label = _CURRENCY_LABELS[kind][code]

        def replace(match: re.Match[str], suffix: str = label) -> str:
            return f"{_amount_words(match.group(1), code)} {suffix}"

        text = pattern.sub(replace, text)
    return text


def _replace_acronyms(text: str, language: str) -> str:
    if _language_code(language) != "pt":
        return text

    def expand(match: re.Match[str]) -> str:
        token = match.group(0)
        mapped = _ACRONYMS.get(token)
        if mapped is not None:
            return mapped
        parts: list[str] = []
        for character in token:
            if character.isdigit():
                parts.append(_single_digit_word(character, "pt"))
            else:
                parts.append(
                    _LETTER_NAMES_PT.get(character.lower(), character.lower())
                )
        return " ".join(parts)

    return _ACRONYM_RE.sub(expand, text)


def normalize_word_for_mms(text: str, language: str = "pt") -> str:
    """Normalize technical text into MMS_FA's lowercase ASCII phonetic words.

    Expands numbers (0..9999), decimal and thousand separators, versions,
    percentages, currencies and technical acronyms, folds diacritics and keeps
    only ``[a-z']`` words separated by single spaces. Pure punctuation returns
    an empty string.
    """
    code = _language_code(language)
    raw = str(text or "").replace("’", "'").replace("‘", "'")
    if not raw.strip():
        return ""

    raw = _replace_currency(raw, code)
    raw = _PERCENT_RE.sub(
        lambda match: (
            f"{_amount_words(match.group(1), code)} {_PERCENT_LABELS[code]}"
        ),
        raw,
    )
    raw = _VERSION_RE.sub(
        lambda match: f"ve {_decimal_words(match.group(1), code)}",
        raw,
    )
    if code in {"pt", "it"}:
        raw = _THOUSANDS_RE.sub(
            lambda match: match.group(0).replace(".", ""),
            raw,
        )
    raw = _COMMA_DECIMAL_RE.sub(
        lambda match: _decimal_parts_words(
            match.group(1),
            match.group(2),
            code,
            comma=True,
        ),
        raw,
    )
    raw = _DECIMAL_RE.sub(
        lambda match: _decimal_words(match.group(1), code),
        raw,
    )
    raw = _replace_acronyms(raw, code)

    words: list[str] = []
    for token in _TOKEN_RE.findall(raw):
        if token.isdigit():
            words.append(_integer_words(token, code))
            continue
        folded = unicodedata.normalize("NFKD", token.casefold())
        cleaned = "".join(
            character
            for character in folded
            if not unicodedata.combining(character)
        )
        cleaned = re.sub(r"[^a-z']+", "", cleaned)
        if cleaned:
            words.append(cleaned)
    return " ".join(" ".join(words).split())
