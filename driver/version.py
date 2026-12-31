# ATLAS - Приложение водителя: версия
VERSION = "1.0.1"


def older(version: str, than: str) -> bool:
    """Меньше ли версия: сравнение по числам, пустая - самая старая."""
    def parts(text: str) -> list[int]:
        return [int(part) for part in text.split(".") if part.isdigit()]

    return parts(version) < parts(than)
