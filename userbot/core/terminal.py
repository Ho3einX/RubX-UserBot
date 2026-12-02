"""Start-up banner and status lines on the terminal (Rich when installed)."""

from __future__ import annotations

from collections.abc import Iterable

__all__ = ["print_banner", "print_status"]

BANNER = r"""
 ____        _    __  __  _   _               ____        _
|  _ \ _   _| |__ \ \/ / | | | |___  ___ _ __| __ )  ___ | |_
| |_) | | | | '_ \ \  /  | | | / __|/ _ \ '__|  _ \ / _ \| __|
|  _ <| |_| | |_) |/  \  | |_| \__ \  __/ |  | |_) | (_) | |_
|_| \_\\__,_|_.__//_/\_\  \___/|___/\___|_|  |____/ \___/ \__|
"""


def print_banner(version: str, rows: Iterable[tuple[str, str]]) -> None:
    """Print the banner and a table of runtime facts."""
    items = list(rows)
    try:
        from rich.console import Console
        from rich.panel import Panel
        from rich.table import Table
    except ImportError:
        print(BANNER)
        print(f"RubX Userbot v{version}")
        for key, value in items:
            print(f"  {key}: {value}")
        return
    console = Console()
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold cyan")
    table.add_column()
    for key, value in items:
        table.add_row(key, value)
    console.print(f"[bold magenta]{BANNER}[/bold magenta]")
    console.print(Panel(table, title=f"RubX Userbot v{version}", border_style="magenta"))


def print_status(message: str, ok: bool = True) -> None:
    """Print one start-up step."""
    mark = "✓" if ok else "✗"
    try:
        from rich.console import Console

        Console().print(f"[{'green' if ok else 'red'}]{mark}[/] {message}")
    except ImportError:
        print(f"{mark} {message}")
