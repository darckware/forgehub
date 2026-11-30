"""Final signature for written WhatsApp messages authored by Maia."""
import re

SIGNATURE = "Maia | Personal Assistant\nby Marcelo Darck"
_LINE = re.compile(
    r"^(?:Maia\s*\|\s*Personal Assistant|by Marcelo Darck|"
    r"Maia\s*[,|]\s*assistente (?:virtual |pessoal )?do Marcelo(?: Darck)?)$",
    re.IGNORECASE,
)


def is_signature_line(line: str) -> bool:
    return bool(_LINE.fullmatch(line.strip().strip("*_` ").lstrip("🤖—–- ").strip()))


def sign_whatsapp(text: str) -> str:
    """Replace trailing signature variants. Preserve message text and suppress empty replies."""
    lines = text.strip().splitlines()
    while lines and (not lines[-1].strip() or is_signature_line(lines[-1])):
        lines.pop()
    body = "\n".join(lines)
    return f"{body}\n\n{SIGNATURE}" if body else ""
