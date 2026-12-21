"""Atom is the mechanism: a text that a model reads is never a string in its code.

The words that a reviewer, an agent or the image model is given belong to the Factory (the SKILL.md of an instructional Skill, or a profile), and changing them is never a release of Atom.
This test reads the Python of Atom and of the Skills and fails when it finds a long instruction to a model written as a string. The prompts that were already there when the rule was
made are listed in KNOWN_DEBT with how many each file holds: a file may only hold fewer, and a new one is a failure."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("atom_media", "atom_skill", "atom_cli", "atom_capabilities", "factory_adapters", "factory_core")
MARKERS = re.compile(r"Answer ONLY|\bYou are (?:the|a|an|one|precise|strict)\b|Read the (?:image|two image|contact)|\bJSON object\b|[Pp]hotographic still|\bjudge (?:it|this|the)\b|Reply with only")
MINIMUM_WORDS = 14

# Prompts that were in the code before the rule: the older commands of the Atom CLI that ask the text model of the node. They move to the set of definitions when those commands are replaced by Skills.
KNOWN_DEBT: dict[str, int] = {
    "atom_media/storyboard.py": 2,  # the older command `atom skill scene-compose`, which asks the text model of the node for a storyboard; the Factory has the director (an agent Stage) for that
    "factory_core/executors/agent.py": 2,  # the frame that the Core gives an agent: the Stage contract (read these Skills, answer with outputs and verdicts); it is the mechanism of the specification, not the policy of a Factory
}


def prompts_in(path: Path) -> int:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    documentation: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
            documentation.add(id(node.body[0].value))
    found = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in documentation:
            if len(node.value.split()) >= MINIMUM_WORDS and MARKERS.search(node.value):
                found += 1
    return found


class AtomHoldsNoPromptsTests(unittest.TestCase):
    def files(self) -> list[Path]:
        found = [path for folder in FOLDERS for path in sorted((ROOT / folder).rglob("*.py")) if "__pycache__" not in path.parts]
        return found + sorted((ROOT / "definitions").rglob("run.py"))

    def test_a_text_that_a_model_reads_is_not_a_string_of_atom_or_of_a_skill(self) -> None:
        counts = {str(path.relative_to(ROOT)): prompts_in(path) for path in self.files()}
        offenders = {name: count for name, count in counts.items() if count > KNOWN_DEBT.get(name, 0)}
        self.assertEqual({}, offenders, "A prompt is a SKILL.md of the set of definitions or a key of a profile, never a string of Atom: docs/definitions-pattern.md")

    def test_the_debt_that_was_paid_is_taken_out_of_the_list(self) -> None:
        for name, count in KNOWN_DEBT.items():
            self.assertLessEqual(0, count)
            self.assertGreater(prompts_in(ROOT / name), 0, f"{name} holds no prompt any more: remove it from KNOWN_DEBT")


if __name__ == "__main__":
    unittest.main()
