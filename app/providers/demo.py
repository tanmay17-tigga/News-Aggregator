import asyncio
import random
import re
import time
from datetime import datetime, timedelta, timezone

import httpx

from ..models import Article, Source
from ..normalize import make_id
from .base import Provider, ProviderResult

SOURCES = {
    "tech": [("ByteWire", "bytewire.example"), ("Circuit Ledger", "circuitledger.example"), ("Stack Signal", "stacksignal.example"), ("The Silicon Post", "siliconpost.example")],
    "finance": [("Market Pulse", "marketpulse.example"), ("Ledger Street", "ledgerstreet.example"), ("Capital Brief", "capitalbrief.example"), ("The Yield Desk", "yielddesk.example")],
    "global": [("World Desk", "worlddesk.example"), ("Global Dispatch", "globaldispatch.example"), ("Meridian Times", "meridiantimes.example"), ("Horizon Report", "horizonreport.example")],
    "sports": [("Sideline Report", "sidelinereport.example"), ("Pitch Times", "pitchtimes.example"), ("Final Whistle", "finalwhistle.example"), ("Boundary Line", "boundaryline.example")],
}

AUTHORS = ["Asha Menon", "Daniel Okafor", "Priya Raman", "Lucas Ferreira", "Mei Tanaka", "Omar Haddad", "Sara Lindqvist", "Rahul Verma", "Grace Kim", "Tomás Rivera"]

QUALIFIERS = ["", " ahead of schedule", " after months of talks", " despite early doubts", " in a surprise move", " as demand rises", " after a strong week", " amid fresh scrutiny", " following a pilot run", " to mixed reactions", " in a first for the sector", " as rivals watch closely"]

HEADLINES = {
    "tech": [
        ("A leading chipmaker", "unveils a new on-device AI model"),
        ("An open-source AI lab", "rolls out end-to-end encrypted backups"),
        ("A major cloud provider", "cuts data-center energy use with liquid cooling"),
        ("A smartphone maker", "opens its developer platform to third-party agents"),
        ("A cybersecurity startup", "patches a widespread zero-day flaw"),
        ("A browser team", "ships a faster rendering engine"),
        ("A robotics company", "launches a warehouse robot for small retailers"),
        ("A semiconductor alliance", "announces a 2nm production timeline"),
        ("A quantum computing group", "reports a new error-correction milestone"),
        ("A social media platform", "redesigns its feed around user controls"),
    ],
    "finance": [
        ("The central bank", "holds interest rates steady for a third meeting"),
        ("A large private lender", "reports stronger-than-expected quarterly profit"),
        ("Global equity markets", "rally as inflation cools"),
        ("A fintech payments firm", "expands instant cross-border transfers"),
        ("Oil producers", "agree to extend output cuts"),
        ("A top asset manager", "launches a low-cost index fund range"),
        ("The bond market", "signals a shift as yields fall"),
        ("An insurance group", "raises its climate-risk reserves"),
        ("Emerging-market currencies", "strengthen against the dollar"),
        ("A retail brokerage", "adds fractional trading for new investors"),
    ],
    "global": [
        ("Coastal nations", "sign a pact to protect fishing grounds"),
        ("A regional trade bloc", "agrees to lower tariffs on green goods"),
        ("UN climate negotiators", "reach a draft deal on adaptation funding"),
        ("Health ministers", "launch a joint vaccine-supply plan"),
        ("A coalition of cities", "commits to car-free city centers"),
        ("Aid agencies", "scale up relief after severe flooding"),
        ("Farmers across the region", "adopt drought-resistant crops"),
        ("Election officials", "confirm record turnout in early voting"),
        ("Space agencies", "plan a shared lunar research station"),
        ("Water authorities", "roll out new desalination projects"),
    ],
    "sports": [
        ("The defending champions", "clinch the title on the final day"),
        ("A teenage sprinter", "breaks a 20-year junior record"),
        ("The national cricket side", "wins the series after a tense chase"),
        ("A veteran goalkeeper", "signs a two-year contract extension"),
        ("The league leaders", "extend their unbeaten run to 15 games"),
        ("A rookie quarterback", "leads a late comeback on debut"),
        ("The tennis world No. 3", "reaches the final without dropping a set"),
        ("An underdog club", "knocks out the favorites in the cup"),
        ("The women’s hockey team", "qualifies for the world championships"),
        ("A marathon runner", "sets a new course record in windy conditions"),
    ],
}

DETAILS = {
    "tech": [
        "Engineers said the change was tested for months across a wide range of devices before release.",
        "Early benchmarks show a clear gain in speed while keeping memory use low.",
        "Analysts expect rivals to respond with similar features within the next two quarters.",
        "Privacy groups welcomed the move but asked for an independent audit of the system.",
        "The company said developers can start using the new tools through a public preview this week.",
        "Costs for users are expected to stay the same, at least for the first year.",
        "Some researchers warned that the long-term reliability of the approach is still unproven.",
        "The update arrives as regulators look more closely at how large platforms handle user data.",
        "Partners in Asia and Europe have already signed up to test the technology in production.",
        "The firm plans to publish a detailed technical paper explaining its design choices.",
    ],
    "finance": [
        "Policymakers said future moves will depend on incoming data on prices and jobs.",
        "Revenue growth was driven mainly by fee income and lower funding costs.",
        "Traders moved quickly to price in a softer path for rates over the coming year.",
        "Smaller businesses are expected to benefit most from faster and cheaper payments.",
        "Some economists cautioned that a sudden demand shock could reverse the trend.",
        "The firm said it would keep fees among the lowest in the industry.",
        "Volatility indexes fell to their lowest level in several months after the news.",
        "Regulators have asked lenders to share more detail on their exposure to weather risk.",
        "Exporters said a steadier currency would help them plan contracts with more confidence.",
        "Retail participation has grown sharply over the past two years, according to exchange data.",
    ],
    "global": [
        "Officials described the agreement as a practical first step rather than a final solution.",
        "The plan includes a review in two years to check whether targets are being met.",
        "Local groups said they want a bigger say in how the money is spent on the ground.",
        "Several smaller countries pushed for faster timelines during the final round of talks.",
        "Funding will come from a mix of public budgets and development banks.",
        "Experts said the success of the effort will depend on steady political support.",
        "Satellite data played a key role in shaping where resources will go first.",
        "Neighboring states are watching closely and may join the scheme next year.",
        "Residents interviewed in the affected areas said they hope the changes come quickly.",
        "A follow-up summit has been scheduled to settle the remaining open questions.",
    ],
    "sports": [
        "The coach praised the squad for staying calm under heavy pressure in the closing minutes.",
        "Fans packed the stadium well before kick-off, creating a loud and lively atmosphere.",
        "Statistics show the side has improved most in defense since the start of the season.",
        "The athlete said a change in training routine over the winter made the difference.",
        "Rivals now face a tough schedule as they try to close the gap in the standings.",
        "Medical staff confirmed that the minor injury picked up earlier is not serious.",
        "Commentators called it one of the best individual performances of the year.",
        "Ticket sales for the next home match sold out within hours of the result.",
        "The club plans to invest further in its youth academy over the next three years.",
        "Organizers said the event drew a record online audience across several countries.",
    ],
}

MAX_PAGES = 10


def _day() -> int:
    return int(time.time() // 86400)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def build_article(category: str, index: int) -> Article:
    day = _day()
    rnd = random.Random(f"{category}-{index}-{day}")
    order = list(range(len(HEADLINES[category])))
    random.Random(f"{category}-order-{day}").shuffle(order)
    subject, action = HEADLINES[category][order[index % len(order)]]
    qualifier = QUALIFIERS[(index // len(order)) % len(QUALIFIERS)]
    name, domain = rnd.choice(SOURCES[category])
    details = DETAILS[category][:]
    rnd.shuffle(details)
    headline = f"{subject} {action}{qualifier}"
    kind = "international" if category == "global" else category
    lead = f"{headline}, in one of the most closely watched {kind} stories this week."
    paragraphs = [" ".join([lead, details[0], details[1]]), " ".join(details[2:5]), " ".join(details[5:7])]
    url = f"https://{domain}/{category}/{index}-{_slug(headline)}"
    minutes_ago = index * 37 + rnd.randint(0, 29)
    published = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return Article(
        id=make_id(url),
        title=headline,
        description=f"{lead} {details[0]}",
        content="\n\n".join(paragraphs),
        contentTruncated=False,
        url=url,
        image=f"https://picsum.photos/seed/{category}{index}{day % 97}/800/450",
        author=rnd.choice(AUTHORS),
        publishedAt=published.isoformat().replace("+00:00", "Z"),
        category=category,
        source=Source(name=name, domain=domain, url=f"https://{domain}"),
        provider="demo",
    )


class DemoProvider(Provider):
    key = "demo"
    name = "Demo dataset"

    async def fetch(self, client: httpx.AsyncClient, category: str, page: int, page_size: int) -> ProviderResult:
        await asyncio.sleep(0.25 + random.random() * 0.3)
        total = MAX_PAGES * page_size
        if page > MAX_PAGES:
            return ProviderResult(articles=[], total=total)
        start = (page - 1) * page_size
        return ProviderResult(articles=[build_article(category, start + i) for i in range(page_size)], total=total)
