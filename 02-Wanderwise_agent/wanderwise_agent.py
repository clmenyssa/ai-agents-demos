"""
Wanderwise agent: the back-end of the demo.

The big idea: the AI talks, the code decides.
- The AI (the model) understands the customer, chooses which tool to use and in which order,
  and writes the answers.
- Our Python code checks every request, computes every price, saves the bookings
  and sends the notifications. The AI never computes a price and never takes money.

How to read this file, from top to bottom:
1. Settings: the files, the API key and the model.
2. Business rules: the prices and limits of Wanderwise, in plain Python.
3. The catalog: the flights and hotels, read from CSV files.
4. Checks and prices: plain Python, no AI.
5. The tools of the agent: the Python functions the AI can ask us to run.
   - search_offers(): find flight + hotel offers in the Wanderwise catalog
   - create_quote(): build a quote. The price is computed by our code, never by the AI.
   - get_booking(): read an existing booking (the same tool as in the lecture)
   - escalate_to_human(): hand the customer over to a sales person
   The agent also uses web_search, a tool run by OpenAI itself (weather, restaurants, events).
6. What the model knows: the description of each tool, and the instructions of the agent.
7. The agent loop: ask_agent(), the same loop as in the lecture.
8. After the conversation: confirm_booking() runs when the customer clicks "Pay".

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

# Read the secret keys: from the .env file on your computer, or from the secrets of the app online.
# A key is never written in the code.
load_dotenv()

# ---------- 1. Settings ----------

# A safety net: for one message, the agent can go back and forth with our tools at most 6 times
MAX_ROUNDS = 6

# ntfy.sh is a free service that pushes notifications to a phone.
# Install the ntfy app, subscribe to your topic, and every sale rings on your phone.
NTFY_URL = "https://ntfy.sh/"
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")  # "" means: no notification

# The files live in the same folder as this script.
# Path(__file__).parent is that folder, wherever the project is on the computer.
FOLDER = Path(__file__).parent
FLIGHTS_FILE = FOLDER / "data" / "flights.csv"  # the catalog: we only read it
HOTELS_FILE = FOLDER / "data" / "hotels.csv"  # the catalog: we only read it
BOOKINGS_FILE = FOLDER / "bookings.csv"  # one line is added when a customer pays
LEADS_FILE = FOLDER / "leads.csv"  # one line is added when the agent hands over to a sales person

# The columns of the two files we write: a small "database" in CSV files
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

# The connection to the AI. Two ways to connect:
# - your own OpenAI key (OPENAI_API_KEY): it is used first if it exists;
# - the Jedha key of the course: the Jedha server needs the name of the provider in front of the model.
# gpt-5-nano is small, fast and cheap. A bigger model talks better and costs more.
if "OPENAI_API_KEY" in os.environ:
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    MODEL = "gpt-5-nano"
else:
    client = OpenAI(
        api_key=os.environ["JEDHA_AI_API_KEY"],
        base_url=os.environ["JEDHA_AI_BASE_URL"],
    )
    MODEL = "openai/gpt-5-nano"

# ---------- 2. Business rules: our code decides the price ----------
# Change a number here and every price changes at once: there is no prompt to rewrite.

SERVICE_FEE = 29  # euros, once per booking
HIGH_SEASON_MONTHS = [7, 8, 12]  # July, August, December
HIGH_SEASON_SURCHARGE = 30  # percent added to the flights in high season
PROMO_CODES = {"JEDHA10": 10}  # promo code -> percent off the trip
MAX_TRAVELERS = 8  # bigger groups go to a sales person
MAX_NIGHTS = 14  # longer stays are refused


# ---------- 3. The catalog ----------
# A CSV file works as a small table: one line per flight, per hotel, per booking.


def load_csv(file_path):
    """Read a CSV file. Return a list of dictionaries, one per line.
    Return an empty list if the file does not exist yet."""
    rows = []
    if not file_path.exists():
        return rows

    with open(file_path, encoding="utf-8") as file:
        # DictReader uses the first line of the file (the column names) as the keys of each dictionary
        reader = csv.DictReader(file)
        for row in reader:
            rows.append(row)
    return rows


def add_csv_line(file_path, columns, row):
    """Add one line at the end of a CSV file. Create the file the first time."""
    file_is_new = not file_path.exists()
    # "a" means append: the new line goes at the end, the old lines stay
    with open(file_path, "a", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        if file_is_new:
            writer.writeheader()
        writer.writerow(row)


# Read the catalog once, when the program starts
FLIGHTS = load_csv(FLIGHTS_FILE)
HOTELS = load_csv(HOTELS_FILE)

# The list of our destinations, given to the model so it cannot invent one
# (see "enum" in the description of search_offers, part 6).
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
    """Return the cheapest round-trip flight price of every destination.
    Used by website.py for the destination cards of the home page."""
    prices = {}
    for flight in FLIGHTS:
        destination = flight["destination"]
        # A CSV file only contains text: int() turns "139" into the number 139
        price = int(flight["price_per_person"])
        if destination not in prices:
            prices[destination] = price
        if price < prices[destination]:
            prices[destination] = price
    return prices


# ---------- 4. Checks and prices: plain Python, no AI ----------
# The error messages below are written for the AI: it reads them, then corrects its request
# or explains the problem to the customer. That is why they are in French and say what to do.


def check_trip(travelers, nights, departure_date):
    """Check the details of a trip. Return an error message, or "" if everything is fine."""
    if travelers < 1:
        return "Il faut au moins un voyageur."
    if travelers > MAX_TRAVELERS:
        return f"Groupe de plus de {MAX_TRAVELERS} personnes : utilise escalate_to_human pour passer la main à un conseiller."
    if nights < 1 or nights > MAX_NIGHTS:
        return f"La durée doit être comprise entre 1 et {MAX_NIGHTS} nuits."

    # The model writes the date as text: check that it is a real date, like "2027-03-12"
    try:
        departure = datetime.date.fromisoformat(departure_date)
    except ValueError:
        return "La date de départ doit être au format AAAA-MM-JJ."

    # The AI sometimes picks a date in the past: the code refuses it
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

    # Hotel: one room for every two travelers (3 travelers need 2 rooms).
    # // is the division without decimals: (3 + 1) // 2 = 2
    rooms = (travelers + 1) // 2
    night_price = int(hotel["price_per_night"])
    hotel_total = night_price * nights * rooms

    # Promo code: a percentage off the trip, before the service fee
    trip_total = flights_total + season_surcharge + hotel_total
    discount_amount = trip_total * promo_percent / 100
    promo_discount = round(discount_amount)
    total = trip_total - promo_discount + SERVICE_FEE

    # Every line of the price, so the website can show the detail of the quote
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
    # Each test removes the flights that do not match: a flight that passes every test is kept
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
    # Same idea as flight_matches: each test removes the hotels that do not match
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
    """Used to sort the offers, cheapest first: sort() calls it on each offer to compare them."""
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


# ---------- 5. The tools of the agent ----------
# A tool is a normal Python function. It receives a dictionary of arguments chosen by the model,
# and returns a dictionary that we send back to the model.
# When something is wrong, the tool returns {"error": "..."} instead of crashing:
# the model reads the error and adapts.


def search_offers(arguments):
    """Tool: find the flight + hotel offers that match the wishes of the customer, cheapest first."""
    # 1. Read the arguments chosen by the model.
    # .get() gives a default value when the model left out an optional argument.
    travelers = arguments["travelers"]
    nights = arguments["nights"]
    departure_date = arguments["departure_date"]
    destination = arguments.get("destination", "toutes")
    max_budget = arguments.get("max_budget", 0)  # 0 means: no budget given
    direct_only = arguments.get("direct_only", False)
    near_beach = arguments.get("near_beach", False)
    boutique_only = arguments.get("boutique_only", False)

    # 2. Check the trip before searching
    error = check_trip(travelers, nights, departure_date)
    if error != "":
        return {"error": error}

    # 3. Try every flight with every hotel of the same city
    return_date = get_return_date(departure_date, nights)
    rooms = (travelers + 1) // 2
    offers = []
    for flight in FLIGHTS:
        if flight_matches(flight, destination, direct_only, travelers):
            for hotel in HOTELS:
                if hotel_matches(hotel, flight["destination"], near_beach, boutique_only, rooms):
                    # The same price function as the quote: the price shown is the price paid
                    price = compute_price(flight, hotel, travelers, nights, departure_date, 0)
                    total_price = price["total"]
                    if max_budget == 0 or total_price <= max_budget:
                        # Everything the model needs to present the offer to the customer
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

    # 4. Keep the 5 cheapest offers: a short list is easier for the model to read, and cheaper
    offers.sort(key=get_total_price)
    best_offers = offers[:5]
    if len(best_offers) == 0:
        return {"offers": [], "message": "Aucune offre ne correspond. Propose d'assouplir un critère : budget, vol direct, plage ou style d'hôtel."}
    return {"offers": best_offers}


def create_quote(arguments):
    """Tool: build the quote of the trip chosen by the customer.
    Every price comes from compute_price(), never from the AI."""
    # 1. Read the arguments chosen by the model
    flight_id = arguments["flight_id"]
    hotel_id = arguments["hotel_id"]
    travelers = arguments["travelers"]
    nights = arguments["nights"]
    departure_date = arguments["departure_date"]
    promo_code = arguments.get("promo_code", "")

    # 2. Check everything again: never trust the arguments of the model
    error = check_trip(travelers, nights, departure_date)
    if error != "":
        return {"error": error}

    # The ids come from the model: check that they exist in our catalog
    flight = find_flight(flight_id)
    hotel = find_hotel(hotel_id)
    if flight is None or hotel is None:
        return {"error": "Vol ou hôtel inconnu : utilise search_offers pour trouver des identifiants valides."}
    if hotel["city"] != flight["destination"]:
        return {"error": "Le vol et l'hôtel ne sont pas dans la même ville."}

    # Enough seats and rooms? We reuse the two functions of the search
    rooms = (travelers + 1) // 2
    flight_has_seats = flight_matches(flight, "toutes", False, travelers)
    hotel_has_rooms = hotel_matches(hotel, hotel["city"], False, False, rooms)
    if not flight_has_seats or not hotel_has_rooms:
        return {"error": "Plus assez de places dans ce vol ou dans cet hôtel. Propose une autre offre."}

    # Promo codes are checked here: the AI cannot invent one
    promo_percent = 0
    if promo_code != "":
        code = promo_code.upper()  # "jedha10" works as well as "JEDHA10"
        if code not in PROMO_CODES:
            return {"error": f"Le code promo {promo_code} n'existe pas. Aucune réduction n'est possible."}
        promo_percent = PROMO_CODES[code]

    # 3. Compute the price and the return date with our code
    price = compute_price(flight, hotel, travelers, nights, departure_date, promo_percent)
    return_date = get_return_date(departure_date, nights)

    # 4. Build the quote. The website shows it with the "Pay" button.
    # A random number is enough for a demo: a real system would take the next number in a database.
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

    # Save the lead in leads.csv: the back-office shows it in "Prospects à rappeler"
    now = datetime.datetime.now()
    row = {
        "created_at": now.strftime("%Y-%m-%d %H:%M"),
        "reason": reason,
        "summary": summary,
    }
    add_csv_line(LEADS_FILE, LEAD_COLUMNS, row)

    # Warn the sales team on their phones, then tell the model what happened
    send_notification(f"🧑‍💼 Prospect à rappeler : {reason}", summary)
    return {"status": "transmis", "message": "Un conseiller Wanderwise va reprendre contact avec le client."}


# ---------- 6. What the model knows: the tools and the instructions ----------
# The model never sees our Python code. It only reads these descriptions:
# the name of the tool, what it does, and its parameters (in the JSON Schema format).
# A clear description is what makes the model choose the right tool, with the right arguments.
# - "enum": the model can only choose one of these values
# - "required": the model must always give these arguments; the others are optional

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

# The tools given to the model with every request.
# {"type": "web_search"} is a built-in tool: OpenAI runs the web search itself,
# so there is no Python function to write for it.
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

# The instructions of the agent: its role, how it works, and its style.
# Several rules were added after a test went wrong (see "What we learned while testing" in the README).
# The rules about money are also in the code (check_trip, compute_price, PROMO_CODES):
# the instructions guide the AI, the code enforces the rules.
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
    """Run the Python function that the model asked for.
    The model only sends the NAME of a tool: here, each name leads to one of our functions."""
    if name == "search_offers":
        return search_offers(arguments)
    if name == "create_quote":
        return create_quote(arguments)
    if name == "get_booking":
        return get_booking(arguments)
    if name == "escalate_to_human":
        return escalate_to_human(arguments)
    # An unknown name gives an error message to the model, never a crash
    return {"error": f"Outil inconnu : {name}"}


# ---------- 7. The agent loop (the same loop as in the lecture) ----------
# 1. Send the message of the customer to the model, with the list of tools.
# 2. The model answers with text, or asks us to run tools.
# 3. We run the tools in Python, and send the results back to the model.
# 4. We start again, until the model writes its final answer (or after MAX_ROUNDS rounds).


def ask_agent(message, previous_response_id, show_step):
    """Send the message of the customer to the agent, and run the agent loop.
    show_step is the function used to show each step live (the status box of the website).
    Return a dictionary with the answer, the steps, the id of the last response
    (to continue the conversation), and the quote if the agent created one."""
    # The model does not know today's date: we give it in the instructions
    today = datetime.date.today()
    today_text = today.isoformat()
    instructions = f"Nous sommes le {today_text}.\n\n{AGENT_INSTRUCTIONS}"

    # Step 1. The first request: the message of the customer, with the instructions and the tools.
    # previous_response_id links this message to the previous ones: OpenAI keeps the conversation,
    # so we do not send the whole history again.
    # reasoning "low": the model thinks less before answering, so it is faster and cheaper.
    response = client.responses.create(
        model=MODEL,
        reasoning={"effort": "low"},
        instructions=instructions,
        tools=AGENT_TOOLS,
        previous_response_id=previous_response_id,
        input=message,
    )
    quote = None  # filled if the agent creates a quote
    steps = []  # every step of the agent, shown on the website

    # The agent loop: at most MAX_ROUNDS rounds, so the agent can never loop forever
    for round_number in range(MAX_ROUNDS):
        function_results = []

        # Step 2. Look at every item of the response: a web search, a function call, or the text of the answer
        for item in response.output:
            # A web search was already run by OpenAI: we only show it
            if item.type == "web_search_call":
                step = WEB_SEARCH_LABEL
                show_step(step)
                steps.append(step)

            # A function call: the model asks us to run one of our Python functions
            if item.type == "function_call":
                label = STEP_LABELS.get(item.name, item.name)
                arguments_text = item.arguments
                step = f"{label} : `{arguments_text}`"
                show_step(step)
                steps.append(step)

                # Step 3. The model sends the arguments as JSON text: json.loads turns them into a dictionary.
                # Then we run our Python function with the arguments chosen by the model.
                arguments = json.loads(arguments_text)
                result = run_tool(item.name, arguments)

                # Keep the quote, so the website can show the "Pay" button
                if item.name == "create_quote" and "quote_id" in result:
                    quote = result

                # Prepare the result for the model.
                # The call_id tells the model which of its requests this result answers.
                result_json = json.dumps(result, ensure_ascii=False)
                function_result = {
                    "type": "function_call_output",
                    "call_id": item.call_id,
                    "output": result_json,
                }
                function_results.append(function_result)

        # No function to run: the model has written its final answer, the loop stops
        if len(function_results) == 0:
            break

        # Step 4. Send the results back, so the model can continue its work:
        # it may ask for another tool, or write its answer
        response = client.responses.create(
            model=MODEL,
            reasoning={"effort": "low"},
            instructions=instructions,
            tools=AGENT_TOOLS,
            previous_response_id=response.id,
            input=function_results,
        )

    # The final answer of the agent: the text of the last response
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


# ---------- 8. After the conversation: payment and notifications ----------
# These functions are called by the website, never by the AI.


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
        "priority": 4,  # high priority: the phone rings
    }
    # A notification problem must never block a sale: we print the error and carry on
    try:
        response = requests.post(NTFY_URL, json=payload, timeout=10)  # never wait more than 10 seconds
        response.raise_for_status()  # turns an HTTP error (like 404 or 500) into an exception
    except requests.RequestException as error:
        print(f"The notification failed: {error}")
        return False
    return True


def confirm_booking(quote, first_name):
    """Runs when the customer clicks "Pay" (simulated payment).
    Save the booking, warn the sales team, and return the booking reference.
    Only a click of the customer can book a trip: the AI cannot call this function."""
    # The website already asks for a first name: this default is only a safety net
    if first_name == "":
        first_name = "Client"

    reference_number = random.randint(1000, 9999)
    reference = f"WW-{reference_number}"
    price = quote["price"]
    total = price["total"]

    # 1. Save the booking in bookings.csv: the back-office reads this file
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

    # 2. Warn the sales team on their phones
    destination = quote["destination"]
    travelers = quote["travelers"]
    nights = quote["nights"]
    departure_date = quote["departure_date"]
    title = f"💰 Nouvelle vente : {destination}, {total} €"
    message = f"{first_name} · {travelers} voyageur(s) · {nights} nuit(s) · départ le {departure_date}\nRéservation {reference}"
    send_notification(title, message)
    return reference
