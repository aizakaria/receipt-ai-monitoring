import threading
from prometheus_client import Counter, Histogram, Gauge, start_http_server, REGISTRY

METRICS_PORT = 8000

# ── Définition des métriques ─────────────────────────────────────────────────

def _register(metric_class, name, description, *args, **kwargs):
    """Crée une métrique ou récupère l'existante en cas de rechargement Streamlit."""
    try:
        return metric_class(name, description, *args, **kwargs)
    except ValueError:
        return REGISTRY._names_to_collectors.get(name) \
            or REGISTRY._names_to_collectors.get(f"{name}_total")


ANALYSIS_COUNTER = _register(
    Counter,
    "receipt_analysis_total",
    "Nombre total d'analyses de tickets",
    ["status"],          # labels : success | error
)

ANALYSIS_LATENCY = _register(
    Histogram,
    "receipt_analysis_latency_seconds",
    "Latence des appels Azure Document Intelligence (secondes)",
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0],
)

API_AVAILABILITY = _register(
    Gauge,
    "receipt_api_availability",
    "Disponibilité de l'API Azure (1 = disponible, 0 = indisponible)",
)

ANALYSIS_AMOUNT = _register(
    Histogram,
    "receipt_analysis_amount_euros",
    "Montants des tickets analysés (€)",
    buckets=[1, 5, 10, 20, 50, 100, 200, 500, 1000],
)

# ── Métriques métier par ticket ───────────────────────────────────────────────

TICKET_AMOUNT = _register(
    Gauge,
    "receipt_ticket_amount_euros",
    "Montant d'un ticket analysé (€)",
    ["filename", "merchant"],
)

TICKET_ITEMS = _register(
    Gauge,
    "receipt_ticket_items_count",
    "Nombre d'articles dans un ticket",
    ["filename", "merchant"],
)

TOTAL_AMOUNT_CUMUL = _register(
    Gauge,
    "receipt_total_amount_cumul_euros",
    "Montant cumulé de tous les tickets (€)",
)

TOTAL_TICKETS = _register(
    Gauge,
    "receipt_total_tickets_count",
    "Nombre total de tickets dans l'historique",
)

# Initialement on considère l'API disponible
API_AVAILABILITY.set(1)

# ── Démarrage du serveur HTTP de métriques ───────────────────────────────────

_server_started = False
_lock = threading.Lock()


def start_metrics_server() -> None:
    global _server_started
    with _lock:
        if _server_started:
            return
        try:
            start_http_server(METRICS_PORT)
            _server_started = True
        except OSError:
            # Port déjà ouvert (hot-reload Streamlit)
            _server_started = True


# ── Fonctions utilitaires appelées depuis l'app ──────────────────────────────

def record_success(latency_seconds: float, amount=None) -> None:
    ANALYSIS_COUNTER.labels(status="success").inc()
    ANALYSIS_LATENCY.observe(latency_seconds)
    API_AVAILABILITY.set(1)
    if amount is not None:
        try:
            ANALYSIS_AMOUNT.observe(float(amount))
        except (TypeError, ValueError):
            pass


def record_error(latency_seconds: float) -> None:
    ANALYSIS_COUNTER.labels(status="error").inc()
    ANALYSIS_LATENCY.observe(latency_seconds)
    API_AVAILABILITY.set(0)


def record_ticket_business(filename: str, merchant: str, amount, items_count: int) -> None:
    """Expose les données métier d'un ticket dans Prometheus."""
    merchant_label = (merchant or "Inconnu")[:64]
    filename_label = (filename or "—")[:64]
    try:
        if amount is not None:
            TICKET_AMOUNT.labels(filename=filename_label, merchant=merchant_label).set(float(amount))
        TICKET_ITEMS.labels(filename=filename_label, merchant=merchant_label).set(items_count)
    except (TypeError, ValueError):
        pass


def update_global_stats(history: list) -> None:
    """Met à jour les jauges globales depuis l'historique complet."""
    totals = []
    for e in history:
        try:
            v = float(e.get("total"))
            totals.append(v)
        except (TypeError, ValueError):
            pass
    TOTAL_AMOUNT_CUMUL.set(sum(totals))
    TOTAL_TICKETS.set(len(history))
