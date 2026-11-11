import pytest

from followup_desk.domain import MissingValue, mask_phone, render, template_problems

ALLOWED = {"name", "shop_name", "birthday_voucher"}


def test_render_substitutes_case_insensitively():
    assert render("Hi {Name}, {shop_name}", {"name": "Aisha", "shop_name": "Demo"}) == "Hi Aisha, Demo"


def test_render_refuses_to_send_half_empty_messages():
    with pytest.raises(MissingValue) as err:
        render("Voucher: {birthday_voucher}", {"birthday_voucher": ""})
    assert err.value.key == "birthday_voucher"


def test_validation_catches_typos_before_they_reach_a_customer():
    assert template_problems("Hi {nmae}", ALLOWED) == ["unknown placeholder '{nmae}'"]


def test_validation_accepts_good_templates_and_rejects_empty_or_unbalanced():
    assert template_problems("Hi {name} from {shop_name}", ALLOWED) == []
    assert template_problems("   ", ALLOWED) == ["the message is empty"]
    assert "unmatched curly bracket" in template_problems("Hi {name", ALLOWED)
    assert "unmatched curly bracket" in template_problems("Hi name}", ALLOWED)


def test_attribute_access_style_input_is_not_a_placeholder_and_is_never_evaluated():
    assert template_problems("{name.__class__}", ALLOWED) == ["'{name.__class__}' is not a valid placeholder"]
    assert template_problems("{0}", ALLOWED) == ["unknown placeholder '{0}'"]
    # and if one slipped through, rendering refuses (nothing is evaluated, nothing is sent)
    with pytest.raises(MissingValue):
        render("{name.__class__}", {"name": "x"})


def test_phone_masking_hides_the_middle():
    assert mask_phone("60123456789") == "6012****789"
    assert mask_phone("12345") == "*****"
