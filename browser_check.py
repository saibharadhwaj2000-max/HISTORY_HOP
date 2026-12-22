"""Capture the running local app with Playwright and Microsoft Edge."""
from pathlib import Path
from playwright.sync_api import sync_playwright


def capture():
    Path("docs").mkdir(exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://127.0.0.1:8500/", wait_until="networkidle")
        page.screenshot(path="docs/home.png")
        page.fill("#historyTopic", "Artificial Intelligence")
        page.click("#exploreBtn")
        page.locator("#timeline article").first.wait_for(timeout=180000)
        page.wait_for_timeout(1000)
        print(page.inner_text("#resultSummary"))
        page.screenshot(path="docs/timeline.png")
        page.click("#askScout")
        page.fill("#scoutQuestion", "Summarize this timeline")
        with page.expect_response("**/api/chat", timeout=45000) as response:
            page.press("#scoutQuestion", "Enter")
        reply = response.value.json()["answer"]
        page.locator("#scoutLog").get_by_text(reply[:30]).first.wait_for()
        page.screenshot(path="docs/chat.png")
        page.click("#closeScout")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()


def dashboard(url):
    """Exercise browser interactions without depending on a changing news feed."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 860})
        errors, searches = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        articles = [dict(id=str(i), title=f"Research update {i}", topic="Solar power",
                         category="Science" if i % 2 else "Business", keywords=["energy"],
                         source="Fixture" if i < 10 else "Other", published_at=None,
                         url=f"https://example.org/{i}") for i in range(12)]
        payload = dict(articles=articles, categories=["Business", "Science"],
                       errors={}, collected_at="2026-12-21T00:00:00Z")
        def unified(route):
            searches.append(route.request.url)
            request = route.request.post_data_json
            scope = request["scope"]
            timeline = [dict(date=str(year), title="Solar power", description="Fixture",
                             url="https://example.org/evidence") for year in (1990, 1980)]
            route.fulfill(json=dict(
                success=True, query=request["query"], scope=scope,
                category=request.get("category"), source=request.get("source"),
                news=[articles[3]], has_more=False, offset=0,
                categories=["Business", "Science"], sources=["Fixture", "Other"],
                timeline=timeline if scope == "all" else [],
                history_status="complete" if scope == "all" else "not_requested",
                history=dict(success=True, method="Source text", timeline=timeline)
                    if scope == "all" else None,
            ))
        page.route("**/api/news", lambda route: route.fulfill(json=payload))
        page.route("**/api/news/status", lambda route: route.fulfill(json={}))
        page.route("**/api/news/refresh", lambda route: route.fulfill(status=503, json={}))
        page.route("**/api/search", unified)
        page.goto(url)
        page.click("#moreStories")
        assert page.locator("#cards article").count() == 12
        page.select_option("#publisher", value="Fixture")
        page.click('#categories button:text-is("Science")')
        assert page.locator("#cards article").count() == 5
        page.fill("#historyTopic", "energy update 3")
        page.check('input[name="searchScope"][value="recent"]')
        page.click("#exploreBtn")
        page.wait_for_selector("#cards article")
        assert page.locator("#cards article").count() == 1, (
            page.input_value("#historyTopic"), page.locator("#cards h2").all_text_contents(), searches, errors)
        assert len(searches) == 1 and searches[0].endswith("/api/search")
        page.check('input[name="searchScope"][value="all"]')
        page.click("#exploreBtn")
        page.wait_for_selector("#timeline article")
        assert len(searches) == 2
        assert page.locator(".event-year").all_text_contents() == ["1980", "1990"]
        page.locator("#timeline .further-btn").first.click()
        assert page.locator("#timeline article:visible").count() == 1
        page.click(".year-reset")
        assert page.locator("#timeline article:visible").count() == 2
        page.set_viewport_size({"width": 390, "height": 844})
        page.click("#clearFilters")
        page.click("#updateFeed")
        page.wait_for_selector("#feedStatus:has-text('Refresh failed')")
        assert page.locator("#cards article").count() == 9
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()
        print("Dashboard checks passed")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--dashboard", metavar="URL")
    args = parser.parse_args()
    if args.dashboard:
        dashboard(args.dashboard)
    else:
        capture()
