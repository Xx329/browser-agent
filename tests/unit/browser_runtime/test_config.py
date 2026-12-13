import pytest

from browser_agent.browser_runtime import (
    BrowserRuntimeConfig,
    BrowserRuntimeError,
    BrowserRuntimeErrorCode,
)


def test_valid_config() -> None:
    config = BrowserRuntimeConfig(
        headless=False,
        default_timeout_ms=500,
        navigation_timeout_ms=1_000,
        viewport_width=800,
        viewport_height=600,
    )

    assert config.headless is False
    assert config.default_timeout_ms == 500
    assert config.navigation_timeout_ms == 1_000
    assert config.viewport_width == 800
    assert config.viewport_height == 600


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("default_timeout_ms", 0),
        ("default_timeout_ms", -1),
        ("navigation_timeout_ms", 0),
        ("navigation_timeout_ms", -1),
    ],
)
def test_invalid_timeout(field: str, value: int) -> None:
    with pytest.raises(BrowserRuntimeError) as captured:
        BrowserRuntimeConfig(**{field: value})  # type: ignore[arg-type]

    assert captured.value.code is BrowserRuntimeErrorCode.INVALID_ARGUMENT
    assert captured.value.operation == "config"
    assert captured.value.recoverable is False


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("viewport_width", 0),
        ("viewport_width", -1),
        ("viewport_height", 0),
        ("viewport_height", -1),
    ],
)
def test_invalid_viewport(field: str, value: int) -> None:
    with pytest.raises(BrowserRuntimeError) as captured:
        BrowserRuntimeConfig(**{field: value})  # type: ignore[arg-type]

    assert captured.value.code is BrowserRuntimeErrorCode.INVALID_ARGUMENT


def test_bool_is_not_accepted_as_integer_config() -> None:
    with pytest.raises(BrowserRuntimeError) as captured:
        BrowserRuntimeConfig(default_timeout_ms=True)

    assert captured.value.code is BrowserRuntimeErrorCode.INVALID_ARGUMENT

