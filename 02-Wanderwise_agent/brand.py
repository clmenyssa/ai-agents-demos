"""
The Wanderwise brand, shared by every page: the logo, the style sheet, the icons.

The colors and fonts of the theme are in .streamlit/config.toml.
The style of our own blocks (header, banner, cards, footer) is in style.css.

Icons: we use Google Material Symbols, no emojis.
- In a Streamlit text or widget, write ":material/flight_takeoff:".
- In our own HTML, use icon_html("flight_takeoff").
Find the names on https://fonts.google.com/icons
"""

from pathlib import Path

import streamlit as st

LOGO_URL = "https://ai-essentials-assets.s3.eu-west-3.amazonaws.com/M02-Generative_AI/AIE-M02-D01-Wanderwise_logo.png"
STYLE_FILE = Path(__file__).parent / "style.css"


def load_style():
    """Add style.css to the page. It takes no space on the page."""
    st.html(STYLE_FILE)


def icon_html(name):
    """Return the HTML of a Material Symbols icon, for our own HTML blocks."""
    return f'<span class="ww-icon">{name}</span>'


def show_header(note):
    """Show the logo, with a short note on the right."""
    header = f"""
    <div class="ww-header">
        <img class="ww-logo" src="{LOGO_URL}" alt="Wanderwise Paris">
        <span class="ww-header-note">{note}</span>
    </div>
    """
    st.html(header)


def show_section_title(icon_name, title, note):
    """Show a section title with its icon and golden line, and a short note under it."""
    icon = icon_html(icon_name)
    section = f"""
    <div class="ww-section">{icon} {title}</div>
    <p class="ww-section-note">{note}</p>
    """
    st.html(section)


def show_footer():
    """Show the footer of the page."""
    footer = """
    <div class="ww-footer">
        Wanderwise · Paris · Démo pédagogique : agence fictive, catalogue et prix fictifs, paiement simulé.
    </div>
    """
    st.html(footer)
