# PromptSpec LSP

PromptSpec is a small DSL for writing prompts in a structured way. A `.promptx` file separates the main parts of a prompt instead of writing everything as one long text.

The language only has the constructs that are useful for this project:

- `role` says who the assistant should be.
- `task` says what the assistant should do.
- `input` declares values that the prompt needs.
- `constraint` adds rules the answer should follow.
- `output` chooses the expected output format.

Example:

```promptx
prompt ResearchSummary {
  role "You are an academic assistant."
  task "Summarise {{title}} based on the provided abstract."
  input title: "Title of the paper"
  input abstract: "Abstract of the paper"
  constraint "Do not invent facts beyond the provided abstract."
  output markdown
}
```

The title is used as a placeholder because it is short. The abstract is still declared as an input, but it is not repeated inside the task, because an abstract can be long.

This project generates structured prompt text. It does not call an LLM.

## Why editor support is useful

PromptSpec has a small syntax, but it still has relationships that can go wrong. For example, if the task uses `{{title}}`, then an input called `title` should exist. This makes LSP support useful.

| User problem | Editor support |
|---|---|
| A required section is missing | Diagnostic and quick fix |
| A placeholder has no matching input | Diagnostic |
| The same input is declared twice | Diagnostic |
| The user forgets a keyword or input name | Completion |
| A language element is unclear | Hover information |
| The file becomes longer | Document outline |
| Indentation is inconsistent | Format Document |
| The user wants to inspect the final prompt | Generate Prompt Preview |

## Implemented features

- document synchronization for `.promptx` files;
- diagnostics for missing sections, duplicate inputs, unresolved placeholders, unsupported output formats, and unknown constructs;
- completion for PromptSpec keywords, output formats, and declared inputs;
- hover information for keywords, inputs, and placeholders;
- document symbols / outline;
- formatting into one consistent layout;
- a simple quick fix for missing required sections;
- `PromptSpec: Generate Prompt Preview`.

Every feature is connected to a normal editing task for a PromptSpec user.

## Architecture

```text
.promptx file in VS Code
        |
        v
TypeScript VS Code client
        |
        | LSP messages over stdio
        v
Python language server using pygls
        |
        v
PromptSpec parser, checks, formatting, and generation
```

The client starts the Python server and registers the preview command. Most of the actual language logic is in `server/promptspec_core.py`, so it can be tested without opening VS Code.

## Project structure

```text
promptspec-lsp/
  .vscode/
    launch.json
    tasks.json
  examples/
    research_summary.promptx
    broken.promptx
  server/
    promptspec_core.py
    server.py
  src/
    extension.ts
  tests/
    test_core.py
  package.json
  requirements.txt
```

## Setup

Run these commands from the project folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install
```

## Run the checks

In VS Code, open **Terminal -> Run Task** and choose:

```text
PromptSpec: Run all checks
```

This compiles the TypeScript client and runs the Python tests.

The same checks can also be run directly:

```bash
npm run compile
python3 -m unittest discover -s tests -v
```

## Run the extension

1. Open the project folder in VS Code.
2. Press `F5` or `fn + F5` on a MacBook.
3. A new Extension Development Host window opens.
4. Open `examples/research_summary.promptx` or `examples/broken.promptx`.

## Example files

`research_summary.promptx` is the valid example. It can be used to show completion, hover, outline, formatting, and prompt preview.

`broken.promptx` contains intentional mistakes. It can be used to show diagnostics and the quick fix.

## Limits

- The parser is line-based and supports one prompt block per file.
- The quick fix only handles missing required sections.
- Structurally broken files are not reformatted, so unknown text is not removed by accident.
- Prompt Preview generates text only; it does not run the prompt.
