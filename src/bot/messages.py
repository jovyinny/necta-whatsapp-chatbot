"""Native messages, kept inside WhatsApp's limits. The web widget draws the same ones."""

BODY = 1024
TITLE = 20
ROW_TITLE = 24
ROW_NOTE = 72
MAX_BUTTONS = 3
MAX_ROWS = 10


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def clean(text: str) -> str:
    """Sarufi fills in {{...}}, so text from outside must not carry any."""
    return text.replace("{{", "").replace("}}", "").replace("${", "")


def buttons(body: str, *choices: tuple[str, str]) -> dict:
    return {
        "type": "buttons",
        "body": clip(clean(body), BODY),
        "buttons": [
            {"id": id, "title": clip(title, TITLE)}
            for id, title in choices[:MAX_BUTTONS]
        ],
    }


def rows(body: str, button: str, choices: list[tuple[str, str, str]]) -> dict:
    return {
        "type": "list",
        "body": clip(clean(body), BODY),
        "button_text": clip(button, TITLE),
        "items": [
            {
                "id": id,
                "title": clip(clean(title), ROW_TITLE),
                **({"description": clip(clean(note), ROW_NOTE)} if note else {}),
            }
            for id, title, note in choices[:MAX_ROWS]
        ],
    }
