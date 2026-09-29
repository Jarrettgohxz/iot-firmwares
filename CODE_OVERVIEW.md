# main.py — code overview

A map of the structure of `main.py`: the important variables, the classes, and what every function is for. Deliberately written without line references, so it stays accurate as the code changes — use it to find _what_ a piece of code is for, then search the file for the name.

## The mental model

The program is one loop that runs forever until you tell it to stop. Each pass through the loop it does exactly three things:

1. Show a prompt and wait for you to type a line.
2. Decide what that line means.
3. Do the thing, then loop back.

Everything else in the file exists to support step 2 (deciding) and step 3 (doing). Lines starting with `~` go to a model, lines matching a command name look up a handler function, anything else is reported as unknown.

## Python ideas used throughout

Worth knowing before the list, because they repeat everywhere:

- **`async` / `await`** — a function marked `async def` can pause at an `await` while waiting on something slow (a network reply) without freezing everything else. `await` means "pause here until this finishes". You'll see `async def` on nearly every function that touches the model or the prompt.
- **Decorator** — the `@something` line above a function. `@command("chat")` means "take the function below me and also add it to the `COMMANDS` table". It doesn't change what the function does; it's a registration step.
- **Dataclass** — `@dataclass` above a `class` tells Python to write the boring setup code (`__init__`) for you based on the listed fields. You just declare names and types.
- **Type hints** — the `: str` and `-> None` annotations. Python doesn't enforce them; they're documentation for humans and editors.
- **Dict** — `{key: value}` pairs. The whole command system is built on two dicts.

## Module-level variables

| Name                                                | What it is                                                                                                                                                                 |
| --------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `console`                                           | The one Rich output object. Every message you see is printed through this.                                                                                                 |
| `BANNER_TITLE` / `BANNER_SUBTITLE` / `BANNER_WIDTH` | Banner text and its pinned width — the placeholders to swap out.                                                                                                           |
| `PROMPT_ACCENTS`                                    | Maps prompt name → prompt_toolkit colour (`"main"` → cyan, `"chat"` → magenta).                                                                                            |
| `DEFAULT_SYSTEM_PROMPT`                             | The instruction text sent to the model on every request, and what `system reset` restores.                                                                                 |
| `litellm`                                           | The model library. Imported inside a `try`, so if it's missing the variable is `None` and the console still starts (it only fails when you actually ask for a completion). |

## Classes (4)

| Class          | Purpose                                                                                                                                                                                                                                                                                                                                                                               |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Config`       | The settings. Five fields: `model`, `api_base`, `temperature`, `system_prompt`, `prompt_titles`. The first four come from `IOTSEC_*` environment variables at startup; `prompt_titles` comes from the `MAIN_PROMPT` / `CHAT_PROMPT` constants. `field(default_factory=...)` is used rather than a plain default so each instance gets its own value — a dict default would be shared. |
| `Repl`         | The session's memory, passed into nearly every function. `config` (a `Config`), `running` (False stops the program), `in_chat` (True while inside a chat session), `transcript` (the list of past messages, used to give the model context).                                                                                                                                          |
| `Command`      | One entry in the command table: `name`, `summary` (help text), `handler` (the function to run), `usage`, `aliases`. `frozen=True` means instances can't be changed after creation.                                                                                                                                                                                                    |
| `CommandError` | A custom exception for errors meant for _you_ to read. `dispatch` catches it and prints just the message, no scary traceback. Everything else gets printed with its type name.                                                                                                                                                                                                        |

## Functions, by section

### Command registry — the extension machinery

| Function                                                   | What it does                                                                                                                                            |
| ---------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `_register(table, name, summary, usage, aliases, handler)` | Internal helper. Builds a `Command` and stores it under the name _and_ every alias. The leading `_` means "private, not for outside use".               |
| `command(name, summary, usage, aliases)`                   | The `@command(...)` decorator factory for the main prompt. It returns the inner `decorator`, which registers your function and hands it back unchanged. |
| `chat_command(...)`                                        | Identical, but registers into `CHAT_COMMANDS` (the `/`-prefixed commands inside a chat session).                                                        |
| `list_commands(table)`                                     | Returns the commands with aliases collapsed (so `exit`/`quit`/`q` appear once) and sorted by name. Used only to build the help table.                   |

The two tables themselves: `COMMANDS` (main prompt) and `CHAT_COMMANDS` (chat prompt).

### LLM plumbing — talking to the model

| Function                               | What it does                                                                                                                                                                                                                                                                                                                                                                                |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `_delta_text(chunk)`                   | Pulls the text out of one streamed chunk. Providers sometimes send empty chunks or chunks with `content` set to `None`; this returns `""` in those cases instead of crashing.                                                                                                                                                                                                               |
| `complete(repl, messages)`             | The actual model call. Builds the request, calls `litellm.acompletion(..., stream=True)`, and renders the reply live as it arrives via Rich's `Live` + `Markdown`. Returns the full reply as a string. Raises `CommandError` on failure.                                                                                                                                                    |
| `ask_model(repl, prompt, *, remember)` | Wraps `complete`. Assembles the message list — system prompt first, then the transcript if `remember` is true, then your message — and appends both your line and the reply to `repl.transcript` when `remember` is true. The `*` makes `remember` a **keyword-only** argument, so callers must write `remember=True`; that's deliberate, it stops you passing it positionally by accident. |

`remember=True` is the difference between chat (context accumulates) and `~` (each query standalone).

### Built-in commands

`render_help(table, prefix)` is a helper, not a command — it draws the Rich table listing commands. The rest are handlers. Each has the same shape: `async def cmd_x(repl, arg)`, where `arg` is whatever text followed the command name.

| Handler          | Command                   | Behaviour                                                                                                                                                    |
| ---------------- | ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `cmd_help`       | `help`, `?`               | Prints the command table; inside chat it lists chat commands with a `/` prefix.                                                                              |
| `cmd_chat`       | `chat [<msg>]`            | Sets `in_chat = True`, optionally sends an opening message, then runs `chat_loop`. The `try/finally` guarantees `in_chat` is reset even if something errors. |
| `cmd_model`      | `model [<name>]`          | With an argument, switches `repl.config.model`; without, shows the current one.                                                                              |
| `cmd_system`     | `system [<text>\|reset]`  | Shows, replaces, or resets the system prompt. Strips surrounding quotes so you can paste `"like this"`.                                                      |
| `cmd_clear`      | `clear`, `cls`            | Clears the terminal screen.                                                                                                                                  |
| `cmd_exit`       | `exit`, `quit`, `q`       | Sets `running = False`, which ends the main loop.                                                                                                            |
| `cmd_chat_exit`  | `/exit`, `/quit`, `/back` | Sets `in_chat = False`, which ends the chat loop and returns you to the main prompt.                                                                         |
| `cmd_chat_clear` | `/clear`                  | Empties `repl.transcript` — forgets the conversation.                                                                                                        |

### Prompts and loops

| Function                      | What it does                                                                                                                                                                                                                                                                                                          |
| ----------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `prompt_message(repl, kind)`  | Builds the styled prompt text (`iotsec.tools ❯ `) from the configured title and colour.                                                                                                                                                                                                                               |
| `make_session(repl)`          | Creates the `PromptSession` — the thing that reads typed input. The `message=` is a `lambda` (a tiny unnamed function) rather than a fixed string, so the prompt is rebuilt each time and correctly shows `chat ❯` vs `iotsec.tools ❯` depending on `in_chat`. Also sets the bottom toolbar showing the active model. |
| `dispatch(repl, table, line)` | The "decide what the line means" step. Splits off the first word, looks it up in the table, runs the handler with the rest as `arg`. Unknown name → error message. Wraps the call so a failing command prints an error instead of killing the console.                                                                |
| `chat_loop(repl)`             | The inner loop. Repeats while `running and in_chat`. Lines starting with `/` go to `dispatch` (chat table); anything else is sent to the model with `remember=True`.                                                                                                                                                  |
| `repl_loop(repl)`             | The outer loop. Lines starting with `~` are one-shot queries (`remember=False`); everything else goes to `dispatch` (main table).                                                                                                                                                                                     |

Both loops handle two interruptions: `Ctrl-C` raises `KeyboardInterrupt`, caught to clear the line and re-prompt; `Ctrl-D` raises `EOFError`, caught to leave.

### Entrypoint

| Function                     | What it does                                                                                                                                                                                                                  |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `show_banner(repl)`          | Draws the startup panel with the active model, then the hint line.                                                                                                                                                            |
| `main()`                     | Creates the `Repl`, shows the banner, warns if `litellm` is missing, runs `repl_loop`, prints `bye`, returns `0`.                                                                                                             |
| `if __name__ == "__main__":` | Runs `main()` only when the file is executed directly (`python3 main.py`), not when imported. `asyncio.run(...)` is what starts the async machinery, and `SystemExit(...)` turns the returned `0` into the process exit code. |

## How one line of input flows through

Say you type `~what is UART?` at the main prompt:

1. `main` → `repl_loop` → `session.prompt_async()` returns your text.
2. `repl_loop` sees the leading `~`, strips it, calls `ask_model(repl, "what is UART?", remember=False)`.
3. `ask_model` builds `[{system}, {user}]` and calls `complete`.
4. `complete` calls `litellm.acompletion(stream=True)` and loops over the chunks, updating the on-screen Markdown as each arrives.
5. The reply string comes back up, nothing is added to the transcript (because `remember=False`), and `repl_loop` prompts again.

Type `model gpt-4o-mini` instead, and step 2 goes to `dispatch`, which finds `cmd_model` in `COMMANDS` and calls it with `arg="gpt-4o-mini"`, changing `repl.config.model`. The next request uses the new model.

## Adding your own command

That's the registry's entire purpose. Write the handler, stack the decorators, done — no edits to any other function:

```python
@command("firmware", summary="Unpack a firmware image", usage="firmware <path>")
@chat_command("firmware", summary="Unpack a firmware image", usage="firmware <path>")
async def cmd_firmware(repl: "Repl", arg: str) -> None:
    if not arg:
        raise CommandError("give me a path")   # printed as "! give me a path"
    console.print(f"[green]unpacking[/green] {arg}")
```

Both decorators are applied to the same function, so it registers in both tables; the first decorator listed is applied last, but since neither modifies the function, order doesn't matter here. It automatically appears in `help` with its summary, and `firmware` — plus no aliases unless you add them — works immediately.

## Call flow

The program runs in three phases: registration happens once at import, setup happens once at startup, and everything else repeats inside one of the two loops. The class objects all come into existence in the first two phases — after startup, no new `Config`, `Repl` or `Command` is ever created.

### Phase 1 — import time: building the command tables

```text
IMPORT TIME — the module runs top to bottom, before main() is ever called
───────────────────────────────────────────────────────────────────────
   @command(…)      @chat_command(…)          10 of these in the file
        │                    │
        └─────────┬──────────┘
                  ▼
            _register(…)                     called once per decorator
                  │                          stores the entry under the
                  ▼                          name AND each alias
     Command(name, summary, handler, usage, aliases)
                  │
        ┌─────────┴─────────┐
        ▼                   ▼
   COMMANDS            CHAT_COMMANDS
 (main prompt)        (chat prompt)
        │                   │
        └───── filled before main() runs ─────┘
```

### Phase 2 — startup and the two loops

```text
STARTUP — runs once
───────────────────
  asyncio.run(main())
        │
        ├──► Config()           5 settings, read from IOTSEC_* env vars
        ├──► Repl(config=…)     the one session object for the whole run
        │                       (running · in_chat · transcript)
        ├──► show_banner(repl)
        └──► repl_loop(repl)

MAIN PROMPT — repl_loop(repl)          ↺ repeats until `exit` or Ctrl-D
──────────────────────────────────────────────────────────────────────
        make_session(repl) ─► prompt_message(repl, "main")
        await session.prompt_async()          ◄── you type a line
                │
                ├── "~…"      ──► ask_model(repl, text, remember=False)   one-shot
                │
                ├── "name …"  ──► dispatch(repl, COMMANDS, line)
                │                       │
                │                       └──► cmd_help · cmd_chat · cmd_model
                │                            cmd_system · cmd_clear · cmd_exit
                │
                └── Ctrl-D    ──► EOFError ──► leave

CHAT PROMPT — chat_loop(repl)          ↺ entered from cmd_chat
──────────────────────────────────────────────────────────────────────
        make_session(repl) ─► prompt_message(repl, "chat")
        await session.prompt_async()          ◄── you type a line
                │
                ├── "/name …" ──► dispatch(repl, CHAT_COMMANDS, line)
                │                       │
                │                       └──► /exit · /clear · /model · /help
                │
                └── anything  ──► ask_model(repl, line, remember=True)
```

### Phase 3 — the model call, and what happens when it fails

```text
MODEL CALL
──────────
  ask_model(repl, prompt, remember)
        │  builds the message list:
        │     [system prompt?] + [transcript, if remember] + [your message]
        ▼
  complete(repl, messages)
        │
        ├──► litellm.acompletion(model=…, stream=True)  ──► Ollama / OpenAI / …
        │           │
        │           ├──► _delta_text(chunk)             once per streamed chunk
        │           └──► Live.update(Markdown(reply))   redraws the reply on screen
        │
        └──► returns the full reply text
                │
                ▼
  back in ask_model: repl.transcript += [user message, assistant reply]
                     (only when remember=True — this is the chat/`~` difference)

ERROR PATH — CommandError
─────────────────────────
  complete() raises CommandError when:
        • litellm is not installed
        • acompletion() fails — model unreachable, or an unknown model name
        • the stream breaks part-way through a reply

  It is caught by whichever loop started the call:
        dispatch()    ← commands, including `chat <message>`
        chat_loop()   ← plain chat messages
        repl_loop()   ← `~` queries

  Printed as:   ! <message>          (no traceback)
```

### Reading the diagrams

- `Config` and `Repl` are constructed exactly once each, at the top of `main()`.
- `Command` is constructed during import, never at runtime — which is why adding a command is a code change, not something the prompt can do.
- `CommandError` is the only class created during normal use, and only on failure.
- Both loops share the same shape: get a line, decide what it means, act. The difference is the table they dispatch into (`COMMANDS` vs `CHAT_COMMANDS`) and whether the model call remembers the conversation.
