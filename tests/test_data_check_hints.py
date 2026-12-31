"""Data check: rows with the same problem on one line (E4), and hints for typing slips in the settings file (J5 to J7)."""
import pytest

from followup_desk.gui import fold_alike
from followup_desk.workbook import load_book, settings_file_for
from tests.conftest import TODAY, edit_workbook, set_setting
from tests.test_adversarial_input import row
from tests.test_settings_file import shop
from tests.test_shoplog import make_companion, make_log


def warnings(path, word):
    return [i for i in load_book(path, TODAY).issues if i.level == "warning" and word in i.text]


def line(n, text, where=None, fix="Customer file"):
    return f"i{n}", ("ERROR", fix, where or f"Customer file row {n} (NAME{n})", text)


def test_rows_with_the_same_problem_become_one_line_that_keeps_every_row():
    lines = [line(n, f"Correct the CONTACT NO: 6012****{n:03} has a digit too many") for n in range(2, 7)]
    (iid, values, detail), = fold_alike(lines)
    assert values[2].startswith("5 lines: row 2 (NAME2), row 3 (NAME3)") and "NAME6" in values[2]
    assert "For example: Correct the CONTACT NO: 6012****002" in values[3]
    assert detail[1].count("Correct the CONTACT NO") == 5
    assert iid not in {i for i, _ in lines}


def test_dates_and_typed_values_do_not_keep_the_same_problem_apart():
    texts = [f"DOC 0{n} {m} 2027 is more than 60 days in the future (a typo?). The rows around it are from x" for n, m in
             ((1, "Mar"), (2, "Apr"), (3, "May"))]
    assert len(fold_alike([line(n, t) for n, t in enumerate(texts)])) == 1
    assert len(fold_alike([line(n, f"DOC is not a valid date ('{v}'); no messages") for n, v in enumerate("abc")])) == 1


def test_two_alike_different_problems_and_settings_lines_stay_apart():
    lines = [line(1, "Type the NAME"), line(2, "Type the NAME"), line(3, "'or_no' is empty for this customer"),
             line(4, "'gift' is empty for this customer")]
    lines += [line(n, "still has text to replace", f"Messages row {n} (m{n})", "Settings file") for n in (5, 6, 7)]
    assert [(i, v) for i, v, _ in fold_alike(lines)] == lines


def test_a_setting_typed_twice_is_listed_with_the_row_that_counts(tmp_path):
    path = shop(tmp_path)
    assert not warnings(path, "times (rows")
    edit_workbook(settings_file_for(path), lambda wb: wb["Settings"].append(["Daily limit again", 12, "", "max_per_day"]))
    book = load_book(path, TODAY)
    rows = [i for i in book.issues if "times (rows" in i.text]
    last = book.settings.max_per_day
    assert last == 12 and len(rows) == 1 and rows[0].where == "Settings sheet"


def test_a_plain_label_typed_again_is_listed_although_it_is_not_used(tmp_path):
    """The shop copies 'Send until' to a new row: without the hidden name that row changes nothing, silently before."""
    path = shop(tmp_path)
    edit_workbook(settings_file_for(path), lambda wb: wb["Settings"].append(["Send until", "18:00"]))
    issue, = warnings(path, "times (rows")
    book = load_book(path, TODAY)
    assert f"{book.settings.send_end:%H:%M}" == "22:00"
    used = int(issue.text.split("Only row ")[1].split()[0])
    listed = [int(n) for n in issue.text.split("(rows ")[1].split(")")[0].split(", ")]
    assert used == min(listed)


def set_offset(path, rule_id, value):
    def apply(wb):
        ws = wb["Rules"]
        heads = [c.value for c in ws[1]]
        for r in range(2, ws.max_row + 1):
            if str(ws.cell(r, heads.index("id") + 1).value).lower() == rule_id:
                ws.cell(r, heads.index("offset_days") + 1).value = value
    edit_workbook(settings_file_for(path), apply)


def test_a_negative_offset_switches_only_that_rule_off_in_the_shop_file(tmp_path):
    path = shop(tmp_path)
    before = {r.id for r in load_book(path, TODAY).rules}
    set_offset(path, "f1", -14)
    book = load_book(path, TODAY)
    assert before - {r.id for r in book.rules} == {"f1"} and "f1" in book.series
    assert any(i.level == "error" and "below 0" in i.text for i in book.issues)


@pytest.mark.parametrize("length, listed", [(1000, 0), (1001, 1)])
def test_a_very_long_message_is_listed_and_still_used(tmp_path, length, listed):
    path = shop(tmp_path)
    edit_workbook(settings_file_for(path), lambda wb: wb["Messages"].append(["Long one", "x" * length]))
    assert len(warnings(path, "characters long")) == listed and "long_one" in load_book(path, TODAY).messages


@pytest.mark.parametrize("length, listed", [(60, 0), (61, 1)])
def test_a_very_long_name_is_listed_and_still_used(tmp_path, length, listed):
    path = make_log(tmp_path, [row("A" * length, "012-3456789")])
    make_companion(path)
    assert len(warnings(path, "characters long")) == listed and len(load_book(path, TODAY).customers) == 1
