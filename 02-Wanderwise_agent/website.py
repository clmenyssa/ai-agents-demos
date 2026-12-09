"""
The Wanderwise website, with its travel agent: the page the customers see.

It is opened by app.py: run the demo with  streamlit run app.py
Every visitor gets their own conversation.
"""

import streamlit as st
from openai import OpenAIError

import wanderwise_agent

LOGO_URL = "https://ai-essentials-assets.s3.eu-west-3.amazonaws.com/M02-Generative_AI/AIE-M02-D01-Wanderwise_logo.png"

FLAGS = {
    "Portugal": "🇵🇹",
    "Espagne": "🇪🇸",
    "Grèce": "🇬🇷",
    "Italie": "🇮🇹",
    "Maroc": "🇲🇦",
}

st.set_page_config(page_title="Wanderwise · Week-ends au soleil", page_icon="✈️")

# ---------- The memory of this visitor's conversation ----------

if "messages" not in st.session_state:
    st.session_state["messages"] = []
    st.session_state["previous_response_id"] = None
    st.session_state["quote"] = None
    st.session_state["just_booked"] = False


def show_quote(quote):
    """Show the quote created by the agent, with the pay button."""
    quote_id = quote["quote_id"]
    destination = quote["destination"]
    departure_date = quote["departure_date"]
    return_date = quote["return_date"]
    travelers = quote["travelers"]
    nights = quote["nights"]
    flight = quote["flight"]
    hotel = quote["hotel"]
    price = quote["price"]
    total = price["total"]

    with st.container(border=True):
        st.markdown(f"#### 🧾 Votre devis {quote_id} · {destination}")
        st.markdown(f"📅 Du {departure_date} au {return_date} · {travelers} voyageur(s) · {nights} nuit(s)")
        st.markdown(f"✈️ {flight}")
        st.markdown(f"🏨 {hotel}")

        # Every line of the price was computed by our code, not by the AI
        flights_price = price["flights"]
        hotel_price = price["hotel"]
        rooms = price["rooms"]
        surcharge = price["high_season_surcharge"]
        discount = price["promo_discount"]
        service_fee = price["service_fee"]

        lines = []
        lines.append("| Détail | Prix |")
        lines.append("|---|---:|")
        lines.append(f"| Vols aller-retour | {flights_price} € |")
        if surcharge > 0:
            lines.append(f"| Supplément haute saison | {surcharge} € |")
        lines.append(f"| Hôtel · {rooms} chambre(s) | {hotel_price} € |")
        if discount > 0:
            lines.append(f"| Code promo | -{discount} € |")
        lines.append(f"| Frais de service | {service_fee} € |")
        lines.append(f"| **Total** | **{total} €** |")
        table = "\n".join(lines)
        st.markdown(table)

        # The agent cannot take money: the customer fills this form and clicks to pay.
        # A form sends nothing before the click, and the Enter key does not pay.
        pay_label = f"💳 Payer {total} € (paiement simulé)"
        with st.form("payment", border=False, enter_to_submit=False):
            first_name = st.text_input("Votre prénom", placeholder="Claire")
            pay_clicked = st.form_submit_button(pay_label, type="primary")
        clean_name = first_name.strip()

        # No name, no booking: a click by mistake never books a trip
        if pay_clicked and clean_name == "":
            st.warning("Entrez votre prénom pour payer.")
        if pay_clicked and clean_name != "":
            reference = wanderwise_agent.confirm_booking(quote, clean_name)
            confirmation = f"✅ Paiement reçu, merci ! Votre réservation **{reference}** pour {destination} est confirmée. Bon voyage ☀️"
            message = {"role": "assistant", "content": confirmation, "steps": []}
            st.session_state["messages"].append(message)
            st.session_state["quote"] = None
            st.session_state["just_booked"] = True
            st.rerun()
        st.caption("Aucune carte bancaire n'est demandée : c'est une démo.")


# ---------- Header ----------

st.image(LOGO_URL, width=160)
st.title("Vos week-ends au soleil, préparés en 2 minutes")
st.caption("Démo pédagogique : Wanderwise est une agence fictive. Catalogue et prix fictifs, paiement simulé.")

# ---------- Our destinations ----------

st.subheader("☀️ Nos destinations")
prices = wanderwise_agent.cheapest_flights()
countries = {}
for flight in wanderwise_agent.FLIGHTS:
    countries[flight["destination"]] = flight["country"]

columns = st.columns(4)
index = 0
for destination in prices:
    country = countries[destination]
    # A new country, not in FLAGS yet, gets a sun instead of a flag
    flag = FLAGS.get(country, "☀️")
    price = prices[destination]
    position = index % 4
    column = columns[position]
    with column:
        with st.container(border=True):
            st.markdown(f"**{flag} {destination}**")
            st.caption(f"Vol A/R dès {price} €")
    index = index + 1

# ---------- The conversation with the agent ----------

st.subheader("💬 Parlez à notre agent de voyage")
st.caption("Il cherche dans notre catalogue, consulte le web (météo, restaurants) et prépare votre devis.")

for message in st.session_state["messages"]:
    role = message["role"]
    content = message["content"]
    steps = message["steps"]
    with st.chat_message(role):
        # Show the steps the agent chose, so everyone can see it work
        if len(steps) > 0:
            step_count = len(steps)
            with st.expander(f"🤖 {step_count} étape(s) de l'agent"):
                for step in steps:
                    st.markdown(step)
        st.markdown(content)

if st.session_state["just_booked"]:
    st.balloons()
    st.session_state["just_booked"] = False

quote = st.session_state["quote"]
if quote is not None:
    show_quote(quote)

question = st.chat_input("Ex. : un week-end au soleil pour 2 en mars, budget 800 €")
if question:
    user_message = {"role": "user", "content": question, "steps": []}
    st.session_state["messages"].append(user_message)
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        # The status box shows each step of the agent while it works
        with st.status("L'agent Wanderwise travaille...", expanded=True) as status:
            previous_response_id = st.session_state["previous_response_id"]
            try:
                result = wanderwise_agent.ask_agent(question, previous_response_id, status.write)
            except OpenAIError as error:
                print(f"The agent failed: {error}")
                result = {
                    "answer": "Désolé, notre agent ne répond pas pour le moment. Réessayez dans un instant.",
                    "steps": [],
                    "response_id": previous_response_id,
                    "quote": None,
                }

    agent_message = {"role": "assistant", "content": result["answer"], "steps": result["steps"]}
    st.session_state["messages"].append(agent_message)
    st.session_state["previous_response_id"] = result["response_id"]
    if result["quote"] is not None:
        st.session_state["quote"] = result["quote"]

    # Show the whole page again, in order: messages, then the quote
    st.rerun()
