#!/usr/bin/env python3
"""
iotsec.tools - interactive console entrypoint.

A prompt_toolkit + Rich REPL that talks to any LLM litellm can reach
(local Ollama, OpenAI, Anthropic, OpenRouter, vLLM, ...).

Usage inside the REPL
    help              list available commands
    chat [<msg>]      open a chat prompt bound to the current model
    ~<text>           one-shot query straight to the model, no session
    model [<name>]    show or switch the active model
    exit              leave

Extending: register a new command with the @command() / @chat_command()
decorators (see the "Command registry" section). Nothing else needs touching.
"""

from __future__ import annotations

import asyncio
import html
import os
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.history import InMemoryHistory
from rich import box
from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

try:  # soft dependency: the console still starts if litellm is missing
    import litellm
except ImportError:  # pragma: no cover
    litellm = None


console = Console()

# ------------------------------------------------------------------
# Banner and prompt cosmetics (placeholders - customise freely)
# ------------------------------------------------------------------

BANNER_TITLE = "iotsec.tools"
BANNER_SUBTITLE = "IoT security research console · placeholder banner"
BANNER_WIDTH = 64  # pinned so the box does not clip its own subtitle

# prompt_toolkit ansicolour name per prompt type
PROMPT_ACCENTS = {"main": "ansicyan", "chat": "ansimagenta"}

# LLM 'chat' system prompt
DEFAULT_SYSTEM_PROMPT = (
    "You are iotsec.tools, an assistant for IoT and embedded security research. "
    "Be concise and technical; prefer concrete commands, file paths and payloads."
)


MAIN_PROMPT = "iotsec.tools"
CHAT_PROMPT = "chat"

# ------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------


@dataclass
class Config:
    """Runtime settings, overridable via environment or at the prompt."""

    model: str = field(
        default_factory=lambda: os.getenv("IOTSEC_MODEL", "ollama/llama3.1")
    )
    # Only needed for self-hosted endpoints (eg. http://localhost:11434 for Ollama)
    api_base: str | None = field(default_factory=lambda: os.getenv("IOTSEC_API_BASE"))
    temperature: float = field(
        default_factory=lambda: float(os.getenv("IOTSEC_TEMPERATURE", "0.2"))
    )
    system_prompt: str = field(
        default_factory=lambda: os.getenv("IOTSEC_SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT)
    )
    prompt_titles: dict[str, str] = field(
        default_factory=lambda: {"main": MAIN_PROMPT, "chat": CHAT_PROMPT}
    )


@dataclass
class Repl:
    """Mutable state shared across the session."""

    config: Config
    running: bool = True
    in_chat: bool = False
    transcript: list[dict[str, str]] = field(default_factory=list)


class CommandError(Exception):
    """User-facing failure: reported without a traceback."""


# ------------------------------------------------------------------
# Command registry (extension point)
# ------------------------------------------------------------------


Handler = Callable[["Repl", str], Awaitable[None]]


@dataclass(frozen=True)
class Command:
    name: str
    summary: str
    handler: Handler
    usage: str = ""
    aliases: tuple[str, ...] = ()


COMMANDS: dict[str, Command] = {}  # main prompt, invoked bare (eg. `chat`)
CHAT_COMMANDS: dict[str, Command] = {}  # chat prompt, invoked with `/` (eg. `/exit`)


def _register(
    table: dict[str, Command],
    name: str,
    summary: str,
    usage: str,
    aliases: tuple[str, ...],
    handler: Handler,
) -> None:
    cmd = Command(name=name, summary=summary, handler=handler, usage=usage, aliases=aliases)
    for key in (name, *aliases):
        table[key] = cmd


def command(
    name: str, summary: str = "", usage: str = "", aliases: tuple[str, ...] = ()
):
    """Register a command on the main prompt."""

    def decorator(handler: Handler) -> Handler:
        _register(COMMANDS, name, summary, usage, aliases, handler)
        return handler

    return decorator


def chat_command(
    name: str, summary: str = "", usage: str = "", aliases: tuple[str, ...] = ()
):
    """Register a command available inside a chat session (/name)."""

    def decorator(handler: Handler) -> Handler:
        _register(CHAT_COMMANDS, name, summary, usage, aliases, handler)
        return handler

    return decorator


def list_commands(table: dict[str, Command]) -> list[Command]:
    """Unique commands, aliases collapsed."""
    seen: set[str] = set()
    unique: list[Command] = []
    for cmd in table.values():
        if cmd.name not in seen:
            seen.add(cmd.name)
            unique.append(cmd)
    return sorted(unique, key=lambda c: c.name)


# ------------------------------------------------------------------
# LLM definition ('chat' feature)
# ------------------------------------------------------------------


def _delta_text(chunk) -> str:
    """Pull the streamed text out of a litellm chunk, tolerating empty ones."""
    choices = getattr(chunk, "choices", None) or []
    if not choices:
        return ""
    delta = getattr(choices[0], "delta", None)
    return getattr(delta, "content", None) or ""


async def complete(repl: "Repl", messages: list[dict[str, str]]) -> str:
    """Stream a completion to the terminal and return the full reply text."""
    if litellm is None:
        raise CommandError("litellm is not installed · run 'pip install litellm'.")

    kwargs: dict = {
        "model": repl.config.model,
        "messages": messages,
        "temperature": repl.config.temperature,
        "stream": True,
    }
    if repl.config.api_base:
        kwargs["api_base"] = repl.config.api_base

    try:
        stream = await litellm.acompletion(**kwargs)
    except Exception as exc:
        raise CommandError(f"{repl.config.model}: {exc}") from exc

    reply = ""
    try:
        with Live(
            Markdown(""),
            console=console,
            refresh_per_second=10,
            vertical_overflow="visible",
        ) as live:
            async for chunk in stream:
                delta = _delta_text(chunk)
                if delta:
                    reply += delta
                    live.update(Markdown(reply))
    except KeyboardInterrupt:
        console.print("\n[dim]· generation interrupted[/dim]")
    except Exception as exc:
        console.print()
        raise CommandError(f"{repl.config.model}: {exc}") from exc

    if reply:
        console.print()
    else:
        console.print("[dim]· empty response[/dim]")
    return reply


async def ask_model(repl: "Repl", prompt: str, *, remember: bool) -> str:
    """Send a single user message, optionally carrying the chat transcript."""
    messages: list[dict[str, str]] = []
    if repl.config.system_prompt:
        messages.append({"role": "system", "content": repl.config.system_prompt})
    if remember:
        messages.extend(repl.transcript)
    messages.append({"role": "user", "content": prompt})

    reply = await complete(repl, messages)

    if remember:
        repl.transcript.append({"role": "user", "content": prompt})
        if reply:
            repl.transcript.append({"role": "assistant", "content": reply})
    return reply


# ------------------------------------------------------------------
# Built-in commands
# ------------------------------------------------------------------


def render_help(table: dict[str, Command], prefix: str = "") -> None:
    grid = Table(
        title="commands", title_justify="left", show_edge=False, box=None, pad_edge=False
    )
    grid.add_column("command", style="cyan", no_wrap=True)
    grid.add_column("description", style="white")
    for cmd in list_commands(table):
        # usage is written as "<name> <args>"; show it whole, minus the name
        args = cmd.usage[len(cmd.name) :].strip() if cmd.usage.startswith(cmd.name) else ""
        grid.add_row(f"{prefix}{cmd.name} {args}".rstrip(), cmd.summary)
    console.print(grid)


@command("help", summary="List available commands", aliases=("?",))
@chat_command("help", summary="List chat commands", aliases=("?",))
async def cmd_help(repl: "Repl", arg: str) -> None:
    render_help(CHAT_COMMANDS if repl.in_chat else COMMANDS, "/" if repl.in_chat else "")
    if not repl.in_chat:
        console.print(
            "[dim]prefix a line with '~' to query the model directly, "
            "or run 'chat' for a full session[/dim]"
        )


@command("chat", summary="Open a chat session with the current model", usage="chat [<message>]")
async def cmd_chat(repl: "Repl", arg: str) -> None:
    repl.in_chat = True
    console.print(
        f"[dim]chatting with [b]{repl.config.model}[/b] · "
        "/exit to return · /clear to reset · Ctrl-D to leave[/dim]"
    )
    try:
        if arg:
            await ask_model(repl, arg, remember=True)
        await chat_loop(repl)
    finally:
        repl.in_chat = False


@command("model", summary="Show or switch the active model", usage="model [<name>]")
@chat_command("model", summary="Show or switch the active model", usage="model [<name>]")
async def cmd_model(repl: "Repl", arg: str) -> None:
    if arg:
        repl.config.model = arg
        console.print(f"[green]✓[/green] model → [b]{arg}[/b]")
        return
    console.print(f"model: [b]{repl.config.model}[/b]")
    console.print(
        "[dim]eg. model ollama/qwen2.5-coder · model gpt-4o-mini · "
        "model openrouter/anthropic/claude-sonnet-5[/dim]"
    )


@command("system", summary="Show, set or reset the system prompt", usage="system [<text>|reset]")
async def cmd_system(repl: "Repl", arg: str) -> None:
    if not arg:
        console.print(Panel(repl.config.system_prompt or "[dim]<empty>[/dim]", title="system prompt"))
        return
    if arg.lower() == "reset":
        repl.config.system_prompt = DEFAULT_SYSTEM_PROMPT
        console.print("[green]✓[/green] system prompt reset to default")
        return
    repl.config.system_prompt = arg.strip().strip("\"'")
    console.print("[green]✓[/green] system prompt updated")


@command("clear", summary="Clear the terminal", aliases=("cls",))
async def cmd_clear(repl: "Repl", arg: str) -> None:
    console.clear()


@command("exit", summary="Leave iotsec.tools", aliases=("quit", "q"))
async def cmd_exit(repl: "Repl", arg: str) -> None:
    repl.running = False


@chat_command("exit", summary="Return to the main prompt", aliases=("quit", "back"))
async def cmd_chat_exit(repl: "Repl", arg: str) -> None:
    repl.in_chat = False


@chat_command("clear", summary="Forget the current conversation")
async def cmd_chat_clear(repl: "Repl", arg: str) -> None:
    repl.transcript.clear()
    console.print("[green]✓[/green] conversation cleared")


# ------------------------------------------------------------------
# Prompts and REPL loops (asyncio)
# ------------------------------------------------------------------


def prompt_message(repl: "Repl", prompt_type: str):
    """Prompt text for `prompt_type`, built from the configured titles."""

    # Fallback to the prompt_type itself keeps the prompt sane if a title was never set
    title = html.escape(repl.config.prompt_titles.get(prompt_type, prompt_type))
    accent = PROMPT_ACCENTS.get(prompt_type, "ansicyan")
    
    return HTML(f"<{accent}><b>{title}</b></{accent}><ansigreen><b>></b></ansigreen> ")


def make_session(repl: "Repl") -> PromptSession:
    return PromptSession(
        history=InMemoryHistory(),
        message=lambda: prompt_message(repl, "chat" if repl.in_chat else "main"),
        bottom_toolbar=lambda: HTML(
            f"<ansibrightblack> model: {html.escape(repl.config.model)} </ansibrightblack>"
        ),
    )


async def dispatch(repl: "Repl", table: dict[str, Command], line: str) -> None:
    """Look up and run a command from `line`, reporting failures as text."""
    name, _, arg = line.partition(" ")
    cmd = table.get(name)
    if cmd is None:
        console.print(f"[red]unknown command[/red] [b]{name}[/b] · try [b]help[/b]")
        return
    try:
        await cmd.handler(repl, arg.strip())
    except CommandError as exc:
        console.print(f"[red]![/red] {exc}")
    except Exception as exc:  # keep the REPL alive on unexpected errors
        console.print(f"[red]! {type(exc).__name__}:[/red] {exc}")


async def chat_loop(repl: "Repl") -> None:
    session = make_session(repl)
    while repl.running and repl.in_chat:
        try:
            line = (await session.prompt_async()).strip()
        except KeyboardInterrupt:
            continue  # Ctrl-C clears the line
        except EOFError:
            break  # Ctrl-D leaves the session

        if not line:
            continue
        if line.startswith("/"):
            await dispatch(repl, CHAT_COMMANDS, line[1:].strip())
            continue
        try:
            await ask_model(repl, line, remember=True)
        except CommandError as exc:
            console.print(f"[red]![/red] {exc}")


async def repl_loop(repl: "Repl") -> None:
    session = make_session(repl)
    while repl.running:
        try:
            line = (await session.prompt_async()).strip()
        except KeyboardInterrupt:
            continue  # Ctrl-C clears the line
        except EOFError:
            break  # Ctrl-D exits

        if not line:
            continue
        if line.startswith("~"):
            payload = line[1:].strip()
            if not payload:
                continue
            try:
                await ask_model(repl, payload, remember=False)
            except CommandError as exc:
                console.print(f"[red]![/red] {exc}")
            continue
        await dispatch(repl, COMMANDS, line)


# ------------------------------------------------------------------
# Entrypoint
# ------------------------------------------------------------------


def show_banner(repl: "Repl") -> None:
    """Placeholder banner: swap BANNER_TITLE / BANNER_SUBTITLE (or the body) out."""
    body = Text(justify="center")
    body.append("model ", style="dim")
    body.append(repl.config.model, style="green")
    if repl.config.api_base:
        body.append("\napi_base ", style="dim")
        body.append(repl.config.api_base, style="green")
    console.print(
        Panel(
            body,
            title=f"[bold cyan]{BANNER_TITLE}[/bold cyan]",
            subtitle=f"[dim]{BANNER_SUBTITLE}[/dim]",
            box=box.ROUNDED,
            border_style="cyan",
            padding=(1, 4),
            # expand must stay True, else Rich sizes the box to its content and
            # truncates the subtitle instead of honouring `width`
            width=min(BANNER_WIDTH, console.width),
        )
    )
    console.print(
        "[dim]type [b]help[/b] for commands · [b]chat[/b] for a session · "
        "[b]~<question>[/b] to ask the model directly[/dim]\n"
    )


async def main() -> int:
    repl = Repl(config=Config())
    show_banner(repl)
    if litellm is None:
        console.print("[yellow]![/yellow] litellm not installed · model calls will fail\n")
    try:
        await repl_loop(repl)
    except KeyboardInterrupt:
        pass
    console.print("[dim]bye[/dim]")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
