"""Plugin discovery, trust boundary, load/unload/reload, dependencies and isolation."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from tests.conftest import FakeRubX, make_update
from userbot.core.app import Application
from userbot.core.plugin_manager import PluginError

GOOD = '''
"""A test plugin."""
from userbot.core.command import command, on_message

PLUGIN_NAME = "hello"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "tests"
PLUGIN_DESCRIPTION = "Says hello"
PLUGIN_CONFIG = {"greeting": "hello"}
PLUGIN_STRINGS = {"en": {"hello.hi": "Hi {name}"}, "fa": {"hello.hi": "سلام {name}"}}
EVENTS = []


async def setup(plugin):
    plugin.app.state_marker = "setup"


async def teardown(plugin):
    plugin.app.state_marker = "teardown"


@command("hello", description="Greets")
async def hello(ctx):
    config = await ctx.app.plugins.handles["hello"].get_config()
    await ctx.respond(ctx.t("hello.hi", name=config["greeting"]) + " MARK")


@on_message()
async def watch(event):
    EVENTS.append(event.text)
'''


async def install(app: Application, source: str, name: str = "hello") -> None:
    data = source.encode()
    staged = app.plugins.stage(f"{name}.py", data)
    assert staged.sha256 == hashlib.sha256(data).hexdigest()
    await app.plugins.approve(name, staged.sha256)


async def test_unapproved_plugins_are_never_imported(bare_app: Application, tmp_path: Path) -> None:
    plugin_dir = bare_app.settings.plugins_dir
    (plugin_dir / "evil.py").write_text("raise SystemExit('imported!')\n")
    results = await bare_app.plugins.load_all()
    assert "evil" not in results
    with pytest.raises(PluginError, match="not approved"):
        await bare_app.plugins.load("evil")


async def test_stage_validation(bare_app: Application) -> None:
    with pytest.raises(PluginError):
        bare_app.plugins.stage("Bad-Name.py", b"x = 1")
    with pytest.raises(PluginError):
        bare_app.plugins.stage("x.txt", b"x = 1")
    with pytest.raises(PluginError):
        bare_app.plugins.stage("broken.py", b"def (:")
    with pytest.raises(PluginError):
        bare_app.plugins.stage("big.py", b"x" * 300_000)
    staged = bare_app.plugins.stage("ok_one.py", b'@command("abc")\nasync def f(ctx): pass\n')
    assert staged.commands == ["abc"]
    assert not (bare_app.settings.plugins_dir / "ok_one.py").exists()
    with pytest.raises(PluginError):
        await bare_app.plugins.approve("ok_one", "0" * 64)


async def test_install_run_reload_unload(bare_app: Application, fake: FakeRubX) -> None:
    await install(bare_app, GOOD)
    info = bare_app.plugins.plugins["hello"]
    assert info.loaded and not info.builtin and info.version == "1.0.0"
    assert bare_app.state_marker == "setup"
    await bare_app.dispatcher.handle_update(make_update(fake, ".hello"))
    assert fake.called("edit_message")[0][0][2] == "Hi hello MARK"
    module = info.module
    assert module is not None
    await bare_app.dispatcher.handle_update(make_update(fake, "plain text", author="u0x" + "0" * 28))
    assert module.EVENTS == ["plain text"]

    path = bare_app.settings.plugins_dir / "hello.py"
    path.write_text(GOOD.replace("MARK", "V2"))
    with pytest.raises(PluginError, match="changed since it was approved"):
        await bare_app.plugins.reload("hello")
    assert "hello" not in bare_app.registry.commands
    await install(bare_app, GOOD.replace("MARK", "V2"))
    await bare_app.dispatcher.handle_update(make_update(fake, ".hello", message_id="501"))
    assert fake.called("edit_message")[-1][0][2] == "Hi hello V2"

    await bare_app.plugins.set_enabled("hello", False)
    assert bare_app.state_marker == "teardown"
    assert bare_app.registry.resolve("hello") is None and len(bare_app.events) == 0
    assert (await bare_app.repos.plugins.states())["hello"] is False
    await bare_app.plugins.set_enabled("hello", True)
    assert bare_app.registry.resolve("hello") is not None
    await bare_app.plugins.uninstall("hello")
    assert not path.exists() and "hello" not in await bare_app.repos.plugins.trusted()


async def test_invalid_metadata_and_collisions(bare_app: Application) -> None:
    with pytest.raises(PluginError, match="PLUGIN_NAME"):
        await install(bare_app, GOOD.replace('PLUGIN_NAME = "hello"', 'PLUGIN_NAME = "other"'))
    with pytest.raises(PluginError, match="PLUGIN_VERSION"):
        await install(bare_app, GOOD.replace('"1.0.0"', '"one"'))
    with pytest.raises(PluginError, match="missing dependencies"):
        await install(bare_app, GOOD.replace("EVENTS = []", 'EVENTS = []\nPLUGIN_DEPENDS = ("nothere",)'))
    await install(bare_app, GOOD)
    clash = GOOD.replace('PLUGIN_NAME = "hello"', 'PLUGIN_NAME = "hello2"')
    with pytest.raises(PluginError, match="already used"):
        await install(bare_app, clash, name="hello2")
    assert bare_app.registry.resolve("hello").plugin == "hello"


async def test_failing_setup_leaves_nothing_registered(bare_app: Application) -> None:
    broken = GOOD.replace('plugin.app.state_marker = "setup"', 'raise RuntimeError("no")')
    with pytest.raises(PluginError, match="setup failed"):
        await install(bare_app, broken)
    assert bare_app.registry.resolve("hello") is None


async def test_import_error_is_reported(bare_app: Application) -> None:
    with pytest.raises(PluginError, match="import failed"):
        await install(bare_app, "import not_a_real_module_xyz\n")


async def test_dependents_block_unload(bare_app: Application) -> None:
    await install(bare_app, GOOD)
    child = (
        GOOD.replace('PLUGIN_NAME = "hello"', 'PLUGIN_NAME = "child"')
        .replace('@command("hello"', '@command("child"')
        .replace("EVENTS = []", 'EVENTS = []\nPLUGIN_DEPENDS = ("hello",)')
    )
    await install(bare_app, child, name="child")
    with pytest.raises(PluginError, match="required by"):
        await bare_app.plugins.unload("hello")
    await bare_app.plugins.shutdown()
    assert not any(info.loaded for info in bare_app.plugins.plugins.values())


async def test_trusted_plugins_load_at_startup(bare_app: Application) -> None:
    await install(bare_app, GOOD)
    await bare_app.plugins.unload("hello")
    results = await bare_app.plugins.load_all()
    assert results == {"hello": None}


async def test_plugin_config_and_handles(bare_app: Application) -> None:
    await install(bare_app, GOOD)
    handle = bare_app.plugins.handles["hello"]
    assert (await handle.get_config())["greeting"] == "hello"
    await handle.set_config("greeting", "yo")
    assert (await handle.get_config())["greeting"] == "yo"
    with pytest.raises(KeyError):
        await handle.set_config("unknown", 1)


async def test_example_plugin_installs(bare_app: Application, fake: FakeRubX) -> None:
    from pathlib import Path

    from userbot.core.plugin_manager import PluginInfo

    source = (Path(__file__).resolve().parent.parent / "examples" / "hello_plugin.py").read_bytes()
    bare_app.plugins.plugins["system"] = PluginInfo(name="system", loaded=True)
    staged = bare_app.plugins.stage("hello_plugin.py", source)
    assert staged.commands == ["hello"]
    await bare_app.plugins.approve("hello_plugin", staged.sha256)
    await bare_app.dispatcher.handle_update(make_update(fake, ".hello Ali"))
    assert fake.called("edit_message")[0][0][2] == "Hello, Ali! (I have seen 0 messages)"
