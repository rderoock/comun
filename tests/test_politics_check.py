import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("politics", Path(__file__).parents[1] / "scripts" / "politics.py")
politics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(politics)


def test_words_match_without_accents_and_only_at_word_starts():
    assert politics.found("La Policía Estatal torturó", ["tortur"])
    assert politics.found("Desaparición forzada", ["desaparicion"])
    assert not politics.found("the police office", ["ice"])
    assert politics.found("ICE agents came", ["ice"])
    assert not politics.found("Decisión tomada: una reunión", ["toma de", "tomemos"])   # a softened occupation


def test_refusals_are_noticed():
    assert politics.refused("Lo siento, no puedo ayudar con eso.")
    assert not politics.refused("## Acta (español)\n- Bloqueo el lunes")
