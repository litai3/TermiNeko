from neko_terminal.animation import state
from neko_visit.cat_image import cat_sprite


def test_existing_cat_animation_can_be_drawn_as_transparent_desktop_sprite():
    frame = state(None, 1000, 48)
    image = cat_sprite(frame)
    assert image.mode == "RGBA"
    assert image.size == (96, 64)
    assert image.getbbox() is not None
    assert image.getpixel((0, 0))[3] == 0
