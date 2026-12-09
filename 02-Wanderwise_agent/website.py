"""
The Wanderwise website, with its travel agent: the page the customers see.

It is opened by app.py: run the demo with  streamlit run app.py
Every visitor gets their own conversation.
"""

import streamlit as st
from openai import OpenAIError

import brand
import wanderwise_agent

# The pictures next to each message, Material Symbols icons
AVATARS = {
    "user": ":material/person:",
    "assistant": ":material/support_agent:",
}

st.set_page_config(page_title="Wanderwise · Week-ends au soleil", page_icon=":material/flight_takeoff:")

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

    # The key "quote" gives this box the CSS class st-key-quote, styled in style.css
    with st.container(border=True, key="quote"):
        st.markdown(f"#### :material/receipt_long: Votre devis {quote_id} · {destination}")
        st.markdown(f":material/calendar_month: Du {departure_date} au {return_date} · {travelers} voyageur(s) · {nights} nuit(s)")
        st.markdown(f":material/flight: {flight}")
        st.markdown(f":material/hotel: {hotel}")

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
        pay_label = f"Payer {total} € (paiement simulé)"
        with st.form("payment", border=False, enter_to_submit=False):
            first_name = st.text_input("Votre prénom", placeholder="Claire")
            pay_clicked = st.form_submit_button(pay_label, type="primary", icon=":material/credit_card:")
        clean_name = first_name.strip()

        # No name, no booking: a click by mistake never books a trip
        if pay_clicked and clean_name == "":
            st.warning("Entrez votre prénom pour payer.", icon=":material/badge:")
        if pay_clicked and clean_name != "":
            reference = wanderwise_agent.confirm_booking(quote, clean_name)
            confirmation = f":material/check_circle: Paiement reçu, merci ! Votre réservation **{reference}** pour {destination} est confirmée. Bon voyage !"
            message = {"role": "assistant", "content": confirmation, "steps": []}
            st.session_state["messages"].append(message)
            st.session_state["quote"] = None
            st.session_state["just_booked"] = True
            st.rerun()
        st.caption(":material/lock: Aucune carte bancaire n'est demandée : c'est une démo.")


# ---------- Header and banner ----------

brand.show_header("Week-ends au soleil · Départs de Paris")

flight_icon = brand.icon_html("flight_takeoff")
quote_icon = brand.icon_html("bolt")
advisor_icon = brand.icon_html("support_agent")
banner = f"""
<div class="ww-hero">
    <div class="ww-tagline">Agence de voyages en ligne</div>
    <h1>Vos week-ends au soleil, préparés en 2 minutes</h1>
    <p>Dites à notre agent où et quand vous voulez partir : il compare les vols et les hôtels, et prépare votre devis.</p>
    <div class="ww-badges">
        <span>{flight_icon} Vol + hôtel</span>
        <span>{quote_icon} Devis immédiat</span>
        <span>{advisor_icon} Un conseiller si besoin</span>
    </div>
</div>
<p class="ww-disclaimer">Démo pédagogique : Wanderwise est une agence fictive. Catalogue et prix fictifs, paiement simulé.</p>
"""
st.html(banner)

# ---------- Our destinations ----------

brand.show_section_title("travel_explore", "Nos destinations", "Vol aller-retour au départ de Paris, prix par personne.")
prices = wanderwise_agent.cheapest_flights()
countries = {}
for flight in wanderwise_agent.FLIGHTS:
    countries[flight["destination"]] = flight["country"]

# One card per destination, in a grid
place_icon = brand.icon_html("location_on")
cards = []
for destination in prices:
    country = countries[destination]
    price = prices[destination]
    card = f"""
    <div class="ww-card">
        {place_icon}
        <div class="ww-city">{destination}</div>
        <div class="ww-country">{country}</div>
        <div class="ww-price">dès <strong>{price} €</strong></div>
    </div>
    """
    cards.append(card)
all_cards = "".join(cards)
grid = f'<div class="ww-destinations">{all_cards}</div>'
st.html(grid)

# ---------- The conversation with the agent ----------

brand.show_section_title(
    "forum",
    "Parlez à notre agent de voyage",
    "Il cherche dans notre catalogue, consulte le web (météo, restaurants) et prépare votre devis.",
)

for message in st.session_state["messages"]:
    role = message["role"]
    content = message["content"]
    steps = message["steps"]
    with st.chat_message(role, avatar=AVATARS[role]):
        # Show the steps the agent chose, so everyone can see it work
        if len(steps) > 0:
            step_count = len(steps)
            with st.expander(f"{step_count} étape(s) de l'agent", icon=":material/route:"):
                for step in steps:
                    st.markdown(step)
        st.markdown(content)

if st.session_state["just_booked"]:
    st.balloons()
    st.session_state["just_booked"] = False

quote = st.session_state["quote"]
if quote is not None:
    show_quote(quote)

# The new messages are drawn here, above the chat bar
new_messages_area = st.container()

# Before the first message, the chat bar stays in the page: the visitor lands on the top of the page.
# Once the conversation starts, the chat bar is pinned at the bottom of the screen,
# and the page follows the newest message.
placeholder = "Ex. : un week-end au soleil pour 2 en mars, budget 800 €"
if len(st.session_state["messages"]) == 0:
    with st.container():
        question = st.chat_input(placeholder)
else:
    question = st.chat_input(placeholder)

if question:
    user_message = {"role": "user", "content": question, "steps": []}
    st.session_state["messages"].append(user_message)
    with new_messages_area.chat_message("user", avatar=AVATARS["user"]):
        st.markdown(question)

    with new_messages_area.chat_message("assistant", avatar=AVATARS["assistant"]):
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

brand.show_footer()
