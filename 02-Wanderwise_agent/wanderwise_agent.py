"""
Wanderwise agent: the back-end of the demo.

The agent talks with the customer and decides which tool to use, and in which order.
Its tools are plain Python functions:
- search_offers(): find flight + hotel offers in the Wanderwise catalog
- create_quote(): build a quote. The price is computed by our code, never by the AI.
- get_booking(): read an existing booking (the same tool as in the lecture)
- escalate_to_human(): hand the customer over to a sales person
It also uses the built-in web_search tool for the weather, restaurants and events.

confirm_booking() runs when the customer clicks "Pay": the agent cannot take money itself.

Wanderwise is a fictional travel company. Its flights, hotels and prices are fictional.
"""

import csv
import datetime
import json
import os
import random
from pathlib import Path

import requests
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# ---------- Settings ----------

MAX_ROUNDS = 6  # the model is chosen below, with the API key
NTFY_URL = "https://ntfy.sh/"
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")

# The files live in the same folder as this script
FOLDER = Path(__file__).parent
FLIGHTS_FILE = FOLDER / "data" / "flights.csv"
HOTELS_FILE = FOLDER / "data" / "hotels.csv"
BOOKINGS_FILE = FOLDER / "bookings.csv"
LEADS_FILE = FOLDER / "leads.csv"

BOOKING_COLUMNS = [
    "booked_at",
    "reference",
    "first_name",
    "destination",
    "flight",
    "hotel",
    "departure_date",
    "return_date",
    "travelers",
    "nights",
    "total",
]
LEAD_COLUMNS = ["created_at", "reason", "summary"]

# Two ways to connect: your own OpenAI key, or the Jedha key of the course.
# The Jedha server needs the name of the provider in front of the model.
if "OPENAI_API_KEY" in os.environ:
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    MODEL = "gpt-5-nano"
else:
    client = OpenAI(
        api_key=os.environ["JEDHA_AI_API_KEY"],
        base_url=os.environ["JEDHA_AI_BASE_URL"],
    )
    MODEL = "openai/gpt-5-nano"

# ---------- Business rules: our code decides the price ----------

SERVICE_FEE = 29  # euros, once per booking
HIGH_SEASON_MONTHS = [7, 8, 12]  # July, August, December
HIGH_SEASON_SURCHARGE = 30  # percent added to the flights in high season
PROMO_CODES = {"JEDHA10": 10}  # promo code -> percent off the trip
MAX_TRAVELERS = 8  # bigger groups go to a sales person
MAX_NIGHTS = 14


# ---------- The catalog ----------


def load_csv(file_path):
    """Read a CSV file. Return a list of dictionaries, one per line.
    Return an empty list if the file does not exist yet."""
    rows = []
    if not file_path.exists():
        return rows

    with open(file_path, encoding="utf-8") as file:
        reader = csv.DictReader(file)
        for row in reader:
            rows.append(row)
    return rows


def add_csv_line(file_path, columns, row):
    """Add one line at the end of a CSV file. Create the file the first time."""
    file_is_new = not file_path.exists()
    with open(file_path, "a", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        if file_is_new:
            writer.writeheader()
        writer.writerow(row)


FLIGHTS = load_csv(FLIGHTS_FILE)
HOTELS = load_csv(HOTELS_FILE)

# The list of our destinations, given to the model so it cannot invent one.
# "toutes" means: search in every city.
DESTINATIONS = []
for catalog_flight in FLIGHTS:
    if catalog_flight["destination"] not in DESTINATIONS:
        DESTINATIONS.append(catalog_flight["destination"])
DESTINATION_CHOICES = DESTINATIONS + ["toutes"]


def find_flight(flight_id):
    """Return the flight with this id, or None."""
    for flight in FLIGHTS:
        if flight["flight_id"] == flight_id:
            return flight
    return None


def find_hotel(hotel_id):
    """Return the hotel with this id, or None."""
    for hotel in HOTELS:
        if hotel["hotel_id"] == hotel_id:
            return hotel
    return None


def cheapest_flights():
    """Return the cheapest round-trip flight price of every destination, for the home page."""
    prices = {}
    for flight in FLIGHTS:
        destination = flight["destination"]
        price = int(flight["price_per_person"])
        if destination not in prices:
            prices[destination] = price
        if price < prices[destination]:
            prices[destination] = price
    return prices


# ---------- Checks and prices: plain Python, no AI ----------


def check_trip(travelers, nights, departure_date):
    """Check the details of a trip. Return an error message, or "" if everything is fine."""
    if travelers < 1:
        return "Il faut au moins un voyageur."
    if travelers > MAX_TRAVELERS:
        return f"Groupe de plus de {MAX_TRAVELERS} personnes : utilise escalate_to_human pour passer la main à un conseiller."
    if nights < 1 or nights > MAX_NIGHTS:
        return f"La durée doit être comprise entre 1 et {MAX_NIGHTS} nuits."

    try:
        departure = datetime.date.fromisoformat(departure_date)
    except ValueError:
        return "La date de départ doit être au format AAAA-MM-JJ."

    today = datetime.date.today()
    if departure <= today:
        return "La date de départ doit être dans le futur."
    return ""


def get_return_date(departure_date, nights):
    """Compute the return date: the AI is bad at counting days, the code is not."""
    departure = datetime.date.fromisoformat(departure_date)
    stay = datetime.timedelta(days=nights)
    return_day = departure + stay
    return_date = return_day.isoformat()
    return return_date


def compute_price(flight, hotel, travelers, nights, departure_date, promo_percent):
    """Compute every line of the price. This is the only place where prices are computed."""
    departure = datetime.date.fromisoformat(departure_date)

    # Flights: one seat per traveler, more expensive in high season
    flight_price = int(flight["price_per_person"])
    flights_total = flight_price * travelers
    season_surcharge = 0
    if departure.month in HIGH_SEASON_MONTHS:
        surcharge = flights_total * HIGH_SEASON_SURCHARGE / 100
        season_surcharge = round(surcharge)

    # Hotel: one room for every two travelers (3 travelers need 2 rooms)
    rooms = (travelers + 1) // 2
    night_price = int(hotel["price_per_night"])
    hotel_total = night_price * nights * rooms

    # Promo code: a percentage off the trip, before the service fee
    trip_total = flights_total + season_surcharge + hotel_total
    discount_amount = trip_total * promo_percent / 100
    promo_discount = round(discount_amount)
    total = trip_total - promo_discount + SERVICE_FEE

    price = {
        "flights": flights_total,
        "high_season_surcharge": season_surcharge,
        "hotel": hotel_total,
        "rooms": rooms,
        "promo_discount": promo_discount,
        "service_fee": SERVICE_FEE,
        "total": total,
    }
    return price


def flight_matches(flight, destination, direct_only, travelers):
    """Return True if the flight matches the wishes of the customer and has enough seats."""
    if destination != "toutes" and flight["destination"] != destination:
        return False
    if direct_only and flight["direct"] != "oui":
        return False
    seats_left = int(flight["seats_left"])
    if seats_left < travelers:
        return False
    return True


def hotel_matches(hotel, city, near_beach, boutique_only, rooms):
    """Return True if the hotel matches the wishes of the customer and has enough rooms."""
    if hotel["city"] != city:
        return False
    if near_beach and hotel["near_beach"] != "oui":
        return False
    if boutique_only and hotel["style"] != "boutique":
        return False
    rooms_left = int(hotel["rooms_left"])
    if rooms_left < rooms:
        return False
    return True


def get_total_price(offer):
    """Used to sort the offers, cheapest first."""
    return offer["total_price"]


def describe_flight(flight):
    """Return a flight in one line of text, for the quote."""
    airline = flight["airline"]
    airport = flight["departure_airport"]
    outbound_time = flight["outbound_time"]
    return_time = flight["return_time"]
    duration = flight["duration"]
    return f"{airline} · {airport} · aller {outbound_time}, retour {return_time} · {duration}"


def describe_hotel(hotel):
    """Return a hotel in one line of text, for the quote."""
    name = hotel["name"]
    stars = hotel["stars"]
    description = hotel["description"]
    return f"{name} · {stars} étoiles · {description}"


# ---------- The tools of the agent ----------


def search_offers(arguments):
    """Tool: find the flight + hotel offers that match the wishes of the customer, cheapest first."""
    travelers = arguments["travelers"]
    nights = arguments["nights"]
    departure_date = arguments["departure_date"]
    destination = arguments.get("destination", "toutes")
    max_budget = arguments.get("max_budget", 0)
    direct_only = arguments.get("direct_only", False)
    near_beach = arguments.get("near_beach", False)
    boutique_only = arguments.get("boutique_only", False)

    error = check_trip(travelers, nights, departure_date)
    if error != "":
        return {"error": error}

    # Try every flight with every hotel of the same city
    return_date = get_return_date(departure_date, nights)
    rooms = (travelers + 1) // 2
    offers = []
    for flight in FLIGHTS:
        if flight_matches(flight, destination, direct_only, travelers):
            for hotel in HOTELS:
                if hotel_matches(hotel, flight["destination"], near_beach, boutique_only, rooms):
                    price = compute_price(flight, hotel, travelers, nights, departure_date, 0)
                    total_price = price["total"]
                    if max_budget == 0 or total_price <= max_budget:
                        offer = {
                            "flight_id": flight["flight_id"],
                            "hotel_id": hotel["hotel_id"],
                            "destination": flight["destination"],
                            "country": flight["country"],
                            "airline": flight["airline"],
                            "direct": flight["direct"],
                            "outbound_time": flight["outbound_time"],
                            "return_time": flight["return_time"],
                            "duration": flight["duration"],
                            "departure_date": departure_date,
                            "return_date": return_date,
                            "hotel": hotel["name"],
                            "stars": hotel["stars"],
                            "style": hotel["style"],
                            "near_beach": hotel["near_beach"],
                            "hotel_description": hotel["description"],
                            "total_price": total_price,
                        }
                        offers.append(offer)

    offers.sort(key=get_total_price)
    best_offers = offers[:5]
    if len(best_offers) == 0:
        return {"offers": [], "message": "Aucune offre ne correspond. Propose d'assouplir un critère : budget, vol direct, plage ou style d'hôtel."}
    return {"offers": best_offers}


def create_quote(arguments):
    """Tool: build the quote of the trip chosen by the customer.
    Every price comes from compute_price(), never from the AI."""
    flight_id = arguments["flight_id"]
    hotel_id = arguments["hotel_id"]
    travelers = arguments["travelers"]
    nights = arguments["nights"]
    departure_date = arguments["departure_date"]
    promo_code = arguments.get("promo_code", "")

    error = check_trip(travelers, nights, departure_date)
    if error != "":
        return {"error": error}

    flight = find_flight(flight_id)
    hotel = find_hotel(hotel_id)
    if flight is None or hotel is None:
        return {"error": "Vol ou hôtel inconnu : utilise search_offers pour trouver des identifiants valides."}
    if hotel["city"] != flight["destination"]:
        return {"error": "Le vol et l'hôtel ne sont pas dans la même ville."}

    rooms = (travelers + 1) // 2
    flight_has_seats = flight_matches(flight, "toutes", False, travelers)
    hotel_has_rooms = hotel_matches(hotel, hotel["city"], False, False, rooms)
    if not flight_has_seats or not hotel_has_rooms:
        return {"error": "Plus assez de places dans ce vol ou dans cet hôtel. Propose une autre offre."}

    # Promo codes are checked here: the AI cannot invent one
    promo_percent = 0
    if promo_code != "":
        code = promo_code.upper()
        if code not in PROMO_CODES:
            return {"error": f"Le code promo {promo_code} n'existe pas. Aucune réduction n'est possible."}
        promo_percent = PROMO_CODES[code]

    price = compute_price(flight, hotel, travelers, nights, departure_date, promo_percent)
    return_date = get_return_date(departure_date, nights)

    quote_number = random.randint(1000, 9999)
    quote = {
        "quote_id": f"Q-{quote_number}",
        "destination": flight["destination"],
        "country": flight["country"],
        "flight": describe_flight(flight),
        "hotel": describe_hotel(hotel),
        "departure_date": departure_date,
        "return_date": return_date,
        "travelers": travelers,
        "nights": nights,
        "promo_code": promo_code,
        "price": price,
    }
    return quote


def get_booking(arguments):
    """Tool: return a booking if the reference exists, an error message otherwise."""
    reference = arguments["reference"]
    bookings = load_csv(BOOKINGS_FILE)
    for booking in bookings:
        if booking["reference"] == reference:
            return booking
    return {"error": "Aucune réservation avec cette référence."}


def escalate_to_human(arguments):
    """Tool: hand the customer over to a sales person, and warn the sales team."""
    reason = arguments["reason"]
    summary = arguments["summary"]

    now = datetime.datetime.now()
    row = {
        "created_at": now.strftime("%Y-%m-%d %H:%M"),
        "reason": reason,
        "summary": summary,
    }
    add_csv_line(LEADS_FILE, LEAD_COLUMNS, row)
    send_notification(f"🧑‍💼 Prospect à rappeler : {reason}", summary)
    return {"status": "transmis", "message": "Un conseiller Wanderwise va reprendre contact avec le client."}


# What the model knows about each tool: its name, what it does, and its parameters
search_offers_tool = {
    "type": "function",
    "name": "search_offers",
    "description": "Cherche dans le catalogue Wanderwise les offres vol aller-retour + hôtel au départ de Paris. Renvoie les 5 offres les moins chères avec leur prix total pour tout le groupe.",
    "parameters": {
        "type": "object",
        "properties": {
            "travelers": {"type": "integer", "description": "Nombre de voyageurs"},
            "nights": {"type": "integer", "description": "Nombre de nuits"},
            "departure_date": {"type": "string", "description": "Date de départ, au format AAAA-MM-JJ"},
            "destination": {
                "type": "string",
                "enum": DESTINATION_CHOICES,
                "description": "Ville de destination, ou « toutes » si le client n'a pas choisi de ville",
            },
            "max_budget": {"type": "integer", "description": "Budget maximum en euros pour tout le groupe"},
            "direct_only": {"type": "boolean", "description": "True pour garder seulement les vols directs"},
            "near_beach": {"type": "boolean", "description": "True pour garder seulement les hôtels près d'une plage"},
            "boutique_only": {"type": "boolean", "description": "True pour garder seulement les boutique-hôtels"},
        },
        "required": ["travelers", "nights", "departure_date"],
    },
}

create_quote_tool = {
    "type": "function",
    "name": "create_quote",
    "description": "Crée le devis de l'offre choisie par le client. Le prix est calculé par Wanderwise. Un bouton de paiement s'affiche ensuite pour le client.",
    "parameters": {
        "type": "object",
        "properties": {
            "flight_id": {"type": "string", "description": "Identifiant du vol, par exemple FL-LIS-1"},
            "hotel_id": {"type": "string", "description": "Identifiant de l'hôtel, par exemple HT-LIS-2"},
            "travelers": {"type": "integer", "description": "Nombre de voyageurs"},
            "nights": {"type": "integer", "description": "Nombre de nuits"},
            "departure_date": {"type": "string", "description": "Date de départ, au format AAAA-MM-JJ"},
            "promo_code": {"type": "string", "description": "Code promo donné par le client, s'il en a un"},
        },
        "required": ["flight_id", "hotel_id", "travelers", "nights", "departure_date"],
    },
}

get_booking_tool = {
    "type": "function",
    "name": "get_booking",
    "description": "Lit une réservation Wanderwise à partir de sa référence, par exemple WW-1042.",
    "parameters": {
        "type": "object",
        "properties": {
            "reference": {"type": "string", "description": "La référence de la réservation, par exemple WW-1042"},
        },
        "required": ["reference"],
    },
}

escalate_to_human_tool = {
    "type": "function",
    "name": "escalate_to_human",
    "description": "Transmet la demande à un conseiller Wanderwise, qui rappellera le client.",
    "parameters": {
        "type": "object",
        "properties": {
            "reason": {"type": "string", "description": "La raison en quelques mots, par exemple : groupe de 20 personnes"},
            "summary": {"type": "string", "description": "Le résumé de la demande du client pour le conseiller"},
        },
        "required": ["reason", "summary"],
    },
}

AGENT_TOOLS = [
    search_offers_tool,
    create_quote_tool,
    get_booking_tool,
    escalate_to_human_tool,
    {"type": "web_search"},
]

# What the website shows while the agent works.
# ":material/luggage:" is a Material Symbols icon, drawn by Streamlit.
STEP_LABELS = {
    "search_offers": ":material/luggage: Recherche dans le catalogue Wanderwise",
    "create_quote": ":material/calculate: Calcul du devis",
    "get_booking": ":material/folder_open: Lecture de la réservation",
    "escalate_to_human": ":material/support_agent: Transmission à un conseiller",
}
WEB_SEARCH_LABEL = ":material/travel_explore: Recherche sur le web"

AGENT_INSTRUCTIONS = """Tu es l'agent de voyage en ligne de Wanderwise, une agence qui vend des courts séjours au soleil au départ de Paris (vol aller-retour + hôtel).
Ton objectif : aider le client à choisir un voyage, puis créer son devis.

Comment travailler :
- Pour chercher des offres, il te faut le nombre de voyageurs, la date de départ et le nombre de nuits. S'il en manque, pose la question.
- Si le client donne une date sans l'année, prends la prochaine fois que cette date arrive (jamais une date passée), sans lui redemander.
- Utilise search_offers pour trouver les vols et les hôtels du catalogue. Si le client n'a pas choisi de ville, cherche dans toutes les villes. Ne propose jamais un vol, un hôtel ou un prix qui ne vient pas de tes outils.
- Utilise la recherche web pour la météo, les restaurants, les quartiers et les événements sur place.
- Quand le client a choisi une offre, crée le devis avec create_quote. Le devis et un bouton « Payer » s'affichent alors sous ta réponse : invite le client à vérifier le devis et à cliquer sur ce bouton. Tu ne peux pas encaisser toi-même.
- Tu ne peux accorder aucune réduction. Seul un code promo accepté par create_quote donne une réduction.
- Dès que le client annonce un groupe de plus de 8 personnes, une demande spéciale (mariage, séminaire...) ou veut parler à un humain, utilise escalate_to_human tout de suite, sans poser d'autres questions. Ensuite, dis seulement qu'un conseiller va le recontacter, sans promettre ce que le conseiller fera.
- Pour une réservation existante (référence WW-xxxx), utilise get_booking.
- Ne propose jamais un service que tes outils ne permettent pas (envoyer un e-mail, modifier ou annuler une réservation...).

Style : réponds en français, vouvoie le client, de façon chaleureuse et courte (6 phrases au maximum), avec des listes à puces pour comparer des offres. N'utilise jamais d'emoji. Donne toujours le prix total pour tout le groupe."""


def run_tool(name, arguments):
    """Run the Python function that the model asked for."""
    if name == "search_offers":
        return search_offers(arguments)
    if name == "create_quote":
        return create_quote(arguments)
    if name == "get_booking":
        return get_booking(arguments)
    if name == "escalate_to_human":
        return escalate_to_human(arguments)
    return {"error": f"Outil inconnu : {name}"}


# ---------- The agent loop (the same loop as in the lecture) ----------


def ask_agent(message, previous_response_id, show_step):
    """Send the message of the customer to the agent, and run the agent loop.
    show_step is the function used to show each step live (the status box of the website).
    Return a dictionary with the answer, the steps, the id of the last response
    (to continue the conversation), and the quote if the agent created one."""
    # The model does not know today's date: we give it
    today = datetime.date.today()
    today_text = today.isoformat()
    instructions = f"Nous sommes le {today_text}.\n\n{AGENT_INSTRUCTIONS}"

    # First request: the message of the customer, after the previous messages
    response = client.responses.create(
        model=MODEL,
        reasoning={"effort": "low"},
        instructions=instructions,
        tools=AGENT_TOOLS,
        previous_response_id=previous_response_id,
        input=message,
    )
    quote = None
    steps = []

    # The agent loop: at most MAX_ROUNDS rounds, so the agent can never loop forever
    for round_number in range(MAX_ROUNDS):
        function_results = []

        # Look at every step the model took in this round
        for item in response.output:
            if item.type == "web_search_call":
                step = WEB_SEARCH_LABEL
                show_step(step)
                steps.append(step)
            if item.type == "function_call":
                label = STEP_LABELS.get(item.name, item.name)
                arguments_text = item.arguments
                step = f"{label} : `{arguments_text}`"
                show_step(step)
                steps.append(step)

                # Run your Python function with the arguments chosen by the model
                arguments = json.loads(arguments_text)
                result = run_tool(item.name, arguments)

                # Keep the quote, so the website can show the "Pay" button
                if item.name == "create_quote" and "quote_id" in result:
                    quote = result

                # Prepare the result for the model
                result_json = json.dumps(result, ensure_ascii=False)
                function_result = {
                    "type": "function_call_output",
                    "call_id": item.call_id,
                    "output": result_json,
                }
                function_results.append(function_result)

        # No function to run: the model has written its final answer
        if len(function_results) == 0:
            break

        # Send the results back, so the model can continue its work
        response = client.responses.create(
            model=MODEL,
            reasoning={"effort": "low"},
            instructions=instructions,
            tools=AGENT_TOOLS,
            previous_response_id=response.id,
            input=function_results,
        )

    answer = response.output_text
    response_id = response.id
    if answer == "":
        # The agent used all its rounds without answering: start a new conversation
        answer = "Désolé, je me suis perdu dans mes recherches. Pouvez-vous reformuler votre demande ?"
        response_id = None

    result = {
        "answer": answer,
        "steps": steps,
        "response_id": response_id,
        "quote": quote,
    }
    return result


# ---------- After the conversation: payment and notifications ----------


def send_notification(title, message):
    """Push a notification to the phones of the sales team.
    Return True if it was sent."""
    if NTFY_TOPIC == "":
        print("No NTFY_TOPIC in the .env file: notification skipped.")
        return False

    payload = {
        "topic": NTFY_TOPIC,
        "title": title,
        "message": message,
        "priority": 4,
    }
    try:
        response = requests.post(NTFY_URL, json=payload, timeout=10)
        response.raise_for_status()
    except requests.RequestException as error:
        print(f"The notification failed: {error}")
        return False
    return True


def confirm_booking(quote, first_name):
    """Runs when the customer clicks "Pay" (simulated payment).
    Save the booking, warn the sales team, and return the booking reference."""
    if first_name == "":
        first_name = "Client"

    reference_number = random.randint(1000, 9999)
    reference = f"WW-{reference_number}"
    price = quote["price"]
    total = price["total"]

    now = datetime.datetime.now()
    row = {
        "booked_at": now.strftime("%Y-%m-%d %H:%M"),
        "reference": reference,
        "first_name": first_name,
        "destination": quote["destination"],
        "flight": quote["flight"],
        "hotel": quote["hotel"],
        "departure_date": quote["departure_date"],
        "return_date": quote["return_date"],
        "travelers": quote["travelers"],
        "nights": quote["nights"],
        "total": total,
    }
    add_csv_line(BOOKINGS_FILE, BOOKING_COLUMNS, row)

    destination = quote["destination"]
    travelers = quote["travelers"]
    nights = quote["nights"]
    departure_date = quote["departure_date"]
    title = f"💰 Nouvelle vente : {destination}, {total} €"
    message = f"{first_name} · {travelers} voyageur(s) · {nights} nuit(s) · départ le {departure_date}\nRéservation {reference}"
    send_notification(title, message)
    return reference
