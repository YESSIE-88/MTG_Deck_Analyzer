# --- SYSTEM DEPENDENCIES (Run once) ---
sudo apt update
sudo apt install python3-venv python3-full
sudo apt install libnss3 libatk-bridge2.0-0 libxcomposite1 libxdamage1 libxrandr2 libgbm1 libgtk-3-0

# --- OPTIONAL: INSTALL OLLAMA ---
# https://ollama.com
# ollama pull llama3.1

# --- VIRTUAL ENVIRONMENT SETUP ---
python3 -m venv .venv
source .venv/bin/activate

# --- INSTALL PYTHON PACKAGES ---
pip install langchain-community playwright bs4 PySide6

# --- INSTALL BROWSER (Run once) ---
playwright install chromium

# --- TO RUN THE SCRIPT ---
python script.py
