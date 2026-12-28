"""app.py: the parts that work without a display."""

import pytest

pytest.importorskip("tkinter")

import app  # noqa: E402


@pytest.mark.parametrize("packed, expected", [
    (30, 30),
    ((-30) & 0xFFFF, -30),
    ((5 << 16) | ((-7) & 0xFFFF), -7),
    (-1 << 16, 0),
])
def test_touchpad_delta_y_unpacks_the_vertical_part(packed, expected):
    assert app.touchpad_delta_y(packed) == expected
