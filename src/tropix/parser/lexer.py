"""Tokenizer for the Clarisse .project format.

Lexical rules (inferred from real .project files, format version 0.98)
----------------------------------------------------------------------

Whitespace
    Spaces, tabs, CR, LF are token separators and otherwise insignificant.

Tokens
    LBRACE       ``{``
    RBRACE       ``}``
    STRING       ``"..."`` with backslash escapes (very rarely used in practice).
    NUMBER       integer or float, supports scientific notation.
                 Examples: ``42``, ``-27.938``, ``1.8917529268385e-43``.
    IDENT        identifier or unquoted keyword: ``GeometryPolybox``, ``yes``,
                 ``no``, ``frame``, ``IntegratorPathtracer``, etc.
                 Allowed chars: ``[A-Za-z_][A-Za-z0-9_]*``.
    HASH_DIR     a directive starting with ``#`` at the start of a logical
                 element. Examples: ``#version 0.96``, ``#created 1455809270``,
                 ``#Isotropix_Clarisse_Version 5``, ``#preferences``.
                 We emit one HASH_DIR token holding the *name only* (without
                 the leading ``#``). The values that follow are emitted as
                 regular tokens.
    EMPTY        the literal ``<empty>``. Sentinel value.

Comments
    There are no real comments in .project files. ``#`` always denotes a
    directive. Anything we don't recognize as a known directive is still
    emitted as HASH_DIR for the parser to handle.

Output
    A flat ``list[Token]``. The parser consumes it with a cursor.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto


class TokenType(Enum):
    LBRACE = auto()
    RBRACE = auto()
    STRING = auto()
    NUMBER = auto()
    IDENT = auto()
    HASH_DIR = auto()
    EMPTY = auto()
    NEWLINE = auto()
    EOF = auto()


@dataclass
class Token:
    type: TokenType
    value: object  # str | int | float | None
    line: int
    column: int

    def __repr__(self) -> str:
        return f"Token({self.type.name}, {self.value!r}, L{self.line}:C{self.column})"


class LexerError(ValueError):
    """Raised when the input cannot be tokenized."""


# Single-char tokens
_SINGLE = {"{": TokenType.LBRACE, "}": TokenType.RBRACE}


def _is_ident_start(c: str) -> bool:
    return c.isalpha() or c == "_"


def _is_ident_cont(c: str) -> bool:
    return c.isalnum() or c == "_"


def _is_number_start(c: str, nxt: str) -> bool:
    if c.isdigit():
        return True
    if c == "-" and nxt and (nxt.isdigit() or nxt == "."):
        return True
    if c == "." and nxt and nxt.isdigit():
        return True
    return False


def tokenize(source: str) -> list[Token]:
    """Tokenize a .project source string into a flat token list.

    Parameters
    ----------
    source:
        The full file contents. CRLF line endings are tolerated.
    """

    tokens: list[Token] = []
    i = 0
    line = 1
    col = 1
    n = len(source)

    def _push_newline() -> None:
        """Push a NEWLINE token, collapsing consecutive newlines into one."""
        if tokens and tokens[-1].type == TokenType.NEWLINE:
            return
        tokens.append(Token(TokenType.NEWLINE, None, line, col))

    while i < n:
        c = source[i]

        # Whitespace — newlines are significant; other whitespace is not.
        if c == "\n":
            _push_newline()
            i += 1
            line += 1
            col = 1
            continue
        if c in " \t\r":
            i += 1
            col += 1
            continue

        # Braces
        if c in _SINGLE:
            tokens.append(Token(_SINGLE[c], c, line, col))
            i += 1
            col += 1
            continue

        # String literal
        if c == '"':
            start_line, start_col = line, col
            i += 1
            col += 1
            buf: list[str] = []
            while i < n:
                ch = source[i]
                if ch == "\\" and i + 1 < n:
                    # Minimal escape support
                    nxt = source[i + 1]
                    buf.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"'}.get(nxt, nxt))
                    i += 2
                    col += 2
                    continue
                if ch == '"':
                    i += 1
                    col += 1
                    tokens.append(Token(TokenType.STRING, "".join(buf), start_line, start_col))
                    break
                if ch == "\n":
                    raise LexerError(f"Unterminated string at L{start_line}:C{start_col}")
                buf.append(ch)
                i += 1
                col += 1
            else:
                raise LexerError(f"Unterminated string at L{start_line}:C{start_col}")
            continue

        # <empty> sentinel
        if c == "<" and source.startswith("<empty>", i):
            tokens.append(Token(TokenType.EMPTY, None, line, col))
            i += 7
            col += 7
            continue

        # Hash directive: #name then the rest is regular tokens
        if c == "#":
            start_line, start_col = line, col
            i += 1
            col += 1
            buf = []
            while i < n and (source[i].isalnum() or source[i] in "_"):
                buf.append(source[i])
                i += 1
                col += 1
            if not buf:
                raise LexerError(f"Empty directive at L{start_line}:C{start_col}")
            tokens.append(Token(TokenType.HASH_DIR, "".join(buf), start_line, start_col))
            continue

        # Number
        nxt = source[i + 1] if i + 1 < n else ""
        if _is_number_start(c, nxt):
            start_line, start_col = line, col
            j = i
            if source[j] == "-":
                j += 1
            # Integer part
            while j < n and source[j].isdigit():
                j += 1
            is_float = False
            # Fractional part
            if j < n and source[j] == ".":
                is_float = True
                j += 1
                while j < n and source[j].isdigit():
                    j += 1
            # Exponent
            if j < n and source[j] in "eE":
                is_float = True
                j += 1
                if j < n and source[j] in "+-":
                    j += 1
                while j < n and source[j].isdigit():
                    j += 1
            raw = source[i:j]
            try:
                value: int | float = float(raw) if is_float else int(raw)
            except ValueError as exc:
                raise LexerError(f"Invalid number {raw!r} at L{start_line}:C{start_col}") from exc
            col += j - i
            i = j
            tokens.append(Token(TokenType.NUMBER, value, start_line, start_col))
            continue

        # Identifier / keyword
        if _is_ident_start(c):
            start_line, start_col = line, col
            j = i + 1
            while j < n and _is_ident_cont(source[j]):
                j += 1
            ident = source[i:j]
            col += j - i
            i = j
            tokens.append(Token(TokenType.IDENT, ident, start_line, start_col))
            continue

        raise LexerError(f"Unexpected character {c!r} at L{line}:C{col}")

    tokens.append(Token(TokenType.EOF, None, line, col))
    return tokens
