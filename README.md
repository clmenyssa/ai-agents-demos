# AI agents demo: Wanderwise ✈️

You already use ChatGPT or Claude every day. This demo shows what Python adds: an agent that works on a company website, uses the company's own data and rules, and acts in its systems.

**[02 · Wanderwise agent](02-Wanderwise_agent/README.md)**: a fictional travel company sells trips on its website. The agent searches the catalog, checks the weather on the web and prepares a quote. The customer pays in one click (simulated payment), and the sales team sees the sale live.

The rule behind it: **let the AI talk, let the code decide.** The model chooses its tools; the code computes the prices, takes the payment and sets the limits.

The take-away: ChatGPT to explore, no-code to test fast, code to run in production.

## Run it

**On your computer:** see [02-Wanderwise_agent/README.md](02-Wanderwise_agent/README.md). The keys go in a `.env` file, which is never saved in Git.

**Online, for a class with people at home:** host `02-Wanderwise_agent/app.py` on Streamlit Community Cloud, with your keys and an `ACCESS_CODE` in its secrets. The steps are in the README of the demo. No key is ever written in the code.
