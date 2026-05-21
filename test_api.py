from pathlib import Path
from app.azure_receipt_client import analyze_receipt

receipt_path = Path("sample_receipts/ticket_test.jpg")

if not receipt_path.exists():
    raise FileNotFoundError(
        "Ajoute une image de ticket dans sample_receipts/ticket_test.jpg"
    )

file_bytes = receipt_path.read_bytes()

result = analyze_receipt(file_bytes)

print("Analyse réussie.")
print("Clés principales du résultat :")
print(result.keys())

print("\nDocuments détectés :")
print(result.get("documents", []))
