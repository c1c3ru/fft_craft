"""Testes para validate_ptbr.py (#828, "Validação automatizada"). Roda só
sobre os arquivos já commitados em translation/source/ e translation/ptbr/
-- não precisa do .obb original (dado protegido por direitos autorais, só
existe na máquina do usuário).

Os contadores de {br}/tags abaixo são um PIN explícito (mesmo padrão de
b01_inventory_audit.py): as 2 strings de entry38 e as 49 de entry41 já
foram inspecionadas manualmente (ver docs/LOCALIZATION_INVENTORY_828.md) e
são drift de quebra de linha aparentemente intencional (texto PT-BR mais
longo que o original em inglês, reembrulhado em mais linhas) -- não um
round-trip quebrado. Qualquer contagem NOVA acima do pin falha o teste,
para pegar uma regressão futura sem exigir revisão manual de novo em toda
tradução já revisada.
"""
import unittest

from validate_ptbr import ENTRY_FILES, validate_entry

# (nome do arquivo -> número de strings com contagem de tag/{br} diferente
# do original, já inspecionadas e aceitas como drift editorial legítimo)
KNOWN_TAG_DRIFT = {
    "entry36_atchelp.json": 0,
    "entry37_spell.json": 0,
    "entry38_sample.json": 2,
    "entry39_world.json": 0,
    "entry40_open.json": 0,
    "entry41_join.json": 49,
    "entry42_help.json": 0,
    "entry43_wldhelp.json": 0,
}


class ValidatePtbrTests(unittest.TestCase):
    def test_all_known_entry_files_are_validated(self):
        self.assertEqual(set(ENTRY_FILES), set(KNOWN_TAG_DRIFT))

    def test_no_length_mismatch(self):
        for name in ENTRY_FILES:
            with self.subTest(entry=name):
                report = validate_entry(name)
                self.assertFalse(
                    report.length_mismatch,
                    f"{name}: número de strings diferente entre source/ e ptbr/")

    def test_no_terminator_mismatch(self):
        for name in ENTRY_FILES:
            with self.subTest(entry=name):
                report = validate_entry(name)
                self.assertEqual(
                    report.terminator_mismatch_errors, [],
                    f"{name}: terminador (0xFE/0xFF) mudou em alguma string -- "
                    "isso corrompe o container no repacking")

    def test_roundtrip_encode_decode(self):
        """Toda string PT-BR precisa ser codificável nos bytes/fonte reais do
        jogo (fft_text.encode_string) e decodificar de volta idêntica --
        senão o repacking grava lixo ou aborta."""
        for name in ENTRY_FILES:
            with self.subTest(entry=name):
                report = validate_entry(name)
                self.assertEqual(
                    report.roundtrip_errors, [],
                    f"{name}: decode(encode(s)) != s em pelo menos uma string")

    def test_tag_drift_within_known_baseline(self):
        """Contagem de {br}/tags que mudou entre source e ptbr não pode
        crescer além do que já foi revisado manualmente (ver docstring do
        módulo). Uma contagem MENOR que o baseline também é aceita (alguém
        corrigiu um drift já conhecido)."""
        for name in ENTRY_FILES:
            with self.subTest(entry=name):
                report = validate_entry(name)
                baseline = KNOWN_TAG_DRIFT[name]
                self.assertLessEqual(
                    len(report.tag_mismatch_errors), baseline,
                    f"{name}: {len(report.tag_mismatch_errors)} strings com "
                    f"drift de tag/{{br}}, acima do baseline conhecido "
                    f"({baseline}) -- revisar as novas antes de atualizar o pin")

    def test_passthrough_files_are_byte_identical_to_source(self):
        """entry36/37/39/40/43 são passthrough deliberado (conteúdo em
        japonês ou bloqueado por formato) -- não devem ter NENHUMA string
        mudada, para não arriscar lixo onde ninguém revisou a tradução."""
        passthrough = {"entry36_atchelp.json", "entry37_spell.json",
                        "entry39_world.json", "entry40_open.json",
                        "entry43_wldhelp.json"}
        for name in passthrough:
            with self.subTest(entry=name):
                report = validate_entry(name)
                self.assertEqual(
                    report.changed_strings, 0,
                    f"{name}: esperado passthrough puro (0 strings mudadas), "
                    f"achei {report.changed_strings}")


if __name__ == "__main__":
    unittest.main()
