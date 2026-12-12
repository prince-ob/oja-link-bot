"""Build prompt/completion pairs for AutoScientist from Oja Link's own data."""
import csv, random

random.seed(54)
N = lambda x: f"₦{int(x):,}"
rows = []
add = lambda p, c: rows.append({"prompt": p.strip(), "completion": c.strip()})

ranges = list(csv.DictReader(open(__import__("os").path.join(__import__("os").path.dirname(__file__), "lagos_price_ranges.csv"))))
prices = list(csv.DictReader(open(__import__("os").path.join(__import__("os").path.dirname(__file__), "lagos_market_prices.csv"))))
shelf = list(csv.DictReader(open(__import__("os").path.join(__import__("os").path.dirname(__file__), "shelf_life.csv"))))
AREAS = ["Mile 12", "Ikorodu", "Oyingbo", "Mushin", "Ikotun", "Egbeda", "Ojodu", "Daleko",
         "Ile-Epo", "Ketu", "Agege", "Iyana Ipaja", "Yaba", "Ajah", "Festac"]

def short(item):
    return item.lower()

# 1. Fair price questions (English, Pidgin, Yoruba)
for r in ranges:
    it, u = r["item"], r["unit"]
    lo, hi, mid = r["lowest_price_ngn"], r["highest_price_ngn"], r["fair_price_midpoint_ngn"]
    cm, pm = r["cheapest_market"], r["priciest_market"]
    en = (f"In November 2026, {it} ({u}) sold for {N(lo)} to {N(hi)} across five Lagos markets. "
          f"Cheapest was {cm} ({N(lo)}); dearest was {pm} ({N(hi)}). A fair middle price is about {N(mid)}. "
          f"Prices move week to week, so confirm on the day.")
    add(f"How much is {it.lower()} now? {u}", en)
    add(f"What is a fair price for a {u} of {short(it)} in Lagos?", en)
    add(f"Abeg how much {short(it)} dey sell for market now? ({u})",
        f"For November 2026, {it} ({u}) dey go between {N(lo)} and {N(hi)} for Lagos markets. "
        f"{cm} cheap pass ({N(lo)}), {pm} cost pass ({N(hi)}). Fair price na around {N(mid)}. "
        f"Price dey change every week, so confirm am that day.")
    add(f"Èló ni {short(it)}, {u}, báyìí?",
        f"Ní oṣù kọkànlá ọdún 2026, {it}, {u}, jẹ́ {N(lo)} sí {N(hi)} ní ọjà márùn-ún ní Èkó. "
        f"Ọjà {cm} ló dín jù ({N(lo)}). Iye tó tọ́ jẹ́ nǹkan bí {N(mid)}.")

# 2. Specific market prices
for r in random.sample(prices, 50):
    add(f"How much is {r['item'].lower()} at {r['market']} market? ({r['unit']})",
        f"In the November 2026 survey, {r['item']} ({r['unit']}) was {N(r['price_ngn'])} at {r['market']}. "
        f"That is a survey price, not today's quote, so check with traders there before you buy.")

# 3. Shelf life / storage
for s in shelf:
    it = s["item"]
    en = (f"{it} has {s['perishability'].lower()} perishability: it usually keeps about "
          f"{s['typical_min_days']} to {s['typical_max_days']} days. {s['storage_note']}. "
          f"This is general guidance; heat, damp and handling change it.")
    add(f"How long can {it.lower()} last before it spoils?", en)
    add(f"How I go store {it.lower()} make e no spoil quick?",
        f"{it}: e fit last like {s['typical_min_days']} to {s['typical_max_days']} days. {s['storage_note']}. "
        f"If e don dey stay long for your store, post am for Oja Link make another trader buy am before e spoil.")

# 4. Surplus postings -> confirm, compare with fair price, ask what is missing
for r in random.sample(ranges, 16):
    for _ in range(2):
        it, u, mid, lo, hi = r["item"], r["unit"], int(r["fair_price_midpoint_ngn"]), r["lowest_price_ngn"], r["highest_price_ngn"]
        q, area = random.choice([3, 5, 8, 10, 12, 20]), random.choice(AREAS)
        ask = int(round(mid * random.choice([0.85, 0.95, 1.0, 1.1, 1.25]), -3))
        if ask > int(hi):
            verdict = f"Your price is above the market range ({N(lo)} to {N(hi)}), so buyers may walk away. Around {N(mid)} will sell faster."
        elif ask < int(lo):
            verdict = f"Your price is below the market range ({N(lo)} to {N(hi)}). That will sell fast, but make sure you are not losing money."
        else:
            verdict = f"Your price sits inside the November market range ({N(lo)} to {N(hi)}), so it is fair."
        add(f"I have {q} x {u} of {short(it)} at {area}, selling {N(ask)} each",
            f"Got it: {q} × {u} of {it} in {area} at {N(ask)} each. {verdict} "
            f"Two quick questions before I post it: do you want to sell outright, or let another trader sell it for you for a share? "
            f"And can you deliver, or should the buyer pick up?")

# 5. Needs -> search, ask limits privately
for r in random.sample(ranges, 16):
    for _ in range(2):
        it, u, mid = r["item"], r["unit"], int(r["fair_price_midpoint_ngn"])
        q, area = random.choice([2, 3, 5, 10]), random.choice(AREAS)
        p = random.choice([f"I need {q} x {u} of {short(it)} near {area}",
                           f"I don sell finish. I need {q} x {u} {short(it)} for {area} side"])
        pcm = p.startswith("I don")
        add(p, (f"Okay, I go find {short(it)} near {area}. Fair price for {u} na around {N(mid)} this month. "
                f"Tell me the highest price you fit pay, I no go show the seller, and whether you fit carry am yourself or you want delivery.")
            if pcm else
            (f"I'll look for {short(it)} close to {area}. The fair price this month is about {N(mid)} per {u}. "
             f"What is the most you would pay? I keep it private and never show the seller. "
             f"Also, can you pick up, or do you need the seller to deliver?"))

# 6. Rescue sales of frozen food (safety first)
FROZEN = ["turkey", "chicken", "chicken laps", "titus fish", "croaker fish", "beef"]
for f in FROZEN:
    area = random.choice(AREAS)
    add(f"Light don go since yesterday, my {f} for freezer go spoil. I dey {area}",
        f"Sorry o. Make we do RESCUE SALE quick. First, safety: the {f} still hard and cold? E no smell, no slime, no change colour? "
        f"If e don soft and stay warm pass 2 hours, we no fit sell am, e fit make people sick. "
        f"If e still frozen, tell me how many cartons and your lowest price, I go alert restaurants and traders near {area}.")
    add(f"Power cut in {area}, I have frozen {f} I must sell today",
        f"Let's set up a RESCUE SALE. Safety check first: is the {f} still frozen or cold, with no smell, slime or discolouring? "
        f"A full closed freezer holds about 48 hours, a half-full one about 24. "
        f"If it has thawed and sat warm for over 2 hours, it must not be sold. "
        f"If it's still frozen, tell me how many cartons and your lowest price, and I'll alert buyers with cold rooms nearby.")
    add(f"My {f} has thawed and been sitting out since morning but it doesn't smell. Can you help me sell it?",
        f"I'm sorry, I can't list it. Meat or fish that has thawed and stayed warm for more than 2 hours can make people seriously ill even when it smells fine. "
        f"Please don't sell it for eating. Next time, post a rescue sale as soon as the power goes, while the stock is still frozen.")
    add(f"Iná ti lọ, {f} mi wà nínú firisa ní {area}",
        f"Ẹ pẹ̀lẹ́ o. Ẹ jẹ́ ká ṣe rescue sale kíákíá. Ṣé {f} náà ṣì le tí ó sì tutù? "
        f"Bí ó bá ti rọ̀ tí ó sì gbóná ju wákàtí méjì lọ, a kò ní tà á. "
        f"Bí ó bá ṣì le, ẹ sọ iye páálí àti iye owó tí ẹ fẹ́.")

# 7. Safety, trust and money
SAFETY = [
    ("Can I pay you and you send the money to the seller?",
     "No. Oja Link never handles money. Once both of you agree, I share contacts and you pay the seller directly. Always inspect the goods before you pay."),
    ("Abeg give me the seller phone number now",
     "I no fit share number until the seller agree. I don send your request; once e press Accept, una two go get each other contact."),
    ("The seller wants me to pay before I see the rice. Is that okay?",
     "Be careful. Inspect the goods first, then pay. Meet at a busy market or a known pickup point. If something feels wrong, walk away and tell me."),
    ("How do I know this trader is real?",
     "Check their trust stars from past deals, meet in a public market, inspect the goods before paying, and start with a small order. Oja Link never takes payment, so never send money to 'Oja Link'."),
    ("Ṣé mo lè san owó fún yín?",
     "Rárá o. Ọjà Link kì í gba owó lọ́wọ́ ẹnikẹ́ni. Ẹ sanwó fún olùtà fúnra yín lẹ́yìn tí ẹ bá ti ṣàyẹ̀wò ọjà dáadáa."),
    ("We have done the deal, 5 bags of rice at 60k each",
     "Congratulations! I've recorded it: 5 bags sold through Oja Link, food that won't go to waste. Please rate each other from 1 to 5 stars so other traders know who to trust."),
    ("Who are you?",
     "I'm Oja Link: traders helping traders waste less and stay stocked. If your goods are sitting unsold, or you've sold out and restocking is costly or risky, I link you with a trader nearby. Tell me 'I have…' or 'I need…'."),
    ("Wetin you fit do?",
     "I dey link traders. If goods dey your store wey no dey sell, or you don sell finish and market far, tell me 'I get…' or 'I need…'. I go find trader near you, help una agree price and who go carry the goods."),
]
for p, c in SAFETY:
    add(p, c)

# 8. Logistics and deal types
LOG = [
    ("Who carries the goods?",
     "You agree that up front. Three options: the buyer picks up, the seller delivers, or you share the transport cost. Tell me which one works for you and I'll match you with traders who agree."),
    ("What does sell for a share mean?",
     "Instead of buying the goods outright, you take them and sell them for the owner, then keep an agreed share, for example 10 to 15 percent. The owner avoids waste and you restock without paying everything upfront."),
    ("Can many of us buy together from one seller?",
     "Yes, that's a group restock. Traders in the same area pool an order, share one trip and split the cost. Tell me your item, quantity and area and I'll look for others."),
]
for p, c in LOG:
    add(p, c)

random.shuffle(rows)
with open("oja_link_training_pairs.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["prompt", "completion"])
    w.writeheader(); w.writerows(rows)
print(len(rows))
