"""
Which visitors' content may go to Google's Gemini.

Yarnboard uses Gemini's free plan, and Google's terms allow only the paid
plan for users in the European Economic Area, Switzerland and the UK
(https://ai.google.dev/gemini-api/terms, "Use Restrictions"). So a request
from one of those countries, or from a country we can't tell, only ever
goes to Groq. The privacy policy (frontend/src/pages/PrivacyPage.tsx)
promises this: change the two together.

The rule follows the person making the request, not the pattern's author.
"""

import os

from flask import has_request_context

from .extensions import visitor_country

# Set to "true" to turn the rule off: once the Gemini key's project has
# billing turned on (the paid plan is allowed everywhere), or on your own
# machine, where no Worker tells us the country.
ALL_COUNTRIES_ENV = "GEMINI_ALL_COUNTRIES"

# ISO 3166-1 codes, as Cloudflare reports them.
PAID_PLAN_ONLY_COUNTRIES = frozenset(
    # European Union
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE "
    # Parts of the EU with a code of their own: Åland, French Guiana,
    # Guadeloupe, Martinique, Mayotte, Réunion, Saint Martin
    "AX GF GP MQ YT RE MF "
    # The rest of the EEA, then Switzerland and the UK
    "IS LI NO CH GB".split()
)


def gemini_allowed_for_visitor() -> bool:
    """Whether the current request's content may go to Gemini. True outside
    a request (a command-line script): there is no visitor then."""
    if (os.environ.get(ALL_COUNTRIES_ENV) or "").strip().lower() == "true":
        return True
    if not has_request_context():
        return True
    country = visitor_country()
    return country is not None and country not in PAID_PLAN_ONLY_COUNTRIES
