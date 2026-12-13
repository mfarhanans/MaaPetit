"""Translated text for the agent's run log (the GUI log panel and ``debug/messages``).

The GUI already exports its interface language to every agent process as
``PI_CLIENT_LANGUAGE`` (ProjectInterface v2: ``zh_cn``, ``zh_tw``, ``en_us``,
``ja_jp``, ``ko_kr``), see ``client/src/utils/piEnv.ts``. ``tr`` reads it, so the agent
needs no extra channel. Mirroring ``interface.json``, ``zh_*`` selects the Chinese
catalog and every other language the English one.

Some agent processes start without the variable (the ``start_game`` pretask, older
clients, direct runs). Then the language the GUI saved in ``config/mxu-MaaPetit.json``
(``settings.language``, e.g. ``en-US``) is used. Only when that is missing or unreadable
too is the Chinese catalog used, so behaviour stays as it was before translation.

Catalogs are ``resource/i18n/agent.<lang>.json``: flat ``key -> text`` maps, separate
from the GUI dictionaries because they are never shown by the front end. Texts use
``str.format`` placeholders. Keys are stable and namespaced (``fishing.cast.start``);
keep both catalogs in step (``tests/test_agent_i18n.py`` enforces it).

Only text meant for people belongs here. Strings matched against game text (OCR
keywords and expected labels) must stay in the language of the game client.
"""
from __future__ import annotations

from functools import cache
import json
import os

from maapetit.paths import app_root

ENV_VAR = "PI_CLIENT_LANGUAGE"
DEFAULT_LANGUAGE = "zh_cn"
ENGLISH = "en_us"
CONFIG_FILE = ("config", "mxu-MaaPetit.json")


@cache
def config_language() -> str:
    """Return the GUI language saved in the client config (``settings.language``), or ``""``.

    Read once per process and never raises: a missing, unreadable or malformed config
    yields ``""``. Nothing else is taken from the file.
    """
    try:
        data = json.loads(app_root().joinpath(*CONFIG_FILE).read_text(encoding="utf-8-sig"))
        value = data["settings"]["language"]
    except (OSError, ValueError, LookupError, TypeError):
        return ""
    return value.strip() if isinstance(value, str) else ""


def current_language() -> str:
    """Return the catalog language for this process: ``zh_cn`` or ``en_us``.

    ``PI_CLIENT_LANGUAGE`` wins; when it is missing or empty the saved GUI language is used.
    """
    raw = os.environ.get(ENV_VAR, "").strip() or config_language()
    raw = raw.lower().replace("-", "_")
    if not raw or raw.startswith("zh"):
        return DEFAULT_LANGUAGE
    return ENGLISH


@cache
def load_catalog(language: str) -> dict[str, str]:
    """Load and cache one catalog; a missing or unreadable file yields an empty one."""
    path = app_root() / "resource" / "i18n" / f"agent.{language}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def tr(key: str, /, **params: object) -> str:
    """Return the log text for ``key`` in the current language, formatted with ``params``.

    Falls back to the Chinese text, then to the key itself. It never raises: a template
    that does not match ``params`` is returned unformatted rather than losing the log line.
    """
    text = load_catalog(current_language()).get(key)
    if text is None:
        text = load_catalog(DEFAULT_LANGUAGE).get(key)
    if text is None:
        return key
    if not params:
        return text
    try:
        return text.format(**params)
    except (KeyError, IndexError, ValueError):
        return text
