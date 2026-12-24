"""#828: integridade de src/res/values-pt-rBR/strings.xml contra values/.

Somente leitura. Verifica que a tradução PT-BR das strings da interface
Android usa apenas chaves existentes, preserva os placeholders de formato,
não deixa apóstrofo sem escape (o aapt2 recusa) e não repete o inglês.
Não prova legibilidade em aparelho; isso fica para a verificação da #828.
"""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

RES = Path(__file__).resolve().parents[2] / "src/res"
FORMAT = re.compile(r"%(?:\d+\$)?[sdf]")


def load(folder):
    root = ET.parse(RES / folder / "strings.xml").getroot()
    out = {}
    for node in root.findall("string"):
        name = node.get("name")
        if name in out:
            raise AssertionError(f"{folder}: chave duplicada {name}")
        out[name] = node.text or ""
    return out


def raw_values(folder):
    text = (RES / folder / "strings.xml").read_text(encoding="utf-8")
    return re.findall(r'<string name="[^"]+">(.*?)</string>', text, re.S)


class AndroidStringsPtBr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load("values")
        cls.ptbr = load("values-pt-rBR")

    def test_only_known_keys(self):
        self.assertEqual(set(self.ptbr) - set(self.base), set())

    def test_every_translatable_key_is_present(self):
        untranslated = {"app_name", "app_btn_ok", "kilobytes_per_second"}
        self.assertEqual(set(self.base) - set(self.ptbr), untranslated)

    def test_format_placeholders_preserved(self):
        for key, value in self.ptbr.items():
            with self.subTest(key=key):
                self.assertEqual(sorted(FORMAT.findall(value)),
                                 sorted(FORMAT.findall(self.base[key])))

    def test_no_unescaped_apostrophe(self):
        for value in raw_values("values-pt-rBR"):
            quoted = value.startswith('"') and value.endswith('"')
            if not quoted:
                self.assertNotRegex(value, r"(?<!\\)'", value)

    def test_not_identical_to_english(self):
        for key, value in self.ptbr.items():
            with self.subTest(key=key):
                self.assertNotEqual(value, self.base[key])

    def test_line_breaks_preserved(self):
        for key, value in self.ptbr.items():
            with self.subTest(key=key):
                self.assertEqual(value.count("\n"), self.base[key].count("\n"))


if __name__ == "__main__":
    unittest.main()
