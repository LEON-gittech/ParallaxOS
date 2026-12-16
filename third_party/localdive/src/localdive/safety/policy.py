import re
from dataclasses import dataclass
from typing import Any

_RISK_WORDS = (
    "send",
    "submit",
    "post",
    "delete",
    "discard",
    "remove",
    "erase",
    "empty trash",
    "pay",
    "purchase",
    "buy",
    "transfer",
    "install",
    "uninstall",
    "publish",
    "order",
    "checkout",
)
_TERMINAL_WORDS = (
    "terminal",
    "iterm",
    "konsole",
    "xterm",
    "powershell",
    "alacritty",
    "wezterm",
    "command prompt",
)


@dataclass(frozen=True)
class PolicyDecision:
    risky: bool
    confirmation_required: bool
    reason: str = ""


def _contains_word(text: str, words: tuple[str, ...]) -> str | None:
    for word in words:
        if re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text, re.IGNORECASE):
            return word
    return None


def _valid_card_number(text: str) -> bool:
    for match in re.finditer(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)", text):
        digits = re.sub(r"\D", "", match.group(0))
        if not 13 <= len(digits) <= 19:
            continue
        total = 0
        parity = len(digits) % 2
        for index, digit in enumerate(digits):
            value = int(digit)
            if index % 2 == parity:
                value *= 2
                if value > 9:
                    value -= 9
            total += value
        if total % 10 == 0:
            return True
    return False


class SafetyPolicy:
    def __init__(self, *, yolo: bool = False, dry_run: bool = False) -> None:
        self.yolo = yolo
        self.dry_run = dry_run

    def evaluate(
        self,
        action: str,
        arguments: dict[str, Any],
        window_title: str = "",
    ) -> PolicyDecision:
        reason = self.risk_reason(action, arguments, window_title)
        return PolicyDecision(
            risky=reason is not None,
            confirmation_required=reason is not None and not self.yolo,
            reason=reason or "",
        )

    def risk_reason(
        self,
        action: str,
        arguments: dict[str, Any],
        window_title: str = "",
    ) -> str | None:
        text = " ".join(
            str(value)
            for value in (
                arguments.get("target", ""),
                arguments.get("from_target", ""),
                arguments.get("to_target", ""),
                arguments.get("text", ""),
                arguments.get("what", ""),
                window_title,
            )
        )
        word = _contains_word(text, _RISK_WORDS)
        if word is not None:
            return f"This action may {word} data or start an external transaction."

        if _contains_word(text, ("password", "passcode", "passphrase", "card number", "cvv")):
            return "This action involves authentication or payment credentials."
        if _valid_card_number(str(arguments.get("text", ""))):
            return "The typed text contains a payment card number."

        target_and_window = f"{arguments.get('target', '')} {window_title}"
        if action in {"type_text", "press_keys"} and _contains_word(
            target_and_window, _TERMINAL_WORDS
        ):
            return "Typing or pressing keys in a terminal can execute commands."
        if action == "type_text" and re.search(
            r"(?:^|\s)(?:sudo|rm\s+-[a-z]*r|mkfs|shutdown|reboot)(?:\s|$)",
            str(arguments.get("text", "")),
            re.IGNORECASE,
        ):
            return "The typed text contains a command with system-wide effects."

        keys = {str(key).lower() for key in arguments.get("keys", [])}
        if keys in (
            {"alt", "f4"},
            {"cmd", "q"},
            {"command", "q"},
            {"ctrl", "w"},
            {"mod", "q"},
        ):
            return "This shortcut can close work without saving it."
        if "close" in text.lower() and re.search(
            r"(?:unsaved|\*|modified|without saving)", text, re.IGNORECASE
        ):
            return "This action can close work without saving it."
        return None
