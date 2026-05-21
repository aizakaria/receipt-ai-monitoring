import streamlit as st
import streamlit.components.v1 as components
import sys
import os
import json
import time
from datetime import datetime
from pathlib import Path
from PIL import Image
import io

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.azure_receipt_client import analyze_receipt
from app.utils import (
    build_dataframe,
    build_items_dataframe,
    to_excel,
    to_csv,
    compute_stats,
    save_history,
    load_history,
)
from app.metrics import start_metrics_server, record_success, record_error, record_ticket_business, update_global_stats

ROOT_DIR = Path(__file__).parent.parent
SAMPLE_DIR = ROOT_DIR / "sample_receipts"
EXPORTS_DIR = ROOT_DIR / "exports"
SAMPLE_DIR.mkdir(exist_ok=True)
EXPORTS_DIR.mkdir(exist_ok=True)

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".pdf"}
GRAFANA_URL = "http://localhost:3000"
GRAFANA_DASHBOARD_UID = "receipts-monitoring"

st.set_page_config(
    page_title="Tickets de Casse — IA Azure",
    page_icon="🧾",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Démarrage unique du serveur de métriques Prometheus (port 8000)
@st.cache_resource
def _init_metrics():
    start_metrics_server()
    return True

_init_metrics()

st.markdown(
    """
    <style>
    .metric-card { background:#f0f4ff; border-radius:10px; padding:16px 20px;
                   text-align:center; border-left:4px solid #4f6df5; }
    .item-row { background:#fafafa; border-radius:6px; padding:8px 12px; margin:4px 0; }
    .success-box { background:#e6f4ea; border-left:4px solid #34a853;
                   border-radius:6px; padding:10px 14px; }
    .folder-badge { background:#fff3cd; border-left:4px solid #ffc107;
                    border-radius:6px; padding:8px 14px; margin-bottom:8px; }
    .grafana-link { background:#1a1a2e; color:#e94560; border-radius:8px;
                    padding:12px 18px; text-align:center; margin:8px 0; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ── Session state — chargement persistant depuis data/history.json ────────────
if "history" not in st.session_state:
    st.session_state.history = load_history()

if "latencies" not in st.session_state:
    # Reconstitue les latences connues depuis l'historique sauvegardé
    st.session_state.latencies = [
        {
            "ts": e.get("analyzed_at", "—"),
            "latency": e.get("latency_s", 0),
            "status": "success",
            "filename": e.get("filename", "—"),
        }
        for e in st.session_state.history
        if e.get("latency_s") is not None
    ]

if "metrics_restored" not in st.session_state:
    # Restaure tous les compteurs et jauges depuis l'historique sauvegardé
    for e in st.session_state.history:
        record_success(e.get("latency_s", 0), e.get("total"))
        record_ticket_business(
            e.get("filename", "—"),
            e.get("merchant") or "Inconnu",
            e.get("total"),
            len(e.get("items", [])),
        )
    update_global_stats(st.session_state.history)
    st.session_state.metrics_restored = True

# ── Helpers ───────────────────────────────────────────────────────────────────
def already_analyzed(name: str):
    return next((e for e in st.session_state.history if e["filename"] == name), None)


def _fmt_amount(value) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.2f} €"
    except (ValueError, TypeError):
        return str(value)


def run_analysis(file_bytes: bytes, filename: str) -> dict:
    t0 = time.time()
    try:
        result = analyze_receipt(file_bytes)
        latency = time.time() - t0
        record_success(latency, result.get("total"))
        st.session_state.latencies.append({
            "ts": datetime.now().strftime("%H:%M:%S"),
            "latency": round(latency, 2),
            "status": "success",
            "filename": filename,
        })
        result["filename"] = filename
        result["analyzed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        result["latency_s"] = round(latency, 2)
        record_ticket_business(
            filename,
            result.get("merchant") or "Inconnu",
            result.get("total"),
            len(result.get("items", [])),
        )
        return result
    except Exception as e:
        latency = time.time() - t0
        record_error(latency)
        st.session_state.latencies.append({
            "ts": datetime.now().strftime("%H:%M:%S"),
            "latency": round(latency, 2),
            "status": "error",
            "filename": filename,
        })
        raise e


def display_result(result: dict):
    st.subheader("Informations extraites")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("Marchand", result.get("merchant") or "—")
        st.metric("Date", str(result.get("date") or "—"))
    with c2:
        st.metric("Total", _fmt_amount(result.get("total")))
        st.metric("Taxes", _fmt_amount(result.get("tax")))
    with c3:
        st.metric("Latence API", f"{result.get('latency_s', '—')} s")
        st.metric("Sous-total", _fmt_amount(result.get("subtotal")))

    items = result.get("items", [])
    if items:
        st.subheader(f"Articles détectés ({len(items)})")
        for item in items:
            desc = item.get("description") or "Article"
            qty = item.get("quantity")
            unit = item.get("unit_price")
            total_item = item.get("total_price")
            parts = []
            if qty is not None:
                parts.append(f"Qté : <b>{qty}</b>")
            if unit is not None:
                parts.append(f"P.U. : <b>{_fmt_amount(unit)}</b>")
            if total_item is not None:
                parts.append(f"Total : <b>{_fmt_amount(total_item)}</b>")
            st.markdown(
                f'<div class="item-row">📦 {desc} &nbsp;|&nbsp; {" &nbsp;|&nbsp; ".join(parts)}</div>',
                unsafe_allow_html=True,
            )
    else:
        st.info("Aucun article détecté dans ce ticket.")

    with st.expander("Données brutes JSON"):
        raw_safe = {k: v for k, v in result.items() if k != "raw"}
        st.code(json.dumps(raw_safe, ensure_ascii=False, indent=2, default=str), language="json")


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.image("https://upload.wikimedia.org/wikipedia/commons/a/a8/Microsoft_Azure_Logo.svg", width=140)
    st.title("Tickets de Casse")
    st.caption("Azure Document Intelligence")
    st.divider()

    page = st.radio(
        "Navigation",
        ["Analyser — Upload", "Analyser — Dossier", "Historique & Stats", "Tableau de bord"],
        index=0,
    )

    st.divider()
    if st.session_state.history:
        stats = compute_stats(st.session_state.history)
        st.metric("Tickets analysés", stats["nb_tickets"])
        st.metric("Montant total", _fmt_amount(stats["total_montant"]))

        if st.session_state.latencies:
            avg_lat = sum(x["latency"] for x in st.session_state.latencies) / len(st.session_state.latencies)
            errors = sum(1 for x in st.session_state.latencies if x["status"] == "error")
            total_calls = len(st.session_state.latencies)
            st.metric("Latence moy. API", f"{avg_lat:.2f} s")
            st.metric("Disponibilité", f"{((total_calls - errors) / total_calls * 100):.0f} %")

        st.divider()
        col1, col2 = st.columns(2)
        with col1:
            st.download_button(
                "CSV", data=to_csv(st.session_state.history),
                file_name=f"tickets_{datetime.now().strftime('%Y%m%d')}.csv",
                mime="text/csv", use_container_width=True,
            )
        with col2:
            st.download_button(
                "Excel", data=to_excel(st.session_state.history),
                file_name=f"tickets_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        st.divider()
        if st.button("Effacer l'historique", use_container_width=True, type="secondary"):
            st.session_state.history = []
            st.session_state.latencies = []
            save_history([])
            st.rerun()
    else:
        st.info("Aucun ticket analysé.")


# ════════════════════════════════════════════════════════════════════════════
# PAGE 1 — Upload
# ════════════════════════════════════════════════════════════════════════════
if page == "Analyser — Upload":
    st.title("🧾 Analyser un ticket — Pièce jointe")
    st.markdown("Déposez une ou plusieurs photos/PDF. L'IA Azure extrait automatiquement les données.")

    uploaded_files = st.file_uploader(
        "Sélectionner les tickets",
        type=["jpg", "jpeg", "png", "bmp", "tiff", "pdf"],
        accept_multiple_files=True,
    )

    if not uploaded_files:
        st.info("Aucun fichier sélectionné.")
        st.stop()

    for uploaded_file in uploaded_files:
        st.divider()
        col_img, col_result = st.columns([1, 2], gap="large")
        file_bytes = uploaded_file.read()

        with col_img:
            st.subheader(f"📄 {uploaded_file.name}")
            if uploaded_file.type != "application/pdf":
                try:
                    st.image(Image.open(io.BytesIO(file_bytes)), use_container_width=True)
                except Exception:
                    st.warning("Aperçu impossible.")
            else:
                st.markdown("📑 **Fichier PDF**")

        with col_result:
            existing = already_analyzed(uploaded_file.name)
            if existing:
                st.markdown('<div class="success-box">✅ Déjà analysé — résultat en cache.</div>', unsafe_allow_html=True)
                display_result(existing)
            else:
                with st.spinner(f"Analyse de {uploaded_file.name}…"):
                    try:
                        result = run_analysis(file_bytes, uploaded_file.name)
                        st.session_state.history.append(result)
                        save_history(st.session_state.history)
                        update_global_stats(st.session_state.history)
                        st.markdown('<div class="success-box">✅ Analyse terminée.</div>', unsafe_allow_html=True)
                        display_result(result)
                    except Exception as e:
                        st.error(f"Erreur : {e}")


# ════════════════════════════════════════════════════════════════════════════
# PAGE 2 — Dossier
# ════════════════════════════════════════════════════════════════════════════
elif page == "Analyser — Dossier":
    st.title("📁 Analyser — Dossier sample_receipts")

    ticket_files = sorted([
        f for f in SAMPLE_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ])

    st.markdown(
        f'<div class="folder-badge">📂 <code>{SAMPLE_DIR}</code> — <b>{len(ticket_files)} fichier(s)</b></div>',
        unsafe_allow_html=True,
    )

    if not ticket_files:
        st.warning(f"Aucun ticket trouvé. Placez vos images dans :\n`{SAMPLE_DIR}`")
        st.stop()

    file_names = [f.name for f in ticket_files]
    selected_names = st.multiselect("Choisir les tickets à analyser", options=file_names, default=file_names)

    if not selected_names:
        st.info("Sélectionnez au moins un ticket.")
        st.stop()

    selected_files = [f for f in ticket_files if f.name in selected_names]
    analyze_btn = st.button("Analyser la sélection", type="primary")

    for ticket_path in selected_files:
        st.divider()
        col_img, col_result = st.columns([1, 2], gap="large")

        with col_img:
            st.subheader(f"📄 {ticket_path.name}")
            if ticket_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"}:
                try:
                    st.image(Image.open(ticket_path), use_container_width=True)
                except Exception:
                    st.warning("Aperçu impossible.")
            else:
                st.markdown("📑 **Fichier PDF**")

        with col_result:
            existing = already_analyzed(ticket_path.name)
            if existing and not analyze_btn:
                st.markdown('<div class="success-box">✅ Déjà analysé — résultat en cache.</div>', unsafe_allow_html=True)
                display_result(existing)
            elif analyze_btn:
                st.session_state.history = [e for e in st.session_state.history if e["filename"] != ticket_path.name]
                with st.spinner(f"Analyse de {ticket_path.name}…"):
                    try:
                        result = run_analysis(ticket_path.read_bytes(), ticket_path.name)
                        st.session_state.history.append(result)
                        save_history(st.session_state.history)
                        update_global_stats(st.session_state.history)
                        st.markdown('<div class="success-box">✅ Analyse terminée.</div>', unsafe_allow_html=True)
                        display_result(result)
                    except Exception as e:
                        st.error(f"Erreur : {e}")
            else:
                st.info("Cliquez sur **Analyser la sélection** pour lancer l'analyse.")


# ════════════════════════════════════════════════════════════════════════════
# PAGE 3 — Historique & Stats
# ════════════════════════════════════════════════════════════════════════════
elif page == "Historique & Stats":
    st.title("📋 Historique des Tickets Analysés")

    if not st.session_state.history:
        st.info("Aucun ticket analysé.")
        st.stop()

    stats = compute_stats(st.session_state.history)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tickets traités", stats["nb_tickets"])
    c2.metric("Montant total", _fmt_amount(stats["total_montant"]))
    c3.metric("Montant moyen", _fmt_amount(stats["montant_moyen"]))
    c4.metric("Nb articles total", stats["nb_articles"])

    st.divider()
    st.subheader("Tableau des tickets")
    st.dataframe(build_dataframe(st.session_state.history), use_container_width=True, hide_index=True)

    st.subheader("Détail des articles")
    df_items = build_items_dataframe(st.session_state.history)
    if df_items.empty:
        st.info("Aucun article extrait.")
    else:
        st.dataframe(df_items, use_container_width=True, hide_index=True)

    st.divider()
    col_a, col_b = st.columns(2)
    with col_a:
        st.download_button(
            "Télécharger CSV",
            data=to_csv(st.session_state.history),
            file_name=f"tickets_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            mime="text/csv", use_container_width=True,
        )
    with col_b:
        st.download_button(
            "Télécharger Excel",
            data=to_excel(st.session_state.history),
            file_name=f"tickets_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )


# ════════════════════════════════════════════════════════════════════════════
# PAGE 4 — Tableau de bord (métriques + Grafana)
# ════════════════════════════════════════════════════════════════════════════
elif page == "Tableau de bord":
    st.title("📊 Tableau de Bord — Métriques & Monitoring")

    # ── KPIs métier ──────────────────────────────────────────────────────────
    tab_metier, tab_perf, tab_grafana = st.tabs(["Métriques métier", "Performance API", "Grafana"])

    with tab_metier:
        if not st.session_state.history:
            st.info("Aucun ticket analysé.")
        else:
            stats = compute_stats(st.session_state.history)
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Tickets", stats["nb_tickets"])
            c2.metric("Total cumulé", _fmt_amount(stats["total_montant"]))
            c3.metric("Moyenne/ticket", _fmt_amount(stats["montant_moyen"]))
            c4.metric("Ticket max", _fmt_amount(stats["montant_max"]))
            c5.metric("Ticket min", _fmt_amount(stats["montant_min"]))

            st.divider()
            import pandas as pd
            df = build_dataframe(st.session_state.history)

            col_left, col_right = st.columns(2)
            with col_left:
                st.subheader("Montant par ticket")
                chart_data = df[["Fichier", "Total (€)"]].dropna().set_index("Fichier")
                if not chart_data.empty:
                    st.bar_chart(chart_data)

            with col_right:
                st.subheader("Total par marchand")
                if "Marchand" in df.columns:
                    merchant_totals = (
                        df.groupby("Marchand")["Total (€)"].sum()
                        .reset_index().rename(columns={"Total (€)": "Total"})
                        .set_index("Marchand")
                    )
                    st.bar_chart(merchant_totals)

    # ── Performance API ───────────────────────────────────────────────────────
    with tab_perf:
        import pandas as pd

        if not st.session_state.latencies:
            st.info("Aucun appel API enregistré dans cette session.")
        else:
            lats = st.session_state.latencies
            total_calls = len(lats)
            errors = sum(1 for x in lats if x["status"] == "error")
            successes = total_calls - errors
            avg_lat = sum(x["latency"] for x in lats) / total_calls
            max_lat = max(x["latency"] for x in lats)
            min_lat = min(x["latency"] for x in lats)
            availability = (successes / total_calls) * 100

            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Appels API", total_calls)
            c2.metric("Disponibilité", f"{availability:.0f} %",
                      delta=f"{successes} succès / {errors} erreurs",
                      delta_color="normal" if errors == 0 else "inverse")
            c3.metric("Latence moy.", f"{avg_lat:.2f} s")
            c4.metric("Latence max", f"{max_lat:.2f} s")
            c5.metric("Latence min", f"{min_lat:.2f} s")

            st.divider()
            df_lats = pd.DataFrame(lats).set_index("ts")

            col_left, col_right = st.columns(2)
            with col_left:
                st.subheader("Latence par appel (s)")
                st.bar_chart(df_lats[["latency"]])

            with col_right:
                st.subheader("Statut des appels")
                status_counts = df_lats["status"].value_counts().reset_index()
                status_counts.columns = ["Statut", "Nombre"]
                st.dataframe(status_counts, use_container_width=True, hide_index=True)

            st.subheader("Détail des appels API")
            st.dataframe(
                pd.DataFrame(lats)[["ts", "filename", "latency", "status"]].rename(columns={
                    "ts": "Heure", "filename": "Fichier",
                    "latency": "Latence (s)", "status": "Statut",
                }),
                use_container_width=True, hide_index=True,
            )

            st.info(
                f"Les métriques Prometheus sont exposées sur **http://localhost:8000/metrics** "
                f"et collectées par Prometheus toutes les 5 secondes."
            )

    # ── Grafana ───────────────────────────────────────────────────────────────
    with tab_grafana:
        st.subheader("Dashboard Grafana")
        st.markdown(
            "Grafana visualise les métriques Prometheus en temps réel : "
            "latence, disponibilité, taux de succès, distribution des montants."
        )

        col_btn, col_info = st.columns([1, 2])
        with col_btn:
            st.link_button(
                "Ouvrir Grafana",
                f"{GRAFANA_URL}/d/{GRAFANA_DASHBOARD_UID}",
                use_container_width=True,
                type="primary",
            )
            st.link_button(
                "Prometheus",
                "http://localhost:9090",
                use_container_width=True,
            )
        with col_info:
            st.markdown("""
**Accès Grafana :** `http://localhost:3000`
- Login : `admin` / `admin`
- Dashboard : *Tickets de Casse - Monitoring*

**Pour démarrer Prometheus + Grafana :**
```bash
docker-compose up -d
```
""")

        st.divider()
        st.subheader("Dashboard intégré")
        components.iframe(
            f"{GRAFANA_URL}/d/{GRAFANA_DASHBOARD_UID}?orgId=1&kiosk=tv&refresh=5s",
            height=600,
            scrolling=True,
        )
