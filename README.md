# Oja Link 🛒

**Traders helping traders waste less and stay stocked.** Oja Link links a trader whose goods are sitting unsold with a nearby trader who has sold out, so they can agree a sale or a selling share – cutting waste, avoiding the risky restock trip, and keeping customers supplied.

Built for the [Model Citizens](https://build54.com/builds/model-citizens) hackathon (Build54 × Adaption), Food and Farming track.

Try it on Telegram: **[@OjaLinkNG_bot](https://t.me/OjaLinkNG_bot)**

## The problem
- One trader's goods sit unsold (no audience, poor location, wrong price) and spoil.
- Another trader has sold out and must travel to Mile 12 or Daleko to restock – paying transport, losing time, and facing bad or unsafe roads.
- Frozen meat and fish can spoil in a day when a community transformer fails.

## What Oja Link does
| Feature | How |
| --- | --- |
| Language first | Traders pick English, Pidgin or Yoruba on /start (change anytime with /language); the bot follows whatever language they write in |
| Match surplus ↔ need | Traders post "I have…" / "I need…" in English, Pidgin or Yoruba; the bot searches open listings, nearest and most perishable first |
| Fair price | Searches November 2026 prices from five Lagos markets (Nairametrics survey) via the Adaption stack |
| Quick Sale | Shelf-life data flags perishables and suggests pricing toward the low end |
| Rescue Sale | Frozen meat/fish during power cuts – after a food-safety check – alerts nearby traders, restaurants and households |
| Private negotiation | Each side's limit stays hidden; the bot proposes a price in the overlap or reports the gap |
| Consent-based contacts | Contacts shared only when the other trader taps Accept |
| Logistics agreed up front | Buyer picks up / seller delivers / share the cost; known market meeting points |
| Restock alerts | "Tell me when garri is posted near Iju" |
| Oja Link Saved counter | `/saved` – food value moved before it could waste |
| Trust stars | 1–5 star ratings after deals |
| Photos | Send a photo of goods; the multimodal model describes their condition |

Oja Link never handles money.

## Architecture
- **Adaption inference stack** (`stack/gemma-4-31b-it-1`): Gemma 4 31B, RAG over our indexed datasets (147 rows: market prices, price ranges, shelf life, frozen-food safety, supply-risk notes, sample listings), web search, memory, self-improvement.
- **This bot** (Python, python-telegram-bot): calls the stack through the Responses API with function tools for live listings, negotiation, alerts, deals and ratings (SQLite).

## Run it
```bash
pip install -r requirements.txt
export TELEGRAM_TOKEN=...        # from @BotFather
export ADAPTION_API_KEY=...      # from adaptionlabs.ai → Settings → API keys
python bot.py                    # polling locally; webhook when RENDER_EXTERNAL_URL is set
```
Deploys to Render with `render.yaml`.

## Data sources
- Nairametrics Lagos food price survey, November 2026 (Mile 12, Daleko, Oyingbo, Mushin, Ile-Epo)
- Sample trader listings: some based on public Jiji.ng Lagos ads with seller details removed; others invented for the demo and labelled as such
