"""Overlay language: English, or Portuguese (Brazil) when Windows' display language is Portuguese.

Override with `language = "en"` or `"pt"` in config.toml, or the DESKREINS_LANG environment
variable. Only text the user reads on screen is translated; tool results stay English for the
model.
"""
from __future__ import annotations

import ctypes
import os
import sys

_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title.default": "AI is controlling this computer",
        "title.approval": "Your confirmation is needed",
        "title.waiting": "Waiting for your answer",
        "title.paused": "Paused: you took over",
        "title.stopped": "Stopped by you",
        "sub.acting": "acting",
        "sub.observing": "looking at the screen",
        "sub.thinking": "thinking about the next step",
        "sub.waiting": "waiting for you in chat",
        "sub.approval": "waiting for your answer",
        "sub.paused": "resumes by itself when you stop using the PC",
        "sub.stopped": "click Resume to continue",
        "sub.refused": "an action was refused",
        "label.preparing": "Preparing…",
        "label.step_plan": "Step {step} · {plan}",
        "notice.blocked": "blocked",
        "notice.timeout": "confirmation timed out — waiting for you",
        "btn.allow": "Allow",
        "btn.always": "Always",
        "btn.deny": "Deny",
        "btn.stop": "Stop",
        "btn.resume": "Resume",
        "hint.stop": "{hotkey} to stop",
        "prompt.password": "Allow the agent to type into a password field?",
        "prompt.consequential": ('Allow the agent to click "{what}"? '
                                 "This may send, pay, delete or publish something."),
    },
    "pt": {
        "title.default": "IA controlando este computador",
        "title.approval": "Precisa da sua confirmação",
        "title.waiting": "Aguardando sua resposta",
        "title.paused": "Pausado: você assumiu o controle",
        "title.stopped": "Parado por você",
        "sub.acting": "agindo",
        "sub.observing": "olhando a tela",
        "sub.thinking": "pensando no próximo passo",
        "sub.waiting": "aguardando você no chat",
        "sub.approval": "aguardando sua resposta",
        "sub.paused": "continua sozinho quando você parar de usar",
        "sub.stopped": "clique em Retomar para continuar",
        "sub.refused": "uma ação foi recusada",
        "label.preparing": "Preparando…",
        "label.step_plan": "Etapa {step} · {plan}",
        "notice.blocked": "bloqueado",
        "notice.timeout": "confirmação expirou — aguardando você",
        "btn.allow": "Permitir",
        "btn.always": "Sempre",
        "btn.deny": "Negar",
        "btn.stop": "Parar",
        "btn.resume": "Retomar",
        "hint.stop": "{hotkey} para parar",
        "prompt.password": "Permitir que o agente digite em um campo de senha?",
        "prompt.consequential": ('Permitir que o agente clique em "{what}"? '
                                 "Isso pode enviar, pagar, apagar ou publicar algo."),
    },
    "es": {
        "title.default": "IA controlando esta computadora",
        "title.approval": "Se necesita tu confirmación",
        "title.waiting": "Esperando tu respuesta",
        "title.paused": "En pausa: tomaste el control",
        "title.stopped": "Detenido por ti",
        "sub.acting": "actuando",
        "sub.observing": "mirando la pantalla",
        "sub.thinking": "pensando en el siguiente paso",
        "sub.waiting": "esperándote en el chat",
        "sub.approval": "esperando tu respuesta",
        "sub.paused": "continúa solo cuando dejes de usar la PC",
        "sub.stopped": "haz clic en Reanudar para continuar",
        "sub.refused": "una acción fue rechazada",
        "label.preparing": "Preparando…",
        "label.step_plan": "Paso {step} · {plan}",
        "notice.blocked": "bloqueado",
        "notice.timeout": "confirmación expirada — esperándote",
        "btn.allow": "Permitir",
        "btn.always": "Siempre",
        "btn.deny": "Denegar",
        "btn.stop": "Detener",
        "btn.resume": "Reanudar",
        "hint.stop": "{hotkey} para detener",
        "prompt.password": "¿Permitir que el agente escriba en un campo de contraseña?",
        "prompt.consequential": ('¿Permitir que el agente haga clic en "{what}"? '
                                 "Esto puede enviar, pagar, eliminar o publicar algo."),
    },
}
LANGUAGES = tuple(_STRINGS)
_LANG_SPANISH = 0x0A
_LANG_PORTUGUESE = 0x16  # PRIMARYLANGID of a Windows LANGID
_current: str | None = None


def detect() -> str:
    env = os.environ.get("DESKREINS_LANG", "").lower()[:2]
    if env in _STRINGS:
        return env
    if sys.platform == "win32":
        try:
            primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
            if primary == _LANG_PORTUGUESE:
                return "pt"
            if primary == _LANG_SPANISH:
                return "es"
        except (AttributeError, OSError):
            pass
    return "en"


def set_language(lang: str | None) -> str:
    """"auto"/None detects; unknown values fall back to English. Returns the language used."""
    global _current
    lang = (lang or "auto").lower()[:2]
    _current = detect() if lang in ("au", "") else (lang if lang in _STRINGS else "en")
    return _current


def t(key: str, **kw: str) -> str:
    if _current is None:
        set_language(None)
    text = _STRINGS[_current].get(key) or _STRINGS["en"][key]
    return text.format(**kw) if kw else text
