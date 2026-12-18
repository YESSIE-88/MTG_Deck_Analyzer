import sys
import types
import pytest

# ---- Stub heavy/network deps BEFORE importing the module under test ----
mpl = types.ModuleType("matplotlib")
mpl_pyplot = types.ModuleType("matplotlib.pyplot")
mpl_patches = types.ModuleType("matplotlib.patches")
mpl_pyplot.rcParams = {}
mpl_pyplot.subplots = lambda *a, **k: (None, None)
mpl_patches.Patch = object
sys.modules.setdefault("matplotlib", mpl)
sys.modules.setdefault("matplotlib.pyplot", mpl_pyplot)
sys.modules.setdefault("matplotlib.patches", mpl_patches)

import color_analyzer as ca


# =========================================================
# Helpers so parametrize IDs read like sentences
# =========================================================

def _id_parse(case):
    line, _expected = case
    return f"parse::{line!r}"

def _id_color(identity):
    return f"color::{identity!r}"

def _id_guild(identity, expected):
    return f"guild::{identity}->{expected}"


# =========================================================
# parse_deck_line
# =========================================================

PARSE_CASES = [
    pytest.param(
        "1 Dryad Arbor (V12) 5 *F*",
        (1, "Dryad Arbor", "V12", "5", True),
        id="foil + set + collector",
    ),
    pytest.param(
        "1 Ancient Tomb (TMP) 315 *F*",
        (1, "Ancient Tomb", "TMP", "315", True),
        id="foil + set + collector (Ancient Tomb)",
    ),
    pytest.param(
        "1 Sol Ring (PLST) C18-222",
        (1, "Sol Ring", "PLST", "C18-222", False),
        id="PLST collector with dash",
    ),
    pytest.param(
        "1 Mountain (MID) 274",
        (1, "Mountain", "MID", "274", False),
        id="basic land with set",
    ),
    pytest.param(
        "1 Mountain (ONE) 368 *F*",
        (1, "Mountain", "ONE", "368", True),
        id="foil basic land",
    ),
    pytest.param(
        "1 Sol Ring",
        (1, "Sol Ring", None, None, False),
        id="name only, no printing",
    ),
    pytest.param(
        "4 Lightning Bolt",
        (4, "Lightning Bolt", None, None, False),
        id="quantity > 1",
    ),
    pytest.param(
        "1 Force of Will (ALL) 30",
        (1, "Force of Will", "ALL", "30", False),
        id="multi-word name with set",
    ),
]

@pytest.mark.parametrize("line, expected", PARSE_CASES)
def test_parse_deck_line_formats(line, expected):
    """parse_deck_line must extract (qty, name, set, collector, foil)."""
    result = ca.parse_deck_line(line)
    assert result == expected, (
        f"\n  input:    {line!r}"
        f"\n  expected: {expected!r}"
        f"\n  actual:   {result!r}"
    )
    print(f"OK  {line!r} -> {result!r}")


BLANK_CASES = [
    pytest.param("", id="empty string"),
    pytest.param("   ", id="whitespace only"),
    pytest.param("// sideboard", id="comment line"),
    pytest.param("Sideboard:", id="section header"),
    pytest.param("not a card line", id="garbage"),
    pytest.param("0 Sol Ring", id="zero quantity (still parses?)"),
]

@pytest.mark.parametrize("line", BLANK_CASES)
def test_parse_deck_line_blank_and_garbage(line):
    """Unparseable lines must return None, never raise."""
    try:
        result = ca.parse_deck_line(line)
    except Exception as e:
        pytest.fail(f"parse_deck_line({line!r}) raised {type(e).__name__}: {e}")
    # Note: "0 Sol Ring" is syntactically valid -> returns a tuple, not None.
    if line.strip().startswith("0 "):
        assert result is not None, f"expected tuple for {line!r}, got None"
    else:
        assert result is None, f"expected None for {line!r}, got {result!r}"
    print(f"OK  {line!r} -> {result!r}")


def test_parse_deck_line_quantity_preserved():
    q, name, set_code, num, foil = ca.parse_deck_line("2 Blood Moon (2XM) 120")
    assert q == 2, f"quantity: expected 2, got {q}"
    assert name == "Blood Moon", f"name: expected 'Blood Moon', got {name!r}"
    assert set_code == "2XM", f"set: expected '2XM', got {set_code!r}"
    assert num == "120", f"collector: expected '120', got {num!r}"
    assert foil is False, f"foil: expected False, got {foil!r}"
    print(f"OK  quantity preserved: {q} x {name} ({set_code} {num}) foil={foil}")


# =========================================================
# get_color_group_key — the two reported bug classes
# =========================================================

def test_colorless_is_colorless_not_sorted_letters():
    """Regression: 'Colorless' was sorted to 'CELLOORSS' -> '9-Color (CELLOORSS)'."""
    actual = ca.get_color_group_key("Colorless")
    assert actual == "Colorless", (
        f"\n  input:    'Colorless'"
        f"\n  expected: 'Colorless'"
        f"\n  actual:   {actual!r}"
        f"\n  (old bug: got '9-Color (CELLOORSS)')"
    )
    assert ca.get_color_group_key("") == "Colorless", (
        f"empty string should also map to Colorless, got {ca.get_color_group_key('')!r}"
    )
    print(f"OK  'Colorless' -> {actual!r}")


def test_sol_ring_colorless_label():
    """Sol Ring is colorless; must not produce a 9-Color bucket."""
    label = ca.get_color_group_key("Colorless")
    assert label == "Colorless", f"expected 'Colorless', got {label!r}"
    assert "CELLOORSS" not in label, f"leaked sorted letters: {label!r}"
    assert "9-Color" not in label, f"leaked 9-Color bucket: {label!r}"
    print(f"OK  Sol Ring bucket = {label!r}")


GUILD_CASES = [
    pytest.param("UW", "Azorius (WU)", id="UW (was checked as 'WU')"),
    pytest.param("WU", "Azorius (WU)", id="WU"),
    pytest.param("BU", "Dimir (UB)",   id="BU (was checked as 'UB')"),
    pytest.param("UB", "Dimir (UB)",   id="UB"),
    pytest.param("GR", "Gruul (RG)",   id="GR (was checked as 'RG')"),
    pytest.param("RG", "Gruul (RG)",   id="RG"),
    pytest.param("BW", "Orzhov (WB)",  id="BW (was checked as 'WB')"),
    pytest.param("WB", "Orzhov (WB)",  id="WB"),
    pytest.param("RU", "Izzet (UR)",   id="RU (was checked as 'UR')"),
    pytest.param("UR", "Izzet (UR)",   id="UR"),
]

@pytest.mark.parametrize("identity, expected", GUILD_CASES, ids=_id_guild)
def test_two_color_guilds_match_after_sorting(identity, expected):
    """All ten guilds must match regardless of input letter order."""
    actual = ca.get_color_group_key(identity)
    assert actual == expected, (
        f"\n  input:    {identity!r}"
        f"\n  expected: {expected!r}"
        f"\n  actual:   {actual!r}"
        f"\n  (old bug: sorted letters compared to unsorted literal)"
    )
    print(f"OK  {identity} -> {actual}")


MONO_AND_GUILD_CASES = [
    pytest.param("W", "White",        id="W -> White"),
    pytest.param("U", "Blue",         id="U -> Blue"),
    pytest.param("B", "Black",        id="B -> Black"),
    pytest.param("R", "Red",          id="R -> Red"),
    pytest.param("G", "Green",        id="G -> Green"),
    pytest.param("BR", "Rakdos (BR)", id="BR -> Rakdos"),
    pytest.param("RG", "Gruul (RG)",  id="RG -> Gruul"),
    pytest.param("GW", "Selesnya (GW)", id="GW -> Selesnya"),
    pytest.param("BG", "Golgari (BG)",  id="BG -> Golgari"),
    pytest.param("GU", "Simic (GU)",    id="GU -> Simic"),
    pytest.param("RW", "Boros (RW)",    id="RW -> Boros"),
]

@pytest.mark.parametrize("identity, expected", MONO_AND_GUILD_CASES, ids=_id_guild)
def test_all_ten_guilds_and_monos(identity, expected):
    actual = ca.get_color_group_key(identity)
    assert actual == expected, (
        f"\n  input:    {identity!r}"
        f"\n  expected: {expected!r}"
        f"\n  actual:   {actual!r}"
    )
    print(f"OK  {identity} -> {actual}")


THREE_COLOR_CASES = [
    pytest.param("WUB", "Esper (WUB)",     id="WUB -> Esper"),
    pytest.param("UBR", "Grixis (UBR)",    id="UBR -> Grixis"),
    pytest.param("BRG", "Jund (BRG)",      id="BRG -> Jund"),
    pytest.param("RGW", "Naya (RGW)",      id="RGW -> Naya"),
    pytest.param("GWU", "Bant (GWU)",      id="GWU -> Bant"),
    pytest.param("WUR", "Jeskai (WUR)",    id="WUR -> Jeskai"),
    pytest.param("UBG", "Sultai (UBG)",    id="UBG -> Sultai"),
    pytest.param("RWB", "Mardu (RWB)",     id="RWB -> Mardu"),
    pytest.param("RGU", "Temur (RGU)",     id="RGU -> Temur"),
    pytest.param("WBG", "Abzan (WBG)",     id="WBG -> Abzan"),
    pytest.param("WUBRG", "5-Color (WUBRG)", id="WUBRG -> 5-Color"),
]

@pytest.mark.parametrize("identity, expected", THREE_COLOR_CASES, ids=_id_guild)
def test_three_color_and_five_color(identity, expected):
    actual = ca.get_color_group_key(identity)
    assert actual == expected, (
        f"\n  input:    {identity!r}"
        f"\n  expected: {expected!r}"
        f"\n  actual:   {actual!r}"
    )
    print(f"OK  {identity} -> {actual}")


# =========================================================
# Network mocking for get_card_info / enrich_deck
# =========================================================

class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload

    def __repr__(self):
        return f"<FakeResponse {self.status_code} payload_keys={list(self._payload)}>"


SOL_RING_PAYLOAD = {
    "name": "Sol Ring",
    "type_line": "Artifact",
    "oracle_text": "{T}: Add {C}{C}.",
    "mana_cost": "{1}",
    "colors": [],
    "color_identity": [],
    "prices": {"usd": "1.50", "usd_foil": "5.00"},
    "rarity": "uncommon",
    "set_name": "Commander Masters",
    "set": "cmm",
    "collector_number": "123",
    "released_at": "2023-08-04",
}


@pytest.fixture
def no_network(monkeypatch):
    """Fail loudly if any real HTTP call is attempted."""
    def boom(*a, **k):
        raise AssertionError("Network call attempted in test")
    monkeypatch.setattr(ca.requests, "get", boom)
    print("  [fixture] no_network: requests.get -> boom")


@pytest.fixture
def fake_scryfall(monkeypatch):
    """Patch requests.get with a deterministic Scryfall-like response."""
    calls = []

    def fake_get(url, headers=None, timeout=None):
        calls.append(url)
        print(f"  [fake_scryfall] GET {url}")
        low = url.lower()
        if "sol%20ring" in low or "sol ring" in low or "/plst/" in low:
            return FakeResponse(200, SOL_RING_PAYLOAD)
        return FakeResponse(404, text="not found")

    monkeypatch.setattr(ca.requests, "get", fake_get)
    print("  [fixture] fake_scryfall: requests.get -> fake_get")
    return calls


def test_get_card_info_uses_mock_and_reports_colorless(fake_scryfall, monkeypatch):
    """Mocked Scryfall response flows through process_card_data -> Colorless."""
    monkeypatch.setattr(ca, "scryfall_cache", {})
    monkeypatch.setattr(ca, "save_cache", lambda *a, **k: None)

    card = ca.get_card_info("Sol Ring", 1)
    assert card is not None, "get_card_info returned None (mock not hit?)"
    assert card["name"] == "Sol Ring", f"name: got {card['name']!r}"

    assert card["color_identity_str"] == "Colorless", (
        f"color_identity_str: expected 'Colorless', got {card['color_identity_str']!r}"
    )
    bucket = ca.get_color_group_key(card["color_identity_str"])
    assert bucket == "Colorless", (
        f"graph bucket: expected 'Colorless', got {bucket!r} "
        f"(old bug produced '9-Color (CELLOORSS)')"
    )
    assert fake_scryfall, "expected at least one mocked HTTP call"
    print(f"OK  Sol Ring -> color_identity_str={card['color_identity_str']!r}, "
          f"bucket={bucket!r}, calls={fake_scryfall}")


def test_enrich_deck_with_mocked_network(fake_scryfall, monkeypatch):
    monkeypatch.setattr(ca, "scryfall_cache", {})
    monkeypatch.setattr(ca, "save_cache", lambda *a, **k: None)

    entries = [{
        "quantity": 1,
        "name": "Sol Ring",
        "set_code": None,
        "collector_number": None,
        "is_foil": False,
    }]
    enriched = ca.enrich_deck(entries)
    assert len(enriched) == 1, f"expected 1 enriched card, got {len(enriched)}"
    card = next(iter(enriched.values()))
    assert card["name"] == "Sol Ring", f"name: got {card['name']!r}"
    assert card["quantity"] == 1, f"quantity: got {card['quantity']}"
    print(f"OK  enrich_deck -> {card['name']} x{card['quantity']}")


def test_no_network_used_when_cache_hit(no_network, monkeypatch):
    """Cache hit must not touch requests.get (which is set to boom)."""
    monkeypatch.setattr(ca, "scryfall_cache", {"sol ring": SOL_RING_PAYLOAD})
    card = ca.get_card_info("Sol Ring", 1)
    assert card is not None, "get_card_info returned None on cache hit"
    assert card["color_identity_str"] == "Colorless", (
        f"cached payload: expected 'Colorless', got {card['color_identity_str']!r}"
    )
    print(f"OK  cache hit -> no HTTP, color={card['color_identity_str']!r}")