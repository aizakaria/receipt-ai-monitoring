# Tickets de Casse — Analyse IA avec Azure

Application Streamlit qui analyse automatiquement des **tickets de casse** (photos ou PDF) grâce à **Azure Document Intelligence**.

---

## Table des matières

1. [Architecture du projet](#1-architecture-du-projet)
2. [Prérequis](#2-prérequis)
3. [Installation](#3-installation)
4. [Configuration Azure](#4-configuration-azure)
5. [Lancer l'application](#5-lancer-lapplication)
6. [Comment utiliser l'application](#6-comment-utiliser-lapplication)
7. [Comment fonctionne l'analyse IA](#7-comment-fonctionne-lanalyse-ia)
8. [Structure des fichiers](#8-structure-des-fichiers)
9. [Explication du code](#9-explication-du-code)

---

## 1. Architecture du projet

```
receipt-ai-monitoring/
│
├── app/
│   ├── __init__.py               # Package Python
│   ├── azure_receipt_client.py   # Client Azure Document Intelligence
│   ├── streamlit_app.py          # Interface utilisateur Streamlit
│   └── utils.py                  # Export CSV/Excel, statistiques
│
├── sample_receipts/              # Dossier pour les photos de tickets
├── exports/                      # Fichiers exportés (CSV, Excel)
│
├── .env                          # Clés et endpoint Azure (non versionné)
├── requirements.txt              # Dépendances Python
├── test_api.py                   # Script de test de l'API Azure
├── docker-compose.yml            # Monitoring Prometheus + Grafana
└── README.md                     # Ce fichier
```

---

## 2. Prérequis

- **Python 3.10+**
- Un compte **Microsoft Azure** avec une ressource **Document Intelligence** créée
- Les photos de tickets au format : JPG, PNG, BMP, TIFF ou PDF

---

## 3. Installation

```bash
# 1. Cloner ou ouvrir le dossier du projet
cd receipt-ai-monitoring

# 2. Créer un environnement virtuel (recommandé)
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/Mac

# 3. Installer les dépendances
pip install -r requirements.txt
```

**Dépendances installées :**

| Package | Rôle |
|---------|------|
| `streamlit` | Interface web interactive |
| `azure-ai-documentintelligence` | SDK pour appeler Azure Document Intelligence |
| `azure-core` | Couche de base Azure (authentification, retry…) |
| `python-dotenv` | Lecture du fichier `.env` |
| `pandas` | Manipulation des données tabulaires |
| `pillow` | Affichage des images dans l'interface |
| `openpyxl` | Génération des fichiers Excel |

---

## 4. Configuration Azure

### Créer la ressource Azure Document Intelligence

1. Aller sur [portal.azure.com](https://portal.azure.com)
2. Chercher **Document Intelligence** → Créer
3. Choisir la région, le nom, le tier tarifaire
4. Une fois créée : aller dans **Clés et point de terminaison**
5. Copier la **Clé 1** et le **Point de terminaison**

### Remplir le fichier `.env`

```env
AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT=https://<votre-resource>.cognitiveservices.azure.com/
AZURE_DOCUMENT_INTELLIGENCE_KEY=<votre-clé>
AZURE_DOCUMENT_INTELLIGENCE_MODEL_ID=prebuilt-receipt
```

> Le modèle `prebuilt-receipt` est un modèle pré-entraîné par Microsoft pour les tickets de caisse.
> Il reconnaît automatiquement : marchand, date, articles, prix, taxes, total.

---

## 5. Lancer l'application

```bash
streamlit run app/streamlit_app.py
```

L'application s'ouvre automatiquement dans le navigateur à l'adresse : `http://localhost:8501`

---

## 6. Comment utiliser l'application

L'application propose **4 pages** accessibles via la barre de navigation latérale :

### Page 1 — Analyser — Upload (pièce jointe)

- Cliquez sur **Browse files** ou glissez-déposez vos tickets
- Formats acceptés : JPG, PNG, BMP, TIFF, PDF
- Plusieurs fichiers peuvent être envoyés en même temps
- L'aperçu de chaque image est affiché
- Les résultats s'affichent immédiatement (marchand, date, articles, total)
- Un ticket déjà analysé n'est pas re-envoyé à Azure (cache session)

### Page 2 — Analyser — Dossier

- Lit automatiquement tous les fichiers présents dans `sample_receipts/`
- Sélectionnez les tickets à analyser (tous sélectionnés par défaut)
- Cliquez sur **Analyser la sélection**
- **Idéal pour traiter plusieurs dizaines de tickets d'un coup**

**Comment ajouter des tickets au dossier :**
```
receipt-ai-monitoring/
└── sample_receipts/
    ├── ticket_20260101.jpg
    ├── ticket_supermarche.png
    └── recu_pharmacie.pdf
```

### Page 3 — Historique & Stats

- Tableau récapitulatif de tous les tickets analysés dans la session
- Tableau détaillé des articles extraits ligne par ligne
- Boutons **Télécharger CSV** et **Télécharger Excel**

### Page 4 — Tableau de bord

- KPIs : nombre de tickets, montant total, moyen, max, min
- Graphique en barres : montant par ticket
- Graphique en barres : total par marchand
- Graphique linéaire : évolution des montants dans le temps

### Barre latérale

- Compteurs en temps réel (tickets analysés, montant total)
- Boutons d'export rapide CSV / Excel
- Bouton pour effacer l'historique de session

---

## 7. Comment fonctionne l'analyse IA

### Flux complet

```
Photo ticket (JPG/PNG/PDF)
         │
         ▼
  azure_receipt_client.py
         │
         ▼
  DocumentIntelligenceClient.begin_analyze_document()
         │  (appel HTTPS vers Azure)
         ▼
  Modèle prebuilt-receipt (Microsoft)
         │  (OCR + extraction structurée)
         ▼
  Résultat JSON structuré
         │
         ▼
  _parse_result() → dict Python propre
         │
         ▼
  Affichage Streamlit + Export
```

### Ce que le modèle `prebuilt-receipt` extrait

| Champ Azure | Signification | Exemple |
|-------------|---------------|---------|
| `MerchantName` | Nom du marchand | `CARREFOUR` |
| `TransactionDate` | Date de la transaction | `2026-01-15` |
| `Total` | Montant total TTC | `45.80` |
| `Subtotal` | Sous-total HT | `42.00` |
| `TotalTax` | Montant des taxes | `3.80` |
| `CurrencyCode` | Devise | `EUR` |
| `Items` | Liste des articles | — |
| `Items[].Description` | Nom de l'article | `Lait demi-écrémé` |
| `Items[].Quantity` | Quantité | `2` |
| `Items[].UnitPrice` | Prix unitaire | `1.20` |
| `Items[].TotalPrice` | Prix total ligne | `2.40` |

### Fiabilité

Chaque document retourné par Azure contient un score de **confiance** (0 à 1).
- > 0.9 : extraction très fiable
- 0.7–0.9 : résultats généralement corrects
- < 0.7 : relecture manuelle conseillée (image floue, mal éclairée, texte partiellement coupé)

**Conseils pour de meilleures analyses :**
- Photo nette, bien éclairée, sans reflets
- Ticket à plat, non froissé
- Tout le ticket visible dans le cadre
- Résolution minimale recommandée : 300 DPI

---

## 8. Structure des fichiers

### `app/azure_receipt_client.py`

Contient toute la logique d'appel à Azure :

- `get_client()` : crée le client Azure avec les credentials du `.env`
- `analyze_receipt(file_bytes)` : envoie l'image à Azure, attend le résultat
- `_parse_result(result)` : transforme la réponse Azure en dict Python lisible
- `_get_field_value(fields, key)` : extrait la valeur d'un champ Azure quelle que soit son type (string, number, date…)

### `app/utils.py`

Fonctions utilitaires sans dépendance à Streamlit :

- `build_dataframe(history)` : liste de tickets → DataFrame pandas (une ligne par ticket)
- `build_items_dataframe(history)` : liste de tickets → DataFrame des articles (une ligne par article)
- `to_excel(history)` : génère un fichier Excel avec 2 onglets (Tickets / Articles)
- `to_csv(history)` : génère un CSV des tickets
- `compute_stats(history)` : calcule les KPIs (nb tickets, total, moyenne, max, min)

### `app/streamlit_app.py`

Interface utilisateur organisée en 4 pages :
- Gestion de l'état session (`st.session_state.history`)
- Mise en cache des résultats pour éviter de re-appeler Azure
- Affichage des images, tableaux, graphiques, boutons d'export

---

## 9. Explication du code

### Pourquoi `st.session_state.history` ?

Streamlit re-exécute tout le script à chaque interaction utilisateur.
`st.session_state` est un dictionnaire persistant entre les re-runs.
On stocke les résultats analysés dedans pour :
- Ne pas rappeler Azure inutilement (coût API)
- Afficher l'historique sur toutes les pages

### Pourquoi `begin_analyze_document` et pas `analyze_document` ?

`begin_analyze_document` est une opération **asynchrone longue** (LRO — Long Running Operation).
Azure Document Intelligence analyse l'image côté serveur (quelques secondes).
L'appel `.result()` attend la fin du traitement et retourne le résultat final.

### Pourquoi `_get_field_value` ?

L'API Azure retourne différents types de champs selon la nature de la valeur :
- `value_string` pour les textes
- `value_number` pour les montants
- `value_date` pour les dates
- `content` comme fallback (texte brut OCR)

Cette fonction normalise tout ça en une seule valeur Python.

---

## Dépannage

| Problème | Solution |
|----------|----------|
| `AuthenticationError` | Vérifier la clé dans `.env` |
| `ResourceNotFoundError` | Vérifier l'endpoint dans `.env` |
| Image non reconnue | Vérifier que le fichier n'est pas corrompu |
| Résultats vides | Image trop floue ou ticket non standard |
| `ModuleNotFoundError` | Relancer `pip install -r requirements.txt` |

---

## Test rapide de l'API

Pour tester la connexion Azure sans l'interface Streamlit :

```bash
# Placer une image dans sample_receipts/ticket_test.jpg
python test_api.py
```

Affiche les champs extraits directement dans le terminal.
