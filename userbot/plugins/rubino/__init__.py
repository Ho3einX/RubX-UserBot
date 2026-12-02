"""Rubino plugin: pages, profiles, posts, comments and uploads through RubX's Rubino client."""

from __future__ import annotations

import re
from typing import Any

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import truncate
from userbot.core.helpers import download_media, items

PLUGIN_NAME = "rubino"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Rubino pages, profiles, posts, comments and uploads (RubX Rubino client)"
PLUGIN_DEPENDS = ("system",)

CATEGORY = "rubino"
PROFILE_ID = re.compile(r"^[0-9a-f]{24}$")
PROFILE_TTL = 600.0


async def _rubino_call(ctx: Context, method: str, *args: Any, idempotent: bool = True, **kwargs: Any) -> Any:
    rubino = ctx.api.rubino()
    return await ctx.client.call(getattr(rubino, method), *args, idempotent=idempotent, **kwargs)


async def _profiles(ctx: Context) -> list[Any]:
    result = await _rubino_call(ctx, "get_profile_list", limit=20)
    return items(result, "profiles")


async def default_profile(ctx: Context) -> str:
    """Id of the account's default Rubino page (cached for ten minutes)."""
    cached = ctx.app.cache.get("rubino:default")
    if isinstance(cached, str):
        return cached
    profiles = await _profiles(ctx)
    if not profiles:
        raise UserError("rubino.no_pages")
    chosen = next((profile for profile in profiles if profile.is_default), profiles[0])
    profile_id = str(chosen.id)
    ctx.app.cache.set("rubino:default", profile_id, PROFILE_TTL)
    return profile_id


async def _target_profile(ctx: Context, value: str) -> str:
    """A page id from an id or a username."""
    if PROFILE_ID.match(value):
        return value
    result = await _rubino_call(ctx, "is_exist_username", value.lstrip("@"))
    profile_id = result.find_keys("id") if result is not None else None
    if not result.find_keys("exist") or not profile_id:
        raise UserError("rubino.no_profile", name=value)
    return str(profile_id)


def _profile_lines(ctx: Context, profile: Any) -> list[tuple[str, Any]]:
    return [
        (ctx.t("account.username"), f"@{profile.username}" if profile.username else None),
        (ctx.t("account.name"), profile.name),
        ("id", f"`{profile.id}`" if profile.id else None),
        (ctx.t("rubino.posts"), profile.post_count),
        (ctx.t("rubino.followers"), profile.follower_count),
        (ctx.t("rubino.following"), profile.following_count),
        (ctx.t("account.bio"), profile.bio),
    ]


@command(
    "rubino",
    aliases=["rpages"],
    description="Your Rubino pages",
    description_fa="صفحه‌های روبینوی شما",
    category=CATEGORY,
)
async def rubino_command(ctx: Context) -> None:
    """List pages, marking the default one."""
    profiles = await _profiles(ctx)
    lines = [
        f"{'⭐' if profile.is_default else '•'} @{profile.username or '-'} — `{profile.id}` "
        f"({profile.follower_count or 0} {ctx.t('rubino.followers')})"
        for profile in profiles
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("rubino.pages_title", count=len(profiles)), lines or ["-"]))


@command(
    "rprofile",
    usage="[page id]",
    description="Details of your Rubino page",
    description_fa="جزئیات صفحه روبینوی شما",
    category=CATEGORY,
)
async def rprofile_command(ctx: Context) -> None:
    """``get_my_profile_info``."""
    profile_id = ctx.args.get(0) or await default_profile(ctx)
    result = await _rubino_call(ctx, "get_my_profile_info", profile_id)
    profile = result.find_keys("profile") or result
    await ctx.respond(ctx.fmt.block(ctx.t("rubino.profile_title"), _profile_lines(ctx, profile)))


@command(
    "rprofileinfo",
    usage="<@username | page id>",
    description="Details of any Rubino page",
    description_fa="جزئیات هر صفحه روبینو",
    category=CATEGORY,
    min_args=1,
)
async def rprofileinfo_command(ctx: Context) -> None:
    """``get_profile_info`` of a target page."""
    target = await _target_profile(ctx, ctx.args.get(0) or "")
    result = await _rubino_call(ctx, "get_profile_info", await default_profile(ctx), target)
    profile = result.find_keys("profile") or result
    await ctx.respond(ctx.fmt.block(ctx.t("rubino.profile_title"), _profile_lines(ctx, profile)))


def _post_line(post: Any) -> str:
    caption = truncate(str(post.caption or "").replace("\n", " "), 50) or "-"
    return f"`{post.id}` ❤️{post.likes_count or 0} 💬{post.comment_count or 0} {caption}"


@command(
    "rposts",
    usage="[@username | page id] [count]",
    description="Recent posts of a Rubino page (see the docs for a RubX caveat)",
    description_fa="پست‌های اخیر یک صفحه روبینو (به نکته RubX در مستندات توجه کنید)",
    category=CATEGORY,
)
async def rposts_command(ctx: Context) -> None:
    """``get_profile_posts``; RubX sends it as ``getRecentFollowingPosts``."""
    mine = await default_profile(ctx)
    first = ctx.args.get(0)
    target = await _target_profile(ctx, first) if first and not first.isdigit() else mine
    count = ctx.args.int(1 if first and not first.isdigit() else 0, default=10, minimum=1, maximum=30)
    result = await _rubino_call(ctx, "get_profile_posts", target, mine, limit=count)
    posts = items(result, "posts")
    await ctx.respond(
        ctx.fmt.section(ctx.t("rubino.posts_title", count=len(posts)), [_post_line(p) for p in posts] or ["-"])
    )


async def _post_from_link(ctx: Context, link: str) -> Any:
    result = await _rubino_call(ctx, "get_post_by_share_link", link, await default_profile(ctx))
    post = result.find_keys("post") if result is not None else None
    if post is None:
        raise UserError("rubino.no_post")
    return post


@command(
    "rpost",
    usage="<share link>",
    description="Details of a Rubino post from its share link",
    description_fa="جزئیات پست روبینو از لینک اشتراک",
    category=CATEGORY,
    min_args=1,
)
async def rpost_command(ctx: Context) -> None:
    """``get_post_by_share_link``."""
    post = await _post_from_link(ctx, ctx.args.get(0) or "")
    pairs = [
        ("id", f"`{post.id}`"),
        (ctx.t("rubino.page"), f"`{post.profile_id}`"),
        (ctx.t("rubino.likes"), post.likes_count),
        (ctx.t("rubino.comments"), post.comment_count),
        (ctx.t("rubino.views"), post.view_count),
        (ctx.t("rubino.caption"), truncate(str(post.caption or ""), 500) or None),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("rubino.post_title"), pairs))


@command(
    "rcomments",
    usage="<share link> [count]",
    description="Comments of a Rubino post",
    description_fa="نظرهای یک پست روبینو",
    category=CATEGORY,
    min_args=1,
)
async def rcomments_command(ctx: Context) -> None:
    """``get_comments`` of the post behind a share link."""
    post = await _post_from_link(ctx, ctx.args.get(0) or "")
    count = ctx.args.int(1, default=15, minimum=1, maximum=50)
    result = await _rubino_call(
        ctx, "get_comments", str(post.id), await default_profile(ctx), str(post.profile_id), limit=count
    )
    comments = items(result, "comments")
    lines = [
        f"@{comment.find_keys('username') or '-'}: {truncate(str(comment.content or comment.text or ''), 80)}"
        for comment in comments
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("rubino.comments_title", count=len(comments)), lines or ["-"]))


@command(
    "rupload",
    usage="[caption] (reply to a photo or video)",
    description="Publish the replied photo or video on your Rubino page (asks for confirmation)",
    description_fa="انتشار عکس یا ویدیوی ریپلای‌شده در صفحه روبینو (با تایید)",
    category=CATEGORY,
    requires_reply=True,
)
async def rupload_command(ctx: Context) -> None:
    """``add_picture`` or ``add_video`` after confirmation (posts are public)."""
    replied = await ctx.require_reply()
    if not (replied.photo or replied.video):
        raise UserError("rubino.media_required")
    profile_id = await default_profile(ctx)
    caption = ctx.args.text_after(0) or None
    is_video = bool(replied.video)

    async def publish() -> str:
        data, info = await download_media(ctx, replied)
        method = "add_video" if is_video else "add_picture"
        name = str(info.get("file_name") or ("video.mp4" if is_video else "photo.jpg"))
        await _rubino_call(ctx, method, profile_id, data, caption, name, idempotent=False)
        return ctx.t("rubino.published")

    await ctx.confirm(ctx.t("rubino.upload_review"), publish)
