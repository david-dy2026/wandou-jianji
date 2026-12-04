#!/usr/bin/env python3
"""
Wandou Video Engine - Style 2 (wandou-zazhi) Config-Driven Renderer (render_style2.py).
Supports all 4 presets on 1440x1080 30fps:
  - A      (豌豆活力波点版: cream polka dots + hard shadows + left 1/3 browser PiP)
  - B      (豌豆圆形杂志版: 5-act dot grid + soft shadows + bottom-left circular PiP)
  - C_plus (杂志实战 Plus 版: B + top yellow-border banner + left macOS browser + right progressive cards)
  - AB     (混搭: B magazine canvas + A left 1/3 rectangle PiP)

AI writes a compact 50-100 line plan.json instead of 1,000 lines of Pillow/ffmpeg code!

Usage:
  python3 render_style2.py "<plan.json>"
"""
import json
import os
import subprocess
import sys
from PIL import Image, ImageDraw, ImageFilter

from common import (
    FFMPEG,
    apply_privacy_blurs,
    draw_arrow_right,
    draw_check,
    draw_cross,
    draw_hard_shadow_box,
    draw_soft_shadow_box,
    get_video_encoder_args,
    load_font,
    make_verify_sheet,
    measure_text,
    parse_highlight_text,
    probe_video,
    strip_urls,
    synthesize_lofi_bgm,
    synthesize_sfx_track,
    wrap_plain_text,
)

W, H = 1440, 1080

# 5-act subtle editorial dot-grid palettes (B / C_plus / AB)
ACT_PALETTES = {
    0: ((247, 244, 238), (229, 224, 214)),  # 00 Warm ivory
    1: ((242, 244, 247), (222, 227, 234)),  # 01 Editorial gray
    2: ((246, 241, 234), (228, 219, 208)),  # 02 Warm sand
    3: ((241, 245, 242), (220, 229, 223)),  # 03 Soft sage
    4: ((247, 243, 236), (229, 223, 212)),  # 04 Warm cream
}

CHARCOAL = (28, 28, 30, 255)
MUTED = (108, 112, 120, 255)
TERRACOTTA = (217, 74, 56, 255)
RED_SOFT = (253, 240, 238, 255)
BLUE = (59, 124, 196, 255)
BLUE_SOFT = (234, 242, 250, 255)
GREEN = (46, 139, 87, 255)
GREEN_SOFT = (232, 245, 238, 255)
YELLOW_HI = (252, 211, 77, 255)
YELLOW_SOFT = (254, 246, 220, 255)
CARD_BORDER = (224, 220, 212, 255)


def make_dot_background(preset: str, act: int) -> Image.Image:
    """Create 1440x1080 RGBA background canvas with fine dot-grid or polka dots."""
    if preset == "A":
        bg_rgb, dot_rgb = (250, 244, 230), (224, 213, 190)
        img = Image.new("RGBA", (W, H), bg_rgb + (255,))
        d = ImageDraw.Draw(img)
        for y in range(18, H, 36):
            for x in range(18, W, 36):
                d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=dot_rgb + (255,))
        return img

    bg_rgb, dot_rgb = ACT_PALETTES.get(act % 5, ACT_PALETTES[0])
    img = Image.new("RGBA", (W, H), bg_rgb + (255,))
    d = ImageDraw.Draw(img)
    for y in range(14, H, 28):
        for x in range(14, W, 28):
            d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=dot_rgb + (255,))
    return img


def draw_card_box(canvas: Image.Image, box, preset: str, fill=(255, 255, 255, 255),
                  outline=None, radius: int = 20):
    if preset == "A":
        draw_hard_shadow_box(canvas, box, radius=radius, fill=fill,
                             outline=outline or (26, 26, 26, 255), outline_w=4, shadow_offset=(7, 7))
    else:
        draw_soft_shadow_box(canvas, box, radius=radius, fill=fill,
                             outline=outline or CARD_BORDER, outline_w=2,
                             shadow_offset=(0, 10), shadow_blur=18, shadow_alpha=38)


def draw_header_and_watermark(canvas: Image.Image, preset: str, theme_title: str,
                              act: int, chapter_tag: str, total_acts: int = 5):
    """Draw editorial top header bar and large faint act watermark."""
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    f_hdr = load_font("hiragino", 20, index=2)
    f_tag = load_font("hiragino", 18, index=2)

    if preset == "A":
        # Neo-brutalist top pill + progress dots
        pill_txt = strip_urls(chapter_tag or f"0{act} · {theme_title}")
        pw = measure_text(d, pill_txt, f_hdr)[0] + 44
        draw_hard_shadow_box(canvas, (56, 26, 56 + pw, 72), radius=23,
                             fill=(255, 217, 74, 255), outline=(26, 26, 26, 255), outline_w=3, shadow_offset=(4, 4))
        d.text((56 + pw // 2, 49), pill_txt, font=f_hdr, fill=(26, 26, 26, 255), anchor="mm")
        # Progress dots top-right
        for k in range(total_acts):
            cx = W - 64 - (total_acts - 1 - k) * 28
            col = (224, 90, 71, 255) if k == act else (210, 200, 182, 255)
            d.ellipse([cx - 8, 41, cx + 8, 57], fill=col, outline=(26, 26, 26, 255), width=2)
        canvas.alpha_composite(fg)
        return

    # Editorial magazine header (B / C_plus / AB)
    if act > 0:
        f_wm = load_font("hiragino", 320, index=2)
        wm_col = (205, 200, 192, 58)
        d.text((925, 110), f"{act:02d}", font=f_wm, fill=wm_col)

    d.line([(64, 66), (1376, 66)], fill=CHARCOAL, width=2)
    d.ellipse([64, 30, 78, 44], fill=TERRACOTTA)
    d.text((90, 37), strip_urls(theme_title or "WANDOU EDITORIAL"), font=f_hdr, fill=CHARCOAL, anchor="lm")
    right_lbl = strip_urls(chapter_tag or f"ACT / {act:02d}")
    d.text((1376, 37), right_lbl, font=f_tag, fill=MUTED, anchor="rm")
    canvas.alpha_composite(fg)


def draw_cplus_banner(canvas: Image.Image, banner_text: str):
    """C Plus signature top high-contrast dark charcoal + bright yellow border pop banner."""
    txt = strip_urls(banner_text or "")
    if not txt:
        return
    segs = parse_highlight_text(txt)
    f = load_font("hiragino", 28, index=2)
    tmp = ImageDraw.Draw(canvas)
    total_w = sum(measure_text(tmp, s, f)[0] for s, _ in segs)
    pad_l, pad_r = 56, 36
    bw = min(1240, total_w + pad_l + pad_r)
    if total_w + pad_l + pad_r > 1240:
        f = load_font("hiragino", 23, index=2)
        total_w = sum(measure_text(tmp, s, f)[0] for s, _ in segs)
        bw = min(1280, total_w + pad_l + pad_r)
    x0 = (W - bw) // 2
    y0, y1 = 84, 146
    draw_soft_shadow_box(
        canvas, (x0, y0, x0 + bw, y1), radius=31,
        fill=(28, 28, 30, 248), outline=YELLOW_HI, outline_w=3,
        shadow_offset=(0, 8), shadow_blur=14, shadow_alpha=70,
    )
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    cy = (y0 + y1) // 2
    d.ellipse([x0 + 22, cy - 7, x0 + 36, cy + 7], fill=TERRACOTTA)
    tx = x0 + pad_l
    for s, hi in segs:
        d.text((tx, cy), s, font=f, fill=YELLOW_HI if hi else (255, 255, 255, 255), anchor="lm")
        tx += measure_text(d, s, f)[0]
    canvas.alpha_composite(fg)


def draw_pip_frame_decoration(canvas: Image.Image, preset: str, micro_label: str = ""):
    """Draw border/shadow decoration around PiP area (the video itself is composited in ffmpeg)."""
    if preset in ("A", "AB"):
        # Left 1/3 macOS browser box frame (x=56..486, y=126..890)
        x0, y0, x1, y1 = 56, 126, 486, 890
        draw_card_box(canvas, (x0, y0, x1, y1), preset=preset, fill=(255, 255, 255, 255), radius=20)
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        # Top macOS browser bar (y=126..170)
        d.rounded_rectangle([x0 + 2, y0 + 2, x1 - 2, y0 + 44], radius=18, fill=(242, 240, 236, 255))
        d.rectangle([x0 + 2, y0 + 24, x1 - 2, y0 + 44], fill=(242, 240, 236, 255))
        d.line([(x0 + 2, y0 + 44), (x1 - 2, y0 + 44)], fill=(215, 210, 202, 255), width=2)
        for idx, col in enumerate([(255, 95, 86, 255), (255, 189, 46, 255), (39, 201, 63, 255)]):
            cx = x0 + 26 + idx * 24
            d.ellipse([cx - 6, y0 + 16, cx + 6, y0 + 28], fill=col)
        canvas.alpha_composite(fg)
    else:
        # Bottom-left circular PiP shadow + 6px white ring + optional micro label
        # Circle box: (64, 742, 328, 1006), center=(196, 874), r=132
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sd.ellipse([64, 750, 328, 1014], fill=(0, 0, 0, 62))
        sh = sh.filter(ImageFilter.GaussianBlur(16))
        canvas.alpha_composite(sh)
        # Micro label to the right of circle
        if micro_label:
            fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(fg)
            f = load_font("hiragino", 18, index=0)
            d.text((356, 862), strip_urls(micro_label), font=f, fill=(138, 142, 150, 255), anchor="lm")
            canvas.alpha_composite(fg)


def draw_style2_subtitle(canvas: Image.Image, text: str, preset: str):
    """Draw Style 2 bottom subtitle (strictly single-line no wrap!)."""
    if not text or not text.strip():
        return
    flat = text.replace("\n", " ").strip()
    segs = parse_highlight_text(flat)
    tmp = ImageDraw.Draw(canvas)

    if preset == "A":
        sz = 38
        f = load_font("hiragino", sz, index=2)
        tw = sum(measure_text(tmp, s, f)[0] for s, _ in segs)
        max_w = 1180
        if tw > max_w and tw > 0:
            sz = max(26, int(sz * max_w / tw))
            f = load_font("hiragino", sz, index=2)
            tw = sum(measure_text(tmp, s, f)[0] for s, _ in segs)
        pad_x = 30
        bw = tw + pad_x * 2
        bh = 68
        x0 = (W - bw) // 2
        y0 = 964 - bh // 2
        draw_hard_shadow_box(canvas, (x0, y0, x0 + bw, y0 + bh), radius=34,
                             fill=(255, 255, 255, 255), outline=(26, 26, 26, 255), outline_w=4, shadow_offset=(5, 5))
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        tx = x0 + pad_x
        cy = y0 + bh // 2
        for s, hi in segs:
            d.text((tx, cy), s, font=f, fill=(224, 90, 71, 255) if hi else (26, 26, 26, 255), anchor="lm")
            tx += measure_text(d, s, f)[0]
        canvas.alpha_composite(fg)
        return

    # B / C_plus / AB: 44px dark charcoal rounded bar, auto-shrink to <=1020px, strictly single line
    max_w = 970 if preset != "AB" else 840
    sz = 44
    f = load_font("hiragino", sz, index=2)
    tw = sum(measure_text(tmp, s, f)[0] for s, _ in segs)
    if tw > max_w and tw > 0:
        sz = max(30, int(sz * max_w / tw))
        f = load_font("hiragino", sz, index=2)
        tw = sum(measure_text(tmp, s, f)[0] for s, _ in segs)

    pad_x = 28
    bw = tw + pad_x * 2
    bh = 72
    cx = 870 if preset != "AB" else 960
    x0 = max(356 if preset != "AB" else 520, cx - bw // 2)
    if x0 + bw > 1386:
        x0 = 1386 - bw
    y0 = 944 - bh // 2

    draw_soft_shadow_box(
        canvas, (x0, y0, x0 + bw, y0 + bh), radius=12,
        fill=(34, 34, 38, 246), outline=None, outline_w=0,
        shadow_offset=(0, 6), shadow_blur=14, shadow_alpha=65,
    )
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    tx = x0 + pad_x
    cy = y0 + bh // 2
    for s, hi in segs:
        d.text((tx, cy), s, font=f, fill=YELLOW_HI if hi else (255, 255, 255, 255), anchor="lm")
        tx += measure_text(d, s, f)[0]
    canvas.alpha_composite(fg)


def draw_ai_bot(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float = 1.0, mood: str = "normal"):
    """Minimalist flat vector AI little character (normal / confused / happy)."""
    r = int(58 * scale)
    # Antenna
    draw.line([(cx, cy - r), (cx, cy - r - int(22 * scale))], fill=CHARCOAL, width=max(3, int(4 * scale)))
    draw.ellipse([cx - int(8 * scale), cy - r - int(32 * scale), cx + int(8 * scale), cy - r - int(16 * scale)],
                 fill=TERRACOTTA)
    # Head box
    draw.rounded_rectangle([cx - r, cy - r, cx + r, cy + int(r * 0.85)],
                           radius=int(24 * scale), fill=(255, 255, 255, 255), outline=CHARCOAL, width=max(3, int(4 * scale)))
    # Screen face
    draw.rounded_rectangle([cx - int(r * 0.76), cy - int(r * 0.62), cx + int(r * 0.76), cy + int(r * 0.45)],
                           radius=int(14 * scale), fill=(32, 36, 44, 255))
    f_face = load_font("hiragino", max(20, int(30 * scale)), index=2)
    face_str = "^ _ ^" if mood == "happy" else ("? _ ?" if mood == "confused" else "o _ o")
    face_col = (120, 235, 165, 255) if mood == "happy" else (YELLOW_HI if mood == "confused" else (255, 255, 255, 255))
    draw.text((cx, cy - int(r * 0.08)), face_str, font=f_face, fill=face_col, anchor="mm")
    # Body
    draw.rounded_rectangle([cx - int(r * 0.62), cy + int(r * 0.94), cx + int(r * 0.62), cy + int(r * 1.68)],
                           radius=int(18 * scale), fill=BLUE_SOFT, outline=CHARCOAL, width=max(3, int(4 * scale)))


def draw_scene_content(canvas: Image.Image, scene: dict, preset: str, has_banner: bool):
    """Render the main visual content area based on scene['layout']."""
    layout = scene.get("layout", "bullets")
    # Safe content rectangle (avoids header, banner, left PiP, and bottom subtitle/circle)
    x_min = 520 if preset in ("A", "AB") else 64
    x_max = 1376
    y_min = 166 if has_banner else 104
    y_max = 718 if preset not in ("A", "AB") else 886
    # For B / C_plus, right side below y=718 up to y=840 is also open if needed, keep clean above 728
    cw = x_max - x_min
    ch = y_max - y_min

    f_title = load_font("hiragino", 36, index=2)
    f_h2 = load_font("hiragino", 28, index=2)
    f_body = load_font("hiragino", 23, index=0)
    f_body_b = load_font("hiragino", 23, index=2)
    f_sm = load_font("hiragino", 19, index=0)

    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)

    if layout == "browser_and_cards":
        # C Plus signature: Left macOS floating browser window + Right progressive highlight cards
        split_w = int(cw * 0.46)
        bx0, by0, bx1, by1 = x_min, y_min + 10, x_min + split_w, y_max
        draw_card_box(canvas, (bx0, by0, bx1, by1), preset=preset, fill=(255, 255, 255, 255), radius=20)
        # macOS title bar
        bar_h = 44
        d.rounded_rectangle([bx0 + 2, by0 + 2, bx1 - 2, by0 + bar_h], radius=18, fill=(244, 242, 238, 255))
        d.rectangle([bx0 + 2, by0 + 22, bx1 - 2, by0 + bar_h], fill=(244, 242, 238, 255))
        d.line([(bx0 + 2, by0 + bar_h), (bx1 - 2, by0 + bar_h)], fill=CARD_BORDER, width=2)
        for idx, col in enumerate([(255, 95, 86, 255), (255, 189, 46, 255), (39, 201, 63, 255)]):
            cx = bx0 + 24 + idx * 22
            d.ellipse([cx - 6, by0 + 16, cx + 6, by0 + 28], fill=col)
        win_title = strip_urls(scene.get("browser_title", "实操演示"))
        d.text(((bx0 + bx1) // 2, by0 + 22), win_title, font=f_sm, fill=MUTED, anchor="mm")

        img_path = scene.get("image")
        inner_w = (bx1 - bx0) - 24
        inner_h = (by1 - by0) - bar_h - 24
        if img_path and os.path.exists(img_path):
            im = Image.open(img_path).convert("RGBA")
            crop_top = float(scene.get("crop_top", 0.0))
            if crop_top > 0:
                im = im.crop((0, int(im.height * crop_top), im.width, im.height))
            if scene.get("blur_boxes") or scene.get("blur_preset"):
                im = apply_privacy_blurs(im, blur_boxes=scene.get("blur_boxes"), preset=scene.get("blur_preset"))
            im.thumbnail((inner_w, inner_h), Image.LANCZOS)
            px = bx0 + 12 + (inner_w - im.width) // 2
            py = by0 + bar_h + 12 + (inner_h - im.height) // 2
            canvas.paste(im, (px, py), im)
        else:
            # Stylized preview card inside browser if no screenshot
            left_lines = scene.get("browser_lines", ["输入一句自然语言指令", "AI 自动调用官方通道完成"])
            ly = by0 + bar_h + 44
            for ln in left_lines[:7]:
                d.text((bx0 + 28, ly), strip_urls(str(ln)), font=f_body_b, fill=CHARCOAL, anchor="lm")
                ly += 52

        # Right side: Progressive staggered cards ("讲到哪弹到哪")
        rx0, rx1 = bx1 + 28, x_max
        items = scene.get("items", [])
        reveal = int(scene.get("reveal", len(items)))
        active_idx = int(scene.get("active_idx", reveal - 1))
        visible = items[:max(1, min(len(items), reveal))]
        n_slots = max(len(items), 1)
        gap = 18
        slot_h = min(155, (ch - 10 - gap * (n_slots - 1)) // n_slots)
        cy = by0
        for idx, it in enumerate(visible):
            is_act = (idx == active_idx)
            bg_c = (255, 255, 255, 255) if is_act else (250, 249, 246, 235)
            out_c = TERRACOTTA if is_act else CARD_BORDER
            draw_card_box(canvas, (rx0, cy, rx1, cy + slot_h), preset=preset, fill=bg_c, outline=out_c, radius=18)
            # Number badge
            badge_bg = TERRACOTTA if is_act else (232, 230, 224, 255)
            badge_fg = (255, 255, 255, 255) if is_act else MUTED
            d.rounded_rectangle([rx0 + 20, cy + 20, rx0 + 68, cy + 62], radius=12, fill=badge_bg)
            d.text((rx0 + 44, cy + 41), f"0{idx+1}", font=f_body_b, fill=badge_fg, anchor="mm")
            title_t = strip_urls(it["title"] if isinstance(it, dict) else str(it))
            desc_t = strip_urls(it.get("desc", "") if isinstance(it, dict) else "")
            d.text((rx0 + 84, cy + 41), title_t, font=f_h2, fill=CHARCOAL if is_act else MUTED, anchor="lm")
            if desc_t:
                wrapped = wrap_plain_text(d, desc_t, f_body, (rx1 - rx0) - 104)[:2]
                dy = cy + 84
                for wl in wrapped:
                    d.text((rx0 + 84, dy), wl, font=f_body, fill=MUTED, anchor="lm")
                    dy += 32
            cy += slot_h + gap
        canvas.alpha_composite(fg)
        return

    if layout == "compare":
        # Two-column editorial comparison card
        title = strip_urls(scene.get("title", ""))
        top_y = y_min + 8
        if title:
            d.text((x_min + cw // 2, top_y + 24), title, font=f_title, fill=CHARCOAL, anchor="mm")
            top_y += 66
        gap = 28
        col_w = (cw - gap) // 2
        lx0, lx1 = x_min, x_min + col_w
        rx0, rx1 = lx1 + gap, x_max
        draw_card_box(canvas, (lx0, top_y, lx1, y_max), preset=preset, fill=RED_SOFT, outline=(235, 165, 158, 255), radius=20)
        draw_card_box(canvas, (rx0, top_y, rx1, y_max), preset=preset, fill=GREEN_SOFT, outline=(130, 200, 155, 255), radius=20)

        # Headers
        d.ellipse([lx0 + 26, top_y + 24, lx0 + 62, top_y + 60], fill=TERRACOTTA)
        draw_cross(d, lx0 + 44, top_y + 42, 24, (255, 255, 255, 255), width=4)
        d.text((lx0 + 78, top_y + 42), strip_urls(scene.get("left_title", "传统做法")), font=f_h2, fill=TERRACOTTA, anchor="lm")

        d.ellipse([rx0 + 26, top_y + 24, rx0 + 62, top_y + 60], fill=GREEN)
        draw_check(d, rx0 + 44, top_y + 42, 26, (255, 255, 255, 255), width=4)
        d.text((rx0 + 78, top_y + 42), strip_urls(scene.get("right_title", "正确做法")), font=f_h2, fill=GREEN, anchor="lm")

        ly = top_y + 106
        for it in scene.get("left_items", [])[:5]:
            for wl in wrap_plain_text(d, f"· {strip_urls(str(it))}", f_body_b, col_w - 64)[:2]:
                d.text((lx0 + 32, ly), wl, font=f_body_b, fill=CHARCOAL, anchor="lm")
                ly += 42
            ly += 16

        ry = top_y + 106
        for it in scene.get("right_items", [])[:5]:
            for wl in wrap_plain_text(d, f"· {strip_urls(str(it))}", f_body_b, col_w - 64)[:2]:
                d.text((rx0 + 32, ry), wl, font=f_body_b, fill=CHARCOAL, anchor="lm")
                ry += 42
            ry += 16
        canvas.alpha_composite(fg)
        return

    if layout == "steps":
        # Horizontal numbered workflow cards connected by vector arrows
        title = strip_urls(scene.get("title", ""))
        top_y = y_min + 12
        if title:
            d.text((x_min + cw // 2, top_y + 24), title, font=f_title, fill=CHARCOAL, anchor="mm")
            top_y += 74
        steps = scene.get("steps", [])[:4]
        n = max(1, len(steps))
        reveal = int(scene.get("reveal", n))
        active_idx = int(scene.get("active_idx", reveal - 1))
        arrow_w = 40
        card_w = (cw - arrow_w * (n - 1)) // n
        card_h = min(380, y_max - top_y - 20)
        cy0 = top_y + (y_max - top_y - card_h) // 2
        for i, st in enumerate(steps[:reveal]):
            sx0 = x_min + i * (card_w + arrow_w)
            sx1 = sx0 + card_w
            is_act = (i == active_idx)
            draw_card_box(canvas, (sx0, cy0, sx1, cy0 + card_h), preset=preset,
                          fill=(255, 255, 255, 255), outline=TERRACOTTA if is_act else CARD_BORDER, radius=20)
            # Step badge
            d.rounded_rectangle([sx0 + 24, cy0 + 24, sx0 + 96, cy0 + 68], radius=14,
                                fill=TERRACOTTA if is_act else BLUE_SOFT)
            d.text((sx0 + 60, cy0 + 46), f"0{i+1}", font=f_h2,
                   fill=(255, 255, 255, 255) if is_act else BLUE, anchor="mm")
            st_title = strip_urls(st["title"] if isinstance(st, dict) else str(st))
            st_desc = strip_urls(st.get("desc", "") if isinstance(st, dict) else "")
            ty = cy0 + 112
            for wl in wrap_plain_text(d, st_title, f_h2, card_w - 48)[:2]:
                d.text((sx0 + 24, ty), wl, font=f_h2, fill=CHARCOAL, anchor="lm")
                ty += 40
            ty += 16
            if st_desc:
                for wl in wrap_plain_text(d, st_desc, f_body, card_w - 48)[:4]:
                    d.text((sx0 + 24, ty), wl, font=f_body, fill=MUTED, anchor="lm")
                    ty += 34
            if i < reveal - 1:
                draw_arrow_right(d, sx1 + 6, cy0 + card_h // 2, sx1 + arrow_w - 6, TERRACOTTA, width=4, head=12)
        canvas.alpha_composite(fg)
        return

    if layout == "chat":
        # macOS Chat Box mockup
        bx0, by0, bx1, by1 = x_min + 40, y_min + 12, x_max - 40, y_max
        draw_card_box(canvas, (bx0, by0, bx1, by1), preset=preset, fill=(255, 255, 255, 255), radius=22)
        d.rounded_rectangle([bx0 + 2, by0 + 2, bx1 - 2, by0 + 50], radius=20, fill=(244, 242, 238, 255))
        d.rectangle([bx0 + 2, by0 + 25, bx1 - 2, by0 + 50], fill=(244, 242, 238, 255))
        for idx, col in enumerate([(255, 95, 86, 255), (255, 189, 46, 255), (39, 201, 63, 255)]):
            d.ellipse([bx0 + 24 + idx * 24 - 6, by0 + 19, bx0 + 24 + idx * 24 + 6, by0 + 31], fill=col)
        d.text(((bx0 + bx1) // 2, by0 + 25), strip_urls(scene.get("title", "AI 对话演示")), font=f_sm, fill=MUTED, anchor="mm")
        msgs = scene.get("messages", [])[:4]
        my = by0 + 82
        max_bw = int((bx1 - bx0) * 0.72)
        for m in msgs:
            role = m.get("role", "user") if isinstance(m, dict) else "ai"
            txt = strip_urls(m.get("text", "") if isinstance(m, dict) else str(m))
            lines = wrap_plain_text(d, txt, f_body_b, max_bw - 44)[:3]
            bw = min(max_bw, max(measure_text(d, ln, f_body_b)[0] for ln in lines) + 48)
            bh = len(lines) * 36 + 30
            if role == "user":
                mx1 = bx1 - 36
                mx0 = mx1 - bw
                d.rounded_rectangle([mx0, my, mx1, my + bh], radius=16, fill=(28, 28, 30, 255))
                tcol = (255, 255, 255, 255)
            else:
                mx0 = bx0 + 36
                mx1 = mx0 + bw
                d.rounded_rectangle([mx0, my, mx1, my + bh], radius=16, fill=BLUE_SOFT, outline=(190, 214, 238, 255), width=2)
                tcol = CHARCOAL
            ly = my + 32
            for ln in lines:
                d.text((mx0 + 24, ly), ln, font=f_body_b, fill=tcol, anchor="lm")
                ly += 36
            my += bh + 22
        canvas.alpha_composite(fg)
        return

    if layout == "ai_bot":
        # Flat vector AI character on left + insight card on right
        bot_cx = x_min + int(cw * 0.22)
        bot_cy = y_min + int(ch * 0.44)
        draw_ai_bot(d, bot_cx, bot_cy, scale=1.35, mood=scene.get("mood", "normal"))
        if scene.get("bot_label"):
            d.text((bot_cx, bot_cy + 165), strip_urls(scene["bot_label"]), font=f_body_b, fill=MUTED, anchor="mm")
        rx0, ry0, rx1, ry1 = x_min + int(cw * 0.40), y_min + 26, x_max, y_max - 20
        draw_card_box(canvas, (rx0, ry0, rx1, ry1), preset=preset, fill=(255, 255, 255, 255), radius=22)
        title = strip_urls(scene.get("title", ""))
        ty = ry0 + 48
        if title:
            d.text((rx0 + 36, ty), title, font=f_title, fill=TERRACOTTA, anchor="lm")
            ty += 64
        for it in scene.get("items", [])[:4]:
            draw_check(d, rx0 + 48, ty, 26, GREEN, width=5)
            for wl in wrap_plain_text(d, strip_urls(str(it)), f_h2, (rx1 - rx0) - 108)[:2]:
                d.text((rx0 + 78, ty), wl, font=f_h2, fill=CHARCOAL, anchor="lm")
                ty += 44
            ty += 22
        canvas.alpha_composite(fg)
        return

    if layout == "quote":
        # Big editorial closing takeaway card
        qx0, qy0, qx1, qy1 = x_min + 70, y_min + 46, x_max - 70, y_max - 36
        draw_card_box(canvas, (qx0, qy0, qx1, qy1), preset=preset,
                      fill=(255, 255, 255, 255), outline=TERRACOTTA, radius=26)
        badge = strip_urls(scene.get("badge", "TAKEAWAY · 核心金句"))
        bw = measure_text(d, badge, f_body_b)[0] + 44
        d.rounded_rectangle([(qx0 + qx1 - bw) // 2, qy0 + 36, (qx0 + qx1 + bw) // 2, qy0 + 82],
                            radius=23, fill=RED_SOFT, outline=TERRACOTTA, width=2)
        d.text(((qx0 + qx1) // 2, qy0 + 59), badge, font=f_body_b, fill=TERRACOTTA, anchor="mm")

        f_big = load_font("hiragino", 46, index=2)
        qtext = strip_urls(scene.get("quote", scene.get("title", "")))
        qlines = wrap_plain_text(d, qtext, f_big, (qx1 - qx0) - 120)[:3]
        cy = (qy0 + qy1) // 2 + 10
        start_y = cy - (len(qlines) - 1) * 34
        for i, ql in enumerate(qlines):
            d.text(((qx0 + qx1) // 2, start_y + i * 68), ql, font=f_big, fill=CHARCOAL, anchor="mm")
        if scene.get("sub"):
            d.text(((qx0 + qx1) // 2, qy1 - 54), strip_urls(scene["sub"]), font=f_body_b, fill=MUTED, anchor="mm")
        canvas.alpha_composite(fg)
        return

    # Default: 'bullets' / 'filetree' clean magazine list card
    cx0, cy0, cx1, cy1 = x_min + 20, y_min + 14, x_max - 20, y_max
    draw_card_box(canvas, (cx0, cy0, cx1, cy1), preset=preset, fill=(255, 255, 255, 255), radius=22)
    title = strip_urls(scene.get("title", ""))
    ty = cy0 + 48
    if title:
        d.rectangle([cx0 + 36, ty - 20, cx0 + 44, ty + 20], fill=TERRACOTTA)
        d.text((cx0 + 62, ty), title, font=f_title, fill=CHARCOAL, anchor="lm")
        ty += 66
    items = scene.get("items", [])
    reveal = int(scene.get("reveal", len(items)))
    active_idx = int(scene.get("active_idx", reveal - 1))
    visible = items[:max(1, min(len(items), reveal))]
    row_h = min(92, max(62, (cy1 - 30 - ty) // max(1, len(items))))
    for idx, it in enumerate(visible):
        is_act = (idx == active_idx)
        bg_r = YELLOW_SOFT if is_act else (248, 247, 244, 255)
        out_r = TERRACOTTA if is_act else CARD_BORDER
        d.rounded_rectangle([cx0 + 36, ty, cx1 - 36, ty + row_h - 14], radius=14, fill=bg_r, outline=out_r, width=2)
        draw_check(d, cx0 + 68, ty + (row_h - 14) // 2, 26, TERRACOTTA if is_act else GREEN, width=5)
        it_txt = strip_urls(it["title"] + ("  —  " + it["desc"] if it.get("desc") else "") if isinstance(it, dict) else str(it))
        d.text((cx0 + 98, ty + (row_h - 14) // 2), it_txt, font=f_h2, fill=CHARCOAL, anchor="lm")
        ty += row_h
    canvas.alpha_composite(fg)


def build_circle_assets(work_dir: str):
    """Create 4x supersampled anti-aliased circular alpha mask (264x264) & 6px white ring overlay."""
    sz = 264
    ss = 4
    big = sz * ss
    # Alpha mask (grayscale L: white circle inside, black outside)
    mask_big = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask_big).ellipse([4, 4, big - 4, big - 4], fill=255)
    mask = mask_big.resize((sz, sz), Image.LANCZOS)
    mask_path = os.path.join(work_dir, "_pip_circle_mask.png")
    mask.save(mask_path)

    # White 6px crisp ring (RGBA)
    ring_big = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(ring_big).ellipse([4, 4, big - 4, big - 4], outline=(255, 255, 255, 255), width=6 * ss)
    ring = ring_big.resize((sz, sz), Image.LANCZOS)
    ring_path = os.path.join(work_dir, "_pip_circle_ring.png")
    ring.save(ring_path)
    return mask_path, ring_path


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 render_style2.py <plan.json>")
        sys.exit(1)

    with open(sys.argv[1], "r", encoding="utf-8") as f:
        plan = json.load(f)

    src_video = os.path.abspath(plan["video"])
    out_video = os.path.abspath(plan["output"])
    work_dir = os.path.abspath(plan.get("work_dir") or os.path.dirname(out_video))
    ov_dir = os.path.join(work_dir, "overlays_s2")
    os.makedirs(ov_dir, exist_ok=True)
    os.makedirs(os.path.dirname(out_video), exist_ok=True)

    preset = plan.get("preset", "C_plus")
    if preset.lower() in ("c", "c_plus", "cplus", "c+"):
        preset = "C_plus"
    elif preset.upper() in ("A", "B", "AB"):
        preset = preset.upper()

    theme_title = plan.get("theme_title", "WANDOU EDITORIAL")
    info = probe_video(src_video)
    sw, sh = info["width"], info["height"]
    orig_dur = info["duration"]
    speed = float(plan.get("speed", 1.0))
    volume = float(plan.get("volume", 1.18))
    out_dur = orig_dur / speed

    def sc(t):
        return max(0.0, min(out_dur, float(t) / speed))

    subs = [(sc(s[0]), sc(s[1]), str(s[2])) for s in plan.get("subtitles", []) if sc(s[1]) > sc(s[0])]
    scenes = [{**sn, "s": sc(sn["start"]), "e": sc(sn["end"])} for sn in plan.get("scenes", []) if sc(sn["end"]) > sc(sn["start"])]
    total_acts = max([int(sn.get("act", 0)) for sn in scenes] + [4]) + 1

    # Collect deduplicated timeline cutpoints
    pts = {0.0, round(out_dur, 4)}
    for s, e, _ in subs:
        pts.add(round(s, 4))
        pts.add(round(e, 4))
    for sn in scenes:
        pts.add(round(sn["s"], 4))
        pts.add(round(sn["e"], 4))
    sorted_pts = sorted(pts)

    bg_cache = {}
    state_cache = {}
    concat_lines = []
    png_count = 0

    for i in range(len(sorted_pts) - 1):
        t0, t1 = sorted_pts[i], sorted_pts[i + 1]
        seg_d = t1 - t0
        if seg_d < 0.008:
            continue
        tm = (t0 + t1) / 2.0
        active_sub = next((idx for idx, (s, e, _) in enumerate(subs) if s <= tm < e), -1)
        active_sn = next((idx for idx, sn in enumerate(scenes) if sn["s"] <= tm < sn["e"]), -1)

        key = (active_sub, active_sn)
        if key not in state_cache:
            sn = scenes[active_sn] if active_sn >= 0 else {"act": 0, "layout": "quote", "quote": theme_title}
            act = int(sn.get("act", 0))
            if (preset, act) not in bg_cache:
                bg_cache[(preset, act)] = make_dot_background(preset, act)
            canvas = bg_cache[(preset, act)].copy()

            draw_header_and_watermark(canvas, preset, theme_title, act, sn.get("chapter_tag", ""), total_acts=total_acts)
            banner_txt = sn.get("banner", "") if preset == "C_plus" else sn.get("banner", "")
            has_banner = bool(banner_txt)
            if has_banner:
                draw_cplus_banner(canvas, banner_txt)
            draw_scene_content(canvas, sn, preset, has_banner=has_banner)
            draw_pip_frame_decoration(canvas, preset, micro_label=sn.get("micro_label", ""))
            if active_sub >= 0:
                draw_style2_subtitle(canvas, subs[active_sub][2], preset)

            png_path = os.path.join(ov_dir, f"bg_{png_count:04d}.png")
            canvas.save(png_path, compress_level=1)
            state_cache[key] = png_path
            png_count += 1

        concat_lines.append(f"file '{state_cache[key]}'")
        concat_lines.append(f"duration {seg_d:.6f}")

    if concat_lines:
        concat_lines.append(concat_lines[-2])

    concat_txt = os.path.join(work_dir, "bg_s2_concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        f.write("\n".join(concat_lines) + "\n")

    # Synthesize micro-SFX + optional Lo-fi BGM
    sfx_events = []
    if plan.get("sfx", True):
        prev_act = -1
        for sn in scenes:
            act = int(sn.get("act", 0))
            kind = sn.get("sfx") or ("whoosh" if (prev_act >= 0 and act != prev_act) else "pop")
            sfx_events.append((sn["s"], kind))
            prev_act = act
    sfx_wav = os.path.join(work_dir, "sfx_s2.wav") if sfx_events else None
    if sfx_wav:
        synthesize_sfx_track(sfx_events, out_dur, sfx_wav)

    bgm_wav = None
    if plan.get("bgm", True):
        bgm_wav = os.path.join(work_dir, "bgm_s2.wav")
        synthesize_lofi_bgm(out_dur, bgm_wav, gain=float(plan.get("bgm_gain", 0.09)))

    # Compute smart PiP crop in source video coordinates
    # pip_crop: [cx_ratio, cy_ratio, scale_ratio] OR explicit [x, y, w, h]
    pip_crop = plan.get("pip_crop")
    if preset in ("A", "AB"):
        # Left browser inner viewport: 422 x 714 at (60, 172)
        vw, vh = 422, 714
        if isinstance(pip_crop, list) and len(pip_crop) == 4:
            cx0, cy0, cw_s, ch_s = [int(v) for v in pip_crop]
        else:
            # Crop vertical 422:714 centered around head & torso
            target_ar = vw / vh
            if sw / max(1, sh) > target_ar:
                ch_s = sh
                cw_s = int(round(ch_s * target_ar))
                cx0 = (sw - cw_s) // 2
                cy0 = 0
            else:
                cw_s = sw
                ch_s = int(round(cw_s / target_ar))
                cx0 = 0
                cy0 = max(0, int((sh - ch_s) * 0.25))
        cmd = [FFMPEG, "-y", "-i", src_video, "-f", "concat", "-safe", "0", "-i", concat_txt]
        next_idx = 2
        v_speed = f"setpts=PTS/{speed:.4f}," if abs(speed - 1.0) > 0.001 else ""
        v_fc = (
            f"[0:v]{v_speed}fps=30,crop={cw_s}:{ch_s}:{cx0}:{cy0},scale={vw}:{vh}:flags=lanczos[pip];"
            f"[1:v]fps=30,format=rgba[bg];"
            f"[bg][pip]overlay=60:172:shortest=1:format=auto[outv]"
        )
    else:
        # Bottom-left circular PiP: 264x264 at (64, 742) with 4x supersampled alpha mask + 6px white ring!
        mask_path, ring_path = build_circle_assets(work_dir)
        if isinstance(pip_crop, list) and len(pip_crop) == 4:
            cx0, cy0, cw_s, ch_s = [int(v) for v in pip_crop]
        elif isinstance(pip_crop, list) and len(pip_crop) == 3:
            cx0, cy0, side = [int(v) for v in pip_crop]
            cw_s = ch_s = side
        else:
            # Smart default: head & shoulders square crop
            side = int(min(sw, sh) * (0.76 if sw > sh else 0.72))
            cx0 = (sw - side) // 2
            cy0 = max(0, int(sh * (0.04 if sw > sh else 0.14)))
            cw_s = ch_s = side
        # Strictly pass -loop 1 -r 30 for static PNGs so shortest=1 NEVER truncates at frame 1!
        cmd = [
            FFMPEG, "-y",
            "-i", src_video,
            "-f", "concat", "-safe", "0", "-i", concat_txt,
            "-loop", "1", "-r", "30", "-i", mask_path,
            "-loop", "1", "-r", "30", "-i", ring_path,
        ]
        next_idx = 4
        v_speed = f"setpts=PTS/{speed:.4f}," if abs(speed - 1.0) > 0.001 else ""
        v_fc = (
            f"[0:v]{v_speed}fps=30,crop={cw_s}:{ch_s}:{cx0}:{cy0},scale=264:264:flags=lanczos,format=rgba[pip_sq];"
            f"[2:v]format=gray[pmask];"
            f"[pip_sq][pmask]alphamerge[pip_circ];"
            f"[1:v]fps=30,format=rgba[bg];"
            f"[bg][pip_circ]overlay=64:742:shortest=1:format=auto[with_pip];"
            f"[with_pip][3:v]overlay=64:742:shortest=1:format=auto[outv]"
        )

    # Audio mixing (voice + optional BGM + optional SFX + alimiter=0.95)
    a_speed = f"atempo={speed:.4f}," if abs(speed - 1.0) > 0.001 else ""
    a_parts = [f"[0:a]{a_speed}volume={volume:.2f}[avoice]"]
    mix_labels = ["[avoice]"]
    if bgm_wav:
        cmd.extend(["-i", bgm_wav])
        mix_labels.append(f"[{next_idx}:a]")
        next_idx += 1
    if sfx_wav:
        cmd.extend(["-i", sfx_wav])
        mix_labels.append(f"[{next_idx}:a]")
        next_idx += 1

    if len(mix_labels) > 1:
        a_parts.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95[outa]"
        )
    else:
        a_parts.append("[avoice]alimiter=limit=0.95[outa]")

    fc = v_fc + ";" + ";".join(a_parts)
    cmd.extend([
        "-filter_complex", fc,
        "-map", "[outv]", "-map", "[outa]",
        *get_video_encoder_args("8M"),
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart", out_video,
    ])
    print(f"[Style 2 · {preset}] Rendering {png_count} unique PNGs -> {out_video} (1440x1080, speed={speed}x)...")
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    # Auto verification sheet (6 key scenes)
    v_times = []
    if scenes:
        step = max(1, len(scenes) // 6)
        for sn in scenes[::step][:6]:
            v_times.append((sn["s"] + sn["e"]) / 2.0)
    while len(v_times) < 6:
        v_times.append(out_dur * (len(v_times) + 0.5) / 6.0)
    verify_jpg = os.path.join(work_dir, "verify_s2.jpg")
    make_verify_sheet(out_video, sorted(v_times[:6]), verify_jpg, cols=3, thumb_w=460)

    size_mb = os.path.getsize(out_video) / (1024 * 1024)
    print(f"OK: Style 2 ({preset}) rendered -> {out_video} ({size_mb:.1f} MB, {out_dur:.1f}s)")
    print(f"Verify sheet -> {verify_jpg}")


if __name__ == "__main__":
    main()
