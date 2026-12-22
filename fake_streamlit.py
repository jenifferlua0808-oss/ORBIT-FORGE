"""
A recording stand-in for the parts of the Streamlit API that OrbitForge uses.

Streamlit is not required to run the test-suite. The fake lets the UI code be executed end to end:
widgets return configurable answers (``answers[key or label]``, else their default), layout helpers return
context managers, and every piece of text the app would display is recorded in ``texts`` so tests can assert
on what a user would actually read.

This verifies that the UI code runs without error and shows the right content. It is NOT a visual test and
does not replace running ``streamlit run app.py``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Dict, List


class SessionState(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        self[name] = value


class _Ctx:
    """Context manager that also forwards widget calls (``with col:`` and ``col.metric(...)`` both work)."""

    def __init__(self, fake: "FakeStreamlit"):
        self._fake = fake

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __getattr__(self, name):
        return getattr(self._fake, name)

    def __bool__(self):
        return False


class FakeStreamlit:
    def __init__(self, answers: Dict[str, Any] | None = None, submit: bool = False):
        self.answers = answers or {}
        self.submit = submit
        self.session_state = SessionState()
        self.texts: List[str] = []
        self.calls: List[tuple] = []
        self.html_blobs: List[str] = []
        self.downloads: List[Dict[str, Any]] = []
        self.tables: List[Any] = []
        self.sidebar = _Ctx(self)
        self.components = SimpleNamespace(v1=SimpleNamespace(html=self._html))

    # ------------------------------------------------------------------ recording
    def _text(self, *args, **kwargs):
        self.texts.extend(str(a) for a in args if isinstance(a, str))

    def _html(self, html, **kwargs):
        self.html_blobs.append(html)

    def _answer(self, label, key, default):
        k = key if key in self.answers else label
        return self.answers.get(k, default)

    # ------------------------------------------------------------------ text elements
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def generic(*args, **kwargs):
            self.calls.append((name, args))
            self._text(*args)
            return _Ctx(self)
        return generic

    def markdown(self, body, *a, **k):
        self._text(body)

    write = caption = info = warning = error = success = subheader = header = title = code = text = markdown

    def metric(self, label, value, *a, **k):
        self._text(label, str(value))

    def dataframe(self, data, *a, **k):
        self.tables.append(data)
        if isinstance(data, list):
            for row in data:
                if isinstance(row, dict):
                    self._text(*[str(v) for v in row.values()])

    table = dataframe

    def json(self, obj, *a, **k):
        self.tables.append(obj)

    # ------------------------------------------------------------------ widgets
    def button(self, label, *a, **k):
        return bool(self.answers.get(label, False))

    def form_submit_button(self, label, *a, **k):
        return bool(self.answers.get(label, self.submit))

    def download_button(self, label, data, *a, **k):
        self.downloads.append({"label": label, "data": data, **k})
        return False

    def radio(self, label, options=None, *a, key=None, **k):
        options = list(options)
        return self._answer(label, key, options[k.get("index", 0)] if options else None)

    def selectbox(self, label, options=None, *a, key=None, index=0, **k):
        options = list(options)
        return self._answer(label, key, options[index] if options else None)

    def multiselect(self, label, options=None, *a, key=None, default=None, **k):
        return self._answer(label, key, list(default or []))

    def text_input(self, label, value="", *a, key=None, **k):
        return self._answer(label, key, value)

    def number_input(self, label, *a, key=None, value=0, **k):
        return self._answer(label, key, value)

    def slider(self, label, *a, key=None, value=0, **k):
        return self._answer(label, key, value)

    def checkbox(self, label, *a, key=None, value=False, **k):
        return self._answer(label, key, value)

    toggle = checkbox

    def chat_input(self, *a, **k):
        return self.answers.get("chat_input")

    # ------------------------------------------------------------------ layout
    def columns(self, spec, *a, **k):
        n = spec if isinstance(spec, int) else len(spec)
        return [_Ctx(self) for _ in range(n)]

    def tabs(self, labels):
        self._text(*labels)
        return [_Ctx(self) for _ in labels]

    def expander(self, label, *a, **k):
        self._text(label)
        return _Ctx(self)

    def form(self, *a, **k):
        return _Ctx(self)

    container = chat_message = spinner = status = empty = form

    # ------------------------------------------------------------------ framework hooks
    def cache_resource(self, *a, **k):
        if a and callable(a[0]):
            return a[0]
        return lambda fn: fn

    cache_data = cache_resource

    def rerun(self):
        raise _Rerun()

    def set_page_config(self, *a, **k):
        pass

    @property
    def all_text(self) -> str:
        return "\n".join(self.texts)


class _Rerun(Exception):
    """Raised by fake st.rerun() so scripts stop where Streamlit would restart them."""
