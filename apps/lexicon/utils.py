import unicodedata

# Letters that don't decompose into base letter + accent, mapped to a keyboard-friendly form.
_TRANSLIT = str.maketrans({
    "ɓ": "b", "ɗ": "d", "ƙ": "k", "ƴ": "y",   # Hausa
    "ɛ": "e", "ɔ": "o", "ŋ": "n",             # Akan/Ewe/etc.
    "ı": "i",
})


def normalize_nfc(text: str) -> str:
    """Canonical form for storage, so identical-looking strings are byte-identical."""
    return unicodedata.normalize("NFC", text.strip())


def strip_diacritics(text: str) -> str:
    """'ọ̀rẹ́' -> 'ore'. Used for search and lenient answer checking."""
    nfd = unicodedata.normalize("NFD", text.lower())
    no_marks = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return no_marks.translate(_TRANSLIT).strip()
