"""User-facing interactions for the independent, private ledgers."""

from itertools import pairwise

import pytest
from playwright.sync_api import expect


def seeded_goal(page, base_url, **overrides):
    data = dict(
        kind="loan",
        name="Cykellån",
        opening="12.000,50",
        target="",
        opened_on="2026-01-01",
    )
    data.update(overrides)
    response = page.request.post(
        base_url + "/budget/goals/add", form=data, max_redirects=0
    )
    assert response.status == 303
    page.goto(base_url + response.headers["location"])
    return page.url


def test_register_and_correct_loan_repayment(authenticated_page, base_url):
    page = authenticated_page
    seeded_goal(page, base_url)
    page.get_by_role("button", name="Registrer afdrag", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Beløb", exact=True).fill("2.000,25")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-01")
    dialog.get_by_label("Note (valgfri)").fill("Afdrag æøå")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("balance")).to_have_text("10.000,25 kr")
    history = page.get_by_role("region", name="Historik", exact=True)
    expect(history).to_contain_text("Afdrag æøå")
    history.get_by_role("button", name="Ret postering").click()
    dialog.get_by_label("Beløb", exact=True).fill("1.000,25")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("balance")).to_have_text("11.000,25 kr")
    page.once("dialog", lambda d: d.accept())
    history.get_by_role("button", name="Slet postering").click()
    expect(page.get_by_test_id("balance")).to_have_text("12.000,50 kr")
    expect(history).not_to_contain_text("Afdrag æøå")


def test_savings_withdrawal_error_keeps_draft_and_balance(authenticated_page, base_url):
    page = authenticated_page
    page.get_by_role("link", name="Lån & mål", exact=True).click()
    page.get_by_role("button", name="Opret opsparing", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Navn", exact=True).fill("Sommerferie")
    dialog.get_by_label("Startsaldo (valgfri)").fill("500")
    dialog.get_by_label("Opsparingsmål", exact=True).fill("1.000")
    dialog.get_by_label("Startdato").fill("2026-01-01")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("balance")).to_have_text("500,00 kr")
    page.get_by_role("button", name="Hæv penge", exact=True).click()
    dialog.get_by_label("Beløb", exact=True).fill("600")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-01")
    dialog.get_by_label("Note (valgfri)").fill("Reservation")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(dialog.get_by_role("alert")).to_contain_text("negativ saldo")
    expect(dialog.get_by_label("Note (valgfri)")).to_have_value("Reservation")
    expect(page.get_by_test_id("balance")).to_have_text("500,00 kr")
    dialog.get_by_label("Beløb", exact=True).fill("100")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("balance")).to_have_text("400,00 kr")
    page.get_by_role("button", name="Sæt penge ind", exact=True).click()
    dialog.get_by_label("Beløb", exact=True).fill("700")
    dialog.get_by_label("Dato", exact=True).fill("2026-03-01")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("balance")).to_have_text("1.100,00 kr")
    expect(page.get_by_role("progressbar")).to_have_attribute(
        "aria-valuetext", "110,0 procent"
    )


def test_correct_savings_entry_type_and_date(authenticated_page, base_url):
    page = authenticated_page
    url = seeded_goal(page, base_url, kind="savings", opening="500", target="1000")
    page.request.post(url + "/entries/add", form=dict(kind="deposit", amount="100", occurred_on="2026-02-01", note="Rettelse"), max_redirects=0)
    page.reload()
    page.get_by_role("button", name="Ret postering", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Type", exact=True).select_option("withdraw")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-03")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("balance")).to_have_text("400,00 kr")
    expect(page.get_by_role("region", name="Historik")).to_contain_text("Udbetaling")
    expect(page.get_by_role("region", name="Historik")).to_contain_text("03.02.2026")


def test_edit_goal_information_and_delete(authenticated_page, base_url):
    page = authenticated_page
    seeded_goal(page, base_url)
    page.get_by_role("button", name="Rediger oplysninger", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Navn", exact=True).fill("Nyt cykellån")
    dialog.get_by_label("Oprindeligt lånebeløb", exact=True).fill("10.000")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_role("heading", name="Nyt cykellån", exact=True)).to_be_visible()
    expect(page.get_by_test_id("balance")).to_have_text("10.000,00 kr")
    page.get_by_role("button", name="Rediger oplysninger", exact=True).click()
    page.once("dialog", lambda d: d.dismiss())
    dialog.get_by_role("button", name="Slet lån", exact=True).click()
    expect(dialog).to_be_visible()
    page.once("dialog", lambda d: d.accept())
    dialog.get_by_role("button", name="Slet lån", exact=True).click()
    expect(
        page.get_by_role("heading", name="Lån, opsparinger og udlæg", exact=True)
    ).to_be_visible()
    expect(page.get_by_role("link", name="Nyt cykellån")).to_have_count(0)


@pytest.mark.parametrize("width", [320, 390])
def test_mobile_layout_and_keyboard_dialog(authenticated_page, base_url, width):
    page = authenticated_page
    page.set_viewport_size({"width": width, "height": 844})
    seeded_goal(page, base_url, name="æ" * 120, opening="1.000.000.000")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    for link in page.locator("nav a").all():
        box = link.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
    page.get_by_role("button", name="Registrer afdrag", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(
        page.get_by_role("button", name="Registrer afdrag", exact=True)
    ).to_be_focused()
    page.evaluate("document.documentElement.classList.remove('dark')")
    page.get_by_role("link", name="Lån, opsparinger og udlæg", exact=True).click()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_mobile_navigation_labels_do_not_collide(authenticated_page, base_url):
    page = authenticated_page
    page.set_viewport_size({"width": 390, "height": 844})
    seeded_goal(page, base_url, opening="15.000")
    page.get_by_role("link", name="Lån, opsparinger og udlæg", exact=True).click()
    labels = [label.bounding_box() for label in page.locator("nav a span").all()]
    for previous, following in pairwise(labels):
        assert following["x"] - previous["x"] - previous["width"] >= 3
    metric = page.get_by_text("15.000,00 kr", exact=True).first
    assert metric.evaluate(
        "e => e.clientHeight <= parseFloat(getComputedStyle(e).lineHeight)"
    )


def test_additional_borrowing_and_full_repayment(authenticated_page, base_url):
    page = authenticated_page
    seeded_goal(page, base_url, opening="100")
    page.get_by_role("button", name="Lån mere", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Type")).to_have_value("borrow")
    dialog.get_by_label("Beløb", exact=True).fill("50,01")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-01")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("balance")).to_have_text("150,01 kr")
    page.get_by_role("button", name="Registrer afdrag", exact=True).click()
    dialog.get_by_label("Beløb", exact=True).fill("150,01")
    dialog.get_by_label("Dato", exact=True).fill("2026-03-01")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("balance")).to_have_text("0,00 kr")
    expect(page.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "100.0")


def test_demo_is_readonly_in_browser(page, base_url):
    page.goto(base_url + "/budget/demo")
    page.goto(base_url + "/budget/demo/toggle")
    page.get_by_role("link", name="Lån & mål", exact=True).click()
    expect(page.get_by_role("button", name="Opret lån", exact=True)).to_have_count(0)
    page.get_by_role("link").filter(
        has=page.get_by_role("heading", name="Cykellån", exact=True)
    ).click()
    expect(page.get_by_role("region", name="Historik")).to_contain_text("Første afdrag")
    expect(
        page.get_by_role("button", name="Registrer afdrag", exact=True)
    ).to_have_count(0)
    expect(page.get_by_role("button", name="Ret postering")).to_have_count(0)


def test_names_and_notes_are_text_not_script(authenticated_page, base_url):
    page = authenticated_page
    name = "<script>window.goalXss=1</script>"
    note = '"><img src=x onerror="window.goalXss=1">'
    url = seeded_goal(page, base_url, name=name)
    response = page.request.post(
        url + "/entries/add",
        form=dict(kind="repay", amount="10", occurred_on="2026-02-01", note=note),
        max_redirects=0,
    )
    assert response.status == 303
    page.reload()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    expect(page.get_by_role("region", name="Historik")).to_contain_text(note)
    assert page.evaluate("window.goalXss === undefined")
    page.get_by_role("button", name="Ret postering").click()
    expect(page.get_by_role("dialog").get_by_label("Note (valgfri)")).to_have_value(
        note
    )


def test_create_loan_from_navigation(authenticated_page, base_url):
    page = authenticated_page
    page.get_by_role("link", name="Lån & mål", exact=True).click()
    expect(
        page.get_by_role("heading", name="Lån, opsparinger og udlæg", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="Opret lån", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Navn", exact=True).fill("Cykellån æøå")
    dialog.get_by_label("Oprindeligt lånebeløb").fill("12.000,50")
    dialog.get_by_label("Startdato").fill("2026-01-01")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_role("heading", name="Cykellån æøå", exact=True)).to_be_visible()
    expect(page.get_by_test_id("balance")).to_have_text("12.000,50 kr")
    page.reload()
    expect(page.get_by_test_id("balance")).to_have_text("12.000,50 kr")
