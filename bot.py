"""Oja Link – Telegram bot that links Lagos food traders with surplus stock to traders who have sold out.

Runs on an Adaption inference stack (model, indexed price/shelf-life data, memory) and keeps live
listings, alerts, deals and ratings in SQLite.
"""
import asyncio
import base64
import html
import json
import re
import logging
import os
from pathlib import Path

from adaption import Adaption
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ojalink")
logging.getLogger("httpx").setLevel(logging.WARNING)  # its request lines include the bot token

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
STACK_MODEL = os.environ.get("ADAPTION_STACK", "stack/gemma-4-31b-it-1")
client = Adaption()  # reads ADAPTION_API_KEY from the environment

BASE_INSTRUCTIONS = (Path(__file__).parent / "instructions.md").read_text()
TOOL_GUIDE = """

## Your tools (use them – never invent listings, prices or results)
- file_search: Lagos market prices, price ranges, shelf life, frozen-food safety, waste and supply-risk notes. Use it before quoting any price or shelf life.
- post_listing: save a trader's SURPLUS or NEED listing once you have item, quantity, unit and area. Ask for their private limit (lowest for sellers, highest for buyers) and say it stays private. For frozen meat/fish, only post after the safety check passes; set rescue=true.
- search_listings: find matching listings. Listings marked demo_listing=true are examples for this demo – say so if you show them.
- negotiate: when a trader wants Oja Link to negotiate, pass the listing id and THEIR private limit. Report the result exactly; never reveal the other side's limit.
- request_connection: when a trader wants to talk to the other side, send a connection request. Contacts are shared only if the other trader accepts.
- set_restock_alert: when nothing matches, offer to alert them when the item is posted.
- record_deal: when BOTH traders have agreed price, quantity and logistics, record it and announce the Oja Link Saved counter.
- rate_trader, my_listings, close_listing, saved_counter: as named.
Keep replies short – this is a phone chat: under about 120 words, at most one short list. Use ₦ for naira.
Do not include citation markers like [S1] in replies. Never narrate your tool use ("let me check…") – just give the answer.
Only compare a listing's price with the market range when the unit matches (e.g. both are 50kg bags). If a listing's bag size is unknown or different, say so and suggest asking the seller – never call it a bargain.
Reply in the trader's language: English, Nigerian Pidgin or Yoruba.
"""
INSTRUCTIONS = BASE_INSTRUCTIONS + TOOL_GUIDE

TOOLS = [
    {"type": "file_search"},
    {
        "type": "function",
        "name": "post_listing",
        "description": "Save a trader's listing. type is 'surplus' (has stock to sell) or 'need' (sold out, wants stock).",
        "parameters": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["surplus", "need"]},
                "item": {"type": "string"},
                "quantity": {"type": "number"},
                "unit": {"type": "string", "description": "e.g. 50kg bags, big baskets, tubers, cartons"},
                "area": {"type": "string", "description": "Lagos area or market"},
                "price_ngn": {"type": "number", "description": "Public asking price per unit (surplus only)"},
                "private_limit_ngn": {"type": "number", "description": "Seller's lowest or buyer's highest price per unit. Never shown to others."},
                "days_in_stock": {"type": "integer"},
                "deal_preference": {"type": "string", "enum": ["buy outright", "commission", "either"]},
                "logistics_preference": {"type": "string", "enum": ["buyer picks up", "seller delivers", "share the cost", "not decided"]},
                "note": {"type": "string"},
                "rescue": {"type": "boolean", "description": "True for an urgent rescue sale (e.g. frozen stock during a power cut) that passed the safety check"},
            },
            "required": ["type", "item", "quantity", "unit", "area"],
        },
    },
    {
        "type": "function",
        "name": "search_listings",
        "description": "Search open listings. To help a buyer, search type='surplus'; to help a seller, search type='need'.",
        "parameters": {
            "type": "object",
            "properties": {
                "item": {"type": "string"},
                "type": {"type": "string", "enum": ["surplus", "need"]},
                "area": {"type": "string"},
            },
            "required": ["item", "type"],
        },
    },
    {
        "type": "function",
        "name": "negotiate",
        "description": "Negotiate privately against a listing's hidden limit. If the trader is buying from a surplus listing, my_limit_ngn is their HIGHEST price; if selling to a need listing, their LOWEST.",
        "parameters": {
            "type": "object",
            "properties": {"listing_id": {"type": "string"}, "my_limit_ngn": {"type": "number"}},
            "required": ["listing_id", "my_limit_ngn"],
        },
    },
    {
        "type": "function",
        "name": "request_connection",
        "description": "Ask the owner of a listing whether they want to connect with this trader. Contacts are shared only if they accept.",
        "parameters": {
            "type": "object",
            "properties": {
                "listing_id": {"type": "string"},
                "message": {"type": "string", "description": "Short note to the other trader: quantity wanted, proposed price, logistics."},
            },
            "required": ["listing_id", "message"],
        },
    },
    {
        "type": "function",
        "name": "set_restock_alert",
        "description": "Alert this trader when a matching item is posted.",
        "parameters": {
            "type": "object",
            "properties": {"item": {"type": "string"}, "area": {"type": "string"}},
            "required": ["item"],
        },
    },
    {
        "type": "function",
        "name": "record_deal",
        "description": "Record a deal both traders agreed. value_ngn is the total naira value of the food moved.",
        "parameters": {
            "type": "object",
            "properties": {
                "listing_id": {"type": "string"},
                "quantity": {"type": "number"},
                "value_ngn": {"type": "number"},
            },
            "required": ["listing_id", "quantity", "value_ngn"],
        },
    },
    {
        "type": "function",
        "name": "rate_trader",
        "description": "Rate the owner of a listing from 1 to 5 stars after a deal.",
        "parameters": {
            "type": "object",
            "properties": {"listing_id": {"type": "string"}, "stars": {"type": "integer", "minimum": 1, "maximum": 5}},
            "required": ["listing_id", "stars"],
        },
    },
    {"type": "function", "name": "my_listings", "description": "List this trader's open listings.",
     "parameters": {"type": "object", "properties": {}}},
    {"type": "function", "name": "close_listing", "description": "Close one of this trader's listings.",
     "parameters": {"type": "object", "properties": {"listing_id": {"type": "string"}}, "required": ["listing_id"]}},
    {"type": "function", "name": "saved_counter", "description": "Total food value saved through Oja Link deals.",
     "parameters": {"type": "object", "properties": {}}},
]

MAX_TURNS = 16


def who(update: Update):
    u = update.effective_user
    return u.full_name or (u.username or "A trader")


def contact_line(chat_id, name, username):
    if username:
        return f"{name} (@{username})"
    return f'<a href="tg://user?id={chat_id}">{name}</a>'


def naira(v):
    return f"₦{v:,.0f}"


# ---------- tool implementations ----------
async def run_tool(name, args, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if name == "post_listing":
        lid = store.add_listing(**args, owner_chat_id=chat_id, owner_name=who(update))
        notified = 0
        if args["type"] == "surplus":
            for a in store.alerts_for(args["item"]):
                if a["chat_id"] == chat_id:
                    continue
                tag = "🚨 RESCUE SALE" if args.get("rescue") else "🔔 Restock alert"
                price = f" at {naira(args['price_ngn'])} each" if args.get("price_ngn") else ""
                try:
                    await ctx.bot.send_message(
                        a["chat_id"],
                        f"{tag}: {args['quantity']:g} {args['unit']} of {args['item']} now available in "
                        f"{args['area']}{price}. Listing {lid}. Reply here to ask Oja Link about it.",
                    )
                    notified += 1
                except Exception as e:  # noqa: BLE001
                    log.warning("alert failed: %s", e)
        return {"listing_id": lid, "saved": True, "alerted_traders": notified}

    if name == "search_listings":
        rows = store.search(args.get("item"), args.get("type"), args.get("area"))
        out = []
        for r in rows:
            p = store.public(r)
            p["owner_rating"] = store.rating_of(r["owner_chat_id"])
            out.append(p)
        return {"matches": out, "count": len(out)}

    if name == "negotiate":
        row = store.get(args["listing_id"])
        if not row:
            return {"error": "No such listing"}
        mine = float(args["my_limit_ngn"])
        theirs = row["private_limit_ngn"]
        if theirs is None:
            theirs = row["price_ngn"]  # demo listings: asking price acts as the limit
        if theirs is None:
            return {"result": "no_limit", "note": "The other trader has not set a price yet. Send a connection request."}
        if row["type"] == "surplus":
            buyer_max, seller_min = mine, theirs
        else:
            buyer_max, seller_min = theirs, mine
        if buyer_max >= seller_min:
            mid = round(((buyer_max + seller_min) / 2) / 100) * 100
            mid = min(max(mid, seller_min), buyer_max)
            asking = row["price_ngn"]
            if row["type"] == "surplus" and asking is not None:
                mid = min(mid, asking)  # a buyer never pays more than the posted price
            return {"result": "overlap", "proposed_price_ngn": mid,
                    "note": "Propose this price per unit to both traders. Nothing is final until both say yes."}
        return {"result": "gap", "gap_ngn": round(seller_min - buyer_max),
                "note": "Tell the trader how far apart they are. Never reveal the other side's limit."}

    if name == "request_connection":
        row = store.get(args["listing_id"])
        if not row:
            return {"error": "No such listing"}
        if row["owner_chat_id"] is None:
            return {"sent": False, "demo_listing": True,
                    "note": "This is a demo listing with no real trader. In live use the owner gets Accept/Decline buttons and contacts are shared only if they accept."}
        if row["owner_chat_id"] == chat_id:
            return {"error": "This is the trader's own listing."}
        cid = store.add_connection(row["id"], chat_id, who(update), args["message"])
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Accept", callback_data=f"conn:accept:{cid}"),
            InlineKeyboardButton("❌ Decline", callback_data=f"conn:decline:{cid}"),
        ]])
        rating = store.rating_of(chat_id)
        stars = f" ({rating['average_stars']}★ from {rating['ratings']})" if rating and rating["ratings"] else ""
        await ctx.bot.send_message(
            row["owner_chat_id"],
            f"🤝 Oja Link: {who(update)}{stars} is interested in your listing {row['id']} "
            f"({row['quantity']:g} {row['unit']} of {row['item']}).\n\n“{args['message']}”\n\n"
            "Do you want to share contacts? Only accept if you want to talk.",
            reply_markup=kb,
        )
        return {"sent": True, "note": "The other trader has been asked. Contacts are shared only if they accept."}

    if name == "set_restock_alert":
        store.add_alert(chat_id, args["item"], args.get("area"))
        return {"alert_set": True}

    if name == "record_deal":
        row = store.get(args["listing_id"])
        item = row["item"] if row else "food"
        unit = row["unit"] if row else ""
        store.record_deal(args["listing_id"], item, args["quantity"], unit, args["value_ngn"])
        tot = store.saved_totals()
        return {"recorded": True,
                "this_deal": f"{args['quantity']:g} {unit} of {item}, about {naira(args['value_ngn'])}",
                "oja_link_saved_total": f"{tot['deals']} deals, about {naira(tot['value_ngn'])} of food moved before waste"}

    if name == "rate_trader":
        row = store.get(args["listing_id"])
        if not row or row["owner_chat_id"] is None:
            return {"rated": False, "note": "Demo listing – no real trader to rate."}
        if row["owner_chat_id"] == chat_id:
            return {"rated": False, "note": "Traders cannot rate themselves."}
        store.add_rating(row["owner_chat_id"], int(args["stars"]), chat_id)
        return {"rated": True, "new_rating": store.rating_of(row["owner_chat_id"])}

    if name == "my_listings":
        return {"listings": [store.public(r) | {"private_limit_ngn": r["private_limit_ngn"]}
                             for r in store.my_listings(chat_id)]}

    if name == "close_listing":
        row = store.get(args["listing_id"])
        if not row or row["owner_chat_id"] != chat_id:
            return {"closed": False, "note": "Only the trader who posted it can close it."}
        store.close(row["id"])
        return {"closed": True}

    if name == "saved_counter":
        tot = store.saved_totals()
        return {"deals": tot["deals"], "value_ngn": tot["value_ngn"]}

    return {"error": f"Unknown tool {name}"}


# ---------- model loop ----------
_model = {"id": STACK_MODEL}


def _instructions(lang):
    if not lang:
        return INSTRUCTIONS
    name = LANG_NAMES[lang]
    return INSTRUCTIONS + (f"\n\nLANGUAGE: This trader chose {name}. Write your WHOLE reply in {name}, even if "
                           "earlier messages or tool results are in English. Only switch if the trader's latest message "
                           "is clearly in another language; then reply in that language. Keep numbers, prices, item "
                           "brand names and place names as they are."
                           + (" Use standard Yoruba with tone marks." if lang == "yo" else ""))


def _create(input_items, lang=None):
    """Call the Adaption stack. The app shows 'stack/<slug>', the docs 'stack:<slug>' – try both."""
    try:
        return client.responses.create(model=_model["id"], instructions=_instructions(lang),
                                       input=input_items, tools=TOOLS, max_tool_calls=8)
    except Exception as e:  # noqa: BLE001
        alt = _model["id"].replace("stack/", "stack:", 1) if "stack/" in _model["id"] else _model["id"].replace("stack:", "stack/", 1)
        if alt == _model["id"] or "model" not in str(e).lower():
            raise
        log.warning("model id %s rejected (%s); trying %s", _model["id"], e, alt)
        _model["id"] = alt
        return client.responses.create(model=alt, instructions=_instructions(lang),
                                       input=input_items, tools=TOOLS, max_tool_calls=8)


async def ask_model(update: Update, ctx: ContextTypes.DEFAULT_TYPE, user_content):
    chat_id = update.effective_chat.id
    turn = store.get_history(chat_id, MAX_TURNS) + [{"role": "user", "content": user_content}]
    for _ in range(6):
        resp = await asyncio.to_thread(_create, turn, store.get_language(chat_id))
        calls = [o for o in resp.output if getattr(o, "type", None) == "function_call"]
        if not calls:
            text = resp.output_text or "Sorry, I didn't catch that. Please try again."
            break
        turn += resp.output
        for c in calls:
            log.info("tool call %s %s", c.name, (c.arguments or "")[:300])
            try:
                args = json.loads(c.arguments or "{}")
                result = await run_tool(c.name, args, update, ctx)
            except Exception as e:  # noqa: BLE001
                log.exception("tool %s failed", c.name)
                result = {"error": str(e)}
            turn.append({"type": "function_call_output", "call_id": c.call_id, "output": json.dumps(result)})
    else:
        text = "Sorry, that took too long. Please try again."

    log.info("chat %s | user: %s | bot: %s", chat_id,
             (user_content if isinstance(user_content, str) else "[photo]")[:200], text[:400].replace("\n", " "))
    summary = user_content if isinstance(user_content, str) else "[sent a photo] " + next(
        (p.get("text", "") for p in user_content if p.get("type") == "input_text"), "")
    store.add_history(chat_id, "user", summary)
    store.add_history(chat_id, "assistant", text)
    return text


# ---------- Telegram handlers ----------
CMDS = "\n\nCommands: /saved · /mylistings · /language · /help\n"
FOOTER = {
    "en": CMDS + "🔒 Oja Link never handles money. Always inspect goods before you pay.",
    "pcm": CMDS + "🔒 Oja Link no dey handle money. Always check goods well before you pay.",
    "yo": CMDS + "🔒 Ọjà Link kì í gba owó lọ́wọ́ ẹnikẹ́ni. Ẹ ṣàyẹ̀wò ọjà dáadáa kí ẹ tó sanwó.",
}

WELCOME = {
    "en": (
        "👋 <b>Welcome to Oja Link</b>: traders helping traders waste less and stay stocked.\n\n"
        "Goods sitting in your store? Sold out, and the market trip will cost you time, money and risk? "
        "I link you with a trader nearby. Buy the goods outright, or sell them for the owner for a share.\n\n"
        "Just tell me:\n"
        "• <b>I have</b> … (e.g. “I get 10 bags of rice for Mile 12”)\n"
        "• <b>I need</b> … (e.g. “I need 50 tubers of yam near Ikorodu”)\n"
        "• <b>Power don cut</b> and your frozen stock is at risk: I’ll run a rescue sale"
    ),
    "pcm": (
        "👋 <b>Welcome to Oja Link</b>: traders dey help traders, make waste reduce and goods always dey.\n\n"
        "Goods dey your store, customers never come? You don sell finish, and to go market go cost you time, "
        "money and risk for road? I go link you with trader wey dey near you. Buy the goods finish, or sell am "
        "for the owner collect your share.\n\n"
        "Just tell me:\n"
        "• <b>I get</b> … (e.g. “I get 10 bags of rice for Mile 12”)\n"
        "• <b>I need</b> … (e.g. “I need 50 tubers of yam near Ikorodu”)\n"
        "• <b>Power don cut</b> and your frozen stock dey for risk: I go run rescue sale"
    ),
    "yo": (
        "👋 <b>Káàbọ̀ sí Ọjà Link</b>: àwọn oníṣòwò ń ran ara wọn lọ́wọ́.\n\n"
        "Ọjà wà ní ilé ìtajà yín tí oníbàárà kò wá? Ẹ ti tà tán, tí ìrìn àjò sí ọjà yóò gba àkókò, owó àti ewu? "
        "Mo so yín pọ̀ mọ́ oníṣòwò tí ó súnmọ́ yín. Ẹ lè ra ọjà náà pátápátá, tàbí kí ẹ tà á fún olówó rẹ̀ fún ìpín.\n\n"
        "Ẹ sọ fún mi:\n"
        "• <b>Mo ní</b> … (e.g. “Mo ní àpò ìrẹsì mẹ́wàá ní Mile 12”)\n"
        "• <b>Mo nílò</b> … (e.g. “Mo nílò iṣu àádọ́ta ní Ikorodu”)\n"
        "• <b>Iná ti lọ</b>, ọjà tútù yín sì wà nínú ewu: màá ṣe rescue sale"
    ),
}
LANG_NAMES = {"en": "English", "pcm": "Nigerian Pidgin", "yo": "Yoruba"}
LANG_PICKER = (
    "👋 Welcome to Oja Link! / Káàbọ̀ sí Ọjà Link!\n\n"
    "Which language do you want to use?\nNa which language you wan use?\nÈdè wo ni ẹ fẹ́ lò?\n\n"
    "Tap one below — or just start typing and I’ll follow your language."
)
LANG_BUTTONS = InlineKeyboardMarkup([[
    InlineKeyboardButton("English", callback_data="lang:en"),
    InlineKeyboardButton("Pidgin", callback_data="lang:pcm"),
    InlineKeyboardButton("Yoruba", callback_data="lang:yo"),
]])


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    store.clear_history(update.effective_chat.id)
    await update.message.reply_text(LANG_PICKER, reply_markup=LANG_BUTTONS)


async def language(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Choose your language / Ẹ yan èdè yín:", reply_markup=LANG_BUTTONS)


async def on_language(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    lang = q.data.split(":")[1]
    store.set_language(update.effective_chat.id, lang)
    store.clear_history(update.effective_chat.id)  # start fresh so old replies don't pull the language back
    await q.edit_message_text(f"✅ {LANG_NAMES[lang]}")
    await ctx.bot.send_message(update.effective_chat.id, WELCOME[lang] + FOOTER[lang], parse_mode="HTML")


async def saved(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    t = store.saved_totals()
    await update.message.reply_text(
        f"🌱 Oja Link Saved: {t['deals']} deals so far, about {naira(t['value_ngn'])} of food sold before it could waste.")


async def mylistings(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = store.my_listings(update.effective_chat.id)
    if not rows:
        await update.message.reply_text("You have no open listings. Tell me what you have or need!")
        return
    lines = [f"{r['id']}: {r['type']} – {r['quantity']:g} {r['unit']} of {r['item']} ({r['area']})" for r in rows]
    await update.message.reply_text("Your open listings:\n" + "\n".join(lines))


def to_telegram_html(text):
    """Turn the model's light markdown into Telegram HTML and drop citation markers."""
    text = re.sub(r"\s*\[(?:S\d+|\d+)(?:,\s*(?:S\d+|\d+))*\]", "", text)
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", text)
    text = re.sub(r"^#+\s*(.+)$", r"<b>\1</b>", text, flags=re.M)
    text = re.sub(r"^\s*[-*]\s+", "• ", text, flags=re.M)
    return text


async def send_reply(update: Update, text):
    try:
        await update.message.reply_text(to_telegram_html(text), parse_mode="HTML",
                                        disable_web_page_preview=True)
    except Exception:  # noqa: BLE001  (malformed HTML -> plain text)
        await update.message.reply_text(re.sub(r"\*\*|\[S\d+\]", "", text))


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    try:
        reply = await ask_model(update, ctx, update.message.text)
    except Exception:  # noqa: BLE001
        log.exception("model call failed")
        reply = "Sorry, Oja Link is having a network problem. Please try again in a minute."
    await send_reply(update, reply)


async def on_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    f = await update.message.photo[-1].get_file()
    data = bytes(await f.download_as_bytearray())
    b64 = base64.b64encode(data).decode()
    caption = update.message.caption or "Here is a photo of my goods."
    content = [
        {"type": "input_text", "text": caption + "\n(Describe what you see and its visible condition; "
                                                 "never claim food is safe from a photo alone.)"},
        {"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64}"},
    ]
    try:
        reply = await ask_model(update, ctx, content)
    except Exception:  # noqa: BLE001
        log.exception("photo call failed")
        reply = "Sorry, I couldn't read that photo. Please describe your goods in words."
    await send_reply(update, reply)


GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_MODEL", "gemini-3.1-flash-lite,gemini-3.5-flash,gemini-3.8-flash").split(",") if m.strip()]
TRANSCRIBE_PROMPT = (
    "Transcribe this voice note from a Lagos food trader exactly as spoken. The speaker may use English, "
    "Nigerian Pidgin, Yoruba, or a mix. Keep their language: do not translate. Write Yoruba in standard "
    "orthography with tone marks, and Pidgin as it is normally written. Write numbers and prices as digits "
    "(e.g. 10 bags, 75000). Lagos market and area names are common and must be spelled correctly, e.g. "
    "Mile 12, Oyingbo, Daleko, Mushin, Ile-Epo, Ikorodu, Ikotun, Egbeda, Agege, Kosofe, Ajah, Lekki, Ojodu, Orile, "
    "Ikeja, Yaba, Iju-Ishaga (so 'May 12' or 'mile twelve' means Mile 12). Return only the transcript. If no speech can be heard, return exactly: [NO SPEECH]"
)
VOICE_FALLBACK = ("🎙️ Sorry, I couldn't hear that voice note clearly. Please try again, "
                  "or type your message – even a short one like “I get 5 bags garri for Oyingbo”.")


async def transcribe(audio: bytes, mime: str):
    """Voice note -> text with the Gemini API. Returns None if it fails."""
    import httpx
    body = {"contents": [{"parts": [
        {"text": TRANSCRIBE_PROMPT},
        {"inline_data": {"mime_type": mime, "data": base64.b64encode(audio).decode()}},
    ]}], "generationConfig": {"temperature": 0}}
    async with httpx.AsyncClient(timeout=httpx.Timeout(35, connect=10)) as http:
        for model in GEMINI_MODELS:
            try:
                r = await http.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": GEMINI_API_KEY}, json=body)
            except httpx.TimeoutException:
                log.warning("gemini model %s timed out", model)
                continue
            if r.status_code >= 400:  # model missing, busy or refused: try the next one
                log.warning("gemini model %s returned %s: %s", model, r.status_code, r.text[:300])
                continue
            parts = r.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            log.info("transcribed with %s: %s", model, text[:200])
            return None if (not text or "[NO SPEECH]" in text) else text
    return None


async def on_voice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not GEMINI_API_KEY:
        await update.message.reply_text(
            "🎙️ Voice notes are coming soon to Oja Link (English, Pidgin and Yoruba). "
            "For now, please type your message – even a short one like “I get 5 bags garri for Oyingbo”.")
        return
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    media = update.message.voice or update.message.audio
    try:
        f = await media.get_file()
        audio = bytes(await f.download_as_bytearray())
        text = await transcribe(audio, getattr(media, "mime_type", None) or "audio/ogg")
    except Exception:  # noqa: BLE001
        log.exception("voice transcription failed")
        text = None
    if not text:
        await update.message.reply_text(VOICE_FALLBACK)
        return
    await update.message.reply_text(f"🎙️ I heard: “{text}”")
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    try:
        reply = await ask_model(update, ctx, text)
    except Exception:  # noqa: BLE001
        log.exception("model call failed")
        reply = "Sorry, Oja Link is having a network problem. Please try again in a minute."
    await send_reply(update, reply)


async def on_connection(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, action, cid = q.data.split(":")
    conn = store.get_connection(int(cid))
    if not conn or conn["status"] != "pending":
        await q.edit_message_text("This request has already been answered.")
        return
    row = store.get(conn["listing_id"])
    owner = update.effective_user
    if action == "decline":
        store.set_connection(conn["id"], "declined")
        await q.edit_message_text("You declined. Your details were not shared.")
        await ctx.bot.send_message(conn["requester_chat_id"],
                                   f"The trader for listing {row['id']} declined for now. I'll keep looking for you.")
        return
    store.set_connection(conn["id"], "accepted")
    requester = await ctx.bot.get_chat(conn["requester_chat_id"])
    owner_line = contact_line(owner.id, owner.full_name, owner.username)
    req_line = contact_line(requester.id, conn["requester_name"], requester.username)
    tips = ("\n\nAgree: price per unit, quantity, who handles transport (buyer picks up / seller delivers / share), "
            "and a busy meeting point. Inspect goods before paying. Oja Link never handles money.")
    await q.edit_message_text(f"✅ Connected! Contact {req_line} about listing {row['id']}.{tips}", parse_mode="HTML")
    await ctx.bot.send_message(conn["requester_chat_id"],
                               f"✅ The trader accepted! Contact {owner_line} about listing {row['id']} "
                               f"({row['quantity']:g} {row['unit']} of {row['item']}).{tips}", parse_mode="HTML")


def main():
    store.init()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler(["start", "help"], start))
    app.add_handler(CommandHandler("language", language))
    app.add_handler(CallbackQueryHandler(on_language, pattern=r"^lang:"))
    app.add_handler(CommandHandler("saved", saved))
    app.add_handler(CommandHandler("mylistings", mylistings))
    app.add_handler(CallbackQueryHandler(on_connection, pattern=r"^conn:"))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    public_url = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("PUBLIC_URL")
    if public_url:
        port = int(os.environ.get("PORT", "8080"))
        import hashlib
        secret = os.environ.get("WEBHOOK_SECRET") or "oja" + hashlib.sha256(TELEGRAM_TOKEN.encode()).hexdigest()[:32]
        app.run_webhook(listen="0.0.0.0", port=port, url_path=secret,
                        webhook_url=f"{public_url.rstrip('/')}/{secret}", secret_token=secret)
    else:
        app.run_polling()


if __name__ == "__main__":
    main()
