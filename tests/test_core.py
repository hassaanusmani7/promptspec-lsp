from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

from promptspec_core import (
    analyze,
    apply_missing_section_fix,
    completion_items,
    format_document,
    generate_from_text,
    hover_text,
    missing_section_lines,
)


class PromptSpecCoreTests(unittest.TestCase):
    def read_example(self, name: str) -> str:
        return (ROOT / "examples" / name).read_text(encoding="utf-8")

    def test_good_file_has_no_diagnostics(self):
        result = analyze(self.read_example("research_summary.promptx"))
        self.assertEqual(result.model.name, "ResearchSummary")
        self.assertEqual(result.model.output, "markdown")
        self.assertEqual(result.diagnostics, [])

    def test_broken_file_reports_expected_problems(self):
        result = analyze(self.read_example("broken.promptx"))
        codes = [item.code for item in result.diagnostics]
        self.assertEqual(codes.count("unresolved-placeholder"), 2)
        self.assertIn("missing-role", codes)
        self.assertIn("duplicate-input", codes)
        self.assertIn("bad-output-format", codes)

    def test_missing_required_sections_are_reported(self):
        result = analyze("prompt X {\n}\n")
        codes = {item.code for item in result.diagnostics}
        self.assertEqual(codes, {"missing-role", "missing-task", "missing-output"})

    def test_comment_placeholder_is_ignored(self):
        source = (
            'prompt X {\n'
            '  // {{not_an_input}} is only mentioned in a comment\n'
            '  role "R"\n'
            '  task "T"\n'
            '  output text\n'
            '}\n'
        )
        codes = {item.code for item in analyze(source).diagnostics}
        self.assertNotIn("unresolved-placeholder", codes)

    def test_keyword_completion_lists_only_useful_constructs(self):
        items = completion_items("", 0, 0)
        self.assertEqual(
            [item["label"] for item in items],
            ["role", "task", "input", "constraint", "output"],
        )

    def test_placeholder_completion_uses_declared_inputs(self):
        source = self.read_example("research_summary.promptx") + "{{"
        line = len(source.splitlines()) - 1
        items = completion_items(source, line, 2)
        self.assertEqual([item["label"] for item in items], ["title", "abstract"])

    def test_output_completion_lists_supported_formats(self):
        items = completion_items("output ", 0, 7)
        self.assertEqual([item["label"] for item in items], ["json", "markdown", "text", "xml"])

    def test_hover_resolves_placeholder(self):
        source = self.read_example("research_summary.promptx")
        text = hover_text(source, 2, 22)
        self.assertIsNotNone(text)
        self.assertIn("Title of the paper", text or "")

    def test_document_symbols_show_prompt_structure(self):
        result = analyze(self.read_example("research_summary.promptx"))
        self.assertEqual(len(result.symbols), 1)
        child_names = [item.name for item in result.symbols[0].children]
        self.assertEqual(
            child_names,
            [
                "role",
                "task",
                "input title",
                "input abstract",
                "constraint",
                "constraint",
                "constraint",
                "output",
            ],
        )

    def test_generation_contains_only_main_sections(self):
        output, diagnostics = generate_from_text(self.read_example("research_summary.promptx"))
        self.assertEqual(diagnostics, [])
        self.assertIn("Role:", output)
        self.assertIn("Task:", output)
        self.assertIn("Inputs:", output)
        self.assertIn("Constraints:", output)
        self.assertIn("Output format:", output)
        self.assertNotIn("Examples:", output)
        self.assertIn("{{title}}", output)
        self.assertNotIn("{{abstract}}", output)
        self.assertEqual(output.count("Abstract of the paper"), 1)

    def test_formatting_is_idempotent(self):
        source = 'prompt X {\nrole "R"\ntask "T"\noutput markdown\n}\n'
        formatted_once = format_document(source)
        formatted_twice = format_document(formatted_once)
        self.assertEqual(formatted_once, formatted_twice)
        self.assertIn('  role "R"', formatted_once)

    def test_formatting_preserves_structurally_invalid_source(self):
        source = (
            'prompt X {\n'
            '  role "R"\n'
            '  task "T"\n'
            '  something unknown\n'
            '  output text\n'
            '}\n'
        )
        self.assertEqual(format_document(source), source)

    def test_quick_fix_defaults_do_not_create_placeholders(self):
        result = analyze("prompt X {\n}\n")
        lines = missing_section_lines(result)
        self.assertEqual(len(lines), 3)
        self.assertNotIn("{{", "".join(lines))

    def test_quick_fix_uses_natural_section_order(self):
        source = (
            'prompt X {\n'
            '  input title: "Paper title"\n'
            '}\n'
        )
        result = analyze(source)
        fixed = apply_missing_section_fix(source, result)
        self.assertEqual(
            fixed,
            'prompt X {\n'
            '  role "You are a helpful assistant."\n'
            '  task "Describe the provided content clearly."\n'
            '  input title: "Paper title"\n'
            '  output markdown\n'
            '}\n',
        )


if __name__ == "__main__":
    unittest.main()
