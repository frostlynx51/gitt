"""Three-pane TUI git history viewer."""
from __future__ import annotations

import re

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.widgets import Footer, Input, Label, OptionList, Static
from textual.widgets.option_list import Option

from . import git as gitlib


VIEW_COMMITS = "commits"
VIEW_FILES = "files"
VIEW_DIFF = "diff"


class CommitsView(Vertical):
    DEFAULT_CSS = """
    CommitsView { height: 100%; }
    CommitsView > .title { background: $boost; color: $text; padding: 0 1; }
    CommitsView > OptionList { height: 1fr; scrollbar-size: 0 0; }
    """

    def compose(self) -> ComposeResult:
        yield Label("Commits", classes="title")
        yield OptionList(id="commits-list")

    def on_mount(self) -> None:
        self.populate()
        try:
            self.query_one(OptionList).focus()
        except Exception:
            pass

    def on_resize(self) -> None:
        self.populate()

    def populate(self) -> None:
        app: "GittApp" = self.app  # type: ignore[assignment]
        try:
            lst = self.query_one(OptionList)
        except Exception:
            return
        # subtract a couple of cells for OptionList's internal padding
        width = max(20, (lst.size.width or 120) - 2)
        lst.clear_options()
        options: list[Option] = []
        sel_index: int | None = None
        for i, c in enumerate(app.commits):
            text = Text(no_wrap=True, overflow="ellipsis")
            graph = c.graph.rstrip()
            if graph:
                text.append(graph, style="bright_cyan")
                text.append(" ")
            text.append(c.date, style="white")
            text.append(" ")
            text.append(f"{c.author[:14]:<14}", style="green")
            text.append(" ")
            if c.refs:
                text.append(f"({c.refs}) ", style="bold magenta")
            text.append(c.subject)
            text.truncate(width, overflow="ellipsis")
            options.append(Option(text, id=c.sha))
            if c.sha == app.selected_sha:
                sel_index = i
        lst.add_options(options)
        if sel_index is not None:
            lst.highlighted = sel_index


class FilesView(Vertical):
    DEFAULT_CSS = """
    FilesView { height: 100%; }
    FilesView > .title { background: $boost; color: $text; padding: 0 1; }
    FilesView > OptionList { height: 1fr; scrollbar-size: 0 0; }
    """

    def compose(self) -> ComposeResult:
        yield Label("Files", classes="title")
        yield OptionList(id="files-list")

    def on_mount(self) -> None:
        self.populate()

    def populate(self) -> None:
        app: "GittApp" = self.app  # type: ignore[assignment]
        try:
            lst = self.query_one(OptionList)
        except Exception:
            return
        lst.clear_options()
        status_styles = {
            "A": "green", "M": "yellow", "D": "red",
            "R": "blue", "C": "blue", "T": "magenta",
        }
        for status, path in app.files:
            style = status_styles.get(status[:1], "white")
            text = Text()
            text.append(f"{status:<3}", style=style)
            text.append(" ")
            text.append(path)
            lst.add_option(Option(text, id=path))


class DiffView(VerticalScroll):
    DEFAULT_CSS = """
    DiffView { height: 100%; scrollbar-size: 0 0; }
    DiffView > #diff-body { padding: 0 1; width: auto; }
    """
    can_focus = True

    def compose(self) -> ComposeResult:
        yield Static("", id="diff-body", markup=True)

    def on_mount(self) -> None:
        self.populate()

    def populate(self) -> None:
        app: "GittApp" = self.app  # type: ignore[assignment]
        try:
            body = self.query_one("#diff-body", Static)
        except Exception:
            return
        body.update(app.diff_markup or "(no commit selected)")
        self.scroll_to(y=0, animate=False)

    def jump_to_file(self, path: str) -> None:
        app: "GittApp" = self.app  # type: ignore[assignment]
        line = app.diff_file_lines.get(path)
        if line is None:
            return
        self.scroll_to(y=line, animate=False)

    # Instant scrolling — override the animated defaults.
    def action_scroll_up(self) -> None: self.scroll_up(animate=False)
    def action_scroll_down(self) -> None: self.scroll_down(animate=False)
    def action_scroll_left(self) -> None: self.scroll_left(animate=False)
    def action_scroll_right(self) -> None: self.scroll_right(animate=False)
    def action_page_up(self) -> None: self.scroll_page_up(animate=False)
    def action_page_down(self) -> None: self.scroll_page_down(animate=False)
    def action_scroll_home(self) -> None: self.scroll_home(animate=False)
    def action_scroll_end(self) -> None: self.scroll_end(animate=False)


class GittApp(App):
    CSS = """
    Screen { layout: vertical; }
    #body { layout: horizontal; height: 1fr; }
    #left { width: 50%; height: 100%; }
    #right { width: 50%; height: 100%; layout: vertical; }
    #right-top { height: 50%; }
    #right-bot { height: 50%; }
    Input.search { dock: bottom; }
    """

    BINDINGS = [
        Binding("f1", "preset(1)", "diff|tree|file"),
        Binding("f2", "preset(2)", "tree|file|diff"),
        Binding("f3", "preset(3)", "file|tree|diff"),
        Binding("s", "open_search", "Search"),
        Binding("escape", "cancel_search", show=False),
        Binding("q", "quit", "Quit"),
    ]

    # left, top-right, bottom-right (clockwise from left)
    PRESETS = {
        1: (VIEW_DIFF, VIEW_COMMITS, VIEW_FILES),
        2: (VIEW_COMMITS, VIEW_FILES, VIEW_DIFF),
        3: (VIEW_FILES, VIEW_COMMITS, VIEW_DIFF),
    }

    def __init__(self, revs: list[str], cwd: str | None = None) -> None:
        super().__init__()
        self.revs = revs
        self.cwd = cwd
        self.commits: list[gitlib.Commit] = []
        self.selected_sha: str | None = None
        self.files: list[tuple[str, str]] = []
        self.diff_markup: str | None = None
        self.diff_file_lines: dict[str, int] = {}
        # left=A=diff, top-right=B=commits, bottom-right=C=files
        self.slot_to_view = {"A": VIEW_DIFF, "B": VIEW_COMMITS, "C": VIEW_FILES}
        self.search_grep: str | None = None
        self.search_pickaxe: str | None = None

    def compose(self) -> ComposeResult:
        with Container(id="body"):
            yield Container(id="left")
            with Vertical(id="right"):
                yield Container(id="right-top")
                yield Container(id="right-bot")
        yield Footer()

    async def on_mount(self) -> None:
        self.title = f"gitt — {' '.join(self.revs)}"
        await self.refresh_commits(initial=True)
        await self.rebuild_layout()

    # ---------- data refresh ----------

    async def refresh_commits(self, *, initial: bool = False) -> None:
        try:
            self.commits = gitlib.get_log(
                self.revs,
                cwd=self.cwd,
                max_count=2000,
                grep=self.search_grep,
                pickaxe=self.search_pickaxe,
            )
        except RuntimeError as e:
            self.commits = []
            if not initial:
                self.notify(f"git log failed: {e}", severity="error")
            else:
                self.exit(message=f"git log failed: {e}")
                return
        if self.commits:
            await self._load_commit_details(self.commits[0].sha)
        else:
            self.selected_sha = None
            self.files = []
            self.diff_markup = None
            self.diff_file_lines = {}

    async def _load_commit_details(self, sha: str) -> None:
        self.selected_sha = sha
        try:
            self.files = gitlib.get_files(sha, cwd=self.cwd)
            diff_text = gitlib.get_diff(sha, cwd=self.cwd)
            self.diff_markup, self.diff_file_lines = render_diff(diff_text)
        except Exception as e:
            self.notify(f"git show failed: {e}", severity="error")
            self.files = []
            self.diff_markup = ""
            self.diff_file_lines = {}

    async def select_commit(self, sha: str) -> None:
        if sha == self.selected_sha:
            return
        await self._load_commit_details(sha)
        # repopulate files + diff views (but not commits — preserves cursor)
        self._refresh_views(skip=(VIEW_COMMITS,))

    def _refresh_views(self, skip: tuple[str, ...] = ()) -> None:
        for slot_id, view_name in self.slot_to_view.items():
            if view_name in skip:
                continue
            for child in self._slot(slot_id).children:
                if hasattr(child, "populate"):
                    child.populate()

    # ---------- layout ----------

    def _slot(self, slot_id: str) -> Container:
        mapping = {"A": "#left", "B": "#right-top", "C": "#right-bot"}
        return self.query_one(mapping[slot_id], Container)

    async def rebuild_layout(self) -> None:
        view_classes = {
            VIEW_COMMITS: CommitsView,
            VIEW_FILES: FilesView,
            VIEW_DIFF: DiffView,
        }
        for slot_id, view_name in self.slot_to_view.items():
            slot = self._slot(slot_id)
            await slot.remove_children()
            await slot.mount(view_classes[view_name]())

    async def action_preset(self, n: int) -> None:
        layout = self.PRESETS.get(int(n))
        if layout is None:
            return
        a, b, c = layout
        if (self.slot_to_view["A"], self.slot_to_view["B"], self.slot_to_view["C"]) == layout:
            return
        self.slot_to_view = {"A": a, "B": b, "C": c}
        await self.rebuild_layout()

    # ---------- selection events ----------

    @on(OptionList.OptionHighlighted, "#commits-list")
    async def _commit_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        sha = event.option.id
        if sha:
            await self.select_commit(sha)

    @on(OptionList.OptionSelected, "#files-list")
    def _file_selected(self, event: OptionList.OptionSelected) -> None:
        path = event.option.id
        if path:
            self._jump_to_file(path)

    def action_jump_to_file(self, path: str) -> None:
        self._jump_to_file(path)

    def _jump_to_file(self, path: str) -> None:
        for slot in ("A", "B", "C"):
            for child in self._slot(slot).children:
                if isinstance(child, DiffView):
                    child.jump_to_file(path)
                    return

    # ---------- search ----------

    _GREP_PLACEHOLDER = "Search commit messages — Enter to apply, Tab: content search, Esc to clear"
    _PICKAXE_PLACEHOLDER = "Pickaxe (-S): match commits that add/remove this string — Tab to switch back"

    async def action_open_search(self) -> None:
        if list(self.query("Input.search")):
            return
        inp = Input(
            placeholder=self._GREP_PLACEHOLDER,
            classes="search",
            id="search-input",
        )
        await self.mount(inp)
        inp.focus()

    @on(Input.Submitted, "#search-input")
    async def _search_submitted(self, event: Input.Submitted) -> None:
        q = event.value.strip()
        is_pickaxe = event.input.placeholder.startswith("Pickaxe")
        self.search_grep = (q or None) if not is_pickaxe else None
        self.search_pickaxe = (q or None) if is_pickaxe else None
        await event.input.remove()
        await self.refresh_commits()
        self._refresh_views()

    async def action_cancel_search(self) -> None:
        inputs = list(self.query("Input.search"))
        if inputs:
            await inputs[0].remove()
            return
        if self.search_grep or self.search_pickaxe:
            self.search_grep = None
            self.search_pickaxe = None
            await self.refresh_commits()
            self._refresh_views()

    def on_key(self, event) -> None:
        if event.key != "tab":
            return
        inputs = list(self.query("Input.search"))
        if not inputs:
            return
        inp = inputs[0]
        if inp.placeholder == self._GREP_PLACEHOLDER:
            inp.placeholder = self._PICKAXE_PLACEHOLDER
        else:
            inp.placeholder = self._GREP_PLACEHOLDER
        event.prevent_default()
        event.stop()


# ---------- diff rendering ----------

_FILE_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")

# Guards against pathological diffs (e.g., one-line minified JSON blobs).
_LINE_MAX_CHARS = 2000
_MAX_LINES = 20000


def _rich_escape(s: str) -> str:
    return s.replace("[", r"\[")


def _action_arg(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


def render_diff(diff_text: str) -> tuple[str, dict[str, int]]:
    """Return (markup-string, {path: line-offset}) for a diff."""
    lines: list[str] = []
    file_lines: dict[str, int] = {}
    raw_lines = diff_text.splitlines()
    truncated = False
    if len(raw_lines) > _MAX_LINES:
        raw_lines = raw_lines[:_MAX_LINES]
        truncated = True
    for i, raw in enumerate(raw_lines):
        if len(raw) > _LINE_MAX_CHARS:
            raw = raw[:_LINE_MAX_CHARS] + f"  … [line truncated, {len(raw)} chars]"
        m = _FILE_HEADER_RE.match(raw)
        if m:
            path_a = m.group(1)
            path_b = m.group(2)
            target = path_b if path_b != "/dev/null" else path_a
            file_lines.setdefault(target, i)
            arg = _action_arg(target)
            lines.append(
                f"[bold]diff --git a/[/]"
                f"[bold blue][@click=app.jump_to_file('{arg}')]{_rich_escape(path_a)}[/][/]"
                f"[bold] b/[/]"
                f"[bold blue][@click=app.jump_to_file('{arg}')]{_rich_escape(path_b)}[/][/]"
            )
            continue
        esc = _rich_escape(raw)
        if raw.startswith(("+++", "---")):
            lines.append(f"[bold]{esc}[/]")
        elif raw.startswith("+"):
            lines.append(f"[green]{esc}[/]")
        elif raw.startswith("-"):
            lines.append(f"[red]{esc}[/]")
        elif raw.startswith("@@"):
            lines.append(f"[cyan]{esc}[/]")
        elif raw.startswith("commit "):
            lines.append(f"[bold yellow]{esc}[/]")
        elif raw.startswith(("Author", "AuthorDate", "Commit", "CommitDate", "Merge:")):
            lines.append(f"[dim]{esc}[/]")
        else:
            lines.append(esc)
    if truncated:
        lines.append(f"[bold red]… diff truncated at {_MAX_LINES} lines[/]")
    return "\n".join(lines), file_lines
