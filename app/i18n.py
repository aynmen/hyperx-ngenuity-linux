"""Translations. English is the source text; locales/<code>.json maps it."""
import json
import os

DEFAULT = "en"
LANGUAGES = {"en": "English", "ar": "العربية", "es": "Español", "fr": "Français",
             "de": "Deutsch", "pt": "Português", "it": "Italiano", "ru": "Русский",
             "tr": "Türkçe", "hi": "हिन्दी", "id": "Bahasa Indonesia", "zh": "简体中文",
             "ja": "日本語", "ko": "한국어"}
_SETTINGS = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
                         "hyperx-linux", "settings.json")
_LOCALES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales")


def _load():
    try:
        code = os.environ.get("HYPERX_LANG")  # the setup window has no saved choice yet
        if not code:
            with open(_SETTINGS) as f:
                code = json.load(f).get("language")
        if code in LANGUAGES and code != DEFAULT:
            with open(os.path.join(_LOCALES, code + ".json")) as f:
                return code, json.load(f)
    except (OSError, ValueError, AttributeError):
        pass
    return DEFAULT, {}


_language, _texts = _load()


def language():
    return _language


def rtl():
    return _language == "ar"


def tr(text):
    return _texts.get(text, text)
