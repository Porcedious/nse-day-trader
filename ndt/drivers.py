"""Current-affairs drivers (HANDOFF 10.5): what moves a sector, and which outside forces are in the news.

  industry(symbol)   NSE's industry for a share, from NSE's own index constituent lists (NIFTY Total Market, 750
                     shares, and NIFTY Microcap 250), nsearchives.nseindia.com/content/indices/ind_*list.csv, cached
                     for a week in data/cache/. Today's classification, not point in time; shares outside both lists
                     have no industry (said so).
  DRIVERS            the five outside drivers Utkarsh named plus the domestic ones, each with GDELT search terms and
                     the headline words that tag them
  EXPOSURE           rule-of-thumb links between drivers and NSE industries ("oil up hurts paints, tyres, airlines and
                     oil marketing companies; helps upstream oil"). These are textbook links written down to organise
                     the research note; they are NOT tested and never used as a signal.
"""

import csv
import datetime
import io
import json
import os
import re

from . import net
from .util import NDTError, cache_path

LISTS = ("https://nsearchives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv",
         "https://nsearchives.nseindia.com/content/indices/ind_niftymicrocap250_list.csv")
CACHE = cache_path("nse-industry.json")

DRIVERS = {
    "us_rates_dollar_fii": {"query": '("Federal Reserve" OR "US Treasury yields" OR "dollar index" OR FPI OR FII) India',
                            "words": r"\bfed\b|federal reserve|treasury yield|dollar index|\bfii|\bfpi|foreign investor"},
    "china": {"query": '(China stimulus OR "China demand" OR yuan OR "China economy") India',
              "words": r"china|chinese|yuan|beijing"},
    "oil_mideast": {"query": '(crude OR Brent OR OPEC OR Iran OR Israel OR Hormuz OR "Middle East") India',
                    "words": r"crude|brent|opec|\boil\b|iran|israel|hormuz|middle east|gulf"},
    "japan_yen": {"query": '("Bank of Japan" OR yen OR "carry trade") markets',
                  "words": r"bank of japan|\bboj\b|\byen\b|carry trade|nikkei"},
    "europe": {"query": '(ECB OR eurozone OR "European Central Bank" OR Europe recession) markets',
               "words": r"\becb\b|eurozone|european central bank|europe"},
    "rbi_domestic_rates": {"query": '(RBI repo OR "monetary policy" OR inflation) India',
                           "words": r"\brbi\b|repo rate|monetary policy|inflation|\bcpi\b"},
    "rupee": {"query": '(rupee dollar OR "rupee hits") India', "words": r"rupee|\binr\b"},
    "budget_policy_tax": {"query": '(budget OR GST OR "capital gains tax" OR SEBI rule) India',
                          "words": r"budget|\bgst\b|\btax\b|sebi"},
    "monsoon_rural": {"query": '(monsoon OR rainfall OR kharif OR rural demand) India',
                      "words": r"monsoon|rainfall|kharif|rabi|rural demand"},
}

# industry (NSE's names) -> {driver: "how it usually hits"}; rule of thumb, not tested
EXPOSURE = {
    "Oil Gas & Consumable Fuels": {"oil_mideast": "crude up helps upstream producers, squeezes refiners/oil marketers",
                                   "rupee": "a weak rupee raises import costs"},
    "Metals & Mining": {"china": "Chinese demand and stimulus drive metal prices",
                        "us_rates_dollar_fii": "a strong dollar usually weighs on metal prices"},
    "Information Technology": {"us_rates_dollar_fii": "US growth and tech budgets drive orders",
                               "rupee": "a weak rupee lifts rupee revenues"},
    "Financial Services": {"rbi_domestic_rates": "rate moves change margins and loan growth",
                           "us_rates_dollar_fii": "banks carry the biggest FII holdings: FII exits hit them first"},
    "Automobile and Auto Components": {"oil_mideast": "fuel and raw-material costs, demand",
                                       "rbi_domestic_rates": "loan rates drive vehicle demand",
                                       "monsoon_rural": "rural demand for two-wheelers and tractors"},
    "Fast Moving Consumer Goods": {"monsoon_rural": "rural demand", "rbi_domestic_rates": "inflation squeezes volumes",
                                   "oil_mideast": "packaging and input costs"},
    "Chemicals": {"oil_mideast": "crude-linked raw materials", "china": "Chinese dumping and supply"},
    "Capital Goods": {"budget_policy_tax": "government capex orders", "rbi_domestic_rates": "project financing"},
    "Construction": {"budget_policy_tax": "government capex", "rbi_domestic_rates": "financing costs"},
    "Construction Materials": {"oil_mideast": "fuel and freight costs", "budget_policy_tax": "infrastructure spending"},
    "Power": {"budget_policy_tax": "policy and tariffs", "rbi_domestic_rates": "heavy borrowing costs"},
    "Realty": {"rbi_domestic_rates": "home-loan rates drive demand"},
    "Healthcare": {"rupee": "exporters gain from a weak rupee", "us_rates_dollar_fii": "US pricing and FDA actions"},
    "Consumer Durables": {"rbi_domestic_rates": "financing and inflation", "monsoon_rural": "rural demand"},
    "Consumer Services": {"oil_mideast": "airlines and travel costs (jet fuel)"},
    "Textiles": {"us_rates_dollar_fii": "US and European export demand", "rupee": "exporters gain from a weak rupee"},
    "Telecommunication": {"budget_policy_tax": "spectrum and regulatory dues"},
    "Media Entertainment & Publication": {"budget_policy_tax": "advertising cycle and regulation"},
    "Services": {"oil_mideast": "logistics and shipping costs"},
}


def _load_lists(fetch=None):
    out = {}
    for url in LISTS:
        raw = (fetch or (lambda u: net.get(u, {"Referer": "https://www.nseindia.com/"})))(url)
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8", "replace"))):
            sym = (r.get("Symbol") or "").strip()
            if sym and sym not in out:
                out[sym] = {"company": (r.get("Company Name") or "").strip(), "industry": (r.get("Industry") or "").strip()}
    return out


def industries(fetch=None, max_age_days=7):
    """{symbol: {company, industry}} from NSE's lists (cached a week)."""
    if fetch is None and os.path.exists(CACHE):
        age = (datetime.datetime.now().timestamp() - os.path.getmtime(CACHE)) / 86400.0
        if age < max_age_days:
            with open(CACHE, encoding="utf-8") as fh:
                return json.load(fh)
    try:
        out = _load_lists(fetch)
    except (NDTError, ValueError) as e:
        if os.path.exists(CACHE):
            with open(CACHE, encoding="utf-8") as fh:
                return json.load(fh)
        raise NDTError("NSE industry lists not available: %s" % e)
    if fetch is None:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w", encoding="utf-8") as fh:
            json.dump(out, fh)
    return out


def tag(title):
    """Driver names whose words appear in a headline."""
    return [d for d, x in DRIVERS.items() if re.search(x["words"], title or "", re.I)]


def exposure(industry):
    """The rule-of-thumb drivers for an NSE industry ({} when unknown)."""
    return EXPOSURE.get(industry or "", {})
