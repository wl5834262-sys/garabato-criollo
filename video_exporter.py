"""Exportador de cadenas de Garabato Criollo a video MP4 vertical (1080x1920, 9:16)."""

from __future__ import annotations

import base64
import io
import math
import os
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

WIDTH = 1080
HEIGHT = 1920
FPS = 24

# Paleta criolla moderna
BG_TOP = (15, 23, 42)       # Slate 900
BG_BOTTOM = (30, 27, 75)    # Indigo 950
CARD_BG = (24, 33, 58)
CARD_BORDER = (56, 72, 112)
WHITE = (248, 250, 252)
PURE_WHITE = (255, 255, 255)
MUTED = (148, 163, 184)
EC_YELLOW = (250, 204, 21)
EC_BLUE = (37, 99, 235)
EC_RED = (239, 68, 68)
MINT = (52, 211, 153)
AMBER_DARK = (120, 53, 15)

AVATAR_COLORS = [
    (234, 179, 8),
    (37, 99, 235),
    (220, 38, 38),
    (16, 185, 129),
    (168, 85, 247),
    (249, 115, 22),
    (236, 72, 153),
    (6, 182, 212),
]


def _find_ffmpeg() -> str:
    """Localiza el ejecutable de ffmpeg en PATH o mediante imageio-ffmpeg."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError(
            "No se encontró ffmpeg. Instala ffmpeg en el sistema o el paquete imageio-ffmpeg."
        ) from exc


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Carga una fuente TTF compatible con tildes/ñ en Windows, Linux o macOS."""
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _clean_text(text: str) -> str:
    """Conserva caracteres latinos (tildes, ñ, ¿, ¡) y elimina emojis no soportados por TTF."""
    cleaned = "".join(ch for ch in text if ord(ch) < 0x10000)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "..."


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _create_base_background() -> Image.Image:
    """Genera el fondo degradado 1080x1920 con acentos tricolores."""
    y_ratio = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
    r = BG_TOP[0] * (1 - y_ratio) + BG_BOTTOM[0] * y_ratio
    g = BG_TOP[1] * (1 - y_ratio) + BG_BOTTOM[1] * y_ratio
    b = BG_TOP[2] * (1 - y_ratio) + BG_BOTTOM[2] * y_ratio

    arr = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    arr[:, :, 0] = np.repeat(r, WIDTH, axis=1).astype(np.uint8)
    arr[:, :, 1] = np.repeat(g, WIDTH, axis=1).astype(np.uint8)
    arr[:, :, 2] = np.repeat(b, WIDTH, axis=1).astype(np.uint8)

    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Círculos decorativos suaves
    draw.ellipse((-180, -140, 480, 520), fill=(250, 204, 21, 22))
    draw.ellipse((650, 1380, 1280, 2010), fill=(37, 99, 235, 28))
    draw.ellipse((-160, 1200, 340, 1700), fill=(239, 68, 68, 18))

    # Barra tricolor superior
    draw.rectangle((0, 0, 540, 14), fill=EC_YELLOW)
    draw.rectangle((540, 0, 810, 14), fill=EC_BLUE)
    draw.rectangle((810, 0, WIDTH, 14), fill=EC_RED)

    # Barra tricolor inferior
    draw.rectangle((0, HEIGHT - 14, 540, HEIGHT), fill=EC_YELLOW)
    draw.rectangle((540, HEIGHT - 14, 810, HEIGHT), fill=EC_BLUE)
    draw.rectangle((810, HEIGHT - 14, WIDTH, HEIGHT), fill=EC_RED)

    return img


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    """Divide texto en líneas que quepan dentro de `max_width` píxeles."""
    words = text.split()
    if not words:
        return ["..."]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _fit_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_height: int,
    start_size: int = 68,
    min_size: int = 34,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, list[str], int]:
    """Encuentra el mayor tamaño de fuente para que el bloque quepa en el área dada."""
    for size in range(start_size, min_size - 1, -4):
        font = _load_font(size, bold=True)
        lines = _wrap_text(draw, text, font, max_width)
        line_height = int(size * 1.28)
        total_height = len(lines) * line_height
        if total_height <= max_height:
            return font, lines, line_height
    font = _load_font(min_size, bold=True)
    lines = _wrap_text(draw, text, font, max_width)
    return font, lines, int(min_size * 1.28)


def _decode_drawing(data_url: str) -> Image.Image:
    """Decodifica una imagen PNG base64 sobre fondo blanco sólido."""
    if "," in data_url:
        _, b64_part = data_url.split(",", 1)
    else:
        b64_part = data_url
    raw = base64.b64decode(b64_part)
    src = Image.open(io.BytesIO(raw)).convert("RGBA")
    bg = Image.new("RGBA", src.size, (255, 255, 255, 255))
    bg.alpha_composite(src)
    return bg.convert("RGB")


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    cx: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, ...],
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    draw.text((cx - w // 2, y), text, font=font, fill=fill)


def _draw_pill(
    draw: ImageDraw.ImageDraw,
    cx: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    bg_color: tuple[int, ...],
    text_color: tuple[int, ...],
    pad_x: int = 38,
    pad_y: int = 16,
) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    w = tw + pad_x * 2
    h = th + pad_y * 2
    x0 = cx - w // 2
    draw.rounded_rectangle((x0, y, x0 + w, y + h), radius=h // 2, fill=bg_color)
    draw.text((x0 + pad_x, y + pad_y - bbox[1]), text, font=font, fill=text_color)
    return y + h


def _draw_player_badge(
    draw: ImageDraw.ImageDraw,
    cx: int,
    y: int,
    author_name: str,
    color_idx: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> int:
    clean_name = _clean_text(author_name)[:22]
    label = f"Por {clean_name}"
    bbox = draw.textbbox((0, 0), label, font=font)
    tw = bbox[2] - bbox[0]
    avatar_size = 58
    total_w = avatar_size + 18 + tw + 44
    x0 = cx - total_w // 2
    h = 78

    draw.rounded_rectangle(
        (x0, y, x0 + total_w, y + h),
        radius=h // 2,
        fill=(30, 41, 59, 235),
        outline=CARD_BORDER,
        width=2,
    )

    av_x = x0 + 12
    av_y = y + (h - avatar_size) // 2
    av_color = AVATAR_COLORS[color_idx % len(AVATAR_COLORS)]
    draw.ellipse((av_x, av_y, av_x + avatar_size, av_y + avatar_size), fill=av_color)

    initial = clean_name[:1].upper() if clean_name else "?"
    init_font = _load_font(30, bold=True)
    ib = draw.textbbox((0, 0), initial, font=init_font)
    iw = ib[2] - ib[0]
    ih = ib[3] - ib[1]
    draw.text(
        (av_x + (avatar_size - iw) // 2, av_y + (avatar_size - ih) // 2 - ib[1]),
        initial,
        font=init_font,
        fill=PURE_WHITE,
    )

    text_y = y + (h - (bbox[3] - bbox[1])) // 2 - bbox[1]
    draw.text((av_x + avatar_size + 18, text_y), label, font=font, fill=WHITE)
    return y + h


def _draw_progress_dots(
    draw: ImageDraw.ImageDraw,
    cx: int,
    y: int,
    current_idx: int,
    total: int,
) -> None:
    dot_r = 10
    gap = 34
    total_w = (total - 1) * gap
    start_x = cx - total_w // 2
    for i in range(total):
        x = start_x + i * gap
        if i == current_idx:
            draw.rounded_rectangle(
                (x - 18, y - dot_r, x + 18, y + dot_r),
                radius=dot_r,
                fill=EC_YELLOW,
            )
        elif i < current_idx:
            draw.ellipse((x - dot_r, y - dot_r, x + dot_r, y + dot_r), fill=MINT)
        else:
            draw.ellipse((x - dot_r, y - dot_r, x + dot_r, y + dot_r), fill=(71, 85, 105))


def _render_intro_card(owner_name: str, total_steps: int) -> Image.Image:
    """Pre-renderiza la tarjeta de portada."""
    card = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card, "RGBA")

    title_font = _load_font(86, bold=True)
    sub_font = _load_font(40, bold=False)
    pill_font = _load_font(36, bold=True)
    owner_font = _load_font(54, bold=True)
    count_font = _load_font(36, bold=True)

    _draw_pill(
        draw,
        WIDTH // 2,
        420,
        "EDICION ECUADOR",
        pill_font,
        EC_YELLOW,
        (15, 23, 42),
    )

    _draw_centered_text(draw, WIDTH // 2, 540, "GARABATO", title_font, PURE_WHITE)
    _draw_centered_text(draw, WIDTH // 2, 640, "CRIOLLO", title_font, EC_YELLOW)
    _draw_centered_text(
        draw,
        WIDTH // 2,
        765,
        "Telefono descompuesto con sabor nacional",
        sub_font,
        MUTED,
    )

    # Tarjeta central de historia
    box_x0, box_y0, box_x1, box_y1 = 110, 900, WIDTH - 110, 1290
    draw.rounded_rectangle(
        (box_x0, box_y0, box_x1, box_y1),
        radius=44,
        fill=(24, 33, 58, 240),
        outline=EC_BLUE,
        width=4,
    )
    _draw_centered_text(draw, WIDTH // 2, 965, "La cadena de", sub_font, MUTED)
    _draw_centered_text(
        draw,
        WIDTH // 2,
        1040,
        _clean_text(owner_name)[:20],
        owner_font,
        PURE_WHITE,
    )
    _draw_pill(
        draw,
        WIDTH // 2,
        1155,
        f"{total_steps} pasos de puro caos",
        count_font,
        (37, 99, 235, 230),
        PURE_WHITE,
    )

    _draw_centered_text(
        draw,
        WIDTH // 2,
        1520,
        "Asi empezo... y asi termino!",
        _load_font(42, bold=True),
        WHITE,
    )
    return card


def _render_step_card(
    step: dict[str, Any],
    step_idx: int,
    total_steps: int,
) -> Image.Image:
    """Pre-renderiza la tarjeta de un paso (frase inicial, dibujo o adivinanza)."""
    card = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card, "RGBA")

    brand_font = _load_font(34, bold=True)
    badge_font = _load_font(34, bold=True)
    player_font = _load_font(38, bold=True)
    footer_font = _load_font(34, bold=True)

    _draw_centered_text(draw, WIDTH // 2, 90, "GARABATO CRIOLLO", brand_font, MUTED)
    _draw_progress_dots(draw, WIDTH // 2, 165, step_idx, total_steps)

    kind = step.get("kind", "prompt")
    author = step.get("author_name", "Pana")
    content = step.get("content", "")

    if kind == "prompt":
        pill_label = f"RONDA {step_idx + 1}  •  FRASE INICIAL"
        pill_bg = EC_YELLOW
        pill_fg = (15, 23, 42)
        accent = EC_YELLOW
        footer_msg = "A ver como dibujan esto pues..."
    elif kind == "drawing":
        pill_label = f"RONDA {step_idx + 1}  •  DIBUJO"
        pill_bg = EC_BLUE
        pill_fg = PURE_WHITE
        accent = EC_BLUE
        footer_msg = "Obra de arte certificada"
    else:
        pill_label = f"RONDA {step_idx + 1}  •  ADIVINANZA"
        pill_bg = EC_RED
        pill_fg = PURE_WHITE
        accent = EC_RED
        footer_msg = "Esto fue lo que entendio..."

    next_y = _draw_pill(draw, WIDTH // 2, 225, pill_label, badge_font, pill_bg, pill_fg)
    next_y = _draw_player_badge(draw, WIDTH // 2, next_y + 28, author, step_idx, player_font)

    card_top = next_y + 44
    card_bottom = 1610
    card_left = 70
    card_right = WIDTH - 70

    # Sombra de tarjeta
    draw.rounded_rectangle(
        (card_left + 10, card_top + 14, card_right + 10, card_bottom + 14),
        radius=44,
        fill=(0, 0, 0, 95),
    )

    if kind == "drawing":
        draw.rounded_rectangle(
            (card_left, card_top, card_right, card_bottom),
            radius=44,
            fill=PURE_WHITE,
            outline=accent,
            width=6,
        )
        try:
            drawing_img = _decode_drawing(content)
            inner_pad = 36
            avail_w = (card_right - card_left) - inner_pad * 2
            avail_h = (card_bottom - card_top) - inner_pad * 2
            scale = min(avail_w / drawing_img.width, avail_h / drawing_img.height)
            new_w = max(1, int(drawing_img.width * scale))
            new_h = max(1, int(drawing_img.height * scale))
            resized = drawing_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            paste_x = card_left + (card_right - card_left - new_w) // 2
            paste_y = card_top + (card_bottom - card_top - new_h) // 2
            card.paste(resized, (paste_x, paste_y))
        except Exception:
            err_font = _load_font(40, bold=True)
            _draw_centered_text(
                draw, WIDTH // 2, (card_top + card_bottom) // 2, "Dibujo no disponible", err_font, MUTED
            )
    else:
        draw.rounded_rectangle(
            (card_left, card_top, card_right, card_bottom),
            radius=44,
            fill=(24, 33, 58, 245),
            outline=accent,
            width=5,
        )
        quote_font = _load_font(120, bold=True)
        draw.text((card_left + 44, card_top + 18), "“", font=quote_font, fill=accent)

        clean = _clean_text(content)
        max_tw = (card_right - card_left) - 120
        max_th = (card_bottom - card_top) - 220
        text_font, lines, line_h = _fit_wrapped_text(draw, clean, max_tw, max_th, start_size=70, min_size=36)
        block_h = len(lines) * line_h
        start_ty = card_top + ((card_bottom - card_top) - block_h) // 2
        for idx, line in enumerate(lines):
            _draw_centered_text(draw, WIDTH // 2, start_ty + idx * line_h, line, text_font, PURE_WHITE)

    _draw_centered_text(draw, WIDTH // 2, 1680, footer_msg, footer_font, MUTED)
    return card


def _render_outro_card(steps: list[dict[str, Any]]) -> Image.Image:
    """Pre-renderiza la comparación final: Frase original vs Resultado final."""
    card = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card, "RGBA")

    title_font = _load_font(54, bold=True)
    pill_font = _load_font(32, bold=True)
    _draw_centered_text(draw, WIDTH // 2, 110, "EXPECTATIVA vs. REALIDAD", title_font, EC_YELLOW)

    first_step = steps[0]
    last_step = steps[-1]

    # Tarjeta superior (Inicio)
    top_box = (80, 230, WIDTH - 80, 740)
    draw.rounded_rectangle(top_box, radius=38, fill=(24, 33, 58, 245), outline=EC_YELLOW, width=4)
    _draw_pill(draw, WIDTH // 2, 265, "COMO EMPEZO", pill_font, EC_YELLOW, (15, 23, 42), pad_x=28, pad_y=10)
    first_txt = _clean_text(first_step.get("content", ""))
    f_font, f_lines, f_lh = _fit_wrapped_text(draw, first_txt, WIDTH - 260, 320, start_size=50, min_size=30)
    start_y = 370 + max(0, (320 - len(f_lines) * f_lh) // 2)
    for i, line in enumerate(f_lines):
        _draw_centered_text(draw, WIDTH // 2, start_y + i * f_lh, line, f_font, PURE_WHITE)

    # Flecha central
    arrow_font = _load_font(54, bold=True)
    _draw_centered_text(draw, WIDTH // 2, 770, "Y TERMINO EN...", arrow_font, MINT)

    # Tarjeta inferior (Final)
    bot_box = (80, 865, WIDTH - 80, 1580)
    if last_step.get("kind") == "drawing":
        draw.rounded_rectangle(bot_box, radius=38, fill=PURE_WHITE, outline=EC_RED, width=5)
        try:
            d_img = _decode_drawing(last_step.get("content", ""))
            avail_w = (bot_box[2] - bot_box[0]) - 60
            avail_h = (bot_box[3] - bot_box[1]) - 120
            scale = min(avail_w / d_img.width, avail_h / d_img.height)
            nw, nh = max(1, int(d_img.width * scale)), max(1, int(d_img.height * scale))
            resized = d_img.resize((nw, nh), Image.Resampling.LANCZOS)
            px = bot_box[0] + ((bot_box[2] - bot_box[0]) - nw) // 2
            py = bot_box[1] + 95 + (avail_h - nh) // 2
            card.paste(resized, (px, py))
        except Exception:
            pass
        _draw_pill(draw, WIDTH // 2, 895, "EL RESULTADO FINAL", pill_font, EC_RED, PURE_WHITE, pad_x=28, pad_y=10)
    else:
        draw.rounded_rectangle(bot_box, radius=38, fill=(24, 33, 58, 245), outline=EC_RED, width=5)
        _draw_pill(draw, WIDTH // 2, 905, "EL RESULTADO FINAL", pill_font, EC_RED, PURE_WHITE, pad_x=28, pad_y=10)
        last_txt = _clean_text(last_step.get("content", ""))
        l_font, l_lines, l_lh = _fit_wrapped_text(draw, last_txt, WIDTH - 260, 440, start_size=56, min_size=32)
        start_ly = 1030 + max(0, (440 - len(l_lines) * l_lh) // 2)
        for i, line in enumerate(l_lines):
            _draw_centered_text(draw, WIDTH // 2, start_ly + i * l_lh, line, l_font, PURE_WHITE)

    _draw_centered_text(
        draw, WIDTH // 2, 1685, "Juega Garabato Criollo con tus panas", _load_font(38, bold=True), WHITE
    )
    return card


def _compose_slide_frame(
    base_bg: Image.Image,
    card: Image.Image,
    static_arr: np.ndarray,
    frame_idx: int,
    total_frames: int,
    accent_bar_color: tuple[int, int, int],
) -> bytes:
    """Compone un frame animado con entrada suave y barra de progreso inferior."""
    anim_frames = 8
    progress = (frame_idx + 1) / max(1, total_frames)
    bar_w = int((WIDTH - 140) * progress)

    if frame_idx < anim_frames:
        t = _ease_out_cubic((frame_idx + 1) / anim_frames)
        y_offset = int((1.0 - t) * 70)
        frame = base_bg.copy()
        frame.paste(card, (0, y_offset), card)
        draw = ImageDraw.Draw(frame)
        draw.rounded_rectangle((70, 1810, WIDTH - 70, 1826), radius=8, fill=(51, 65, 85))
        if bar_w > 16:
            draw.rounded_rectangle((70, 1810, 70 + bar_w, 1826), radius=8, fill=accent_bar_color)
        return frame.tobytes()

    frame_arr = static_arr.copy()
    frame_arr[1810:1826, 70 : WIDTH - 70] = (51, 65, 85)
    if bar_w > 0:
        frame_arr[1810:1826, 70 : 70 + bar_w] = accent_bar_color
    return frame_arr.tobytes()


def _synthesize_soundtrack(duration_sec: float, transition_times: list[float], wav_path: Path) -> None:
    """Genera una pista musical alegre con tonos de transición en WAV estéreo."""
    sample_rate = 44100
    total_samples = int(duration_sec * sample_rate) + sample_rate
    t = np.arange(total_samples, dtype=np.float32) / sample_rate

    # Progresión alegre estilo marimba (Do - Sol - La m - Fa en pentatónica cálida)
    notes_hz = [261.63, 329.63, 392.00, 523.25, 392.00, 329.63, 293.66, 392.00]
    beat_sec = 0.28
    audio = np.zeros(total_samples, dtype=np.float32)

    num_beats = int(duration_sec / beat_sec) + 2
    for b in range(num_beats):
        start = int(b * beat_sec * sample_rate)
        if start >= total_samples:
            break
        freq = notes_hz[b % len(notes_hz)]
        note_len = min(int(0.32 * sample_rate), total_samples - start)
        nt = np.arange(note_len, dtype=np.float32) / sample_rate
        env = np.exp(-nt * 10.5)
        tone = (
            0.55 * np.sin(2.0 * math.pi * freq * nt)
            + 0.25 * np.sin(2.0 * math.pi * (freq * 2.0) * nt)
        ) * env
        audio[start : start + note_len] += tone * 0.22

    # Pulsos suaves de percusión en cada cambio de tarjeta
    for tt in transition_times:
        start = int(tt * sample_rate)
        if start >= total_samples:
            continue
        pop_len = min(int(0.14 * sample_rate), total_samples - start)
        pt = np.arange(pop_len, dtype=np.float32) / sample_rate
        sweep_freq = 440.0 + 360.0 * (pt / 0.14)
        pop = np.sin(2.0 * math.pi * sweep_freq * pt) * np.exp(-pt * 22.0)
        audio[start : start + pop_len] += pop * 0.35

    # Fade out final
    fade_len = min(int(0.6 * sample_rate), total_samples)
    if fade_len > 0:
        audio[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)

    audio = np.clip(audio, -0.85, 0.85)
    pcm = (audio * 32767.0).astype(np.int16)
    stereo = np.column_stack((pcm, pcm)).ravel()

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo.tobytes())


def export_chain_to_mp4(chain_data: dict[str, Any], output_path: str | Path) -> Path:
    """Renderiza una cadena completa de Garabato Criollo a MP4 vertical (1080x1920)."""
    steps: list[dict[str, Any]] = chain_data.get("steps") or []
    if not steps:
        raise ValueError("La cadena no tiene pasos para exportar.")

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = _find_ffmpeg()

    owner_name = str(chain_data.get("owner_name") or "Pana")
    base_bg = _create_base_background()

    # Definir segmentos (card, num_frames, bar_color)
    segments: list[tuple[Image.Image, int, tuple[int, int, int]]] = []
    segments.append((_render_intro_card(owner_name, len(steps)), int(1.8 * FPS), EC_YELLOW))

    for idx, step in enumerate(steps):
        kind = step.get("kind", "prompt")
        dur = 3.0 if kind == "drawing" else 2.6
        color = EC_BLUE if kind == "drawing" else (EC_YELLOW if kind == "prompt" else EC_RED)
        segments.append((_render_step_card(step, idx, len(steps)), int(dur * FPS), color))

    segments.append((_render_outro_card(steps), int(3.0 * FPS), MINT))

    total_frames = sum(seg[1] for seg in segments)
    total_duration = total_frames / FPS

    transition_times: list[float] = []
    acc_frames = 0
    for _, n_frames, _ in segments:
        transition_times.append(acc_frames / FPS)
        acc_frames += n_frames

    with tempfile.TemporaryDirectory(prefix="garabato_vid_") as tmp_dir:
        wav_path = Path(tmp_dir) / "soundtrack.wav"
        stderr_path = Path(tmp_dir) / "ffmpeg_stderr.log"
        _synthesize_soundtrack(total_duration, transition_times, wav_path)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-nostats",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-s",
            f"{WIDTH}x{HEIGHT}",
            "-pix_fmt",
            "rgb24",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-i",
            str(wav_path),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "22",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_file),
        ]

        with open(stderr_path, "wb") as err_fh:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=err_fh,
            )
            assert proc.stdin is not None
            try:
                for card, n_frames, bar_color in segments:
                    static_slide = base_bg.copy()
                    static_slide.paste(card, (0, 0), card)
                    static_arr = np.asarray(static_slide, dtype=np.uint8)
                    for f_idx in range(n_frames):
                        raw_frame = _compose_slide_frame(
                            base_bg, card, static_arr, f_idx, n_frames, bar_color
                        )
                        proc.stdin.write(raw_frame)
                proc.stdin.close()
            except BrokenPipeError:
                pass

            returncode = proc.wait(timeout=180)
        if returncode != 0:
            err_msg = stderr_path.read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg falló al exportar el video: {err_msg[-600:]}")

    return output_file
