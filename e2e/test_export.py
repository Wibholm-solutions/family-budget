"""Budget image exports through real browser capture and downloads."""

import base64
import re
import urllib.request
import uuid

import pytest
from playwright.sync_api import Page, expect

# Serve real library bytes locally: browsers need not reach CDNs during capture.
LIBRARIES = {
    "https://unpkg.com/lucide@latest": "https://unpkg.com/lucide@0.468.0/dist/umd/lucide.js",
    "https://cdn.jsdelivr.net/npm/chart.js": "https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.js",
    "https://cdn.jsdelivr.net/npm/sortablejs@1.15.6/Sortable.min.js":
        "https://cdn.jsdelivr.net/npm/sortablejs@1.15.6/Sortable.min.js",
    "https://cdn.jsdelivr.net/npm/html-to-image@1.11.13/dist/html-to-image.js":
        "https://cdn.jsdelivr.net/npm/html-to-image@1.11.13/dist/html-to-image.js",
}


@pytest.fixture(scope="session")
def export_libraries():
    libraries = {}
    for requested, pinned in LIBRARIES.items():
        with urllib.request.urlopen(pinned, timeout=60) as response:
            libraries[requested] = response.read()
    return libraries


@pytest.fixture
def export_page(page: Page, base_url, export_libraries):
    for url, body in export_libraries.items():
        page.route(url, lambda route, *, body=body: route.fulfill(
            body=body, content_type="application/javascript"))
    response = page.request.post(f"{base_url}/budget/register", form={
        "username": f"export_{uuid.uuid4().hex[:12]}",
        "password": "testpass123", "password_confirm": "testpass123",
    })
    assert response.ok
    page.goto(f"{base_url}/budget/settings")
    page.wait_for_function("typeof htmlToImage !== 'undefined' && typeof Chart !== 'undefined'")
    page.evaluate("""() => {
        window.exportUrls = {created: [], revoked: []};
        const create = URL.createObjectURL.bind(URL);
        const revoke = URL.revokeObjectURL.bind(URL);
        URL.createObjectURL = blob => {
            const url = create(blob);
            window.exportUrls.created.push(url);
            return url;
        };
        URL.revokeObjectURL = url => {
            window.exportUrls.revoked.push(url);
            revoke(url);
        };
    }""")
    return page


def download_png(page, level, tmp_path):
    with page.expect_download() as downloaded:
        page.locator(f"#export-{level}-btn").click()
    download = downloaded.value
    prefix = "oversigt" if level == "summary" else "detaljer"
    assert re.fullmatch(rf"budget-{prefix}-\d{{4}}-\d{{2}}\.png", download.suggested_filename)
    path = tmp_path / download.suggested_filename
    download.save_as(path)
    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    expect(page.locator(f"#export-{level}-btn")).to_be_enabled()
    expect(page.locator("#export-error")).to_be_hidden()
    expect(page.locator("#export-chart-container")).to_have_count(0)
    page.wait_for_function("() => exportUrls.created.length > 0 && "
                           "exportUrls.created.every(url => exportUrls.revoked.includes(url))")
    return path


@pytest.mark.parametrize("level", ["summary", "detailed"])
@pytest.mark.parametrize("failure", ["reject", "null"])
def test_capture_failure_cleans_up_and_allows_retry(export_page, tmp_path, level, failure):
    page = export_page
    seed_budget(page)
    page.evaluate("""failure => {
        const capture = htmlToImage.toBlob;
        htmlToImage.toBlob = async (...args) => {
            htmlToImage.toBlob = capture;
            if (failure === 'null') return null;
            throw new Error('injected capture failure');
        };
    }""", failure)
    button = page.locator(f"#export-{level}-btn")
    button.click()
    expect(page.locator("#export-error")).to_contain_text("Eksport fejlede. Prøv igen.")
    expect(button).to_be_enabled()
    expect(button).to_contain_text(
        "Oversigt som billede" if level == "summary" else "Detaljeret som billede")
    assert page.evaluate('Object.keys(Chart.instances).length') == 0
    assert page.evaluate('exportUrls.created.length') == 0
    expect(page.locator("#export-chart-container")).to_have_count(0)
    path = download_png(page, level, tmp_path)
    assert png_pixels(page, path)['blue'] > 10000


def seed_budget(page):
    """Use real HTTP writes; no fake export data or image results."""
    origin = page.url.split('/budget/')[0]
    response = page.request.post(f"{origin}/budget/income", form={
        "income_name_0": '<b>Søren & Åse</b>',
        "income_amount_0": "25.000", "income_frequency_0": "monthly",
    })
    assert response.ok
    response = page.request.post(f"{origin}/budget/categories/add", form={
        "name": '<b>Hjem & bolig</b>', "icon": "home",
    })
    assert response.ok
    for category, name, amount in [
        ('<b>Hjem & bolig</b>', '<img src=x onerror="window.exportXss=true">', '8.000'),
        ('Mad', 'Dagligvarer', '2.000'),
    ]:
        response = page.request.post(f"{origin}/budget/expenses/add", form={
            "category": category, "name": name, "amount": amount, "frequency": "monthly",
        })
        assert response.ok


def png_pixels(page, path):
    """Decode the downloaded file itself, not the pre-capture DOM/canvas."""
    return page.evaluate("""async data => {
        const image = new Image();
        image.src = 'data:image/png;base64,' + data;
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = image.width;
        canvas.height = image.height;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(image, 0, 0);
        const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
        let blue = 0, white = 0;
        for (let i = 0; i < pixels.length; i += 4) {
            if (pixels[i] === 59 && pixels[i+1] === 130 && pixels[i+2] === 246) blue++;
            if (pixels[i] > 230 && pixels[i+1] > 230 && pixels[i+2] > 230) white++;
        }
        return {width: image.width, height: image.height, blue, white,
                corner: Array.from(pixels.slice(0, 4))};
    }""", base64.b64encode(path.read_bytes()).decode())


@pytest.mark.parametrize("level", ["summary", "detailed"])
def test_download_contains_chart_and_budget_content(export_page, level, tmp_path):
    page = export_page
    seed_budget(page)
    page.evaluate("""() => {
        document.documentElement.classList.add('dark');
        const capture = htmlToImage.toBlob;
        htmlToImage.toBlob = (node, options) => {
            window.capturedText = node.textContent;
            window.capturedUnsafeNodes = node.querySelectorAll('b, img, script').length;
            return capture(node, options);
        };
    }""")
    path = download_png(page, level, tmp_path)
    pixels = png_pixels(page, path)
    assert pixels['blue'] > 10000, 'Downloaded PNG must retain the doughnut, not just legend dots'
    assert pixels['white'] > 1000, 'Budget headings and values must actually render'
    assert pixels['corner'] == [17, 24, 39, 255]
    assert pixels['width'] >= 800
    text = page.evaluate('window.capturedText')
    for value in ['Budget oversigt', '25.000 kr', '10.000 kr', '15.000 kr', '<b>Hjem & bolig</b>']:
        assert value in text
    assert ('<b>Søren & Åse</b>' in text) == (level == 'detailed')
    assert ('<img src=x onerror="window.exportXss=true">' in text) == (level == 'detailed')
    assert page.evaluate('window.capturedUnsafeNodes') == 0
    assert page.evaluate('window.exportXss === undefined')
    assert page.evaluate('Object.keys(Chart.instances).length') == 0
    page.screenshot(path=str(tmp_path / f'{level}-settings-after-export.png'), full_page=True)


@pytest.mark.parametrize("level", ["summary", "detailed"])
@pytest.mark.parametrize("dark", [False, True])
def test_empty_budget_downloads_readable_png(export_page, tmp_path, level, dark):
    page = export_page
    page.evaluate("dark => document.documentElement.classList.toggle('dark', dark)", dark)
    path = download_png(page, level, tmp_path)
    pixels = png_pixels(page, path)
    assert pixels['width'] >= 800
    assert pixels['height'] > 500
    assert pixels['corner'] == ([17, 24, 39, 255] if dark else [255, 255, 255, 255])
    assert pixels['blue'] == 0
    assert page.evaluate('Object.keys(Chart.instances).length') == 0
