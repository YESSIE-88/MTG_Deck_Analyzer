import sys
import time
import json
import os
import random
import requests
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from collections import defaultdict
from typing import Optional, Tuple

# =========================
# CONFIG
# =========================

MY_DECK_FILE = "my_deck.txt"
CACHE_FILE = "scryfall_cache.json"
SCRYFALL_DELAY = 0.5
VERBOSE = True

HEADERS = {
    "User-Agent": "CEDH_Helper/1.0",
    "Accept": "application/json"
}

# Configure matplotlib for better display
plt.rcParams['font.size'] = 9
plt.rcParams['axes.titlesize'] = 12
plt.rcParams['axes.labelsize'] = 10

def log(msg):
    if VERBOSE:
        print(msg)

# =========================
# Load cache
# =========================

scryfall_cache = {}

if os.path.exists(CACHE_FILE):
    with open(CACHE_FILE, "r") as f:
        scryfall_cache = json.load(f)
    log(f"[CACHE] Loaded {len(scryfall_cache)} Scryfall cards")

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

def get_color_identity(colors, color_identity):
    """Get color identity as a readable string."""
    if color_identity:
        return ''.join(color_identity)
    elif colors:
        return ''.join(colors)
    return "Colorless"

def get_price(usd, usd_foil, is_foil):
    """Get price information, showing only USD prices."""
    if is_foil:
        if usd_foil:
            return f"${usd_foil} (foil)"
        elif usd:
            return f"${usd} (non-foil)"
    else:
        if usd:
            return f"${usd}"
    
    return "Price not available"

def get_unique_key(name, set_code, collector_number, is_foil):
    """Generate a unique key for a card printing."""
    if set_code and collector_number:
        key = f"{name}||{set_code}||{collector_number}"
    else:
        key = name
    if is_foil:
        key += "||foil"
    return key

def parse_deck_line(line: str) -> Optional[Tuple[int, str, Optional[str], Optional[str], bool]]:
    """
    Parse a deck line into (quantity, name, set_code, collector_number, is_foil).
    
    Examples:
        "1 Dryad Arbor (V12) 5 *F*" -> (1, "Dryad Arbor", "V12", "5", True)
        "1 Ancient Tomb (TMP) 315 *F*" -> (1, "Ancient Tomb", "TMP", "315", True)
        "1 Sol Ring (PLST) C18-222" -> (1, "Sol Ring", "PLST", "C18-222", False)
        "1 Mountain (MID) 274" -> (1, "Mountain", "MID", "274", False)
        "1 Mountain (ONE) 368 *F*" -> (1, "Mountain", "ONE", "368", True)
        "1 Sol Ring" -> (1, "Sol Ring", None, None, False)
    """
    line = line.strip()
    if not line:
        return None
    
    parts = line.split()
    if not parts or not parts[0].isdigit():
        return None
    
    quantity = int(parts[0])
    
    # Check for foil indicator at the end
    is_foil = False
    if parts and parts[-1] == '*F*':
        is_foil = True
        parts = parts[:-1]  # Remove the foil indicator
    
    # Check if the line has a specific printing specified
    # Format: "QTY Card Name (SET) NUMBER"
    if len(parts) >= 4 and parts[-2].startswith('(') and parts[-2].endswith(')'):
        collector_number = parts[-1]
        set_code = parts[-2][1:-1]  # Remove parentheses
        
        # Handle "The List" cards (PLST) specially
        # The collector number might contain a dash (e.g., "C18-222" or "ARB-117")
        # This is valid for Scryfall's PLST set
        if set_code.upper() == "PLST":
            # Keep the full collector number as-is
            pass
        
        # Name is everything between quantity and set code
        name = ' '.join(parts[1:-2])
        return quantity, name, set_code, collector_number, is_foil
    
    # No specific printing
    name = ' '.join(parts[1:])
    return quantity, name, None, None, is_foil

def get_card_info(card_name: str, quantity: int = 1, set_code: Optional[str] = None, 
                  collector_number: Optional[str] = None, is_foil: bool = False):
    """
    Fetch card info from Scryfall, using cache if available.
    
    If set_code and collector_number are provided, fetches the specific printing.
    Otherwise, fetches the most recent printing.
    """
    # Create cache key based on the specific printing or card name
    if set_code and collector_number:
        cache_key = f"{set_code.lower()}/{collector_number}"
    else:
        cache_key = card_name.lower()
    
    # Check cache first
    if cache_key in scryfall_cache:
        log(f"[SCRYFALL] Cache hit: {card_name}" + (f" ({set_code} {collector_number})" if set_code else ""))
        data = scryfall_cache[cache_key]
    else:
        log(f"[SCRYFALL] Fetching: {card_name}" + (f" ({set_code} {collector_number})" if set_code else ""))
        try:
            if set_code and collector_number:
                # Handle "The List" cards specially
                if set_code.upper() == "PLST":
                    # For PLST cards, we need to search by name and set
                    # The collector number format is "ORIGINALSET-NUMBER"
                    # Example: "C18-222" or "ARB-117"
                    url = f"https://api.scryfall.com/cards/named?exact={card_name}&set=plst"
                    log(f"[SCRYFALL] Using PLST search: {url}")
                else:
                    # Exact printing using set code and collector number
                    url = f"https://api.scryfall.com/cards/{set_code.lower()}/{collector_number}"
            else:
                # Use the named endpoint for most recent printing
                url = f"https://api.scryfall.com/cards/named?exact={card_name}"
            
            r = requests.get(url, headers=HEADERS, timeout=10)
            
            if r.status_code != 200:
                log(f"[SCRYFALL] ❌ Failed: {card_name}" + (f" ({set_code} {collector_number})" if set_code else ""))
                log(f"[SCRYFALL] Status: {r.status_code}, Response: {r.text[:200]}")
                
                # If PLST search failed, try a different approach
                if set_code and set_code.upper() == "PLST" and r.status_code == 404:
                    log(f"[SCRYFALL] Trying alternative PLST search method...")
                    # Try searching with the full card name including the original set code
                    try:
                        # Try to find the card by set name instead
                        url_alt = f"https://api.scryfall.com/cards/search?q=!\"{card_name}\" set:plst"
                        r_alt = requests.get(url_alt, headers=HEADERS, timeout=10)
                        if r_alt.status_code == 200:
                            data_alt = r_alt.json()
                            if data_alt.get("data") and len(data_alt["data"]) > 0:
                                # Find the specific printing by collector number
                                for card in data_alt["data"]:
                                    if card.get("collector_number") == collector_number:
                                        data = card
                                        # Cache it with the original key
                                        scryfall_cache[cache_key] = data
                                        with open(CACHE_FILE, "w") as f:
                                            json.dump(scryfall_cache, f, indent=2)
                                        log(f"[SCRYFALL] ✅ Found PLST card via alternative search")
                                        time.sleep(SCRYFALL_DELAY)
                                        # Process the found card
                                        return process_card_data(data, quantity, is_foil)
                                log(f"[SCRYFALL] ❌ Could not find PLST card with collector number {collector_number}")
                    except Exception as e:
                        log(f"[SCRYFALL] ❌ Alternative search failed: {e}")
                
                return None

            data = r.json()
            scryfall_cache[cache_key] = data
            
            with open(CACHE_FILE, "w") as f:
                json.dump(scryfall_cache, f, indent=2)

            time.sleep(SCRYFALL_DELAY)
        except requests.RequestException as e:
            log(f"[SCRYFALL] ❌ Error fetching {card_name}: {e}")
            return None
    
    return process_card_data(data, quantity, is_foil)

def process_card_data(data, quantity, is_foil):
    """Process raw Scryfall data into our card format."""
    # Extract card data
    # Check if this is a double-faced card
    if "card_faces" in data and data.get("card_faces"):
        # Use the first face for basic info, but include both
        face = data["card_faces"][0]
        name = data["name"]
        type_line = clean_text(face.get("type_line", ""))
        oracle_text = clean_text(face.get("oracle_text", ""))
        mana_cost = face.get("mana_cost", "")
    else:
        name = data["name"]
        type_line = clean_text(data.get("type_line", ""))
        oracle_text = clean_text(data.get("oracle_text", ""))
        mana_cost = data.get("mana_cost", "")

    # Get prices (USD only)
    prices = data.get("prices", {})
    usd = prices.get("usd")
    usd_foil = prices.get("usd_foil")

    # Get color information
    colors = data.get("colors", [])
    color_identity = data.get("color_identity", [])

    card = {
        "name": name,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "mana_cost": mana_cost,
        "quantity": quantity,
        "colors": colors,
        "color_identity": color_identity,
        "color_identity_str": get_color_identity(colors, color_identity),
        "is_foil": is_foil,
        "usd_price": usd,
        "usd_foil_price": usd_foil,
        "price_str": get_price(usd, usd_foil, is_foil),
        "rarity": data.get("rarity", "").capitalize(),
        "set_name": data.get("set_name", ""),
        "set_code": data.get("set", "").upper(),
        "collector_number": data.get("collector_number", ""),
        "released_at": data.get("released_at", ""),
        "card_faces": data.get("card_faces", [])
    }

    if "power" in data and "toughness" in data:
        card["power"] = data["power"]
        card["toughness"] = data["toughness"]
    elif "card_faces" in data and data.get("card_faces"):
        # For double-faced cards, check first face for power/toughness
        face = data["card_faces"][0]
        if "power" in face and "toughness" in face:
            card["power"] = face["power"]
            card["toughness"] = face["toughness"]

    return card

# =========================
# Load deck
# =========================

def load_my_deck(path=MY_DECK_FILE):
    """Load deck from text file with support for specific printings and foils."""
    deck = []
    errors = []

    if not os.path.exists(path):
        log(f"[ERROR] File not found: {path}")
        return deck, errors

    log(f"[MY DECK] Parsing decklist from {path}")
    with open(path, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            parsed = parse_deck_line(line)
            if parsed:
                quantity, name, set_code, collector_number, is_foil = parsed
                deck.append({
                    "quantity": quantity,
                    "name": name,
                    "set_code": set_code,
                    "collector_number": collector_number,
                    "is_foil": is_foil
                })
            else:
                if line.strip():
                    errors.append(f"Line {line_num}: {line.strip()}")

    log(f"[MY DECK] Loaded {len(deck)} card entries")
    
    # Count foils
    foil_count = sum(1 for entry in deck if entry.get("is_foil", False))
    if foil_count > 0:
        log(f"[MY DECK] {foil_count} foil cards detected")
    
    if errors:
        log(f"[WARNING] {len(errors)} lines could not be parsed:")
        for error in errors:
            log(f"  {error}")
    
    return deck, errors

def enrich_deck(deck_entries):
    """Add Scryfall data to each card in the deck."""
    enriched = {}
    for entry in deck_entries:
        card = get_card_info(
            entry["name"], 
            entry["quantity"],
            entry.get("set_code"),
            entry.get("collector_number"),
            entry.get("is_foil", False)
        )
        if card:
            # Generate a unique key that includes printing and foil status
            unique_key = get_unique_key(
                card["name"],
                card.get("set_code"),
                card.get("collector_number"),
                card.get("is_foil", False)
            )
            enriched[unique_key] = card
    return enriched

# =========================
# Display functions
# =========================

def display_card_info(card_data, index=None, total=None):
    """Pretty print a single card's information."""
    index_str = f"[{index}/{total}] " if index and total else ""
    
    printing_info = ""
    if card_data['set_code'] and card_data['collector_number']:
        printing_info = f" ({card_data['set_code']} {card_data['collector_number']})"
    
    foil_indicator = " ✦ FOIL ✦" if card_data.get('is_foil', False) else ""
    
    print(f"\n{'='*70}")
    print(f"{index_str}{card_data['name']}{printing_info}{foil_indicator} (x{card_data['quantity']})")
    print(f"Mana Cost: {card_data['mana_cost']}")
    print(f"Type: {card_data['type_line']}")
    
    if "power" in card_data:
        print(f"P/T: {card_data['power']}/{card_data['toughness']}")
    
    print(f"Color Identity: {card_data['color_identity_str']}")
    print(f"Rarity: {card_data['rarity']}")
    print(f"Set: {card_data['set_name']}")
    print(f"Collector #: {card_data['collector_number']}")
    print(f"Price: {card_data['price_str']}")
    
    if card_data['oracle_text']:
        print(f"\n{card_data['oracle_text']}")
    
    print('='*70)

def display_summary(deck_data):
    """Display a summary of the deck."""
    total_cards = sum(card['quantity'] for card in deck_data.values())
    total_unique = len(deck_data)
    foil_cards = sum(card['quantity'] for card in deck_data.values() if card.get('is_foil', False))
    
    # Color identity breakdown
    color_counts = defaultdict(int)
    for card in deck_data.values():
        color_counts[card['color_identity_str']] += card['quantity']
    
    # Price breakdown (using correct foil/non-foil prices)
    total_price_usd = 0
    cards_with_price = 0
    for card in deck_data.values():
        # Use foil price if card is foil and available, otherwise use non-foil
        if card.get('is_foil', False) and card['usd_foil_price']:
            price = float(card['usd_foil_price'])
            cards_with_price += 1
        elif card['usd_price']:
            price = float(card['usd_price'])
            cards_with_price += 1
        else:
            price = 0
        
        total_price_usd += price * card['quantity']
    
    # Set breakdown
    set_counts = defaultdict(int)
    for card in deck_data.values():
        set_counts[card['set_name']] += card['quantity']
    
    print(f"\n{'='*70}")
    print(f"DECK SUMMARY")
    print(f"Total cards: {total_cards}")
    print(f"Unique printings: {total_unique}")
    
    if foil_cards > 0:
        print(f"Foil cards: {foil_cards} ({foil_cards/total_cards*100:.1f}%)")
    
    print(f"\nColor Distribution:")
    for color, count in sorted(color_counts.items(), key=lambda x: -x[1]):
        percentage = (count / total_cards) * 100
        print(f"  {color}: {count} cards ({percentage:.1f}%)")
    
    if cards_with_price > 0:
        print(f"\nEstimated Total Price (USD): ${total_price_usd:.2f}")
        print(f"  (Based on {cards_with_price} cards with price data)")
        if foil_cards > 0:
            print(f"  ⚠️  Foil prices used where applicable")
    
    print(f"\nSet Distribution (Top 5):")
    for set_name, count in sorted(set_counts.items(), key=lambda x: -x[1])[:5]:
        percentage = (count / total_cards) * 100
        print(f"  {set_name}: {count} cards ({percentage:.1f}%)")
    
    print('='*70)

# =========================
# Graphing functions
# =========================

def get_color_group_key(color_identity_str):
    """Group color identities into logical categories."""
    # Sort the color string for consistent grouping
    sorted_colors = ''.join(sorted(color_identity_str))
    
    # Define color groups
    color_groups = {
        'W': 'White',
        'U': 'Blue',
        'B': 'Black',
        'R': 'Red',
        'G': 'Green',
        'Colorless': 'Colorless'
    }
    
    # Multi-color groups
    if len(sorted_colors) >= 2:
        # Group by combination
        if sorted_colors == 'WU': return 'Azorius (WU)'
        elif sorted_colors == 'UB': return 'Dimir (UB)'
        elif sorted_colors == 'BR': return 'Rakdos (BR)'
        elif sorted_colors == 'RG': return 'Gruul (RG)'
        elif sorted_colors == 'GW': return 'Selesnya (GW)'
        elif sorted_colors == 'WB': return 'Orzhov (WB)'
        elif sorted_colors == 'BG': return 'Golgari (BG)'
        elif sorted_colors == 'GU': return 'Simic (GU)'
        elif sorted_colors == 'UR': return 'Izzet (UR)'
        elif sorted_colors == 'RW': return 'Boros (RW)'
        elif sorted_colors == 'WUB': return 'Esper (WUB)'
        elif sorted_colors == 'UBR': return 'Grixis (UBR)'
        elif sorted_colors == 'BRG': return 'Jund (BRG)'
        elif sorted_colors == 'RGW': return 'Naya (RGW)'
        elif sorted_colors == 'GWU': return 'Bant (GWU)'
        elif sorted_colors == 'WUG': return 'Bant (GWU)'
        elif sorted_colors == 'WUR': return 'Jeskai (WUR)'
        elif sorted_colors == 'URG': return 'Temur (URG)'
        elif sorted_colors == 'WRB': return 'Mardu (WRB)'
        elif sorted_colors == 'WBG': return 'Abzan (WBG)'
        elif sorted_colors == 'RUG': return 'Temur (RUG)'
        elif sorted_colors == 'UBG': return 'Sultai (UBG)'
        elif sorted_colors == 'WBR': return 'Mardu (WBR)'
        elif sorted_colors == 'URW': return 'Jeskai (URW)'
        elif sorted_colors == 'BGW': return 'Abzan (BGW)'
        elif sorted_colors == 'RWB': return 'Mardu (RWB)'
        elif sorted_colors == 'GUR': return 'Temur (GUR)'
        elif sorted_colors == 'WUBR': return '4-Color (WUBR)'
        elif sorted_colors == 'UBRG': return '4-Color (UBRG)'
        elif sorted_colors == 'BRGW': return '4-Color (BRGW)'
        elif sorted_colors == 'RGWU': return '4-Color (RGWU)'
        elif sorted_colors == 'GWUB': return '4-Color (GWUB)'
        elif sorted_colors == 'WUBRG': return '5-Color (WUBRG)'
        else:
            return f'{len(sorted_colors)}-Color ({sorted_colors.upper()})'
    
    # Single color or colorless
    return color_groups.get(sorted_colors, sorted_colors)

def create_price_graph(deck_data):
    """Create a bar graph of card prices grouped by color identity."""
    # Prepare data with color grouping
    card_data = []
    for card in deck_data.values():
        # Get the appropriate price (foil or non-foil)
        if card.get('is_foil', False) and card['usd_foil_price']:
            price = float(card['usd_foil_price'])
        elif card['usd_price']:
            price = float(card['usd_price'])
        else:
            price = 0
        
        # Skip cards with no price
        if price == 0:
            continue
        
        # Create display name
        display_name = card['name']
        if card['set_code'] and card['collector_number']:
            display_name = f"{card['name']}\n({card['set_code']} {card['collector_number']})"
        if card.get('is_foil', False):
            display_name += " ✦"
        
        # Get color group
        color_group = get_color_group_key(card['color_identity_str'])
        
        card_data.append({
            'display_name': display_name,
            'price': price,
            'is_foil': card.get('is_foil', False),
            'quantity': card['quantity'],
            'total_value': price * card['quantity'],
            'color_identity': card['color_identity_str'],
            'color_group': color_group
        })
    
    if not card_data:
        print("\n[WARNING] No cards with price data found for graph.")
        return
    
    # Group cards by color
    color_groups = defaultdict(list)
    for card in card_data:
        color_groups[card['color_group']].append(card)
    
    # Sort color groups by total value or card count
    sorted_groups = sorted(color_groups.items(), key=lambda x: len(x[1]), reverse=True)
    
    # Determine grid layout
    num_groups = len(sorted_groups)
    if num_groups == 0:
        return
    
    # Calculate grid dimensions (aim for roughly square-ish grid)
    if num_groups <= 2:
        nrows, ncols = 1, num_groups
    elif num_groups <= 4:
        nrows, ncols = 2, 2
    elif num_groups <= 6:
        nrows, ncols = 2, 3
    elif num_groups <= 9:
        nrows, ncols = 3, 3
    else:
        nrows, ncols = (num_groups + 3) // 4, 4
    
    # Create figure with subplots
    fig, axes = plt.subplots(nrows, ncols, figsize=(16, 12))
    fig.suptitle('Card Prices by Color Identity', fontsize=16, fontweight='bold')
    
    # Flatten axes for easy iteration
    if nrows == 1 and ncols == 1:
        axes = [axes]
    else:
        axes = axes.flatten()
    
    # Color mapping for bars
    color_map = {
        'W': '#F5F5DC',  # White
        'U': '#0000FF',  # Blue
        'B': '#000000',  # Black
        'R': '#FF0000',  # Red
        'G': '#008000',  # Green
        'Colorless': '#808080'  # Gray
    }
    
    # Create subplot for each color group
    for idx, (group_name, cards) in enumerate(sorted_groups):
        if idx >= len(axes):
            break
        
        ax = axes[idx]
        
        # Sort cards by price within the group (ascending)
        cards_sorted = sorted(cards, key=lambda x: x['price'])
        
        names = [c['display_name'] for c in cards_sorted]
        prices = [c['price'] for c in cards_sorted]
        is_foil = [c['is_foil'] for c in cards_sorted]
        
        # Create bar colors based on foil status
        bar_colors = ['#FFD700' if foil else '#4CAF50' for foil in is_foil]
        
        # Create bars
        bars = ax.bar(names, prices, color=bar_colors, alpha=0.8, edgecolor='black', linewidth=0.5)
        
        # Add value labels
        for bar, price in zip(bars, prices):
            height = bar.get_height()
            ax.text(bar.get_x() + bar.get_width()/2., height + 0.5,
                    f'${price:.2f}', ha='center', va='bottom', fontsize=7, rotation=0)
        
        # Set title with group name and card count
        ax.set_title(f'{group_name} ({len(cards)} cards)', fontsize=11, fontweight='bold')
        ax.set_ylabel('Price (USD)', fontsize=9)
        ax.grid(axis='y', alpha=0.3, linestyle='--')
        
        # Rotate x-axis labels
        plt.setp(ax.xaxis.get_majorticklabels(), rotation=45, ha='right', fontsize=7)
        
        # Add legend for colors
        if any(is_foil):
            green_patch = mpatches.Patch(color='#4CAF50', label='Non-Foil')
            gold_patch = mpatches.Patch(color='#FFD700', label='Foil')
            ax.legend(handles=[green_patch, gold_patch], loc='upper left', fontsize=7)
    
    # Hide any unused subplots
    for idx in range(len(sorted_groups), len(axes)):
        axes[idx].set_visible(False)
    
    # Adjust layout
    plt.tight_layout()
    
    # Show the plot
    plt.show()
    
    # Print statistics by color group
    print(f"\n📊 PRICE STATISTICS BY COLOR IDENTITY:")
    total_deck_value = 0
    for group_name, cards in sorted_groups:
        group_value = sum(c['total_value'] for c in cards)
        total_deck_value += group_value
        avg_price = sum(c['price'] for c in cards) / len(cards)
        print(f"  {group_name}: ${group_value:.2f} total, ${avg_price:.2f} avg, {len(cards)} cards")
    
    # Overall statistics
    all_prices = [c['price'] for c in card_data]
    most_expensive = max(card_data, key=lambda x: x['price'])
    most_value = max(card_data, key=lambda x: x['total_value'])
    
    print(f"\n📊 OVERALL STATISTICS:")
    print(f"  Total deck value: ${total_deck_value:.2f}")
    print(f"  Most expensive card: {most_expensive['display_name']} - ${most_expensive['price']:.2f}")
    print(f"  Highest total value: {most_value['display_name']} - ${most_value['total_value']:.2f} (x{most_value['quantity']})")
    print(f"  Average card price: ${sum(all_prices)/len(all_prices):.2f}")
    print(f"  Median card price: ${sorted(all_prices)[len(all_prices)//2]:.2f}")

# =========================
# Export functions
# =========================

def export_to_json(deck_data, filename="deck_analysis.json"):
    """Export deck data to JSON file."""
    export_data = {}
    for key, card in deck_data.items():
        # Use a clean name for the export
        display_name = card['name']
        if card['set_code'] and card['collector_number']:
            display_name = f"{card['name']} ({card['set_code']} {card['collector_number']})"
        if card.get('is_foil', False):
            display_name += " [FOIL]"
        
        export_data[display_name] = {
            "quantity": card['quantity'],
            "mana_cost": card['mana_cost'],
            "type_line": card['type_line'],
            "color_identity": card['color_identity_str'],
            "rarity": card['rarity'],
            "set_name": card['set_name'],
            "set_code": card['set_code'],
            "collector_number": card['collector_number'],
            "is_foil": card.get('is_foil', False),
            "price_usd": card['usd_foil_price'] if card.get('is_foil', False) else card['usd_price'],
            "oracle_text": card['oracle_text']
        }
    
    with open(filename, "w") as f:
        json.dump(export_data, f, indent=2)
    log(f"[EXPORT] Data exported to {filename}")

# =========================
# MAIN
# =========================

if __name__ == "__main__":
    # Load the deck
    my_deck_raw, parse_errors = load_my_deck()
    
    if not my_deck_raw:
        log("[ERROR] No cards loaded. Exiting.")
        sys.exit(1)
    
    if parse_errors:
        log("\n[WARNING] Some lines were skipped. Please check your deck file format.")
    
    # Enrich with Scryfall data
    log("\n[INFO] Fetching Scryfall data for each card...")
    my_deck = enrich_deck(my_deck_raw)
    
    if not my_deck:
        log("[ERROR] No cards could be enriched with Scryfall data. Exiting.")
        sys.exit(1)
    
    # Display summary
    display_summary(my_deck)
    
    # Create price graph
    print("\n" + "="*70)
    print("GENERATING PRICE GRAPH BY COLOR IDENTITY:")
    print("="*70)
    create_price_graph(my_deck)
    
    # Select a random card
    print("\n" + "="*70)
    print("RANDOM CARD SELECTION:")
    print("="*70)
    
    # Get all cards as a list
    all_cards = list(my_deck.values())
    
    # Select one random card
    random_card = random.choice(all_cards)
    total_unique = len(all_cards)
    
    # Find the index of the random card for display
    sorted_cards = sorted(my_deck.items(), key=lambda x: (x[1]['name'], x[1].get('set_code', ''), x[1].get('is_foil', False)))
    for i, (key, card_data) in enumerate(sorted_cards, 1):
        if card_data is random_card:
            display_card_info(random_card, i, total_unique)
            break
    
    # Export to JSON
    export_to_json(my_deck)
    
    print(f"\n[INFO] Complete! Cache saved to {CACHE_FILE}")
    print(f"[INFO] JSON export saved to deck_analysis.json")