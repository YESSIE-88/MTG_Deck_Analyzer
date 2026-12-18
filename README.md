# MTG Deck Analyzer

A script to analyze the **price and color distribution** of a Magic: The Gathering deck.

- Uses the [Scryfall API](https://scryfall.com/docs/api) to look up card data, prices, and color identity.
- Input a Moxfield EDH deck into `my_deck.txt`.
- Supports specific printings and foil tracking (`(SET) NUMBER *F*` format).
- Outputs a deck summary, a price-by-color-identity graph, a random card showcase, and a JSON export.

## Requirements

- Python 3.10+
- A `my_deck.txt` file in the project root (Moxfield export format — see below)

## Setup

Do this once:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt