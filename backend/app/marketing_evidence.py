"""Uploads have no field-level approval process. Marketing uses the product catalog only."""


def approved_rows(model: str) -> list[dict]:
    return []


def evidence(rows: list[dict], model: str, language: str) -> dict:
    return {}
