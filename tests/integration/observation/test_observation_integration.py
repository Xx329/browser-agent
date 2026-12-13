from datetime import UTC, datetime

import pytest

from browser_agent.browser_runtime import BrowserRuntime
from browser_agent.observation import ObservationLayer


@pytest.mark.asyncio
async def test_observe_main_document(browser_test_server: str) -> None:
    url = f"{browser_test_server}/observation.html"
    async with BrowserRuntime() as runtime:
        await runtime.navigate(url)
        await runtime.fill("#search", "user-entered fixture value")
        started_at = datetime.now(UTC)
        observation = await ObservationLayer(runtime).observe()

    assert observation.url == url
    assert observation.title == "Observation Fixture"
    assert "Visible observation text" in observation.visible_text
    assert "Hidden observation text" not in observation.visible_text
    assert "Hidden by visibility" not in observation.visible_text
    assert "user-entered fixture value" not in observation.visible_text
    assert observation.screenshot_reference is None
    assert observation.timestamp.tzinfo == UTC
    assert started_at <= observation.timestamp <= datetime.now(UTC)

    elements = observation.interactive_elements
    assert [
        (item.dom_id, item.tag, item.role, item.label, item.disabled)
        for item in elements
    ] == [
        ("update", "button", "button", "Update page", False),
        ("search", "input", "searchbox", "Search label", False),
        ("checkout", "div", "button", "Checkout label", True),
        ("agree", "input", "checkbox", "Agree", True),
        ("choices", "select", "listbox", "Choices", False),
        ("next-page", "a", "link", "Next page", False),
    ]


@pytest.mark.asyncio
async def test_observe_refreshes_after_action_and_navigation(
    browser_test_server: str,
) -> None:
    url = f"{browser_test_server}/observation.html"
    async with BrowserRuntime() as runtime:
        layer = ObservationLayer(runtime)
        await runtime.navigate(url)
        before = await layer.observe()
        await runtime.click("#update")
        after = await layer.observe()
        await runtime.click("#next-page")
        next_page = await layer.observe()

    assert "Before click" in before.visible_text
    assert after.url == before.url
    assert "After click" in after.visible_text
    assert "Before click" not in after.visible_text
    assert next_page.url == f"{browser_test_server}/page2.html"
    assert next_page.title != before.title
    assert "After click" not in next_page.visible_text


@pytest.mark.asyncio
async def test_observation_limits_text_and_control_count(
    browser_test_server: str,
) -> None:
    async with BrowserRuntime() as runtime:
        await runtime.navigate(f"{browser_test_server}/observation.html?large")
        observation = await ObservationLayer(runtime).observe()

    assert len(observation.visible_text) == 12_000
    assert len(observation.interactive_elements) == 100
    assert observation.interactive_elements[-1].dom_id == "extra-93"


@pytest.mark.asyncio
async def test_snapshot_does_not_split_surrogate_pair(browser_test_server: str) -> None:
    async with BrowserRuntime() as runtime:
        await runtime.navigate(f"{browser_test_server}/observation.html?unicode")
        snapshot = await runtime.capture_page_snapshot(
            max_text_characters=2, max_elements=1
        )

    assert snapshot.visible_text == "A"
