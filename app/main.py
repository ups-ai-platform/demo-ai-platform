"""
Mini-GPT TUI — interfaz de consola para chatear con Ollama (TinyLlama).
Práctica Fase 1 — Plataforma AI UPS / Gigabyte.
"""
import json
import os

import httpx
from textual import on, work
from textual.app import App, ComposeResult
from textual.containers import ScrollableContainer, Vertical
from textual.reactive import reactive
from textual.widgets import Footer, Header, Input, Static

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("MODEL_NAME", "tinyllama")

# ── Logo UPS-AI ───────────────────────────────────────────────────────────────
# Cada letra tiene 6 filas y ancho fijo.  U corregida: base plana (no V).
# U=9  P=8  S=8  gap=2  A=8  I=3
LOGO = (
    "[bold yellow]██╗   ██╗ ██████╗  ███████╗   █████╗  ██╗[/]\n"
    "[bold yellow]██║   ██║ ██╔══██╗ ██╔════╝  ██╔══██╗ ██║[/]\n"
    "[bold yellow]██║   ██║ ██████╔╝ ███████╗  ███████║ ██║[/]\n"
    "[bold yellow]██║   ██║ ██╔═══╝  ╚════██║  ██╔══██║ ██║[/]\n"
    "[bold yellow]╚██████╔╝ ██║      ███████║  ██║  ██║ ██║[/]\n"
    "[bold yellow] ╚═════╝  ╚═╝      ╚══════╝  ╚═╝  ╚═╝ ╚═╝[/]\n"
    "\n"
    "[bold cyan]  Universidad Politécnica Salesiana[/]\n"
    "[dim]     ── Plataforma AI · Fase 1 ──[/]"
)


# ── Widgets ───────────────────────────────────────────────────────────────────

class ChatMessage(Static):
    """Un globo de mensaje en el historial."""

    def __init__(self, role: str, text: str = "") -> None:
        prefix = "[bold cyan]Tú ›[/]" if role == "user" else f"[bold magenta]{MODEL} ›[/]"
        super().__init__(f"{prefix} {text}", markup=True)
        self._role = role

    def append(self, chunk: str) -> None:
        self.update(self.renderable + chunk)  # type: ignore[operator]


class StatusBar(Static):
    """Barra inferior: modelo + estado de conexión."""
    status: reactive[str] = reactive("verificando...")

    def render(self) -> str:
        return (
            f" modelo: [bold]{MODEL}[/]  |  "
            f"ollama: [bold]{self.status}[/]  |  "
            "[dim]Ctrl+C para salir[/]"
        )


# ── App ───────────────────────────────────────────────────────────────────────

class MiniGPT(App):
    CSS = """
    Screen {
        layers: base;
    }
    #history {
        height: 1fr;
        border: solid $primary-darken-2;
        padding: 0 1;
    }
    ChatMessage {
        margin: 1 0;
        padding: 0 1;
    }
    ChatMessage.-user {
        color: $text;
        background: $primary-darken-3;
        border-left: thick $accent;
    }
    ChatMessage.-bot {
        color: $text;
        background: $surface;
        border-left: thick $primary;
    }
    #input-row {
        height: 3;
        padding: 0 1;
    }
    Input {
        width: 1fr;
    }
    StatusBar {
        height: 1;
        background: $primary-darken-3;
        color: $text-muted;
        padding: 0 1;
    }
    """

    TITLE = "Mini-GPT Demo — AI Platform UPS"
    BINDINGS = [("ctrl+c", "quit", "Salir"), ("ctrl+l", "clear", "Limpiar")]

    def __init__(self) -> None:
        super().__init__()
        self._busy = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield ScrollableContainer(id="history")
        with Vertical(id="input-row"):
            yield Input(placeholder="Escribe tu pregunta y presiona Enter…", id="prompt")
        yield StatusBar(id="status")
        yield Footer()

    def on_mount(self) -> None:
        self._add_system_msg(
            f"{LOGO}\n\n"
            f"Modelo activo: [cyan]{MODEL}[/]   Ollama: [cyan]{OLLAMA_URL}[/]\n"
            "Escribe una pregunta abajo y presiona [bold]Enter[/]."
        )
        self.check_health()
        self.query_one(Input).focus()

    # ── helpers ──────────────────────────────────────────────────────────────

    def _add_system_msg(self, text: str) -> None:
        msg = Static(text, markup=True)
        msg.styles.margin = (1, 0)
        msg.styles.color = "ansi_bright_black"
        self.query_one("#history", ScrollableContainer).mount(msg)
        self._scroll_bottom()

    def _scroll_bottom(self) -> None:
        box = self.query_one("#history", ScrollableContainer)
        box.scroll_end(animate=False)

    # ── health check ─────────────────────────────────────────────────────────

    @work(thread=True)
    def check_health(self) -> None:
        try:
            r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=5)
            models = [m["name"] for m in r.json().get("models", [])]
            label = "conectado" if models else "sin modelos"
        except Exception:
            label = "[red]sin conexión[/]"
        self.query_one(StatusBar).status = label

    # ── chat ─────────────────────────────────────────────────────────────────

    @on(Input.Submitted, "#prompt")
    def send_message(self, event: Input.Submitted) -> None:
        prompt = event.value.strip()
        if not prompt or self._busy:
            return
        event.input.clear()
        self._busy = True
        event.input.disabled = True

        history = self.query_one("#history", ScrollableContainer)

        user_msg = ChatMessage("user", prompt)
        user_msg.add_class("-user")
        history.mount(user_msg)

        bot_msg = ChatMessage("bot", "[dim]pensando…[/]")
        bot_msg.add_class("-bot")
        history.mount(bot_msg)
        self._scroll_bottom()

        self._stream_response(prompt, bot_msg)

    @work(thread=True)
    def _stream_response(self, prompt: str, widget: ChatMessage) -> None:
        first_chunk = True
        accumulated = ""
        try:
            with httpx.stream(
                "POST",
                f"{OLLAMA_URL}/api/generate",
                json={"model": MODEL, "prompt": prompt, "stream": True},
                timeout=120,
            ) as resp:
                for line in resp.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    token = data.get("response", "")
                    if token:
                        if first_chunk:
                            accumulated = token
                            self.call_from_thread(widget.update, f"[bold magenta]{MODEL} ›[/] {accumulated}")
                            first_chunk = False
                        else:
                            accumulated += token
                            self.call_from_thread(
                                widget.update,
                                f"[bold magenta]{MODEL} ›[/] {accumulated}",
                            )
                    if data.get("done"):
                        break
        except Exception as exc:
            self.call_from_thread(
                widget.update,
                f"[bold magenta]{MODEL} ›[/] [red]Error: {exc}[/]",
            )
        finally:
            self.call_from_thread(self._on_done)

    def _on_done(self) -> None:
        self._busy = False
        inp = self.query_one(Input)
        inp.disabled = False
        inp.focus()
        self._scroll_bottom()

    # ── actions ──────────────────────────────────────────────────────────────

    def action_clear(self) -> None:
        history = self.query_one("#history", ScrollableContainer)
        for child in list(history.children):
            child.remove()
        self._add_system_msg("Historial limpiado.")


if __name__ == "__main__":
    MiniGPT().run()
