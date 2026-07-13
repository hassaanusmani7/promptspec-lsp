"""Core logic for the PromptSpec language.

This file is intentionally separate from VS Code and pygls. The language server
uses these functions, and the tests use the same functions directly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

OUTPUT_FORMATS = {"markdown", "json", "text", "xml"}
KEYWORDS = ["role", "task", "input", "constraint", "output"]

PROMPT_RE = re.compile(r"^\s*prompt\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\{\s*$")
ROLE_RE = re.compile(r'^\s*role\s+"(?P<text>.*)"\s*$')
TASK_RE = re.compile(r'^\s*task\s+"(?P<text>.*)"\s*$')
INPUT_RE = re.compile(
    r'^\s*input\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)'
    r'(\s*:\s*"(?P<description>.*)")?\s*$'
)
CONSTRAINT_RE = re.compile(r'^\s*constraint\s+"(?P<text>.*)"\s*$')
OUTPUT_RE = re.compile(r"^\s*output\s+(?P<format>[A-Za-z_][A-Za-z0-9_]*)\s*$")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")

# The formatter rewrites only files whose structure was understood safely.
STRUCTURAL_ERROR_CODES = {
    "empty-document",
    "missing-prompt",
    "unknown-construct",
    "unclosed-prompt",
}


@dataclass
class DiagnosticInfo:
    message: str
    line: int
    start: int = 0
    end: int = 1
    severity: str = "error"
    code: str | None = None


@dataclass
class SymbolInfo:
    name: str
    kind: str
    line: int
    start: int = 0
    end: int = 1
    children: list["SymbolInfo"] = field(default_factory=list)


@dataclass
class PromptInput:
    name: str
    description: str = ""
    line: int = 0


@dataclass
class PromptModel:
    name: str = ""
    prompt_line: int = 0
    role: str | None = None
    task: str | None = None
    inputs: list[PromptInput] = field(default_factory=list)
    constraints: list[tuple[str, int]] = field(default_factory=list)
    output: str | None = None
    end_line: int | None = None

    @property
    def input_names(self) -> set[str]:
        return {item.name for item in self.inputs}

    def input_description(self, name: str) -> str:
        for item in self.inputs:
            if item.name == name:
                return item.description
        return ""


@dataclass
class AnalysisResult:
    model: PromptModel
    diagnostics: list[DiagnosticInfo]
    symbols: list[SymbolInfo]


def _line_range(line_text: str) -> tuple[int, int]:
    """Return a useful underline range for one line."""
    start = len(line_text) - len(line_text.lstrip())
    end = max(start + 1, len(line_text.rstrip()))
    return start, end


def analyze(text: str) -> AnalysisResult:
    """Parse a PromptSpec file and return the model, problems and outline."""
    lines = text.splitlines()
    model = PromptModel()
    diagnostics: list[DiagnosticInfo] = []
    child_symbols: list[SymbolInfo] = []

    if not lines:
        diagnostics.append(DiagnosticInfo("Empty PromptSpec document.", 0, code="empty-document"))
        return AnalysisResult(model, diagnostics, [])

    in_prompt = False
    saw_prompt = False
    declared_inputs: set[str] = set()

    # Placeholders are checked only in text-bearing sections, not comments.
    placeholder_lines: list[tuple[int, str]] = []

    for line_number, line in enumerate(lines):
        stripped = line.strip()

        if not stripped or stripped.startswith("//"):
            continue

        if not in_prompt:
            prompt_match = PROMPT_RE.match(line)
            if prompt_match and not saw_prompt:
                saw_prompt = True
                in_prompt = True
                model.name = prompt_match.group("name")
                model.prompt_line = line_number
                continue

            start, end = _line_range(line)
            diagnostics.append(
                DiagnosticInfo(
                    "PromptSpec document must start with: prompt Name {",
                    line_number,
                    start,
                    end,
                    code="missing-prompt",
                )
            )
            continue

        if stripped == "}":
            model.end_line = line_number
            in_prompt = False
            continue

        role_match = ROLE_RE.match(line)
        if role_match:
            if model.role is not None:
                diagnostics.append(DiagnosticInfo("Duplicate role section.", line_number, 0, len(line), code="duplicate-role"))
            model.role = role_match.group("text")
            child_symbols.append(SymbolInfo("role", "section", line_number, 0, len(line)))
            placeholder_lines.append((line_number, line))
            continue

        task_match = TASK_RE.match(line)
        if task_match:
            if model.task is not None:
                diagnostics.append(DiagnosticInfo("Duplicate task section.", line_number, 0, len(line), code="duplicate-task"))
            model.task = task_match.group("text")
            child_symbols.append(SymbolInfo("task", "section", line_number, 0, len(line)))
            placeholder_lines.append((line_number, line))
            continue

        input_match = INPUT_RE.match(line)
        if input_match:
            name = input_match.group("name")
            description = input_match.group("description") or ""
            if name in declared_inputs:
                diagnostics.append(DiagnosticInfo(f"Duplicate input '{name}'.", line_number, 0, len(line), code="duplicate-input"))
            declared_inputs.add(name)
            model.inputs.append(PromptInput(name, description, line_number))
            child_symbols.append(SymbolInfo(f"input {name}", "input", line_number, 0, len(line)))
            continue

        constraint_match = CONSTRAINT_RE.match(line)
        if constraint_match:
            value = constraint_match.group("text")
            model.constraints.append((value, line_number))
            child_symbols.append(SymbolInfo("constraint", "section", line_number, 0, len(line)))
            placeholder_lines.append((line_number, line))
            continue

        output_match = OUTPUT_RE.match(line)
        if output_match:
            output_format = output_match.group("format")
            model.output = output_format
            child_symbols.append(SymbolInfo("output", "section", line_number, 0, len(line)))

            if output_format not in OUTPUT_FORMATS:
                start = max(0, line.find(output_format))
                diagnostics.append(
                    DiagnosticInfo(
                        f"Unknown output format '{output_format}'. Expected one of: {', '.join(sorted(OUTPUT_FORMATS))}.",
                        line_number,
                        start,
                        start + len(output_format),
                        code="bad-output-format",
                    )
                )
            continue

        start, end = _line_range(line)
        diagnostics.append(
            DiagnosticInfo(
                "Unknown PromptSpec construct. Expected role, task, input, constraint, output, or }.",
                line_number,
                start,
                end,
                code="unknown-construct",
            )
        )

    if saw_prompt and model.end_line is None:
        last_line = max(0, len(lines) - 1)
        diagnostics.append(
            DiagnosticInfo(
                "Prompt block is missing a closing }.",
                last_line,
                0,
                max(1, len(lines[last_line])),
                code="unclosed-prompt",
            )
        )

    if saw_prompt:
        insert_line = model.end_line if model.end_line is not None else len(lines) - 1

        if model.role is None:
            diagnostics.append(DiagnosticInfo("Missing required role section.", insert_line, code="missing-role"))
        if model.task is None:
            diagnostics.append(DiagnosticInfo("Missing required task section.", insert_line, code="missing-task"))
        if model.output is None:
            diagnostics.append(DiagnosticInfo("Missing required output section.", insert_line, code="missing-output"))

        # Every {{name}} reference must match an input declaration.
        for line_number, line in placeholder_lines:
            for match in PLACEHOLDER_RE.finditer(line):
                name = match.group(1)
                if name not in model.input_names:
                    diagnostics.append(
                        DiagnosticInfo(
                            f"Unresolved placeholder '{{{{{name}}}}}'. Declare it with: input {name}: \"...\"",
                            line_number,
                            match.start(),
                            match.end(),
                            code="unresolved-placeholder",
                        )
                    )

    symbols: list[SymbolInfo] = []
    if model.name:
        symbols.append(
            SymbolInfo(
                f"prompt {model.name}",
                "prompt",
                model.prompt_line,
                0,
                len(lines[model.prompt_line]),
                child_symbols,
            )
        )

    return AnalysisResult(model, diagnostics, symbols)


def generate_prompt(model: PromptModel) -> str:
    """Translate the parsed PromptSpec model into final prompt text."""
    sections: list[str] = []

    if model.role:
        sections.append(f"Role:\n{model.role}")
    if model.task:
        sections.append(f"Task:\n{model.task}")
    if model.inputs:
        input_lines = [f"- {item.name}: {item.description or '<provide value>'}" for item in model.inputs]
        sections.append("Inputs:\n" + "\n".join(input_lines))
    if model.constraints:
        constraint_lines = [f"- {value}" for value, _ in model.constraints]
        sections.append("Constraints:\n" + "\n".join(constraint_lines))
    if model.output:
        sections.append(f"Output format:\n{model.output}")

    return "\n\n".join(sections).strip() + "\n"


def generate_from_text(text: str) -> tuple[str, list[DiagnosticInfo]]:
    """Return a best-effort preview plus any diagnostics."""
    result = analyze(text)
    return generate_prompt(result.model), result.diagnostics


def format_document(text: str) -> str:
    """Format a valid PromptSpec file, but leave structurally broken files unchanged."""
    result = analyze(text)

    if not result.model.name:
        return text
    if any(diag.code in STRUCTURAL_ERROR_CODES for diag in result.diagnostics):
        return text

    model = result.model
    lines = [f"prompt {model.name} {{"]

    if model.role is not None:
        lines.append(f'  role "{model.role}"')
    if model.task is not None:
        lines.append(f'  task "{model.task}"')
    for item in model.inputs:
        if item.description:
            lines.append(f'  input {item.name}: "{item.description}"')
        else:
            lines.append(f"  input {item.name}")
    for value, _ in model.constraints:
        lines.append(f'  constraint "{value}"')
    if model.output is not None:
        lines.append(f"  output {model.output}")

    lines.append("}")
    return "\n".join(lines) + "\n"


def word_at_position(text: str, line: int, character: int) -> str:
    """Return the keyword, input name or placeholder under the cursor."""
    lines = text.splitlines()
    if line < 0 or line >= len(lines):
        return ""

    line_text = lines[line]
    character = max(0, min(character, len(line_text)))

    for match in PLACEHOLDER_RE.finditer(line_text):
        if match.start() <= character <= match.end():
            return f"{{{{{match.group(1)}}}}}"

    left = character
    while left > 0 and re.match(r"[A-Za-z0-9_]", line_text[left - 1]):
        left -= 1

    right = character
    while right < len(line_text) and re.match(r"[A-Za-z0-9_]", line_text[right]):
        right += 1

    return line_text[left:right]


def hover_text(text: str, line: int, character: int) -> str | None:
    """Return a short explanation for the item under the cursor."""
    result = analyze(text)
    word = word_at_position(text, line, character)

    keyword_help = {
        "prompt": "Defines one PromptSpec prompt block.",
        "role": "Defines the assistant behaviour or identity.",
        "task": "Defines the main instruction to perform.",
        "input": "Declares a named input that can be used as a placeholder.",
        "constraint": "Defines a rule for the generated answer.",
        "output": "Chooses markdown, json, text, or xml as the output format.",
    }

    if word in keyword_help:
        return keyword_help[word]

    if word.startswith("{{") and word.endswith("}}"):
        name = word[2:-2].strip()
        if name in result.model.input_names:
            description = result.model.input_description(name)
            return f"Placeholder `{name}` resolves to an input declaration. {description}".strip()
        return f'Unresolved placeholder `{name}`. Declare it with `input {name}: "..."`.'

    if word in result.model.input_names:
        description = result.model.input_description(word)
        return f"Input `{word}`. {description}".strip()

    return None


def completion_items(text: str, line: int, character: int) -> list[dict[str, Any]]:
    """Return completion suggestions for the current cursor position."""
    result = analyze(text)
    lines = text.splitlines()
    current_line = lines[line] if 0 <= line < len(lines) else ""
    before_cursor = current_line[:character]

    # Inside an unfinished {{ ... placeholder, suggest declared inputs.
    open_placeholder = before_cursor.rfind("{{")
    if open_placeholder >= 0 and "}}" not in before_cursor[open_placeholder:]:
        return [
            {"label": item.name, "kind": "variable", "detail": item.description}
            for item in result.model.inputs
        ]

    # After output, suggest the allowed output formats.
    if before_cursor.strip().startswith("output"):
        return [
            {"label": output_format, "kind": "value", "detail": "PromptSpec output format"}
            for output_format in sorted(OUTPUT_FORMATS)
        ]

    keyword_details = {
        "role": 'role "You are a helpful assistant."',
        "task": 'task "Describe the provided content clearly."',
        "input": 'input title: "Paper title"',
        "constraint": 'constraint "Do not invent facts."',
        "output": "output markdown",
    }
    return [
        {"label": keyword, "kind": "keyword", "detail": keyword_details[keyword]}
        for keyword in KEYWORDS
    ]


def missing_section_lines(result: AnalysisResult) -> list[str]:
    """Return safe default lines for the quick fix."""
    codes = {diagnostic.code for diagnostic in result.diagnostics}
    lines: list[str] = []

    if "missing-role" in codes:
        lines.append('  role "You are a helpful assistant."\n')
    if "missing-task" in codes:
        lines.append('  task "Describe the provided content clearly."\n')
    if "missing-output" in codes:
        lines.append("  output markdown\n")

    return lines


def apply_missing_section_fix(text: str, result: AnalysisResult) -> str:
    """Insert missing required sections in a natural PromptSpec order."""
    if result.model.end_line is None or not result.model.name:
        return text

    lines = text.splitlines()
    codes = {diagnostic.code for diagnostic in result.diagnostics}
    inserted = 0

    if "missing-role" in codes:
        lines.insert(result.model.prompt_line + 1, '  role "You are a helpful assistant."')
        inserted += 1

    if "missing-task" in codes:
        closing_index = result.model.end_line + inserted
        role_index = next(
            (index for index in range(result.model.prompt_line + 1, closing_index) if ROLE_RE.match(lines[index])),
            result.model.prompt_line,
        )
        lines.insert(role_index + 1, '  task "Describe the provided content clearly."')
        inserted += 1

    if "missing-output" in codes:
        closing_index = result.model.end_line + inserted
        lines.insert(closing_index, "  output markdown")

    fixed = "\n".join(lines)
    return fixed + ("\n" if text.endswith("\n") else "")
