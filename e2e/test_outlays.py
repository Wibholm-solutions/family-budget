"""Real-browser shared-account outlay workflows."""

import re
from itertools import pairwise

import pytest
from playwright.sync_api import expect


def seeded_ledger(page, base_url, **overrides):
    data = dict(
        name="Hverdagsudlæg", person1="Anna", person2="Bo", opened_on="2026-01-01"
    )
    data.update(overrides)
    response = page.request.post(
        base_url + "/budget/outlays/add", form=data, max_redirects=0
    )
    assert response.status == 303
    url = base_url + response.headers["location"]
    page.goto(url)
    page.set_default_timeout(10000)
    return url


def test_expense_custom_split_shows_paid_shares_and_net_not_raw_difference(
    authenticated_page, base_url
):
    page = authenticated_page
    seeded_ledger(page, base_url, default_share1="60")
    page.get_by_role("button", name="Registrer udlæg", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Andel for Anna (%)", exact=True)).to_have_value("60")
    dialog.get_by_label("Lagt ud af", exact=True).select_option("2")
    dialog.get_by_label("Beløb", exact=True).fill("100,01")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-01")
    dialog.get_by_label("Andel for Anna (%)", exact=True).fill("25")
    expect(dialog.get_by_test_id("entry-split-complement")).to_have_text("Bo: 75 %")
    dialog.get_by_label("Note (valgfri)").fill("Middag")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("net-balance")).to_have_text("25,00 kr")
    expect(page.get_by_test_id("owed-direction")).to_have_text("Anna skylder Bo")
    expect(page.get_by_test_id("paid1")).to_have_text("0,00 kr")
    expect(page.get_by_test_id("paid2")).to_have_text("100,01 kr")
    expect(page.get_by_test_id("raw-difference")).to_have_text("100,01 kr")
    expect(page.get_by_test_id("expected1")).to_have_text("25,00 kr")
    expect(page.get_by_test_id("expected2")).to_have_text("75,01 kr")
    expect(page.get_by_role("region", name="Historik")).to_contain_text(
        "Anna: 25 % · Bo: 75 %"
    )
    page.reload()
    expect(page.get_by_test_id("net-balance")).to_have_text("25,00 kr")


def test_settlement_direction_and_invalid_draft_are_explicit(
    authenticated_page, base_url
):
    page = authenticated_page
    url = seeded_ledger(page, base_url)
    assert (
        page.request.post(
            url + "/entries/add",
            form=dict(
                kind="expense", payer="1", amount="100", occurred_on="2026-02-01"
            ),
            max_redirects=0,
        ).status
        == 303
    )
    page.reload()
    page.get_by_role("button", name="Registrer afregning", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Fra → til", exact=True)).to_have_value("2")
    expect(dialog.get_by_label("Fra → til", exact=True)).to_contain_text("Bo → Anna")
    dialog.get_by_label("Beløb", exact=True).fill("50,01")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-02")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(dialog.get_by_role("alert")).to_contain_text("overstiger")
    expect(dialog.get_by_label("Beløb", exact=True)).to_have_value("50,01")
    dialog.get_by_label("Beløb", exact=True).fill("20")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("net-balance")).to_have_text("30,00 kr")
    expect(page.get_by_test_id("paid1")).to_have_text("100,00 kr")
    expect(page.get_by_test_id("raw-difference")).to_have_text("100,00 kr")
    expect(page.get_by_test_id("settled2")).to_have_text("20,00 kr")
    expect(page.get_by_role("region", name="Historik")).to_contain_text("Afregning")
    expect(page.get_by_role("region", name="Historik")).to_contain_text("Bo → Anna")


def test_metadata_names_and_new_default_leave_saved_splits_unchanged(
    authenticated_page, base_url
):
    page = authenticated_page
    url = seeded_ledger(page, base_url)
    page.request.post(
        url + "/entries/add",
        form=dict(kind="expense", payer="1", amount="100", occurred_on="2026-02-01"),
        max_redirects=0,
    )
    page.reload()
    page.get_by_role("button", name="Rediger oplysninger", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Person 1", exact=True).fill("Alma")
    dialog.get_by_label("Person 1's andel (%)", exact=True).fill("75")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_role("region", name="Historik")).to_contain_text(
        "Alma: 50 % · Bo: 50 %"
    )
    page.get_by_role("button", name="Registrer udlæg", exact=True).click()
    expect(
        page.get_by_role("dialog").get_by_label("Andel for Alma (%)", exact=True)
    ).to_have_value("75")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_correct_saved_expense_and_settlement_in_browser(authenticated_page, base_url):
    page = authenticated_page
    url = seeded_ledger(page, base_url)
    page.request.post(
        url + "/entries/add",
        form=dict(
            kind="expense",
            payer="1",
            amount="100",
            occurred_on="2026-02-01",
            share1="60",
            note="Indkøb",
        ),
        max_redirects=0,
    )
    page.reload()
    page.get_by_role("button", name="Ret udlæg", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Andel for Anna (%)", exact=True)).to_have_value("60")
    dialog.get_by_label("Lagt ud af", exact=True).select_option("2")
    dialog.get_by_label("Beløb", exact=True).fill("200,01")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-03")
    dialog.get_by_label("Andel for Anna (%)", exact=True).fill("25")
    dialog.get_by_label("Note (valgfri)").fill("Rettet")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("net-balance")).to_have_text("50,00 kr")
    expect(page.get_by_test_id("owed-direction")).to_have_text("Anna skylder Bo")
    expect(page.get_by_role("region", name="Historik")).to_contain_text("03.02.2026")
    page.get_by_role("button", name="Registrer afregning", exact=True).click()
    dialog.get_by_label("Beløb", exact=True).fill("20")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-04")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("net-balance")).to_have_text("30,00 kr")
    page.get_by_role("button", name="Ret afregning", exact=True).click()
    dialog.get_by_label("Beløb", exact=True).fill("10")
    dialog.get_by_label("Dato", exact=True).fill("2026-02-05")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page.get_by_test_id("net-balance")).to_have_text("40,00 kr")
    page.reload()
    expect(page.get_by_test_id("net-balance")).to_have_text("40,00 kr")


def test_delete_entry_and_ledger_from_browser(authenticated_page, base_url):
    page = authenticated_page
    url = seeded_ledger(page, base_url)
    page.request.post(
        url + "/entries/add",
        form=dict(kind="expense", payer="1", amount="100", occurred_on="2026-02-01"),
        max_redirects=0,
    )
    page.reload()
    page.on("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Slet udlæg", exact=True).click()
    expect(page.get_by_test_id("net-balance")).to_have_text("0,00 kr")
    expect(page.get_by_role("region", name="Historik")).to_contain_text(
        "Ingen udlæg eller afregninger endnu."
    )
    page.get_by_role("button", name="Rediger oplysninger", exact=True).click()
    page.get_by_role("button", name="Slet udlægsoversigt", exact=True).click()
    expect(page).to_have_url(base_url + "/budget/goals")
    expect(page.get_by_role("region", name="Udlæg", exact=True)).not_to_contain_text(
        "Hverdagsudlæg"
    )


@pytest.mark.parametrize("width", [320, 390])
def test_outlay_mobile_layout_keyboard_and_light_mode(
    authenticated_page, base_url, width
):
    page = authenticated_page
    page.set_viewport_size({"width": width, "height": 844})
    seeded_ledger(page, base_url, name="æ" * 120, person1="A" * 120, person2="B" * 120)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    boxes = [label.bounding_box() for label in page.locator("nav a span").all()]
    for previous, following in pairwise(boxes):
        assert following["x"] - previous["x"] - previous["width"] >= 3
    page.get_by_role("button", name="Registrer udlæg", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(
        page.get_by_role("button", name="Registrer udlæg", exact=True)
    ).to_be_focused()
    page.evaluate("document.documentElement.classList.remove('dark')")
    page.get_by_role("button", name="Registrer afregning", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.keyboard.press("Escape")


def test_demo_outlays_are_readonly_in_browser(page, base_url):
    page.goto(base_url + "/budget/demo")
    page.goto(base_url + "/budget/demo/toggle")
    page.goto(base_url + "/budget/goals")
    expect(
        page.get_by_role("button", name="Opret udlægsoversigt", exact=True)
    ).to_have_count(0)
    page.get_by_role("link").filter(
        has=page.get_by_role("heading", name="Fælles hverdag", exact=True)
    ).click()
    expect(page.get_by_role("region", name="Historik")).to_contain_text(
        "Delvis afregning"
    )
    expect(
        page.get_by_role("button", name="Registrer udlæg", exact=True)
    ).to_have_count(0)
    expect(page.get_by_role("button", name="Ret udlæg", exact=True)).to_have_count(0)
    expect(
        page.get_by_role("button", name="Rediger oplysninger", exact=True)
    ).to_have_count(0)


def test_outlay_names_and_notes_are_escaped(authenticated_page, base_url):
    page = authenticated_page
    name = "<script>window.outlayXss=1</script>"
    note = '"><img src=x onerror="window.outlayXss=1">'
    url = seeded_ledger(page, base_url, name=name, person1=name)
    page.request.post(
        url + "/entries/add",
        form=dict(
            kind="expense", payer="1", amount="100", occurred_on="2026-02-01", note=note
        ),
        max_redirects=0,
    )
    page.reload()
    expect(page.get_by_role("heading", name=name, exact=True).first).to_be_visible()
    expect(page.get_by_role("region", name="Historik")).to_contain_text(note)
    assert page.evaluate("window.outlayXss === undefined")
    page.get_by_role("button", name="Ret udlæg", exact=True).click()
    expect(page.get_by_role("dialog").get_by_label("Note (valgfri)")).to_have_value(
        note
    )


def test_create_named_outlay_with_custom_default_on_mobile(
    authenticated_page, base_url
):
    page = authenticated_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("link", name="Lån & mål", exact=True).click()
    expect(
        page.get_by_role("heading", name="Lån, opsparinger og udlæg", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="Opret udlægsoversigt", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Navn", exact=True).fill("Fælles indkøb")
    dialog.get_by_label("Person 1", exact=True).fill("Anna")
    dialog.get_by_label("Person 2", exact=True).fill("Bo")
    expect(dialog.get_by_label("Person 1's andel (%)", exact=True)).to_have_value("50")
    dialog.get_by_label("Person 1's andel (%)", exact=True).fill("60")
    expect(dialog.get_by_test_id("split-complement")).to_have_text("Person 2: 40 %")
    dialog.get_by_label("Startdato", exact=True).fill("2026-01-01")
    dialog.get_by_role("button", name="Gem", exact=True).click()
    expect(page).to_have_url(re.compile(r"/budget/outlays/\d+$"))
    expect(
        page.get_by_role("heading", name="Fælles indkøb", exact=True)
    ).to_be_visible()
    page.reload()
    expect(
        page.get_by_role("heading", name="Fælles indkøb", exact=True)
    ).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
