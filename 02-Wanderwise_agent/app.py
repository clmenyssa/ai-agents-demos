"""
The Wanderwise demo: the customer website and the sales back-office, in one app.

Run it with:  streamlit run app.py
- the website:     http://localhost:8501
- the back-office: http://localhost:8501/backoffice

Both pages run on the same server, so the back-office sees every booking made on the website.
"""

import os

import streamlit as st
from dotenv import load_dotenv

import brand

load_dotenv()

# The Wanderwise style, on every page (the colors are in .streamlit/config.toml)
brand.load_style()

# Online, an access code protects your API key: only your class can talk to the agent.
# On your computer, leave ACCESS_CODE out of the .env file and the demo stays open.
ACCESS_CODE = os.environ.get("ACCESS_CODE", "")

website_page = st.Page("website.py", title="Wanderwise", icon=":material/flight_takeoff:", default=True)
backoffice_page = st.Page("backoffice.py", title="Back-office", icon=":material/monitoring:", url_path="backoffice")

# No menu: the customers see the website, the sales team opens /backoffice
navigation = st.navigation([website_page, backoffice_page], position="hidden")

if "unlocked" not in st.session_state:
    st.session_state["unlocked"] = False

# Ask for the code before showing any page
if ACCESS_CODE != "" and not st.session_state["unlocked"]:
    st.set_page_config(page_title="Wanderwise", page_icon=":material/flight_takeoff:")
    brand.show_header("Démo pédagogique")
    st.subheader(":material/lock: Accès à la démo")
    st.caption("Entrez le code d'accès donné en cours.")
    typed_code = st.text_input("Code d'accès", type="password")
    if typed_code == ACCESS_CODE:
        st.session_state["unlocked"] = True
        st.rerun()
    if typed_code != "":
        st.error("Ce n'est pas le bon code.", icon=":material/block:")
    st.stop()

# Without an API key, explain what to do instead of crashing
has_openai_key = "OPENAI_API_KEY" in os.environ
has_jedha_key = "JEDHA_AI_API_KEY" in os.environ
if not has_openai_key and not has_jedha_key:
    st.set_page_config(page_title="Wanderwise", page_icon=":material/flight_takeoff:")
    st.error(
        "Aucune clé API. En local, ajoutez OPENAI_API_KEY dans le fichier .env. "
        "En ligne, ajoutez-la dans les secrets de l'application (Settings → Secrets).",
        icon=":material/key:",
    )
    st.stop()

navigation.run()
