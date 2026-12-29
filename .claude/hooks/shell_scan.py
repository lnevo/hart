import re
from dataclasses import dataclass, field

SEPARATORS = ";&|()\n"
# why: private-use characters mark a quoted, escaped or ANSI-C `$` or backtick for `marked=True` (shell_parse.py)
LITERAL_DOLLAR, LITERAL_TICK, QUOTED_DOLLAR, ANSI_C = "\ue000", "\ue001", "\ue002", "\ue003"
LITERAL_OUT, LITERAL_IN = "\ue004", "\ue005"
UNMARK = str.maketrans(
    {LITERAL_DOLLAR: "$", LITERAL_TICK: "`", QUOTED_DOLLAR: "$", ANSI_C: "$", LITERAL_OUT: ">", LITERAL_IN: "<"}
)
LITERAL = str.maketrans({"$": LITERAL_DOLLAR, "`": LITERAL_TICK, ">": LITERAL_OUT, "<": LITERAL_IN})
IN_DOUBLE = str.maketrans({"$": QUOTED_DOLLAR, ">": LITERAL_OUT, "<": LITERAL_IN})
DESCRIPTOR = re.compile(r"&|\d+|\{[A-Za-z_]\w*\}")


# why: an unbalanced quote, `$(` or backtick leaves a line the guards cannot split
class ParseError(ValueError):
    pass


@dataclass
class _Part:
    words: list[str] = field(default_factory=list)
    stdin: list[str] = field(default_factory=list)
    before: str = ""  # why: main_guard scopes a cd by the separators before a part's first word


@dataclass(frozen=True)
class _Heredoc:
    delimiter: str
    strip_tabs: bool
    expands: bool  # why: under an unquoted delimiter, `$(...)` in the body runs
    part: _Part


def _skip_single(text: str, i: int) -> int:
    end = text.find("'", i + 1)
    if end < 0:
        raise ParseError("an unbalanced single quote")
    return end + 1


def _skip_backtick(text: str, i: int) -> int:
    j = i + 1
    while j < len(text):
        if text[j] == "\\":
            j += 2
        elif text[j] == "`":
            return j + 1
        else:
            j += 1
    raise ParseError("an unbalanced backtick")


def _skip_double(text: str, i: int) -> int:
    j = i + 1
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
        elif c == '"':
            return j + 1
        elif text.startswith("$(", j):
            j = _match_paren(text, j + 1) + 1
        elif c == "`":
            j = _skip_backtick(text, j)
        else:
            j += 1
    raise ParseError("an unbalanced double quote")


def _heredoc_op(text: str, i: int) -> tuple[str, bool, bool, int]:
    j = i + 2
    strip = j < len(text) and text[j] == "-"
    j += strip
    while j < len(text) and text[j] in " \t":
        j += 1
    start = j
    while j < len(text) and not text[j].isspace() and text[j] not in ";&|()<>":
        j = _skip_single(text, j) if text[j] == "'" else _skip_double(text, j) if text[j] == '"' else j + 1
    raw = text[start:j]
    delimiter = re.sub(r"['\"\\]", "", raw)
    if not delimiter:
        raise ParseError("a heredoc with no delimiter")
    return delimiter, strip, raw == delimiter, j


# why: a body with no closing line runs to the end of the text, as bash reads it
def _heredoc_body(text: str, i: int, delimiter: str, strip_tabs: bool) -> tuple[str, int]:
    lines: list[str] = []
    j = i
    while j < len(text):
        end = text.find("\n", j)
        end = len(text) if end < 0 else end
        line = text[j:end]
        j = end + 1
        if (line.lstrip("\t") if strip_tabs else line) == delimiter:
            return "\n".join(lines), j
        lines.append(line)
    return "\n".join(lines), len(text)


def _skip_quoted(text: str, j: int) -> int:
    c = text[j]
    if c == "'":
        return _skip_single(text, j)
    if c == '"':
        return _skip_double(text, j)
    return _skip_backtick(text, j)


def _skip_bodies(text: str, j: int, pending: list[tuple[str, bool]]) -> int:
    for delimiter, strip in pending:
        _body, j = _heredoc_body(text, j, delimiter, strip)
    return j


def _match_paren(text: str, i: int) -> int:
    level, j, pending = 1, i + 1, []
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
        elif c in "'\"`":
            j = _skip_quoted(text, j)
        elif text.startswith("<<<", j):
            j += 3  # why: a herestring's last `<` starts no heredoc
        elif text.startswith("<<", j):
            delimiter, strip, _expands, j = _heredoc_op(text, j)
            pending.append((delimiter, strip))
        elif c == "\n" and pending:
            j = _skip_bodies(text, j + 1, pending)
            pending = []
        else:
            level += (c == "(") - (c == ")")
            if level == 0:
                return j
            j += 1
    raise ParseError("an unbalanced $(")


# why: a heredoc body that expands runs its `$(...)` and backticks as a double-quoted string does
def _substitutions(text: str) -> list[str]:
    found, j = [], 0
    while j < len(text):
        if text[j] == "\\":
            j += 2
        elif text.startswith("$(", j):
            end = _match_paren(text, j + 1)
            found.append(text[j + 2 : end])
            j = end + 1
        elif text[j] == "`":
            end = _skip_backtick(text, j)
            found.append(_unescape_backtick(text[j + 1 : end - 1]))
            j = end
        else:
            j += 1
    return found


def _unescape_backtick(inner: str) -> str:
    return re.sub(r"\\([`\\$])", r"\1", inner)


class _Scanner:
    def __init__(self, text: str) -> None:
        self.text = text
        self.parts: list[_Part] = [_Part()]
        self.subs: list[tuple[_Part, str]] = []
        self.word: list[str] | None = None
        self.pending: list[_Heredoc] = []
        self.seps = ""
        self.arrow = -2  # why: where the last unquoted `<` or `>` operator character stands

    def on_descriptor(self, i: int) -> bool:
        # why: `2>f` and `{fd}>f` redirect a descriptor; `x2>f`, `"2">f` and `\2>f` pass the word on
        word = "".join(self.word or [])
        start = i - len(word)
        return bool(
            DESCRIPTOR.fullmatch(word)
            and self.text[start:i] == word
            and (word == "&" or self.text[max(start - 1, 0) : start] not in ("\\", "'", '"'))
        )

    def operator(self, i: int) -> None:
        if self.arrow != i - 1 and not self.on_descriptor(i):
            self.end_word()
        self.add(self.text[i])
        self.arrow = i

    def end_word(self) -> None:
        if self.word is not None:
            part = self.parts[-1]
            if not part.words:
                part.before, self.seps = self.seps, ""
            part.words.append("".join(self.word))
            self.word = None

    def separator(self, c: str) -> None:
        self.end_word()
        self.seps += c
        self.parts.append(_Part())

    def add(self, chars: str) -> None:
        if self.word is None:
            self.word = []
        self.word.append(chars)

    def substitution(self, i: int, opener: int, dollar: str = "$") -> int:
        end = _match_paren(self.text, opener)
        self.subs.append((self.parts[-1], self.text[opener + 1 : end]))
        self.add(dollar + self.text[i + 1 : end + 1] if self.text[i] == "$" else self.text[i : end + 1])
        return end + 1

    def double_quoted(self, i: int) -> int:
        j, chars = i + 1, []
        while True:
            if j >= len(self.text):
                raise ParseError("an unbalanced double quote")
            c = self.text[j]
            if c == "\\" and j + 1 < len(self.text) and self.text[j + 1] in '$`"\\\n':
                chars.append(self.text[j + 1].translate(LITERAL) if self.text[j + 1] != "\n" else "")
                j += 2
            elif c == '"':
                self.add("".join(chars))
                return j + 1
            elif self.text.startswith("$(", j):
                self.add("".join(chars))
                chars = []
                # why: inside double quotes the output stays one word, as a quoted $NAME's value does
                j = self.substitution(j, j + 1, QUOTED_DOLLAR)
            elif c == "`":
                end = _skip_backtick(self.text, j)
                self.subs.append((self.parts[-1], _unescape_backtick(self.text[j + 1 : end - 1])))
                chars.append(self.text[j:end])
                j = end
            else:
                chars.append(c.translate(IN_DOUBLE))
                j += 1

    def newline(self, i: int) -> int:
        self.separator("\n")
        j = i + 1
        for doc in self.pending:
            body, j = _heredoc_body(self.text, j, doc.delimiter, doc.strip_tabs)
            doc.part.stdin.append(body)
            if doc.expands:
                self.subs.extend((doc.part, found) for found in _substitutions(body))
        self.pending = []
        return j

    def quoted(self, i: int) -> int:
        text, c = self.text, self.text[i]
        if c == "\\":
            if text[i + 1 : i + 2] != "\n":
                self.add(text[i + 1 : i + 2].translate(LITERAL))
            return i + 2
        if c == "'":
            end = _skip_single(text, i)
            self.add(text[i + 1 : end - 1].translate(LITERAL))
            return end
        if c == '"':
            return self.double_quoted(i)
        self.add(ANSI_C)  # why: the guards see $'...' text with its backslash escapes undecoded
        return i + 1

    def inserted(self, i: int) -> int:
        text = self.text
        if text[i] == "`":
            end = _skip_backtick(text, i)
            self.subs.append((self.parts[-1], _unescape_backtick(text[i + 1 : end - 1])))
            self.add(text[i:end])
            return end
        if text.startswith(("$(", "<(", ">("), i):
            return self.substitution(i, i + 1)
        descriptor = self.on_descriptor(i)
        if text.startswith("<<<", i):
            if not descriptor:
                self.end_word()
            self.add("<<<")  # why: a herestring's last `<` starts no heredoc
            return i + 3
        if descriptor:
            self.word = None  # why: `sh 0<<EOF` reads the body; 0 is no script
        self.end_word()
        delimiter, strip, expands, i = _heredoc_op(text, i)
        self.pending.append(_Heredoc(delimiter, strip, expands, self.parts[-1]))
        return i

    def scan(self) -> tuple[list[_Part], list[tuple[_Part, str]]]:
        text, i = self.text, 0
        while i < len(text):
            c = text[i]
            if c in "\\'\"" or text.startswith("$'", i):
                i = self.quoted(i)
            elif c == "`" or text.startswith(("$(", "<(", ">(", "<<"), i):
                i = self.inserted(i)
            elif c == "\n":
                i = self.newline(i)
            elif c in "&|" and self.arrow == i - 1 and (c == "&" or text[i - 1] != "<"):
                self.operator(i)  # why: 2>&1, >&2 and >| redirect; they do not end a command, but '>'| and '>'& do
                i += 1
            elif c == "&" and text[i + 1 : i + 2] == ">":
                self.end_word()
                self.add(c)
                i += 1
            elif c in "<>":
                self.operator(i)
                i += 1
            elif c in SEPARATORS:
                self.separator(c)
                i += 1
            elif c in " \t\r":
                self.end_word()
                i += 1
            else:
                self.add(c)
                i += 1
        self.end_word()
        return [p for p in self.parts if p.words or p.stdin], self.subs
