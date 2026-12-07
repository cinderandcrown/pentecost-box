import asyncio

from pentecost_box.mt.glossary import Glossary, load_glossary
from pentecost_box.mt.translategemma import MockMt, clean, render_prompt


def test_prompt_matches_template():
    p = render_prompt("Hello", "en", "es-MX")
    assert p.startswith("<start_of_turn>user\nYou are a professional English (en) to Spanish (es-MX) translator.")
    assert p.endswith("Please translate the following English text into Spanish:\n\n\nHello<end_of_turn>\n<start_of_turn>model\n")


def test_arabic_and_farsi_codes():
    assert "Arabic (ar)" in render_prompt("x", "en", "ar")
    assert "Persian (fa-IR)" in render_prompt("x", "en", "fa-IR")


def test_glossary_check_and_retry():
    g = Glossary("es", {"Holy Spirit": ["Espíritu Santo"], "Spirit": ["Espíritu"], "grace": ["gracia"]})
    assert set(g.terms_in("The Holy Spirit gives grace")) == {"Holy Spirit", "grace"}
    v = g.check("by grace alone", "solo por favor")
    assert [x.term for x in v] == ["grace"]
    assert g.check("by grace", "por la GRACIA") == []
    mt = MockMt(0)
    r = asyncio.run(mt.translate("by grace alone", "en", "es-MX", g))
    assert r.retried and r.violations == 0 and "gracia" in r.text and mt.calls == 2


def test_builtin_glossaries_load():
    for lang in ("es", "fa", "ar", "fr", "pt-BR", "zh-Hans"):
        assert load_glossary(lang).terms, lang


def test_clean():
    assert clean("Translation: hola<end_of_turn>junk") == "hola"


# ---- v2: register and pronoun checks -----------------------------------------------------------
from pentecost_box.mt.translategemma import MtBackend


class ScriptedMt(MtBackend):
    """Returns the first answer, then the second when the retry instruction mentions the fix."""
    name = "scripted"

    def __init__(self, first, second):
        self.first, self.second, self.prompts = first, second, []

    async def complete(self, prompt, max_tokens):
        self.prompts.append(prompt)
        return self.second if len(self.prompts) > 1 else self.first


def test_spanish_style_is_sent_on_every_call_and_template_is_intact():
    g = load_glossary("es")
    assert "usted" in g.style and "ustedes" in g.style
    mt = ScriptedMt("Quizás ustedes estén cansados.", "")
    asyncio.run(mt.translate("Maybe you are tired.", "en", "es-MX", g))
    p = mt.prompts[0]
    assert "formal plural throughout" in p                                # the instruction is there
    assert p.startswith("<start_of_turn>user\nYou are a professional English (en) to Spanish (es-MX) translator.")
    assert p.endswith("Maybe you are tired.<end_of_turn>\n<start_of_turn>model\n")
    assert len(mt.prompts) == 1                                            # a formal answer needs no retry


def test_informal_spanish_is_caught_and_retried():
    g = load_glossary("es")
    mt = ScriptedMt("Quizás hayas perdido tu empleo.", "Quizás ustedes hayan perdido su empleo.")
    r = asyncio.run(mt.translate("Maybe you lost a job.", "en", "es-MX", g))
    assert r.retried and r.text == "Quizás ustedes hayan perdido su empleo." and r.violations == 0
    assert "formally with usted" in mt.prompts[1]


def test_the_son_gets_masculine_pronouns():
    g = load_glossary("es")
    src = "He gave his Son because he loves the world."
    assert g.check_rules(src, "La entregó a su hijo porque ama al mundo.")          # the mission 1 error
    assert g.check_rules("God sent his one and only Son", "Dios la envió a su Hijo unigénito")
    assert not g.check_rules(src, "Dio a su Hijo porque ama al mundo.")
    assert g.check_rules("the Son of God is risen", "la hija de Dios ha resucitado")
    mt = ScriptedMt("La entregó a su hijo porque ama al mundo.", "Entregó a su Hijo porque ama al mundo.")
    r = asyncio.run(mt.translate(src, "en", "es-MX", g))
    assert r.retried and r.text.startswith("Entregó a su Hijo") and r.violations == 0
    assert 'write "su Hijo"' in mt.prompts[1]


def test_son_terms_in_glossary():
    g = load_glossary("es")
    assert g.check("the Son of God", "el hijo de Dios") == []
    assert [v.term for v in g.check("Jesus Christ is Lord", "Jesús es Señor")] == ["Jesus Christ"]


def test_divine_names_are_capitalized():
    g = load_glossary("es")
    src = "He gave his son because he loves the world."
    assert g.repair(src, "Él entregó a su hijo porque ama al mundo.") == "Él entregó a su Hijo porque ama al mundo."
    assert g.check_rules(src, "Él entregó a su hijo porque ama al mundo.")
    assert not g.check_rules(src, "Él entregó a su Hijo porque ama al mundo.")
    assert g.repair("that everyone who believes in him shall not perish",
                    "para que todo aquel que crea en él no perezca") == "para que todo aquel que crea en Él no perezca"
    assert g.repair("Father.", "padre.") == "Padre."
    assert g.repair("Maybe his father is sick.", "Quizás su padre esté enfermo.") == "Quizás su padre esté enfermo."
    mt = ScriptedMt("Él entregó a su hijo porque ama al mundo.", "Él entregó a su Hijo porque ama al mundo.")
    r = asyncio.run(mt.translate(src, "en", "es-MX", g))
    assert "su Hijo" in r.text and r.violations == 0
    assert len(mt.prompts) == 1   # repair fixed the capitalization; no retry needed


def test_congregation_is_ustedes_not_usted():
    g = load_glossary("es")
    assert "ustedes" in g.style
    assert g.check_rules("I want to talk with you about hope",
                         "Me gustaría hablar con usted sobre la esperanza")
    assert not g.check_rules("I want to talk with you about hope",
                             "Me gustaría hablar con ustedes sobre la esperanza")
    # prayer to God may use singular usted
    assert not g.check_rules("Help us to trust you in every season",
                             "Ayúdenos a confiar en usted en cada momento de nuestra vida.")
    assert g.check_rules("You are not alone and he will not leave you",
                         "No está usted solo y Él no los abandonará")
    mt = ScriptedMt("Él entregó a su hijo por usted.", "Él entregó a su Hijo por ustedes.")
    r = asyncio.run(mt.translate("He gave his son for you.", "en", "es-MX", g))
    assert r.retried and "Hijo" in r.text and "ustedes" in r.text and r.violations == 0


def test_prayer_ayudenos_and_amor_not_carino():
    g = load_glossary("es")
    typo = "Ayúdennos a confiar en usted en cada etapa de nuestra vida."
    assert g.repair("Help us to trust you in every season.", typo).startswith("Ayúdenos ")
    assert g.check_rules("Help us to trust you in every season.", typo)
    assert not g.check_rules("Help us to trust you in every season.",
                             "Ayúdenos a confiar en usted en cada etapa de nuestra vida.")
    love = "Gracias por su cariño."
    assert g.repair("Thank you for your love.", love) == "Gracias por su amor."
    assert g.check_rules("Thank you for your love.", love)
    assert not g.check_rules("Thank you for your love.", "Gracias por su amor.")
    # human affection is left alone
    assert g.repair("She showed the child some affection.", "Ella le mostró cariño al niño.") == "Ella le mostró cariño al niño."
    mt = ScriptedMt("Gracias por su cariño.", "Gracias por su amor.")
    r = asyncio.run(mt.translate("Thank you for your love.", "en", "es-MX", g))
    assert r.text == "Gracias por su amor." and r.violations == 0
    assert len(mt.prompts) == 1   # repair fixed it; no retry needed
