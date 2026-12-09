from openagi_desktop.dpi import enable_dpi_awareness


def test_enable_dpi_awareness_idempotent():
    enable_dpi_awareness()
    enable_dpi_awareness()
