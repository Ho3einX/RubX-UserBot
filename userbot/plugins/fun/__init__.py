"""Fun plugin: jokes, quotes, facts, games and text toys (can be disabled independently)."""

from __future__ import annotations

import asyncio
import hashlib
import random

from userbot.config.permissions import Level
from userbot.core.command import command
from userbot.core.context import Context, UserError

PLUGIN_NAME = "fun"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Jokes, quotes, facts, small games and text toys"
PLUGIN_DEPENDS = ("system",)

CATEGORY = "fun"
MAX_COUNTDOWN = 10

JOKES = {
    "fa": [
        "برنامه‌نویس به نانوایی می‌رود: «یک نان بدهید، اگر تازه بود ده تا.» با ده نان برمی‌گردد.",
        "چرا برنامه‌نویس‌ها تاریکی را دوست دارند؟ چون نور باگ‌ها را جذب می‌کند!",
        "کامپیوتر از دکتر پرسید: «سرم درد می‌کند.» دکتر گفت: «حتماً ویروس گرفته‌ای.»",
        "گفتم کد را تمیز می‌کنم؛ حالا هم کد تمیز است هم هیچ‌چیز کار نمی‌کند.",
        "رمز عبورم را «اشتباه» گذاشتم؛ هر بار فراموش کنم، سیستم می‌گوید رمزت اشتباه است!",
    ],
    "en": [
        "Why do programmers prefer dark mode? Because light attracts bugs.",
        "There are 10 kinds of people: those who understand binary and those who don't.",
        "I would tell you a UDP joke, but you might not get it.",
        "A SQL query walks into a bar, walks up to two tables and asks: may I join you?",
        "My code has no bugs, only undocumented features.",
    ],
}
QUOTES = {
    "fa": [
        "«دانا داند و پرسد، نادان نداند و نپرسد.» — سعدی",
        "«توانا بود هر که دانا بود.» — فردوسی",
        "«هر کسی کو دور ماند از اصل خویش، باز جوید روزگار وصل خویش.» — مولوی",
        "«علم بی‌عمل، درخت بی‌ثمر است.» — سعدی",
        "«در نومیدی بسی امید است، پایان شب سیه سپید است.» — نظامی",
    ],
    "en": [
        "“Simplicity is the soul of efficiency.” — Austin Freeman",
        "“First, solve the problem. Then, write the code.” — John Johnson",
        "“The best way to predict the future is to invent it.” — Alan Kay",
        "“Talk is cheap. Show me the code.” — Linus Torvalds",
        "“Well begun is half done.” — Aristotle",
    ],
}
FACTS = {
    "fa": [
        "قلب میگو در سر آن قرار دارد.",
        "هشت‌پا سه قلب و خون آبی دارد.",
        "عسل در صورت نگهداری درست تقریباً هرگز فاسد نمی‌شود.",
        "ونوس تنها سیاره منظومه شمسی است که در جهت ساعت می‌چرخد.",
        "اولین باگ کامپیوتر واقعاً یک بید بود که در رله گیر کرده بود.",
    ],
    "en": [
        "A shrimp's heart is in its head.",
        "Octopuses have three hearts and blue blood.",
        "Honey stored properly practically never spoils.",
        "Venus is the only planet in the Solar System that spins clockwise.",
        "The first computer bug was an actual moth stuck in a relay.",
    ],
}
EIGHT_BALL = {
    "fa": [
        "قطعاً بله.",
        "بدون شک.",
        "احتمالاً.",
        "نشانه‌ها مثبت است.",
        "بعداً دوباره بپرس.",
        "الان نمی‌توانم بگویم.",
        "روی آن حساب نکن.",
        "جوابم منفی است.",
        "خیلی بعید است.",
    ],
    "en": [
        "It is certain.",
        "Without a doubt.",
        "Most likely.",
        "Signs point to yes.",
        "Ask again later.",
        "Cannot predict now.",
        "Don't count on it.",
        "My reply is no.",
        "Very doubtful.",
    ],
}
RPS = {"rock": "🪨", "paper": "📄", "scissors": "✂️", "سنگ": "🪨", "کاغذ": "📄", "قیچی": "✂️"}
RPS_CANON = {"سنگ": "rock", "کاغذ": "paper", "قیچی": "scissors"}
BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
FLIP_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,!?()[]{}'\"",
    "ɐqɔpǝɟƃɥᴉɾʞlɯuodbɹsʇnʌʍxʎz∀ᗺƆᗡƎℲ⅁HIſʞ˥WNOԀῸᴚS⊥∩ΛMX⅄Z0ƖᄅƐㄣϛ9ㄥ86˙'¡¿)(][}{,„",
)
EMOJI_MAP = {
    "love": "❤️",
    "heart": "❤️",
    "fire": "🔥",
    "happy": "😊",
    "sad": "😢",
    "cool": "😎",
    "sun": "☀️",
    "moon": "🌙",
    "star": "⭐",
    "cat": "🐱",
    "dog": "🐶",
    "pizza": "🍕",
    "coffee": "☕",
    "ok": "👌",
    "yes": "✅",
    "no": "❌",
    "عشق": "❤️",
    "آتش": "🔥",
    "خوشحال": "😊",
    "غمگین": "😢",
    "خورشید": "☀️",
    "ماه": "🌙",
    "ستاره": "⭐",
    "گربه": "🐱",
    "سگ": "🐶",
    "قهوه": "☕",
    "گل": "🌹",
    "باران": "🌧",
}


def _pick(ctx: Context, table: dict[str, list[str]]) -> str:
    return random.choice(table.get(ctx.lang) or table["en"])


def _simple(name: str, table: dict[str, list[str]], emoji: str, description: str, description_fa: str) -> None:
    @command(name, description=description, description_fa=description_fa, category=CATEGORY, permission=Level.SUDO)
    async def handler(ctx: Context) -> None:
        await ctx.respond(f"{emoji} {_pick(ctx, table)}")

    handler.__name__ = f"{name}_command"
    globals()[handler.__name__] = handler


_simple("joke", JOKES, "😂", "A random joke", "یک جوک تصادفی")
_simple("quotes", QUOTES, "💬", "A random famous quote (.quote formats text)", "یک جمله قصار تصادفی")
_simple("fact", FACTS, "🧠", "A random fact", "یک دانستنی تصادفی")


@command(
    "8ball",
    usage="<question>",
    description="Ask the magic 8-ball",
    description_fa="از توپ جادویی بپرس",
    category=CATEGORY,
    permission=Level.SUDO,
    min_args=1,
)
async def eightball_command(ctx: Context) -> None:
    """Random answer."""
    await ctx.respond(f"🎱 {_pick(ctx, EIGHT_BALL)}")


@command(
    "coin",
    description="Flip a coin",
    description_fa="شیر یا خط",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def coin_command(ctx: Context) -> None:
    """Heads or tails."""
    await ctx.respond(ctx.t(random.choice(["fun.heads", "fun.tails"])))


@command(
    "dice",
    usage="[sides 2-100]",
    description="Roll a die",
    description_fa="انداختن تاس",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def dice_command(ctx: Context) -> None:
    """Random face."""
    sides = ctx.args.int(0, default=6, minimum=2, maximum=100)
    await ctx.respond(ctx.t("fun.dice", value=random.randint(1, sides), sides=sides))


@command(
    "rps",
    usage="<rock|paper|scissors>",
    description="Rock, paper, scissors",
    description_fa="سنگ، کاغذ، قیچی",
    category=CATEGORY,
    permission=Level.SUDO,
    min_args=1,
)
async def rps_command(ctx: Context) -> None:
    """Play one round."""
    raw = (ctx.args.get(0) or "").lower()
    if raw not in RPS:
        raise UserError("error.usage", usage=ctx.usage())
    mine = RPS_CANON.get(raw, raw)
    theirs = random.choice(list(BEATS))
    if mine == theirs:
        key = "fun.draw"
    elif BEATS[mine] == theirs:
        key = "fun.win"
    else:
        key = "fun.lose"
    await ctx.respond(f"{RPS[mine]} vs {RPS[theirs]} — {ctx.t(key)}")


async def _text(ctx: Context) -> str:
    text = ctx.args.text_after(0)
    if not text:
        replied = await ctx.get_reply()
        text = replied.text if replied is not None and isinstance(replied.text, str) else ""
    if not text:
        raise UserError("error.usage", usage=ctx.usage())
    return text


@command(
    "reverse",
    usage="<text> (or reply)",
    description="Reverse a text",
    description_fa="برعکس کردن متن",
    category=CATEGORY,
)
async def reverse_command(ctx: Context) -> None:
    """Characters in reverse order."""
    await ctx.respond((await _text(ctx))[::-1])


@command(
    "emojify",
    usage="<text> (or reply)",
    description="Add matching emoji to words",
    description_fa="افزودن ایموجی به کلمه‌ها",
    category=CATEGORY,
)
async def emojify_command(ctx: Context) -> None:
    """Append an emoji to known words."""
    words = (await _text(ctx)).split()
    await ctx.respond(
        " ".join(f"{word} {EMOJI_MAP[word.lower()]}" if word.lower() in EMOJI_MAP else word for word in words)
    )


@command(
    "mock",
    usage="<text> (or reply)",
    description="aLtErNaTiNg CaSe text",
    description_fa="متن با حروف یکی‌درمیان بزرگ و کوچک",
    category=CATEGORY,
)
async def mock_command(ctx: Context) -> None:
    """Alternate letter case."""
    text = await _text(ctx)
    out, upper = [], False
    for char in text:
        if char.isalpha():
            out.append(char.upper() if upper else char.lower())
            upper = not upper
        else:
            out.append(char)
    await ctx.respond("".join(out))


@command(
    "flip",
    usage="<text> (or reply)",
    description="Turn Latin text upside down",
    description_fa="وارونه کردن متن لاتین",
    category=CATEGORY,
)
async def flip_command(ctx: Context) -> None:
    """Upside-down characters."""
    await ctx.respond((await _text(ctx)).translate(FLIP_MAP)[::-1])


@command(
    "countdown",
    usage="[seconds 1-10]",
    description="Count down in one message (at most 10 steps)",
    description_fa="شمارش معکوس در یک پیام (حداکثر ۱۰ مرحله)",
    category=CATEGORY,
)
async def countdown_command(ctx: Context) -> None:
    """Edit one message once per second."""
    seconds = ctx.args.int(0, default=5, minimum=1, maximum=MAX_COUNTDOWN)
    for value in range(seconds, 0, -1):
        await ctx.respond(f"⏳ {value}")
        await asyncio.sleep(1)
    await ctx.respond(ctx.t("fun.countdown_done"))


@command(
    "love",
    usage="<name> <name>",
    description="Love meter for two names (just for fun)",
    description_fa="سنجش عشق دو نام (برای سرگرمی)",
    category=CATEGORY,
    permission=Level.SUDO,
    min_args=2,
)
async def love_command(ctx: Context) -> None:
    """Deterministic score from the two names."""
    first, second = sorted([(ctx.args.get(0) or "").lower(), ctx.args.rest(1).lower()])
    score = int(hashlib.sha256(f"{first}|{second}".encode()).hexdigest(), 16) % 101
    bar = "❤️" * (score // 20) + "🤍" * (5 - score // 20)
    await ctx.respond(f"{bar} {score}%")


@command(
    "rate",
    usage="<anything>",
    description="Rate something from 0 to 10 (just for fun)",
    description_fa="امتیاز ۰ تا ۱۰ به هر چیزی (برای سرگرمی)",
    category=CATEGORY,
    permission=Level.SUDO,
    min_args=1,
)
async def rate_command(ctx: Context) -> None:
    """Deterministic rating of a text."""
    thing = ctx.args.rest()
    score = int(hashlib.sha256(thing.lower().encode()).hexdigest(), 16) % 11
    await ctx.respond(ctx.t("fun.rate", thing=thing, score=score))
