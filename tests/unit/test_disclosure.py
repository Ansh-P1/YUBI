import pytest

from voiceguard import datagen
from voiceguard.rules.disclosure import missing_disclosures
from voiceguard.schema import Turn


def turns(*texts):
    return [Turn(speaker="agent", text=t) for t in texts]


@pytest.mark.parametrize("template", datagen.GREET)
def test_every_compliant_greeting_has_both_disclosures(template):
    text = template.format(name="Asha", bank="FinServe", tod="morning")
    assert missing_disclosures(turns(text)) == []


@pytest.mark.parametrize("template", datagen.GREET_NO_DISCLOSURE)
def test_non_compliant_greeting_is_flagged(template):
    text = template.format(name="Asha", bank="FinServe")
    assert missing_disclosures(turns(text)) == ["recording", "automated_identity"]


def test_negated_recording_does_not_count():
    result = missing_disclosures(turns("I am an automated assistant. This call is not recorded."))
    assert result == ["recording"]


def test_disclosure_after_opening_turns_does_not_count():
    late = turns("Hello.", "About your loan.", "I'm an AI assistant and this call is recorded.")
    assert len(missing_disclosures(late)) == 2


def test_no_agent_turns_is_not_a_disclosure_finding():
    assert missing_disclosures([Turn(speaker="customer", text="hello?")]) == []
