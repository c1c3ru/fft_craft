"""Cidades, taverna e crônica em PT-BR no OBB: rumores, tarefas, menus do mapa."""
from pathlib import Path
import re
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "translation/tools"))
import build_help_blocks as blocks
import build_system_messages as system
import fix_opening_messages as opening
import patch_tutorial
import patch_world_menus as menus
from fft_text import decode_bytes, encode_string

ELF = blocks.ELF.read_bytes()
RUMORS, ERRANDS = patch_tutorial.load("tavern.json")


def widths(text):
    return blocks.line_widths(ELF, encode_string(re.sub(r"\{0x[^}]*\}", "", text), 0xFE))


class Tavern(unittest.TestCase):
    def test_rumors_start_each_section_on_a_page_of_eight_lines(self):
        for _, text in RUMORS["lines"]:
            lines = text.split("{br}")
            self.assertLessEqual(max(widths(text)), 216)
            blank = [i for i, line in enumerate(lines) if not line]
            for i in blank:  # linhas vazias só completam a página
                self.assertTrue(all(j in blank for j in range(i, i // 8 * 8 + 8)))
            self.assertTrue(lines[-1])

    def test_errands_keep_seven_lines(self):
        for english, text in ERRANDS["lines"]:
            self.assertLessEqual(max(widths(text)), 216)
            self.assertEqual(text.count("{br}"), english.count("{br}"))

    def test_portrait_and_value_codes_are_kept(self):
        for english, text in RUMORS["lines"] + ERRANDS["lines"] + menus.load():
            codes = [sorted(re.findall(r"\{(?!br|SP2)[^}]*\}", t)) for t in (english, text)]
            self.assertEqual(*codes)


class Chronicle(unittest.TestCase):
    """Lugares, tesouros, acontecimentos e relatórios das tarefas."""
    BLOCKS = patch_tutorial.load("chronicle.json")

    def test_pages_keep_the_original_layout(self):
        picture = "{SP2}" * 12  # espaço da figura, ao lado das primeiras linhas
        for block in self.BLOCKS:
            for english, text in block["lines"]:
                before, after = english.split("{br}"), text.split("{br}")
                self.assertLessEqual(len(after), 8, text)
                self.assertLessEqual(max(widths(text)), 216, text)
                # Ao lado da figura o texto é estreito: até 102 pontos em inglês.
                beside = sum(line.startswith(picture) for line in before)
                for line in after[:beside]:
                    self.assertTrue(line.startswith(picture) or line.startswith("{SP2}"), text)
                for line in after:
                    if line.startswith(picture):
                        self.assertLessEqual(max(widths(line[len(picture):])), 102, text)
                for code in ("{E4}", "{EB}", "{font:08}", "{font:00}"):
                    self.assertEqual(text.count(code), english.count(code), text)

    @unittest.skipUnless(opening.fat.OBB.stat().st_size == opening.fat.SIZE, "sem o OBB (Git LFS)")
    def test_blocks_fit_in_the_game_file(self):
        with opening.fat.OBB.open("rb") as source:
            for block in self.BLOCKS:
                source.seek(block["offset"])
                data = source.read(patch_tutorial.ROOM)
                new = patch_tutorial.patch(data, block["lines"])
                self.assertFalse(any(data[len(new):]))  # nada depois do texto
                self.assertEqual([decode_bytes(raw) for raw in patch_tutorial.messages(new[15:].rstrip(b"\0"))],
                                 [decode_bytes(encode_string(text, 0xFE)[:-1]) for _, text in block["lines"]])


class Personae(unittest.TestCase):
    """Biografias, Escrituras de Germonique e frases da volta das tarefas."""
    *PEOPLE, SCRIPTURES = patch_tutorial.load("personae.json")
    NAME = "n" * 18  # folga para o nome que o jogador escolhe

    def test_biographies_keep_the_original_layout(self):
        for block in self.PEOPLE:
            for english, text in block["lines"]:
                if english == text:
                    continue  # vazias e a marca japonesa sem uso
                before, after = english.split("{br}"), text.split("{br}")
                # A tela mostra páginas de 8 linhas: nenhuma página a mais que o original.
                self.assertLessEqual(-(-len(after) // 8), -(-len(before) // 8), text)
                self.assertLessEqual(max(widths(text.replace("{Ramza}", self.NAME))), 220, text)
                if "{SP2}" * 4 in before[0]:  # as três primeiras ficam ao lado do retrato
                    for line in after[:3]:
                        self.assertIn("{SP2}" * 4, line, text)
                self.assertEqual(re.findall(r"\{(?:0x|E4|font)[^}]*\}", text),
                                 re.findall(r"\{(?:0x|E4|font)[^}]*\}", english))

    def test_scriptures_keep_pages_and_pauses(self):
        for english, text in self.SCRIPTURES["lines"]:
            self.assertLessEqual(len(text.split("{br}")), 10, text)
            self.assertLessEqual(max(widths(text.replace("{waitpress}", ""))), 188, text)
            for code in ("{waitpress}", "{0xF55E}", "{0xF649}"):
                self.assertEqual(text.count(code), english.count(code), text)

    def test_errand_phrases_fit_the_balloon(self):
        head = "{font:08}{EB}{br}{font:00}"
        for english, text in patch_tutorial.load_phrases()[1].items():
            if english:
                self.assertTrue(text.startswith(head) and text != english, text)
                self.assertEqual(text.count("{EB}"), english.count("{EB}"), text)
                self.assertLessEqual(len(text.split("{br}")), 3, text)
                self.assertLessEqual(max(widths(text)), 180, text)

    @unittest.skipUnless(opening.fat.OBB.stat().st_size == opening.fat.SIZE, "sem o OBB (Git LFS)")
    def test_blocks_fit_in_the_game_file(self):
        offsets, table = patch_tutorial.load_phrases()
        self.assertEqual(len(offsets), 96)
        jobs = [(block["offset"], block["lines"]) for block in self.PEOPLE + [self.SCRIPTURES]]
        used = set()
        with opening.fat.OBB.open("rb") as source:
            for offset, lines in jobs + [(offset, None) for offset in offsets]:
                source.seek(offset)
                data = source.read(patch_tutorial.ROOM)
                if lines is None:
                    lines = patch_tutorial.phrase_lines(data, table)
                    used.update(english for english, _ in lines)
                new = patch_tutorial.patch(data, lines)
                self.assertTrue(new[15:].startswith(b"".join(encode_string(text, 0xFE) for _, text in lines)))
                self.assertFalse(any(data[len(new):len(new) + 32]))
        self.assertEqual(used, set(table))  # nenhuma tradução sobrando

    def test_phrase_without_translation_is_refused(self):
        data = bytes(15) + encode_string("New phrase.", 0xFE) + bytes(32)
        with self.assertRaisesRegex(ValueError, "sem tradução"):
            patch_tutorial.phrase_lines(data, {})


class Menus(unittest.TestCase):
    def entry(self):
        with opening.fat.OBB.open("rb") as source:
            data = next(d for i, _, d in opening.entries(source) if i == menus.ENTRY)
        return opening.repair(menus.ENTRY, data)

    @unittest.skipUnless(opening.fat.OBB.stat().st_size == opening.fat.SIZE, "sem o OBB (Git LFS)")
    def test_patch_changes_only_the_listed_messages(self):
        old, pairs = self.entry(), menus.load()
        new = menus.patch(old, pairs)
        self.assertEqual(len(new), len(old))
        table = {encode_string(a, end): encode_string(b, end) for a, b in pairs for end in (254, 255)}
        self.assertEqual(menus.messages(new), [table.get(raw, raw) for raw in menus.messages(old)])
        # O cabeçalho aponta para o início das mesmas mensagens.
        starts = opening.boundaries(new[128:])
        self.assertEqual(list(struct.unpack("<32I", new[:128])),
                         [starts[i] for i in opening.GROUPS[menus.ENTRY]])
        with self.assertRaises(ValueError):
            menus.patch(new, pairs)

    @unittest.skipUnless(opening.fat.OBB.stat().st_size == opening.fat.SIZE, "sem o OBB (Git LFS)")
    def test_names_match_the_ones_in_the_apk(self):
        # Fora da batalha, os nomes dos itens vêm desta entrada, não do APK.
        written = {raw[:-1] for raw in menus.messages(menus.patch(self.entry(), menus.load()))}
        names = system.load(["names.json"])
        items = list(names)[list(names).index("Dagger"):list(names).index("Sage's Ring") + 1]
        self.assertGreater(len(items), 200)
        missing = [names[item] for item in items if encode_string(names[item], 0xFE)[:-1] not in written]
        self.assertEqual(missing, [])

    @unittest.skipUnless(opening.fat.OBB.stat().st_size == opening.fat.SIZE, "sem o OBB (Git LFS)")
    def test_character_list_titles(self):
        # Lista de personagens da crônica: 15 cópias de cada nome, uma por fase da história.
        english = r"^(Princess|Prince|Queen|Lord|Duke|Count|Elder|Cardinal|Marquis|Saint|Master|Knight|High|Grand) "
        entry = menus.patch(self.entry(), menus.load())
        titles = {decode_bytes(raw[:-1]) for raw in menus.messages(entry)[4752:5776]}
        self.assertIn("Princesa Ovelia", titles)
        self.assertEqual([title for title in titles if re.match(english, title)], [])
        for title in titles - {"{Ramza}"}:  # o maior em inglês: "Knight Templar Cletienne"
            self.assertLessEqual(max(widths(title)), max(widths("Knight Templar Cletienne")), title)

    def test_tavern_menu_fits_its_box(self):
        # Quadro fixo, da largura de "Recall Units": "Chamar de Volta" vazava no Xiaomi.
        table = dict(menus.load())
        limit = max(widths("Recall Units")) + 4
        for item in ("Rumors", "Errands", "Reports", "Recall Units", "Exit"):
            self.assertLessEqual(max(widths(table[item])), limit, table[item])

    def test_lines_do_not_grow_past_the_original_layout(self):
        for old, new in menus.load():
            self.assertLessEqual(new.count("{br}"), old.count("{br}"))
            self.assertLessEqual(max(widths(new)), max(178, max(widths(old)) + 12))


if __name__ == "__main__":
    unittest.main()
