import os
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential
from dotenv import load_dotenv

load_dotenv()

ENDPOINT = os.getenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
KEY = os.getenv("AZURE_DOCUMENT_INTELLIGENCE_KEY")
MODEL_ID = os.getenv("AZURE_DOCUMENT_INTELLIGENCE_MODEL_ID", "prebuilt-receipt")


def get_client() -> DocumentIntelligenceClient:
    return DocumentIntelligenceClient(
        endpoint=ENDPOINT,
        credential=AzureKeyCredential(KEY),
    )


def analyze_receipt(file_bytes: bytes) -> dict:
    client = get_client()
    poller = client.begin_analyze_document(
        model_id=MODEL_ID,
        body=file_bytes,
        content_type="application/octet-stream",
    )
    result = poller.result()
    return _parse_result(result)


def _parse_result(result) -> dict:
    parsed = {
        "raw": result,
        "documents": [],
        "items": [],
        "merchant": None,
        "date": None,
        "total": None,
        "subtotal": None,
        "tax": None,
        "currency": None,
    }

    if not result.documents:
        return parsed

    for doc in result.documents:
        fields = doc.fields or {}

        parsed["merchant"] = _get_field_value(fields, "MerchantName")
        parsed["date"] = _get_field_value(fields, "TransactionDate")
        parsed["total"] = _get_field_value(fields, "Total")
        parsed["subtotal"] = _get_field_value(fields, "Subtotal")
        parsed["tax"] = _get_field_value(fields, "TotalTax")
        parsed["currency"] = _get_field_value(fields, "CurrencyCode")

        items_field = fields.get("Items")
        if items_field and hasattr(items_field, "value_array") and items_field.value_array:
            for item in items_field.value_array:
                item_fields = item.value_object or {}
                parsed["items"].append({
                    "description": _get_field_value(item_fields, "Description"),
                    "quantity": _get_field_value(item_fields, "Quantity"),
                    "unit_price": _get_field_value(item_fields, "UnitPrice"),
                    "total_price": _get_field_value(item_fields, "TotalPrice"),
                })

        parsed["documents"].append({
            "doc_type": doc.doc_type,
            "confidence": doc.confidence,
        })

    # Fallback : si Azure n'a pas détecté le Total, on le calcule depuis les articles
    if parsed["total"] is None and parsed["items"]:
        item_totals = []
        for item in parsed["items"]:
            v = item.get("total_price")
            if v is not None:
                try:
                    item_totals.append(float(v))
                except (TypeError, ValueError):
                    pass
        if item_totals:
            parsed["total"] = round(sum(item_totals), 2)
            parsed["total_source"] = "calculé depuis les articles"
        else:
            parsed["total_source"] = "non détecté"
    else:
        parsed["total_source"] = "Azure"

    return parsed


def _get_field_value(fields: dict, key: str):
    field = fields.get(key)
    if field is None:
        return None
    # number avant string : évite de récupérer "45.80" (str) au lieu de 45.80 (float)
    if hasattr(field, "value_number") and field.value_number is not None:
        return field.value_number
    if hasattr(field, "value_date") and field.value_date is not None:
        return field.value_date
    if hasattr(field, "value_string") and field.value_string is not None:
        return field.value_string
    if hasattr(field, "content") and field.content is not None:
        return field.content
    return None
