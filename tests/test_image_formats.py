"""Formatos de imagem aceitos: identificação pelo conteúdo, orientação EXIF, cor e rejeições com mensagem clara."""

import io

import numpy as np
import pytest
from PIL import Image

from app.services.storage import ACCEPTED_FORMATS, InvalidImage, load_image

from .conftest import API
from .images import grape_cluster


def _encode(img: Image.Image, fmt: str, orientation: int | None = None, **kw) -> bytes:
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        kw["exif"] = exif.tobytes()
    out = io.BytesIO()
    img.save(out, fmt, **kw)
    return out.getvalue()


def _striped() -> Image.Image:
    """Retângulo deitado, vermelho, com uma faixa verde à esquerda: revela rotação e troca de canais."""
    img = Image.new("RGB", (400, 200), (200, 30, 60))
    img.paste((10, 200, 10), (0, 0, 100, 200))
    return img


def _close(pixel, expected, tol=12) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(pixel, expected))


def test_accepted_formats_list():
    assert ACCEPTED_FORMATS == ["JPEG", "PNG", "WEBP", "HEIC/HEIF", "AVIF", "BMP", "TIFF"]


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "HEIF", "AVIF", "TIFF"])
def test_formats_open_as_rgb_and_follow_exif_orientation(fmt):
    img = load_image(_encode(_striped(), fmt, orientation=6))  # 6 = girar 90° no sentido horário
    assert img.mode == "RGB" and img.size == (200, 400)
    assert _close(img.getpixel((100, 10)), (10, 200, 10))  # a faixa verde da esquerda foi para o topo
    assert _close(img.getpixel((100, 390)), (200, 30, 60))


def test_bmp_without_exif():
    img = load_image(_encode(_striped(), "BMP"))
    assert img.size == (400, 200) and _close(img.getpixel((10, 10)), (10, 200, 10))


def test_large_heic_is_reduced_like_jpeg():
    assert load_image(_encode(Image.new("RGB", (3000, 2000), (90, 30, 80)), "HEIF")).size == (1600, 1067)


@pytest.mark.parametrize("fmt", ["TIFF", "PNG"])
def test_16_bit_images_are_rescaled_not_saturated(fmt):
    ramp = np.linspace(0, 65535, 200 * 100).reshape(100, 200).astype(np.uint16)
    img = load_image(_encode(Image.fromarray(ramp), fmt))
    assert img.getpixel((0, 0)) == (0, 0, 0) and img.getpixel((199, 99)) == (255, 255, 255)
    assert 100 < img.getpixel((100, 50))[0] < 155


def test_transparency_becomes_white_not_black():
    img = load_image(_encode(Image.new("RGBA", (100, 100), (0, 0, 0, 0)), "PNG"))
    assert img.getpixel((5, 5)) == (255, 255, 255)


def test_multipage_tiff_uses_first_page():
    data = _encode(_striped(), "TIFF", save_all=True, append_images=[Image.new("RGB", (400, 200), (0, 0, 255))])
    assert _close(load_image(data).getpixel((300, 100)), (200, 30, 60))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (_encode(Image.new("RGB", (100, 100)), "GIF"), "formato de imagem não é aceito"),
        (b"%PDF-1.4 arquivo que nao e imagem", "pode estar danificado"),
        (b"\xff\xd8\xff\xe0" + b"0" * 200, "danificado"),
        (_encode(_striped(), "JPEG")[:900], "danificado"),
        (_encode(Image.new("RGB", (40, 300)), "PNG"), "pequena demais"),
    ],
    ids=["gif", "pdf", "jpeg-cabecalho", "jpeg-cortado", "pequena"],
)
def test_rejections_have_clear_messages(data, message):
    with pytest.raises(InvalidImage, match=message):
        load_image(data)


def test_ingest_accepts_heic_and_rejects_gif_by_content(client, operador_headers, sensor):
    heic = _encode(grape_cluster(), "HEIF")
    res = client.post(f"{API}/ingest", data={"sensor_id": "T-001", "captured_at": "2026-10-05T08:00:00-03:00"},
                      files={"image": ("IMG_0001.HEIC", heic, "image/heic")}, headers=operador_headers)
    assert res.status_code == 201, res.text
    assert res.json()["clustersDetected"] == 1
    gif_named_jpg = _encode(Image.new("RGB", (100, 100)), "GIF")
    res = client.post(f"{API}/ingest", data={"sensor_id": "T-001"}, files={"image": ("foto.jpg", gif_named_jpg, "image/jpeg")}, headers=operador_headers)
    assert res.status_code == 415 and res.json()["detail"] == "Este formato de imagem não é aceito. Envie a foto em JPG, JPEG, PNG, WEBP, HEIC, HEIF, AVIF, BMP ou TIFF."
