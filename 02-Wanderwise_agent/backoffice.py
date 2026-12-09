"""
The Wanderwise back-office: what the sales team sees, live.

It is opened by app.py, at the address /backoffice (for example http://localhost:8501/backoffice).
It runs on the same server as the website, so it sees every booking.
"""

import streamlit as st

import brand
import wanderwise_agent

st.set_page_config(page_title="Wanderwise · Back-office", page_icon=":material/monitoring:", layout="wide")
brand.show_header("Back-office · Équipe commerciale")
st.title(":material/monitoring: Tableau de bord des ventes")
st.caption("Les ventes et les prospects arrivent ici en direct (mise à jour toutes les 5 secondes).")


@st.fragment(run_every="5s")
def show_sales():
    bookings = wanderwise_agent.load_csv(wanderwise_agent.BOOKINGS_FILE)
    leads = wanderwise_agent.load_csv(wanderwise_agent.LEADS_FILE)

    # The key figures
    revenue = 0
    for booking in bookings:
        total = int(booking["total"])
        revenue = revenue + total

    booking_count = len(bookings)
    if booking_count > 0:
        average_basket = revenue // booking_count
    else:
        average_basket = 0
    lead_count = len(leads)

    column_1, column_2, column_3, column_4 = st.columns(4)
    column_1.metric("Chiffre d'affaires", f"{revenue} €", icon=":material/euro:", border=True)
    column_2.metric("Réservations", booking_count, icon=":material/confirmation_number:", border=True)
    column_3.metric("Panier moyen", f"{average_basket} €", icon=":material/shopping_basket:", border=True)
    column_4.metric("Prospects à rappeler", lead_count, icon=":material/call:", border=True)

    # Show the newest first
    bookings.reverse()
    leads.reverse()

    st.subheader(":material/receipt_long: Dernières ventes")
    if booking_count == 0:
        st.info("Pas encore de vente. Ouvrez le site et parlez à l'agent !", icon=":material/info:")
    else:
        table = []
        for booking in bookings:
            total = int(booking["total"])
            line = {
                "Heure": booking["booked_at"],
                "Référence": booking["reference"],
                "Client": booking["first_name"],
                "Destination": booking["destination"],
                "Départ": booking["departure_date"],
                "Voyageurs": booking["travelers"],
                "Nuits": booking["nights"],
                "Total (€)": total,
            }
            table.append(line)
        st.dataframe(table, hide_index=True)

    st.subheader(":material/support_agent: Prospects à rappeler")
    if lead_count == 0:
        st.info("Aucun prospect pour l'instant.", icon=":material/info:")
    else:
        table = []
        for lead in leads:
            line = {
                "Heure": lead["created_at"],
                "Raison": lead["reason"],
                "Demande": lead["summary"],
            }
            table.append(line)
        st.dataframe(table, hide_index=True)


show_sales()
