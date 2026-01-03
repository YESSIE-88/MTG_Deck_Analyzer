import sys
import time
from datetime import datetime, timedelta, timezone
import requests
import json
from bs4 import BeautifulSoup
from collections import defaultdict
import os

from PySide6.QtWidgets import (
    QApplication, QTreeWidget, QTreeWidgetItem, QWidget,
    QHBoxLayout, QVBoxLayout, QLabel, QSplitter
)
from PySide6.QtCore import Qt

# =========================
# CONFIG
# =========================

COMMANDER_NAME = "Etali, Primal Conqueror // Etali, Primal Sickness"
EDHTOP16_API_URL = "https://edhtop16.com/api/graphql"
FETCH_LIMIT = 25
SCRAPE_DELAY = 1
SCRYFALL_DELAY = 0.5

CACHE_FILE = "scryfall_cache.json"
TOPDECK_CACHE_FILE = "topdeck_cache.json"
MY_DECK_FILE = "my_deck.txt"

VERBOSE = True  # 🔥 toggle verbosity here

HEADERS = {
    "User-Agent": "CEDH_Helper/1.0",
    "Accept": "application/json"
}

def log(msg):
    if VERBOSE:
        print(msg)

# =========================
# Load caches
# =========================

scryfall_cache = {}
topdeck_cache = {}

if os.path.exists(CACHE_FILE):
    with open(CACHE_FILE, "r") as f:
        scryfall_cache = json.load(f)
    log(f"[CACHE] Loaded {len(scryfall_cache)} Scryfall cards")

if os.path.exists(TOPDECK_CACHE_FILE):
    with open(TOPDECK_CACHE_FILE, "r") as f:
        topdeck_cache = json.load(f)
    log(f"[CACHE] Loaded {len(topdeck_cache)} TopDeck lists")

# =========================
# Helper functions
# =========================

def clean_text(text: str) -> str:
    if not text:
        return ""
    return " ".join(
        text.replace("\u2014", "-")
            .replace("\u2013", "-")
            .split()
    )

def get_card_info(card_name: str, quantity: int = 1):
    key = card_name.lower()

    if key not in scryfall_cache:
        log(f"[SCRYFALL] Fetching: {card_name}")
        r = requests.get(
            f"https://api.scryfall.com/cards/named?exact={card_name}",
            headers=HEADERS,
            timeout=10
        )
        if r.status_code != 200:
            log(f"[SCRYFALL] ❌ Failed: {card_name}")
            return None

        scryfall_cache[key] = r.json()
        with open(CACHE_FILE, "w") as f:
            json.dump(scryfall_cache, f, indent=2)

        time.sleep(SCRYFALL_DELAY)
    else:
        log(f"[SCRYFALL] Cache hit: {card_name}")

    data = scryfall_cache[key]

    card = {
        "name": data["name"],
        "type_line": clean_text(data.get("type_line", "")),
        "oracle_text": clean_text(data.get("oracle_text", "")),
        "mana_cost": data.get("mana_cost", ""),
        "quantity": quantity
    }

    if "power" in data and "toughness" in data:
        card["power"] = data["power"]
        card["toughness"] = data["toughness"]

    return card

# =========================
# EDHTop16 fetch
# =========================

def top16_entries(commander_name, limit):
    SIX_MONTHS_AGO = datetime.now(timezone.utc) - timedelta(days=183)
    collected, cursor = [], None

    log("[EDHTOP16] Fetching decklists…")

    query = """
    query CommanderDecklists($name: String!, $first: Int!, $after: String) {
      commander(name: $name) {
        entries(first: $first, after: $after) {
          edges {
            node {
              decklist
              tournament { tournamentDate }
            }
          }
          pageInfo { hasNextPage endCursor }
        }
      }
    }
    """

    while len(collected) < limit:
        log(f"[EDHTOP16] Requesting page (current={len(collected)})")
        r = requests.post(
            EDHTOP16_API_URL,
            json={
                "query": query,
                "variables": {"name": commander_name, "first": 50, "after": cursor}
            },
            timeout=20
        )
        data = r.json()
        edges = data["data"]["commander"]["entries"]["edges"]

        for e in edges:
            if len(collected) >= limit:
                break
            date = e["node"]["tournament"]["tournamentDate"]
            if not date:
                continue
            if datetime.fromisoformat(date.replace("Z", "+00:00")) < SIX_MONTHS_AGO:
                continue

            collected.append(e["node"])
            log(f"[EDHTOP16] ✔ Added deck ({len(collected)})")

        page = data["data"]["commander"]["entries"]["pageInfo"]
        if not page["hasNextPage"]:
            break

        cursor = page["endCursor"]

    log(f"[EDHTOP16] Total decks collected: {len(collected)}")
    return collected

# =========================
# TopDeck.gg scraper
# =========================

def scrape_topdeck_cards(deck_url, commander_name):
    if deck_url in topdeck_cache:
        log(f"[TOPDECK] Cache hit: {deck_url}")
        return topdeck_cache[deck_url]

    log(f"[TOPDECK] Scraping: {deck_url}")
    r = requests.get(deck_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    if r.status_code != 200:
        log("[TOPDECK] ❌ Failed fetch")
        return {}

    soup = BeautifulSoup(r.text, "html.parser")
    cards = {}

    for div in soup.select("div.card-name-text"):
        spans = div.find_all("span")
        if len(spans) >= 2:
            try:
                qty = int(spans[0].text.strip())
                name = spans[1].text.strip()
                if name.lower() != commander_name.lower():
                    cards[name] = qty
            except ValueError:
                continue

    log(f"[TOPDECK] ✔ Found {len(cards)} cards")

    topdeck_cache[deck_url] = cards
    with open(TOPDECK_CACHE_FILE, "w") as f:
        json.dump(topdeck_cache, f, indent=2)

    time.sleep(SCRAPE_DELAY)
    return cards

# =========================
# Personal deck
# =========================

def load_my_deck(path=MY_DECK_FILE):
    deck = defaultdict(int)

    if not os.path.exists(path):
        log("[MY DECK] File not found")
        return deck

    log("[MY DECK] Parsing decklist")
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip() or not line[0].isdigit():
                continue
            qty, name = line.strip().split(maxsplit=1)
            deck[name] += int(qty)

    log(f"[MY DECK] Loaded {len(deck)} unique cards")
    return deck

def enrich(deck):
    enriched = {}
    for name, qty in deck.items():
        card = get_card_info(name, qty)
        if card:
            enriched[name] = card
    return enriched

# =========================
# Dark mode
# =========================

def apply_dark_mode(app):
    app.setStyle("Fusion")
    app.setStyleSheet("""
    QWidget { background-color: #121212; color: #e0e0e0; }
    QTreeWidget { background-color: #1e1e1e; border: 1px solid #333; }
    QTreeWidget::item:selected { background-color: #2a82da; }
    QHeaderView::section { background-color: #2b2b2b; padding: 4px; border: 1px solid #444; }
    QSplitter::handle { background-color: #333; }
    QLabel { font-size: 16px; font-weight: bold; padding: 6px; }
    """)

# =========================
# GUI
# =========================

class DeckComparisonWindow(QWidget):
    def __init__(self, meta_deck, my_deck, meta_deck_count):
        super().__init__()
        self.setWindowTitle("CEDH Meta vs My Deck")
        self.resize(1200, 650)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.panel("Meta", meta_deck, meta_deck_count))
        splitter.addWidget(self.panel("My Deck", my_deck, meta_deck_count))

        layout = QHBoxLayout(self)
        layout.addWidget(splitter)

    def panel(self, title, deck, total_decks):
        container = QWidget()
        vbox = QVBoxLayout(container)

        header = QLabel(title)
        header.setAlignment(Qt.AlignCenter)
        vbox.addWidget(header)

        tree = QTreeWidget()
        tree.setHeaderLabels(["Card", "Inclusion %"])

        # Fixed width for Inclusion %
        inclusion_width = 80
        tree.setColumnWidth(1, inclusion_width)

        # Dynamic column width for Card (rest of space)
        def resize_columns(event):
            tree_width = tree.viewport().width()
            tree.setColumnWidth(0, max(tree_width - inclusion_width, 100))
            event.accept()
        tree.resizeEvent = resize_columns

        items = sorted(deck.items(), key=lambda x: -x[1].get("deck_count", 0))

        for name, info in items:
            inclusion = (info["deck_count"] / total_decks) * 100 if total_decks else 0

            top = QTreeWidgetItem([name, f"{inclusion:.1f}%"])

            # full card description
            details = f"Type: {info['type_line']}\n"
            details += info["oracle_text"]
            if "power" in info:
                details += f"\nP/T: {info['power']}/{info['toughness']}"
            details += f"\nMana: {info['mana_cost']}"

            # Child container
            child = QTreeWidgetItem()
            top.addChild(child)

            # QLabel for dynamic multi-line text
            label = QLabel(details)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            tree.setItemWidget(child, 0, label)

            tree.addTopLevelItem(top)

        # Collapse all top-level items so descriptions are hidden
        for i in range(tree.topLevelItemCount()):
            tree.topLevelItem(i).setExpanded(False)

        vbox.addWidget(tree)
        return container

# =========================
# MAIN
# =========================

if __name__ == "__main__":
    entries = top16_entries(COMMANDER_NAME, FETCH_LIMIT)

    meta_counts = defaultdict(int)
    deck_presence = defaultdict(int)
    successful_deck_count = 0

    for e in entries:
        url = e.get("decklist")
        if not url:
            continue

        cards = scrape_topdeck_cards(url, COMMANDER_NAME)
        if not cards:
            log(f"[META] Skipping deck (no data): {url}")
            continue

        successful_deck_count += 1
        for card in cards:
            meta_counts[card] += cards[card]
            deck_presence[card] += 1

    meta_deck = enrich(meta_counts)
    for card in meta_deck:
        meta_deck[card]["deck_count"] = deck_presence[card]

    my_deck_raw = load_my_deck()
    my_deck = enrich(my_deck_raw)
    for card in my_deck:
        my_deck[card]["deck_count"] = deck_presence.get(card, 0)

    app = QApplication(sys.argv)
    apply_dark_mode(app)

    window = DeckComparisonWindow(meta_deck, my_deck, successful_deck_count)
    window.show()

    sys.exit(app.exec())
