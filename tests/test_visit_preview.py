from PIL import Image

from neko_visit.preview import PreviewReceipt, VisitPreview, nearby_host_x


def test_actual_applications_are_only_captured_during_explicit_sharing():
    wallpaper = Image.new("RGB", (100, 80), "blue")
    calls = []

    def capture(rect):
        calls.append(rect)
        return Image.new("RGB", (rect[2], rect[3]), "red")

    preview = VisitPreview(40, 30)
    assert preview.frame(wallpaper, (50, 40), [], capture).getpixel((0, 0)) == (0, 0, 255)
    assert calls == []

    preview.share_applications()
    assert preview.frame(wallpaper, (50, 40), [], capture).getpixel((0, 0)) == (255, 0, 0)
    assert calls == [(30, 25, 40, 30)]

    preview.end_visit()
    assert preview.frame(wallpaper, (50, 40), [], capture).getpixel((0, 0)) == (0, 0, 255)
    assert len(calls) == 1


def test_host_cat_stays_in_the_visitors_small_view():
    assert nearby_host_x(500, 1000) == 610
    assert nearby_host_x(950, 1000) == 840


def test_cat_at_screen_edge_is_visible_without_leaking_apps():
    wallpaper = Image.new("RGB", (100, 80), "blue")
    cat = Image.new("RGBA", (20, 20), "orange")
    preview = VisitPreview(40, 30)

    def forbidden_capture(_rect):
        raise AssertionError("預設模式不得擷取應用程式")

    frame = preview.frame(wallpaper, (0, 79), [(cat, -10, 60)], forbidden_capture)
    assert frame.getpixel((0, 10)) == (255, 165, 0)


def test_stop_sharing_rejects_older_captured_frames():
    receipt = PreviewReceipt()
    assert receipt.accept_frame(revision=0, sharing=False)
    receipt.change_mode(revision=1, sharing=True)
    assert receipt.accept_frame(revision=1, sharing=True)
    receipt.change_mode(revision=2, sharing=False)
    assert not receipt.accept_frame(revision=1, sharing=True)
    assert receipt.accept_frame(revision=2, sharing=False)
