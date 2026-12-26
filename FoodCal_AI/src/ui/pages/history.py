"""The meal log on a page of its own, https://tyellow.me/history: Streamlit takes the address from this file's name.

It shows what this browser has logged, like the window that opens over the app (src/ui/history.py).
"""
import sys
from pathlib import Path

# Streamlit may start with this file, when someone opens the address directly.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.ui.app import history_page

history_page()
