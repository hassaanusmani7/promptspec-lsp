"""PromptSpec language server.

VS Code starts this Python process through stdio. This file only translates
between LSP objects and the simple functions in promptspec_core.py.
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

# Allow imports from the local server folder when this file is started directly.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pygls.server import LanguageServer
from lsprotocol.types import (
    TEXT_DOCUMENT_CODE_ACTION,
    TEXT_DOCUMENT_COMPLETION,
    TEXT_DOCUMENT_DID_CHANGE,
    TEXT_DOCUMENT_DID_OPEN,
    TEXT_DOCUMENT_DOCUMENT_SYMBOL,
    TEXT_DOCUMENT_FORMATTING,
    TEXT_DOCUMENT_HOVER,
    CodeAction,
    CodeActionKind,
    CompletionItem,
    CompletionItemKind,
    Diagnostic,
    DiagnosticSeverity,
    DocumentSymbol,
    Hover,
    MarkupContent,
    MarkupKind,
    Position,
    Range,
    SymbolKind,
    TextEdit,
    WorkspaceEdit,
)

from promptspec_core import (
    DiagnosticInfo,
    SymbolInfo,
    analyze,
    apply_missing_section_fix,
    completion_items,
    format_document,
    generate_from_text,
    hover_text,
)


class PromptSpecLanguageServer(LanguageServer):
    def __init__(self) -> None:
        super().__init__("promptspec-lsp", "0.1.0")


server = PromptSpecLanguageServer()


def _range(line: int, start: int, end: int) -> Range:
    """Create an LSP source range."""
    return Range(
        start=Position(line=line, character=start),
        end=Position(line=line, character=max(end, start + 1)),
    )


def _document_text(uri: str) -> str:
    """Read the latest in-memory text that VS Code sent to the server."""
    return server.workspace.get_text_document(uri).source


def _lsp_diagnostic(item: DiagnosticInfo) -> Diagnostic:
    severity = {
        "warning": DiagnosticSeverity.Warning,
        "information": DiagnosticSeverity.Information,
    }.get(item.severity, DiagnosticSeverity.Error)

    return Diagnostic(
        range=_range(item.line, item.start, item.end),
        message=item.message,
        severity=severity,
        source="PromptSpec",
        code=item.code,
    )


def _symbol_kind(kind: str) -> SymbolKind:
    return {
        "prompt": SymbolKind.Module,
        "section": SymbolKind.Property,
        "input": SymbolKind.Variable,
    }.get(kind, SymbolKind.String)


def _lsp_symbol(item: SymbolInfo) -> DocumentSymbol:
    item_range = _range(item.line, item.start, item.end)
    return DocumentSymbol(
        name=item.name,
        kind=_symbol_kind(item.kind),
        range=item_range,
        selection_range=item_range,
        children=[_lsp_symbol(child) for child in item.children],
    )


def _publish_diagnostics(uri: str) -> None:
    result = analyze(_document_text(uri))
    server.publish_diagnostics(
        uri,
        [_lsp_diagnostic(item) for item in result.diagnostics],
    )


# Recheck the document whenever it is opened or changed.
@server.feature(TEXT_DOCUMENT_DID_OPEN)
def did_open(_server: PromptSpecLanguageServer, params: Any) -> None:
    _publish_diagnostics(params.text_document.uri)


@server.feature(TEXT_DOCUMENT_DID_CHANGE)
def did_change(_server: PromptSpecLanguageServer, params: Any) -> None:
    _publish_diagnostics(params.text_document.uri)


@server.feature(TEXT_DOCUMENT_DOCUMENT_SYMBOL)
def document_symbols(_server: PromptSpecLanguageServer, params: Any):
    result = analyze(_document_text(params.text_document.uri))
    return [_lsp_symbol(item) for item in result.symbols]


@server.feature(TEXT_DOCUMENT_COMPLETION)
def completions(_server: PromptSpecLanguageServer, params: Any):
    suggestions = completion_items(
        _document_text(params.text_document.uri),
        params.position.line,
        params.position.character,
    )
    kinds = {
        "keyword": CompletionItemKind.Keyword,
        "variable": CompletionItemKind.Variable,
        "value": CompletionItemKind.Value,
    }
    return [
        CompletionItem(
            label=item["label"],
            kind=kinds.get(item.get("kind"), CompletionItemKind.Text),
            detail=item.get("detail"),
        )
        for item in suggestions
    ]


@server.feature(TEXT_DOCUMENT_HOVER)
def hover(_server: PromptSpecLanguageServer, params: Any):
    help_text = hover_text(
        _document_text(params.text_document.uri),
        params.position.line,
        params.position.character,
    )
    if help_text is None:
        return None
    return Hover(
        contents=MarkupContent(kind=MarkupKind.Markdown, value=help_text)
    )


@server.feature(TEXT_DOCUMENT_FORMATTING)
def formatting(_server: PromptSpecLanguageServer, params: Any):
    source = _document_text(params.text_document.uri)
    formatted = format_document(source)

    # Replace the complete document with the canonical layout.
    return [
        TextEdit(
            range=Range(
                start=Position(line=0, character=0),
                end=Position(line=len(source.splitlines()), character=0),
            ),
            new_text=formatted,
        )
    ]


@server.feature(TEXT_DOCUMENT_CODE_ACTION)
def code_actions(_server: PromptSpecLanguageServer, params: Any):
    uri = params.text_document.uri
    source = _document_text(uri)
    result = analyze(source)

    # Only offer this fix when the prompt block has a clear closing brace.
    if result.model.end_line is None:
        return []

    fixed_source = apply_missing_section_fix(source, result)
    if fixed_source == source:
        return []

    # Replace the document with the same source plus the missing sections.
    edit = TextEdit(
        range=Range(
            start=Position(line=0, character=0),
            end=Position(line=len(source.splitlines()), character=0),
        ),
        new_text=fixed_source,
    )
    return [
        CodeAction(
            title="Insert missing PromptSpec sections",
            kind=CodeActionKind.QuickFix,
            edit=WorkspaceEdit(changes={uri: [edit]}),
        )
    ]


def _request_value(params: Any, name: str) -> Any:
    """Read one value from custom request parameters."""
    if isinstance(params, dict):
        return params.get(name)
    value = getattr(params, name, None)
    if value is not None:
        return value
    try:
        return params[name]
    except (KeyError, TypeError):
        return None


@server.feature("promptspec/generate")
def generate(_server: PromptSpecLanguageServer, params: Any):
    text = _request_value(params, "text")
    uri = _request_value(params, "uri")

    if not text and uri:
        text = _document_text(uri)

    output, diagnostics = generate_from_text(text or "")
    return {
        "output": output,
        "diagnostics": [item.message for item in diagnostics],
    }


if __name__ == "__main__":
    server.start_io()
