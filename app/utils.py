import json
import io
from datetime import datetime
from pathlib import Path
import pandas as pd

HISTORY_FILE = Path(__file__).parent.parent / "data" / "history.json"


def save_history(history: list[dict]) -> None:
    HISTORY_FILE.parent.mkdir(exist_ok=True)
    serializable = []
    for entry in history:
        e = {k: v for k, v in entry.items() if k != "raw"}
        if hasattr(e.get("date"), "isoformat"):
            e["date"] = e["date"].isoformat()
        serializable.append(e)
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(serializable, f, ensure_ascii=False, indent=2, default=str)


def load_history() -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def build_dataframe(history: list[dict]) -> pd.DataFrame:
    rows = []
    for entry in history:
        base = {
            "Fichier": entry.get("filename", "—"),
            "Marchand": entry.get("merchant") or "—",
            "Date ticket": entry.get("date") or "—",
            "Sous-total": _to_float(entry.get("subtotal")),
            "Taxes": _to_float(entry.get("tax")),
            "Total (€)": _to_float(entry.get("total")),
            "Devise": entry.get("currency") or "—",
            "Analysé le": entry.get("analyzed_at", "—"),
        }
        rows.append(base)
    return pd.DataFrame(rows)


def build_items_dataframe(history: list[dict]) -> pd.DataFrame:
    rows = []
    for entry in history:
        for item in entry.get("items", []):
            rows.append({
                "Fichier": entry.get("filename", "—"),
                "Marchand": entry.get("merchant") or "—",
                "Description": item.get("description") or "—",
                "Quantité": _to_float(item.get("quantity")),
                "Prix unitaire": _to_float(item.get("unit_price")),
                "Prix total": _to_float(item.get("total_price")),
            })
    return pd.DataFrame(rows)


def to_excel(history: list[dict]) -> bytes:
    df_tickets = build_dataframe(history)
    df_items = build_items_dataframe(history)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_tickets.to_excel(writer, index=False, sheet_name="Tickets de casse")
        df_items.to_excel(writer, index=False, sheet_name="Lignes articles")
    return buffer.getvalue()


def to_csv(history: list[dict]) -> str:
    return build_dataframe(history).to_csv(index=False)


def save_history_json(history: list[dict], path: str) -> None:
    serializable = []
    for entry in history:
        e = {k: v for k, v in entry.items() if k != "raw"}
        # Convert date objects to string
        if hasattr(e.get("date"), "isoformat"):
            e["date"] = e["date"].isoformat()
        serializable.append(e)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(serializable, f, ensure_ascii=False, indent=2, default=str)


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def compute_stats(history: list[dict]) -> dict:
    totals = [_to_float(e["total"]) for e in history if e.get("total") is not None]
    totals = [v for v in totals if v is not None]
    items_count = sum(len(e.get("items", [])) for e in history)
    return {
        "nb_tickets": len(history),
        "total_montant": sum(totals) if totals else 0,
        "montant_moyen": sum(totals) / len(totals) if totals else 0,
        "montant_max": max(totals) if totals else 0,
        "montant_min": min(totals) if totals else 0,
        "nb_articles": items_count,
    }
