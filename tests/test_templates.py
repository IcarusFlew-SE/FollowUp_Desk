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


@pytest.mark.parametrize("gender, title", [("M", "Mr."), ("m", "Mr."), (" Male ", "Mr."), ("Lelaki", "Mr."),
                                           ("F", "Ms."), ("female", "Ms."), ("Perempuan", "Ms."),
                                           ("", ""), (None, ""), ("X", "")])
def test_title_comes_from_the_gender_cell_and_is_blank_when_unknown(gender, title):
    from followup_desk.domain import title_for
    assert title_for(gender or "") == title


def test_title_is_dropped_with_its_space_when_unknown_but_never_blocks_the_message():
    assert render("Hi {title} {name}!", {"name": "Aisha", "title": "Ms."}) == "Hi Ms. Aisha!"
    assert render("Hi {Title} {name}!", {"name": "Aisha", "title": ""}) == "Hi Aisha!"
    assert render("Hi {name}!", {"name": "Aisha"}) == "Hi Aisha!"
    assert template_problems("Hi {title} {name}", ALLOWED | {"title"}) == []


@pytest.mark.parametrize("name, shown", [("AMY TAN", "Ms. AMY"), ("MRS LIM", "MRS LIM"), ("Mr.Tan", "Mr.Tan"),
                                         ("PN AMINAH", "PN AMINAH"), ("TAN SRI ALI", "TAN SRI ALI"),
                                         ("ENG HOCK", "Ms. ENG"), ("DR. WONG", "DR. WONG"),
                                         ("  LIM,  MEI LING ", "Ms. LIM"), ("A. RAHMAN", "Ms. A. RAHMAN"),
                                         ("LI MEI", "Ms. LI"), ("SITI", "Ms. SITI")])
def test_an_existing_title_in_the_name_is_never_doubled(name, shown):
    from followup_desk.domain import titled_name
    assert titled_name(name, "Ms.") == shown


@pytest.mark.parametrize("values, shown", [
    ({"name": "AMY TAN", "title": "Ms."}, "Hi Ms. AMY, AMY"),             # title known: first word everywhere
    ({"name": "AMY TAN", "title": ""}, "Hi AMY TAN, AMY TAN"),            # blank gender: full name, no title
    ({"name": "DR. AMY TAN", "title": "Ms."}, "Hi DR. AMY TAN, DR. AMY TAN"),  # never 'Ms. DR.'
])
def test_explicit_title_uses_the_first_word_and_only_with_a_title(values, shown):
    assert render("Hi {title} {name}, {name}", values) == shown
    auto = render("Hi {name}", values, auto_title=True)
    assert auto == shown.split(",")[0]


def test_a_blank_title_never_swallows_a_line_break():
    assert render("Hi {title}\nWelcome {name}", {"name": "X", "title": ""}) == "Hi \nWelcome X"
