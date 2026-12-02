"""Utilities plugin: time and date, calculator, encoders, generators, timers, polls and lookups."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import random
import secrets
import string
import time
import urllib.parse
import uuid
from datetime import datetime
from ipaddress import ip_address
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from userbot.config.permissions import Level
from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import code_block, human_duration, parse_duration
from userbot.core.http import ServiceDisabled, ServiceError
from userbot.core.jalali import MONTHS_EN, MONTHS_FA, WEEKDAYS_FA, gregorian_to_jalali
from userbot.core.media_tools import has_qrcode, make_qr
from userbot.core.safe_calc import CalcError, evaluate

PLUGIN_NAME = "utilities"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Time, calculator, encoders, generators, timers, polls, weather and IP lookups"
PLUGIN_DEPENDS = ("system",)

CATEGORY = "utilities"
HASHES = ("md5", "sha1", "sha256", "sha512")
MAX_TIMER = 24 * 3600
WEATHER_URL = "https://wttr.in/{city}"
IPINFO_URL = "https://ipinfo.io/{ip}/json"

stopwatches: dict[str, float] = {}


def _zone(ctx: Context, name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or str(ctx.app.prefs.get("timezone")))
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise UserError("error.invalid_value", detail=name or "") from error


@command(
    "time",
    usage="[time zone, e.g. Europe/Berlin]",
    description="Current time in the configured or a given time zone",
    description_fa="ساعت فعلی در منطقه زمانی تنظیم‌شده یا دلخواه",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def time_command(ctx: Context) -> None:
    """Clock time."""
    zone = _zone(ctx, ctx.args.get(0))
    now = datetime.now(zone)
    await ctx.respond(ctx.t("util.time", time=now.strftime("%H:%M:%S"), zone=str(zone)))


@command(
    "date",
    usage="[time zone]",
    description="Today's date in the Gregorian and Solar Hijri calendars",
    description_fa="تاریخ امروز به میلادی و شمسی",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def date_command(ctx: Context) -> None:
    """Gregorian and Jalali dates."""
    now = datetime.now(_zone(ctx, ctx.args.get(0)))
    year, month, day = gregorian_to_jalali(now.date())
    if ctx.lang == "fa":
        jalali = f"{WEEKDAYS_FA[now.weekday()]} {day} {MONTHS_FA[month - 1]} {year}"
    else:
        jalali = f"{day} {MONTHS_EN[month - 1]} {year}"
    await ctx.respond(ctx.t("util.date", gregorian=now.strftime("%A %Y-%m-%d"), jalali=jalali))


@command(
    "weather",
    usage="<city>",
    description="Current weather from wttr.in (external, optional)",
    description_fa="وضعیت هوا از wttr.in (خارجی و اختیاری)",
    category=CATEGORY,
    min_args=1,
    cooldown=5,
)
async def weather_command(ctx: Context) -> None:
    """One-line weather report."""
    city = ctx.args.rest()[:60]
    url = WEATHER_URL.format(city=urllib.parse.quote(city))
    try:
        data = await ctx.app.http.get_json(url, {"format": "j1", "lang": ctx.lang})
    except ServiceDisabled as error:
        raise UserError("error.service_disabled") from error
    except ServiceError as error:
        raise UserError("error.service_failed", detail=str(error)) from error
    try:
        current = data["current_condition"][0]
        localized = current.get(f"lang_{ctx.lang}") or current.get("weatherDesc")
        description = localized[0]["value"] if localized else "-"
    except (KeyError, IndexError, TypeError) as error:
        raise UserError("error.service_failed", detail="unexpected answer") from error
    pairs = [
        (ctx.t("util.condition"), description),
        (ctx.t("util.temperature"), f"{current.get('temp_C')}°C ({current.get('FeelsLikeC')}°C)"),
        (ctx.t("util.humidity"), f"{current.get('humidity')}%"),
        (ctx.t("util.wind"), f"{current.get('windspeedKmph')} km/h"),
    ]
    await ctx.respond(ctx.fmt.block(f"🌤 {city}", pairs))


@command(
    "calc",
    aliases=["calculate"],
    usage="<expression>",
    description="Safe calculator: + - * / // % ** ( ) sqrt sin cos log pi e …",
    description_fa="ماشین‌حساب امن: + - * / // % ** ( ) sqrt sin cos log pi e …",
    category=CATEGORY,
    permission=Level.SUDO,
    min_args=1,
)
async def calc_command(ctx: Context) -> None:
    """Evaluate without ``eval``."""
    expression = ctx.args.text_after(0)
    try:
        result = evaluate(expression)
    except CalcError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    if isinstance(result, float) and result.is_integer() and abs(result) < 1e15:
        result = int(result)
    await ctx.respond(f"🧮 `{expression}` = **{result}**")


@command(
    "random",
    aliases=["rand"],
    usage="[max] | <min> <max>",
    description="Random whole number (1-100 by default)",
    description_fa="عدد تصادفی (پیش‌فرض ۱ تا ۱۰۰)",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def random_command(ctx: Context) -> None:
    """Uniform random integer."""
    if len(ctx.args) >= 2:
        low, high = ctx.args.int(0), ctx.args.int(1)
    else:
        low, high = 1, ctx.args.int(0, default=100)
    if low > high:
        low, high = high, low
    await ctx.respond(ctx.t("util.random", value=random.randint(low, high), low=low, high=high))


@command(
    "choose",
    aliases=["pick"],
    usage="<a | b | c>  or  <a, b, c>",
    description="Pick one option at random",
    description_fa="انتخاب تصادفی یک گزینه",
    category=CATEGORY,
    permission=Level.SUDO,
    min_args=1,
)
async def choose_command(ctx: Context) -> None:
    """Options separated by ``|``, commas or spaces."""
    raw = ctx.args.text_after(0)
    separator = "|" if "|" in raw else "," if "," in raw else None
    options = [item.strip() for item in (raw.split(separator) if separator else ctx.args.args) if item.strip()]
    if len(options) < 2:
        raise UserError("util.need_options")
    await ctx.respond(ctx.t("util.choice", choice=random.choice(options)))


@command(
    "uuid",
    description="Generate a random UUID",
    description_fa="ساخت UUID تصادفی",
    category=CATEGORY,
)
async def uuid_command(ctx: Context) -> None:
    """UUID4."""
    await ctx.respond(f"`{uuid.uuid4()}`")


@command(
    "qr",
    usage="<text>",
    description="QR code image of a text (needs the qrcode package)",
    description_fa="تصویر کد QR از یک متن (نیاز به بسته qrcode)",
    category=CATEGORY,
    min_args=1,
)
async def qr_command(ctx: Context) -> None:
    """PNG QR code."""
    if not has_qrcode():
        raise UserError("error.missing_dependency", name="qrcode")
    text = ctx.args.text_after(0)[:1000]
    data = await make_qr(text)
    await ctx.client.throttle()
    await ctx.client.call(ctx.api.send_photo, ctx.chat_guid, data, reply_to_message_id=ctx.message_id)


@command(
    "base64",
    aliases=["b64"],
    usage="<encode|decode> <text>",
    description="Base64 encode or decode text",
    description_fa="رمزگذاری یا رمزگشایی Base64",
    category=CATEGORY,
    min_args=2,
)
async def base64_command(ctx: Context) -> None:
    """UTF-8 text to and from Base64."""
    mode = (ctx.args.get(0) or "").lower()
    text = ctx.args.text_after(1)
    if mode in ("encode", "e", "enc"):
        result = base64.b64encode(text.encode("utf-8")).decode("ascii")
    elif mode in ("decode", "d", "dec"):
        try:
            result = base64.b64decode(text.strip(), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError) as error:
            raise UserError("error.invalid_value", detail="base64") from error
    else:
        raise UserError("error.usage", usage=ctx.usage())
    await ctx.respond(code_block(result))


@command(
    "urlencode",
    usage="<text>",
    description="Percent-encode text for URLs",
    description_fa="کدگذاری متن برای URL",
    category=CATEGORY,
    min_args=1,
)
async def urlencode_command(ctx: Context) -> None:
    """``urllib.parse.quote``."""
    await ctx.respond(code_block(urllib.parse.quote(ctx.args.text_after(0), safe="")))


@command(
    "urldecode",
    usage="<text>",
    description="Decode percent-encoded text",
    description_fa="رمزگشایی متن کدگذاری‌شده URL",
    category=CATEGORY,
    min_args=1,
)
async def urldecode_command(ctx: Context) -> None:
    """``urllib.parse.unquote``."""
    await ctx.respond(code_block(urllib.parse.unquote(ctx.args.text_after(0))))


@command(
    "hash",
    usage="<md5|sha1|sha256|sha512> <text>",
    description="Hash a text",
    description_fa="محاسبه هش متن",
    category=CATEGORY,
    min_args=2,
)
async def hash_command(ctx: Context) -> None:
    """Hex digest."""
    name = (ctx.args.get(0) or "").lower()
    if name not in HASHES:
        raise UserError("error.invalid_value", detail=name)
    digest = hashlib.new(name, ctx.args.text_after(1).encode("utf-8")).hexdigest()
    await ctx.respond(f"{name}: `{digest}`")


@command(
    "json",
    usage="[json text] (or reply)",
    description="Validate and pretty-print JSON",
    description_fa="اعتبارسنجی و مرتب‌سازی JSON",
    category=CATEGORY,
)
async def json_command(ctx: Context) -> None:
    """Pretty JSON or the parse error."""
    text = ctx.args.text_after(0)
    if not text:
        replied = await ctx.get_reply()
        text = replied.text if replied is not None and isinstance(replied.text, str) else ""
    if not text:
        raise UserError("error.usage", usage=ctx.usage())
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise UserError("util.json_invalid", line=error.lineno, column=error.colno, error=error.msg) from error
    await ctx.respond(code_block(json.dumps(data, ensure_ascii=False, indent=2)[:3500]))


@command(
    "password",
    aliases=["pass"],
    usage="[length 8-64] [--nosymbols]",
    description="Generate a strong random password",
    description_fa="ساخت رمز عبور قوی تصادفی",
    category=CATEGORY,
)
async def password_command(ctx: Context) -> None:
    """Cryptographically random password with every character class."""
    length = ctx.args.int(0, default=16, minimum=8, maximum=64)
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits]
    if not ctx.args.flag("nosymbols"):
        pools.append("!@#$%^&*-_=+?")
    chars = [secrets.choice(pool) for pool in pools]
    alphabet = "".join(pools)
    chars.extend(secrets.choice(alphabet) for _ in range(length - len(chars)))
    random.SystemRandom().shuffle(chars)
    await ctx.respond(f"🔐 `{''.join(chars)}`")


@command(
    "timer",
    usage="<duration e.g. 5m> [label]",
    description="Notify this chat when a timer ends (max 24h; cancel with .cancel)",
    description_fa="اعلام پایان تایمر در همین چت (حداکثر ۲۴ ساعت؛ لغو با .cancel)",
    category=CATEGORY,
    min_args=1,
)
async def timer_command(ctx: Context) -> None:
    """In-memory timer task (not persisted across restarts; use .remind for that)."""
    try:
        seconds = parse_duration(ctx.args.get(0) or "")
    except ValueError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    if seconds > MAX_TIMER:
        raise UserError("error.invalid_value", detail="24h max")
    label = ctx.args.rest(1) or "⏰"
    chat = ctx.chat_guid
    app = ctx.app
    text = ctx.t("util.timer_done", label=label)

    async def ring() -> None:
        await asyncio.sleep(seconds)
        await app.client.send_text(chat, text)

    record = app.tasks.spawn(ring(), f"timer {label}", owner="plugin:utilities", chat_guid=chat)
    await ctx.respond(ctx.t("util.timer_set", duration=human_duration(seconds), id=record.id))


@command(
    "stopwatch",
    aliases=["sw"],
    usage="[start|stop|status]",
    description="A stopwatch for this chat",
    description_fa="کرنومتر برای همین چت",
    category=CATEGORY,
)
async def stopwatch_command(ctx: Context) -> None:
    """Start, read or stop."""
    action = (ctx.args.get(0) or "status").lower()
    started = stopwatches.get(ctx.chat_guid)
    if action == "start":
        stopwatches[ctx.chat_guid] = time.monotonic()
        await ctx.respond(ctx.t("util.sw_started"))
        return
    if started is None:
        await ctx.respond(ctx.t("util.sw_none"))
        return
    elapsed = time.monotonic() - started
    if action == "stop":
        del stopwatches[ctx.chat_guid]
        await ctx.respond(ctx.t("util.sw_stopped", elapsed=f"{elapsed:.1f}s ({human_duration(elapsed)})"))
        return
    await ctx.respond(ctx.t("util.sw_running", elapsed=f"{elapsed:.1f}s"))


@command(
    "poll",
    usage='"<question>" "<option 1>" "<option 2>" … [--quiz=N] [--public] [--multiple]',
    description="Create a poll or quiz in this chat",
    description_fa="ساخت نظرسنجی یا آزمون در همین چت",
    category=CATEGORY,
    chat_types=["group", "channel"],
    min_args=3,
)
async def poll_command(ctx: Context) -> None:
    """``create_poll`` with 2-10 options."""
    question, options = ctx.args.get(0) or "", ctx.args.args[1:]
    if not 2 <= len(options) <= 10 or len(question) > 255:
        raise UserError("util.poll_options")
    quiz = ctx.args.flags.get("quiz")
    anonymous = not ctx.args.flag("public")
    if isinstance(quiz, str):
        index = int(quiz) if quiz.isdigit() else 0
        if not 1 <= index <= len(options):
            raise UserError("util.poll_options")
        await ctx.client.throttle()
        await ctx.client.call(
            ctx.api.create_poll,
            ctx.chat_guid,
            question,
            options,
            type="Quiz",
            is_anonymous=anonymous,
            allows_multiple_answers=False,
            correct_option_index=index - 1,
        )
    else:
        await ctx.client.throttle()
        await ctx.client.call(
            ctx.api.create_poll,
            ctx.chat_guid,
            question,
            options,
            is_anonymous=anonymous,
            allows_multiple_answers=ctx.args.flag("multiple"),
        )
    if ctx.message.is_me:
        await ctx.client.call(ctx.api.delete_messages, ctx.chat_guid, [ctx.message_id])


@command(
    "ipinfo",
    usage="<ip address>",
    description="Location and network of a public IP address (ipinfo.io, external)",
    description_fa="موقعیت و شبکه یک IP عمومی (ipinfo.io، خارجی)",
    category=CATEGORY,
    min_args=1,
    cooldown=5,
)
async def ipinfo_command(ctx: Context) -> None:
    """Public IP lookup; private and reserved addresses are refused."""
    raw = ctx.args.get(0) or ""
    try:
        address = ip_address(raw)
    except ValueError as error:
        raise UserError("error.invalid_value", detail=raw) from error
    if not address.is_global:
        raise UserError("util.ip_private")
    try:
        data = await ctx.app.http.get_json(IPINFO_URL.format(ip=address))
    except ServiceDisabled as error:
        raise UserError("error.service_disabled") from error
    except ServiceError as error:
        raise UserError("error.service_failed", detail=str(error)) from error
    if not isinstance(data, dict):
        raise UserError("error.service_failed", detail="unexpected answer")
    keys = ("ip", "hostname", "city", "region", "country", "loc", "org", "timezone")
    await ctx.respond(ctx.fmt.block("🌐 IP", [(key, data.get(key)) for key in keys]))


@command(
    "useragent",
    aliases=["ua"],
    description="User agent and platform RubX presents to Rubika",
    description_fa="User-Agent و پلتفرمی که RubX به روبیکا نشان می‌دهد",
    category=CATEGORY,
)
async def useragent_command(ctx: Context) -> None:
    """Values from the RubX client."""
    pairs = [("platform", ctx.api.platform), ("user-agent", ctx.api.user_agent)]
    await ctx.respond(ctx.fmt.block("🧭 RubX", pairs))
