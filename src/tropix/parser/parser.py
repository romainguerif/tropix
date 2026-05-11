"""Recursive-descent parser for the Clarisse .project format.

Grammar (informal, inferred from real files; version 0.98)
----------------------------------------------------------

::

    project        := header* (context | preferences)*
    header         := HASH_DIR value+              (file-level, e.g. #Isotropix_*)

    context        := "Context" STRING block
    preferences    := HASH_DIR "preferences" block   (treated as opaque block)

    block          := "{" (entry)* "}"
    entry          := hash_dir
                    | item
                    | attribute

    hash_dir       := HASH_DIR value*               (#version, #created, ...)
    item           := IDENT (STRING? | name_attr) block
    attribute      := IDENT (value+ | block)

    value          := NUMBER | STRING | IDENT | EMPTY

Special rules
-------------
* Inside a block, an item is recognized when an IDENT is immediately followed
  by either ``{`` (anonymous block) or by another IDENT ``name`` followed by a
  STRING then arbitrary attributes then ``{...}``. To keep the grammar simple
  we use a heuristic: at block scope, when we see ``IDENT { ... }`` we treat
  the leading IDENT as a *type name* and the block as that item's body. The
  body is then itself a block which may contain ``name "..."`` as a plain
  attribute — we lift it out post-parse.

* The single special case is ``Context "name" { ... }`` which appears at the
  top level and follows ``IDENT STRING {`` shape directly.

* ``embedded_objects { ... }`` is parsed as a regular attribute whose value
  is a block. The block contents are then re-interpreted as items.

* ``#preferences { ... }`` is captured as an opaque AttributeBlock; we do not
  need any of its content for the USD export and the content is dominated by
  UI state.
"""

from __future__ import annotations

from typing import Any

from .ast import EMPTY, AttributeBlock, Context, Item, Project, _Empty
from .lexer import Token, TokenType, tokenize


class ParserError(ValueError):
    """Raised when the token stream cannot be parsed."""


# Type names we expect to encounter inside blocks. We don't enforce a closed
# set — the lexer guarantees any IDENT that starts an item form (IDENT followed
# by `{`) will be treated as a type name. This list documents intent only.
_KNOWN_TYPE_PREFIXES: tuple[str, ...] = (
    "Camera",
    "Geometry",
    "Light",
    "Material",
    "Texture",
    "Renderer",
    "Integrator",
    "Image",
    "Layer",
    "Group",
    "Scatterer",
    "Combiner",
    "ImageFilter",
    "PointArray",
    "Particle",
)


class Parser:
    """Recursive-descent parser over a token stream produced by ``tokenize``."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    # ------------------------------------------------------------------ token utilities

    def _peek(self, offset: int = 0) -> Token:
        """Peek at the next non-NEWLINE token at the given offset."""
        return self.tokens[self._effective_pos(offset)]

    def _effective_pos(self, offset: int = 0) -> int:
        """Return the index of the n-th non-NEWLINE token from current position."""
        p = self.pos
        # Skip leading newlines first.
        while p < len(self.tokens) and self.tokens[p].type == TokenType.NEWLINE:
            p += 1
        # Then walk `offset` non-newline tokens forward.
        remaining = offset
        while remaining > 0 and p < len(self.tokens):
            p += 1
            while p < len(self.tokens) and self.tokens[p].type == TokenType.NEWLINE:
                p += 1
            remaining -= 1
        return p

    def _consume(self) -> Token:
        """Consume the next non-NEWLINE token."""
        # Advance over any newlines first.
        while self.pos < len(self.tokens) and self.tokens[self.pos].type == TokenType.NEWLINE:
            self.pos += 1
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def _at_newline_or_end(self) -> bool:
        """True if the very next *physical* token is a NEWLINE or EOF.

        Used to bound the value list of an attribute or directive: the file
        format implicitly terminates value lists at end-of-line.
        """
        if self.pos >= len(self.tokens):
            return True
        return self.tokens[self.pos].type in (TokenType.NEWLINE, TokenType.EOF)

    def _expect(self, type_: TokenType) -> Token:
        tok = self._peek()
        if tok.type != type_:
            raise ParserError(
                f"Expected {type_.name} but got {tok.type.name} ({tok.value!r}) "
                f"at L{tok.line}:C{tok.column}"
            )
        return self._consume()

    @staticmethod
    def _token_value(tok: Token) -> Any:
        if tok.type == TokenType.EMPTY:
            return EMPTY
        return tok.value

    @staticmethod
    def _is_value_token(tok: Token) -> bool:
        return tok.type in (TokenType.NUMBER, TokenType.STRING, TokenType.IDENT, TokenType.EMPTY)

    # ------------------------------------------------------------------ entry point

    def parse(self) -> Project:
        project = Project()
        # File header: #Isotropix_* directives followed by their values.
        while self._peek().type == TokenType.HASH_DIR:
            name = self._peek().value
            assert isinstance(name, str)
            if name == "preferences":
                # Preferences block; consume directive then expect a block.
                self._consume()
                self._expect(TokenType.LBRACE)
                project.preferences = self._parse_block_as_attributes()
                continue
            if name.startswith("Isotropix_"):
                self._consume()
                # Read a single value token following the header.
                if self._is_value_token(self._peek()):
                    val = self._token_value(self._consume())
                    self._set_header(project, name, val)
                continue
            # Unknown top-level directive — keep simple: skip name + one value.
            self._consume()
            if self._is_value_token(self._peek()):
                self._consume()

        # Contexts.
        while self._peek().type != TokenType.EOF:
            tok = self._peek()
            if tok.type == TokenType.IDENT and tok.value == "Context":
                project.contexts.append(self._parse_context())
            elif tok.type == TokenType.HASH_DIR and tok.value == "preferences":
                self._consume()
                self._expect(TokenType.LBRACE)
                project.preferences = self._parse_block_as_attributes()
            else:
                # Tolerate trailing garbage with a clear error.
                raise ParserError(
                    f"Unexpected top-level token {tok.type.name} ({tok.value!r}) "
                    f"at L{tok.line}:C{tok.column}"
                )

        return project

    @staticmethod
    def _set_header(project: Project, name: str, value: Any) -> None:
        mapping = {
            "Isotropix_Serial_Version": "serial_version",
            "Isotropix_Clarisse_Version": "clarisse_version",
            "Isotropix_Clarisse_Project_Version": "project_version",
        }
        attr = mapping.get(name)
        if attr is not None:
            setattr(project, attr, str(value))

    # ------------------------------------------------------------------ context

    def _parse_context(self) -> Context:
        self._expect(TokenType.IDENT)  # "Context"
        name_tok = self._expect(TokenType.STRING)
        ctx = Context(name=name_tok.value)  # type: ignore[arg-type]
        self._expect(TokenType.LBRACE)
        self._parse_context_body(ctx)
        return ctx

    def _parse_context_body(self, ctx: Context) -> None:
        while self._peek().type != TokenType.RBRACE:
            tok = self._peek()
            if tok.type == TokenType.HASH_DIR:
                name, vals = self._parse_hash_directive()
                ctx.metadata[name] = vals if len(vals) != 1 else vals[0]
                continue
            if tok.type == TokenType.IDENT and tok.value == "Context":
                ctx.sub_contexts.append(self._parse_context())
                continue
            if tok.type == TokenType.IDENT and self._looks_like_item(self._effective_pos()):
                ctx.items.append(self._parse_item())
                continue
            # Otherwise it's an attribute at context-scope (rare but possible).
            key, value = self._parse_attribute()
            # Store as a synthetic Item to avoid losing data.
            ctx.metadata.setdefault("_attributes", {})[key] = value
        self._expect(TokenType.RBRACE)

    # ------------------------------------------------------------------ item detection

    def _looks_like_item(self, pos: int) -> bool:
        """Heuristic: at block scope, ``TypeName {`` introduces an item.

        Clarisse type names are PascalCase identifiers (``CameraPerspective``,
        ``MaterialPhysicalAutodeskStandardSurface``); attribute names — even
        compound ones like ``color { ... }`` or ``embedded_objects { ... }``
        — are snake_case. We use that convention to disambiguate.
        """
        if pos >= len(self.tokens) or self.tokens[pos].type != TokenType.IDENT:
            return False
        ident = self.tokens[pos].value
        assert isinstance(ident, str)
        # Type names start with an uppercase letter.
        if not ident or not ident[0].isupper():
            return False
        # Find the next non-NEWLINE token after pos.
        q = pos + 1
        while q < len(self.tokens) and self.tokens[q].type == TokenType.NEWLINE:
            q += 1
        return q < len(self.tokens) and self.tokens[q].type == TokenType.LBRACE

    # ------------------------------------------------------------------ item

    def _parse_item(self) -> Item:
        type_tok = self._expect(TokenType.IDENT)
        item = Item(type_name=type_tok.value)  # type: ignore[arg-type]
        self._expect(TokenType.LBRACE)
        self._parse_item_body(item)
        return item

    def _parse_item_body(self, item: Item) -> None:
        """Parse an item body. Entries are either hash directives, sub-items,
        or attributes. ``name "..."`` is lifted into ``item.name``.
        """
        while self._peek().type != TokenType.RBRACE:
            tok = self._peek()
            if tok.type == TokenType.HASH_DIR:
                name, vals = self._parse_hash_directive()
                item.metadata[name] = vals if len(vals) != 1 else vals[0]
                continue
            if tok.type == TokenType.IDENT and self._looks_like_item(self._effective_pos()):
                # Sub-item directly inside item body — uncommon but legal.
                sub = self._parse_item()
                item.attributes.setdefault("_sub_items", []).append(sub)
                continue
            # Attribute.
            key, value = self._parse_attribute()
            if key == "name" and isinstance(value, str):
                item.name = value
                continue
            # Handle embedded_objects: re-interpret block contents as items.
            if key == "embedded_objects" and isinstance(value, AttributeBlock):
                item.attributes["embedded_objects"] = self._reinterpret_as_items(value)
                continue
            item.attributes[key] = value
        self._expect(TokenType.RBRACE)

    def _reinterpret_as_items(self, block: AttributeBlock) -> list[Item]:
        """Convert an AttributeBlock that was actually a list of items.

        When ``embedded_objects { ... }`` is encountered, we parsed its body
        the same way as any attribute block. Re-interpret each entry whose
        key is a known type-name-shape into an Item.
        """
        items: list[Item] = []
        for key, value in block.attributes.items():
            if isinstance(value, AttributeBlock):
                # Materialize the block as an item.
                items.append(self._attribute_block_to_item(key, value))
            else:
                # Should not happen for well-formed embedded_objects.
                pass
        return items

    @staticmethod
    def _attribute_block_to_item(type_name: str, block: AttributeBlock) -> Item:
        item = Item(type_name=type_name)
        for key, value in block.attributes.items():
            if key.startswith("#"):
                # Hash-prefixed keys are metadata that bubbled up during the
                # generic block parse; promote them to ``Item.metadata``.
                item.metadata[key[1:]] = value
                continue
            if key == "name" and isinstance(value, str):
                item.name = value
            elif key == "embedded_objects" and isinstance(value, AttributeBlock):
                item.attributes["embedded_objects"] = [
                    Parser._attribute_block_to_item(k, v)
                    for k, v in value.attributes.items()
                    if isinstance(v, AttributeBlock)
                ]
            else:
                item.attributes[key] = value
        return item

    # ------------------------------------------------------------------ attribute

    def _parse_attribute(self) -> tuple[str, Any]:
        key_tok = self._expect(TokenType.IDENT)
        key = key_tok.value
        assert isinstance(key, str)

        nxt = self._peek()
        if nxt.type == TokenType.LBRACE:
            self._consume()
            block = self._parse_block_as_attributes()
            return key, block

        # Scalar / list of values, terminated by end-of-line.
        values: list[Any] = []
        while not self._at_newline_or_end() and self._is_value_token(self._peek()):
            values.append(self._token_value(self._consume()))
        if not values:
            raise ParserError(
                f"Attribute {key!r} has no value at L{key_tok.line}:C{key_tok.column}"
            )
        if len(values) == 1:
            return key, values[0]
        return key, values

    def _parse_block_as_attributes(self) -> AttributeBlock:
        """Parse ``{ ... }`` as a flat attribute block (no item promotion).

        Used for compound attributes like ``color { value 1 1 1 texture "ibl_tx" }``
        and as the first pass over ``embedded_objects`` and ``#preferences``.

        Inside this block, ``IDENT {`` is *still* recognized as a nested block
        (compound attribute) — but each key keeps the first occurrence's value;
        on duplicate keys we collect into a list to preserve information.
        """
        block = AttributeBlock()
        while self._peek().type != TokenType.RBRACE:
            tok = self._peek()
            if tok.type == TokenType.HASH_DIR:
                name, vals = self._parse_hash_directive()
                # Store hash metadata under a synthetic prefix to avoid clashes.
                # Use list semantics for duplicates.
                hkey = f"#{name}"
                stored = block.attributes.get(hkey)
                payload = vals if len(vals) != 1 else vals[0]
                if stored is None:
                    block.attributes[hkey] = payload
                else:
                    if not isinstance(stored, list) or (vals and isinstance(stored, list) and stored and not isinstance(stored[0], (list, _Empty))):
                        # Different shape — collect.
                        block.attributes[hkey] = [stored, payload]
                    else:
                        block.attributes[hkey] = [stored, payload]
                continue
            if tok.type == TokenType.IDENT:
                # Either a nested block "key { ... }" or a flat attribute.
                # Look at the next non-NEWLINE token to disambiguate.
                lookahead = self._peek(1)
                if lookahead.type == TokenType.LBRACE:
                    key_tok = self._consume()
                    self._consume()  # {
                    inner = self._parse_block_as_attributes()
                    self._store(block.attributes, key_tok.value, inner)  # type: ignore[arg-type]
                    continue
                key, value = self._parse_attribute()
                self._store(block.attributes, key, value)
                continue
            raise ParserError(
                f"Unexpected token in block: {tok.type.name} ({tok.value!r}) "
                f"at L{tok.line}:C{tok.column}"
            )
        self._expect(TokenType.RBRACE)
        return block

    @staticmethod
    def _store(target: dict[str, Any], key: str, value: Any) -> None:
        """Insert into a dict while preserving duplicates as lists."""
        if key not in target:
            target[key] = value
            return
        existing = target[key]
        if isinstance(existing, list) and not isinstance(value, list):
            # Could be either a "list of values" or "list of duplicates" — we
            # disambiguate by wrapping when shapes diverge. For Clarisse files
            # in practice, duplicate keys are very rare outside UI state.
            target[key] = [existing, value]
        else:
            target[key] = [existing, value]

    def _parse_hash_directive(self) -> tuple[str, list[Any]]:
        """Parse a ``#name value*`` directive, terminated by end-of-line."""
        tok = self._expect(TokenType.HASH_DIR)
        name = tok.value
        assert isinstance(name, str)
        values: list[Any] = []
        while not self._at_newline_or_end() and self._is_value_token(self._peek()):
            values.append(self._token_value(self._consume()))
        return name, values


def parse(source: str) -> Project:
    """Parse a .project source string into a :class:`Project`."""
    tokens = tokenize(source)
    return Parser(tokens).parse()
