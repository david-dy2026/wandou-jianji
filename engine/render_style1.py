#!/usr/bin/env python3
"""
Wandou Video Engine - Style 1 (wd-jianji) Config-Driven Renderer (render_style1.py).
AI writes a compact 40-80 line plan.json instead of 800 lines of Pillow/ffmpeg code!

Usage:
  python3 render_style1.py "<plan.json>"
"""
import json
import math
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
    draw_search_icon,
    draw_soft_shadow_box,
    draw_star,
    get_video_encoder_args,
    load_font,
    make_verify_sheet,
    measure_text,
    parse_highlight_text,
    probe_video,
    strip_urls,
    synthesize_sfx_track,
)


def layout_subtitle_lines(draw, text: str, font_norm, font_hi, max_w: int, single_line: bool = False):
    """
    Parse **highlighted** text into lines of [(seg, is_hi), ...], guaranteeing width <= max_w.
    If single_line=True (16:9 landscape), returns single line + scale factor if needed.
    """
    if single_line:
        flat = text.replace("\n", " ").strip()
        segs = parse_highlight_text(flat)
        return [segs]

    lines_out = []
    for raw_line in text.split("\n"):
        segs = parse_highlight_text(raw_line.strip())
        if not segs:
            continue
        # Measure full raw_line first
        cur_w = sum(measure_text(draw, s, font_hi if hi else font_norm)[0] for s, hi in segs)
        if cur_w <= max_w:
            lines_out.append(segs)
            continue
        # Auto-wrap cleanly character by character preserving highlight spans
        cur_line = []
        cur_w = 0
        for s, hi in segs:
            f = font_hi if hi else font_norm
            buf = ""
            for ch in s:
                cw = measure_text(draw, ch, f)[0]
                if cur_w + cw > max_w and (cur_line or buf):
                    if buf:
                        cur_line.append((buf, hi))
                    lines_out.append(cur_line)
                    cur_line = []
                    cur_w = 0
                    buf = ch
                    cur_w = cw
                else:
                    buf += ch
                    cur_w += cw
            if buf:
                cur_line.append((buf, hi))
        if cur_line:
            lines_out.append(cur_line)
    return lines_out


def draw_style1_subtitle(canvas: Image.Image, text: str, W: int, H: int, is_landscape: bool,
                         sub_y: int = None):
    """Render Style 1 Songti SC Black white + warm-yellow highlight subtitle with light stroke + soft shadow."""
    if not text or not text.strip():
        return
    scale = (W / 2560.0) if is_landscape else (W / 1440.0)
    norm_sz = max(32, int(round((74 if is_landscape else 84) * scale)))
    hi_sz = max(34, int(round((78 if is_landscape else 92) * scale)))
    hi_color = (252, 211, 77, 255) if is_landscape else (255, 230, 0, 255)
    max_w = int(W - 360 * scale) if is_landscape else int(min(W - 260 * scale, 1180 * scale))
    stroke_w = max(2, int(round(3 * scale)))
    line_sp = int(round((96 if is_landscape else 108) * scale))

    font_norm = load_font("songti", norm_sz, index=0)
    font_hi = load_font("songti", hi_sz, index=0)

    tmp_d = ImageDraw.Draw(canvas)
    lines = layout_subtitle_lines(tmp_d, text, font_norm, font_hi, max_w, single_line=is_landscape)

    # For landscape single-line, shrink font gracefully if wider than max_w
    if is_landscape and lines:
        lw = sum(measure_text(tmp_d, s, font_hi if hi else font_norm)[0] for s, hi in lines[0])
        if lw > max_w and lw > 0:
            ratio = max_w / lw
            font_norm = load_font("songti", max(28, int(norm_sz * ratio)), index=0)
            font_hi = load_font("songti", max(30, int(hi_sz * ratio)), index=0)

    cy = sub_y if sub_y is not None else (int(H - 155 * scale) if is_landscape else int(H * 0.744))
    total_h = (len(lines) - 1) * line_sp
    start_y = cy - total_h / 2.0

    shadow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    fg_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg_layer)

    sh_off = max(2, int(round(4 * scale)))
    for li, line_segs in enumerate(lines):
        ly = start_y + li * line_sp
        widths = [measure_text(fd, s, font_hi if hi else font_norm)[0] for s, hi in line_segs]
        total_w = sum(widths)
        x = (W - total_w) / 2.0
        for (s, hi), seg_w in zip(line_segs, widths):
            f = font_hi if hi else font_norm
            fill = hi_color if hi else (255, 255, 255, 255)
            sd.text((x + sh_off, ly + sh_off), s, font=f, fill=(0, 0, 0, 140), anchor="lm",
                    stroke_width=stroke_w, stroke_fill=(0, 0, 0, 140))
            fd.text((x, ly), s, font=f, fill=fill, anchor="lm",
                    stroke_width=stroke_w, stroke_fill=(18, 18, 22, 232))
            x += seg_w

    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(max(2, int(round(3 * scale)))))
    canvas.alpha_composite(shadow_layer)
    canvas.alpha_composite(fg_layer)


def draw_hook_text(canvas: Image.Image, hook: dict, W: int, H: int, is_landscape: bool):
    """Render clean Style 1 point-highlight yellow floating text (no box)."""
    text = strip_urls(hook.get("text", ""))
    if not text:
        return
    scale = (W / 2560.0) if is_landscape else (W / 1440.0)
    sz = int(round(hook.get("size", 86) * scale))
    font = load_font("hiragino", sz, index=2)
    y = int(hook.get("y", int(H * 0.13) if not is_landscape else int(H * 0.14)))
    stroke_w = max(3, int(round(5 * scale)))

    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg)

    sd.text((W / 2 + 4, y + 5), text, font=font, fill=(0, 0, 0, 150), anchor="mm",
            stroke_width=stroke_w, stroke_fill=(0, 0, 0, 150))
    fd.text((W / 2, y), text, font=font, fill=(255, 230, 0, 255), anchor="mm",
            stroke_width=stroke_w, stroke_fill=(18, 18, 22, 240))
    sh = sh.filter(ImageFilter.GaussianBlur(4))
    canvas.alpha_composite(sh)
    canvas.alpha_composite(fg)


def draw_landscape_capsule(canvas: Image.Image, cap: dict, W: int, H: int):
    """Render Style 1 16:9 top-left chapter/skill capsule guide."""
    cn = strip_urls(cap.get("cn", ""))
    en = strip_urls(cap.get("en", ""))
    if not cn and not en:
        return
    scale = W / 2560.0
    x0 = int(round(84 * scale))
    y0 = int(round(48 * scale))
    ch = int(round(108 * scale))
    font = load_font("hiragino", max(24, int(round(50 * scale))), index=2)
    tmp = ImageDraw.Draw(canvas)

    w_cn = measure_text(tmp, cn, font)[0] if cn else 0
    sep = " · " if (cn and en) else ""
    w_sep = measure_text(tmp, sep, font)[0] if sep else 0
    w_en = measure_text(tmp, en, font)[0] if en else 0
    dot_area = int(round(78 * scale))
    pad_r = int(round(42 * scale))
    cw = dot_area + w_cn + w_sep + w_en + pad_r

    draw_soft_shadow_box(
        canvas, (x0, y0, x0 + cw, y0 + ch), radius=ch // 2,
        fill=(28, 28, 30, 246), outline=(252, 211, 77, 255), outline_w=max(2, int(round(3 * scale))),
        shadow_offset=(0, 6), shadow_blur=12, shadow_alpha=90,
    )
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    cy = y0 + ch // 2
    r_dot = int(round(9 * scale))
    d.ellipse([x0 + 28 * scale - r_dot, cy - r_dot, x0 + 28 * scale + r_dot, cy + r_dot], fill=(235, 87, 87, 255))
    d.ellipse([x0 + 54 * scale - r_dot, cy - r_dot, x0 + 54 * scale + r_dot, cy + r_dot], fill=(252, 211, 77, 255))
    tx = x0 + dot_area
    if cn:
        d.text((tx, cy), cn, font=font, fill=(255, 255, 255, 255), anchor="lm")
        tx += w_cn
    if sep:
        d.text((tx, cy), sep, font=font, fill=(170, 174, 182, 255), anchor="lm")
        tx += w_sep
    if en:
        d.text((tx, cy), en, font=font, fill=(252, 211, 77, 255), anchor="lm")
    canvas.alpha_composite(fg)


def draw_image_broll(canvas: Image.Image, img_spec: dict, W: int, H: int, is_landscape: bool,
                     scroll_progress: float = 0.0):
    """Render single straight screenshot, dual dark fast-cut screenshots, or left scrolling tall screenshot."""
    paths = img_spec.get("paths") or ([img_spec["path"]] if img_spec.get("path") else [])
    paths = [p for p in paths if p and os.path.exists(p)]
    if not paths:
        return
    mode = img_spec.get("mode", "dual" if (len(paths) >= 2 and is_landscape) else "single")
    crop_phone = bool(img_spec.get("crop_phone", False))
    blur_preset = img_spec.get("blur_preset")
    blur_boxes = img_spec.get("blur_boxes", [])

    def prep_img(p):
        im = Image.open(p).convert("RGBA")
        if crop_phone and im.height > im.width * 1.4:
            top = int(im.height * 0.115)
            bot = int(im.height * 0.88)
            im = im.crop((0, top, im.width, bot))
        if blur_preset or blur_boxes:
            im = apply_privacy_blurs(im, blur_boxes=blur_boxes, preset=blur_preset)
        return im

    if mode == "scroll_left" and is_landscape:
        im = prep_img(paths[0])
        scale = W / 2560.0
        box_w = int(round(1080 * scale))
        box_h = int(round(980 * scale))
        x0 = int(round(84 * scale))
        y0 = int(round(210 * scale))
        new_h = max(box_h, int(round(im.height * box_w / max(1, im.width))))
        im_rs = im.resize((box_w, new_h), Image.LANCZOS)
        max_scroll = max(0, new_h - box_h)
        sy = int(round(max_scroll * max(0.0, min(1.0, scroll_progress))))
        cropped = im_rs.crop((0, sy, box_w, sy + box_h))

        draw_soft_shadow_box(
            canvas, (x0 - 4, y0 - 4, x0 + box_w + 4, y0 + box_h + 4),
            radius=22, fill=(24, 24, 28, 255), outline=(252, 211, 77, 200), outline_w=3,
            shadow_offset=(0, 12), shadow_blur=20, shadow_alpha=120,
        )
        mask = Image.new("L", (box_w, box_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, box_w, box_h], radius=18, fill=255)
        canvas.paste(cropped, (x0, y0), mask)
        return

    if mode == "dual" and len(paths) >= 2:
        # Dark background + two side-by-side rounded screenshots (Style 1 landscape fast-cut)
        bg = Image.new("RGBA", (W, H), (17, 17, 19, 255))
        canvas.alpha_composite(bg)
        scale = W / 2560.0
        target_h = int(round(1120 * scale)) if is_landscape else int(round(H * 0.48))
        gap = int(round(84 * scale)) if is_landscape else 36
        ims = []
        for p in paths[:2]:
            im = prep_img(p)
            tw = int(round(im.width * target_h / max(1, im.height)))
            max_each = (W - gap - 140) // 2
            if tw > max_each:
                target_h_local = int(round(im.height * max_each / max(1, im.width)))
                im = im.resize((max_each, target_h_local), Image.LANCZOS)
            else:
                im = im.resize((tw, target_h), Image.LANCZOS)
            ims.append(im)
        tot_w = ims[0].width + gap + ims[1].width
        sx = (W - tot_w) // 2
        cy = int(H * 0.47)
        for im in ims:
            sy = cy - im.height // 2
            draw_soft_shadow_box(
                canvas, (sx, sy, sx + im.width, sy + im.height),
                radius=26, fill=(28, 28, 32, 255), outline=(255, 255, 255, 45), outline_w=2,
                shadow_offset=(0, 14), shadow_blur=24, shadow_alpha=130,
            )
            mask = Image.new("L", im.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.width, im.height], radius=24, fill=255)
            canvas.paste(im, (sx, sy), mask)
            sx += im.width + gap
        return

    # Default: Style 1 centered straight-edge screenshot (no fancy frame, never dim background)
    im = prep_img(paths[0])
    if is_landscape:
        max_w = int(W * 0.56)
        max_h = int(H * 0.72)
        cy = int(H * 0.45)
    else:
        is_tall = im.height > im.width * 1.15
        max_w = int(W * (0.64 if is_tall else 0.92))
        max_h = int(H * (0.55 if is_tall else 0.38))
        cy = int(H * 0.40)
    im.thumbnail((max_w, max_h), Image.LANCZOS)
    px = (W - im.width) // 2
    py = cy - im.height // 2
    canvas.paste(im, (px, py), im)


def draw_visual_card(canvas: Image.Image, card: dict, W: int, H: int, is_landscape: bool,
                     default_card_y: int = None):
    """
    Built-in high-craft vector visual cards for Style 1 talking-head videos:
      compare | terminal | github | list | stat | formula
    Zero missing-glyph boxes — all icons drawn with Pillow vectors!
    """
    ctype = card.get("type", "list")
    scale = (W / 2560.0) if is_landscape else (W / 1440.0)

    if is_landscape:
        card_w = int(round(1080 * scale))
        card_h = int(round(460 * scale))
        x0 = int(round(84 * scale))
        y0 = int(card.get("y", default_card_y or int(H * 0.46)))
    else:
        card_w = int(round(1240 * scale))
        card_h = int(round(380 * scale))
        x0 = (W - card_w) // 2
        # Default cleanly below chin (y=1465..1845 on 1440x2560) and well above subtitles!
        y0 = int(card.get("y", default_card_y or int(H * 0.572)))
    x1, y1 = x0 + card_w, y0 + card_h

    f_lg = load_font("hiragino", max(26, int(round(46 * scale))), index=2)
    f_md = load_font("hiragino", max(22, int(round(38 * scale))), index=2)
    f_sm = load_font("hiragino", max(18, int(round(30 * scale))), index=0)
    f_sm_b = load_font("hiragino", max(18, int(round(30 * scale))), index=2)

    if ctype == "compare":
        draw_soft_shadow_box(
            canvas, (x0, y0, x1, y1), radius=24,
            fill=(20, 22, 28, 240), outline=(255, 230, 0, 180), outline_w=3,
            shadow_offset=(0, 12), shadow_blur=20, shadow_alpha=120,
        )
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        pad = int(30 * scale)
        row_h = (card_h - pad * 3) // 2
        r1_y0, r1_y1 = y0 + pad, y0 + pad + row_h
        r2_y0, r2_y1 = r1_y1 + pad, y1 - pad
        # Row 1: Bad (Red X)
        d.rounded_rectangle([x0 + pad, r1_y0, x1 - pad, r1_y1], radius=16,
                            fill=(58, 28, 32, 228), outline=(235, 87, 87, 175), width=2)
        cr = int(28 * scale)
        rcx, rcy = x0 + pad + int(54 * scale), (r1_y0 + r1_y1) // 2
        d.ellipse([rcx - cr, rcy - cr, rcx + cr, rcy + cr], fill=(235, 87, 87, 255))
        draw_cross(d, rcx, rcy, cr * 1.25, (255, 255, 255, 255), width=max(4, int(6 * scale)))
        bad_txt = strip_urls(card.get("bad", ""))
        tx = x0 + pad + int(106 * scale)
        d.text((tx, rcy), bad_txt, font=f_lg, fill=(255, 210, 210, 255), anchor="lm")
        if card.get("strike_bad"):
            bw = measure_text(d, bad_txt, f_lg)[0]
            d.line([(tx - 4, rcy), (tx + bw + 4, rcy)], fill=(235, 87, 87, 235), width=max(3, int(5 * scale)))

        # Row 2: Good (Green Check)
        good_txt = strip_urls(card.get("good", ""))
        good_sub = strip_urls(card.get("good_sub", ""))
        if good_txt:
            d.rounded_rectangle([x0 + pad, r2_y0, x1 - pad, r2_y1], radius=16,
                                fill=(24, 54, 40, 236), outline=(78, 210, 130, 220), width=3)
            gcx, gcy = x0 + pad + int(54 * scale), (r2_y0 + r2_y1) // 2
            d.ellipse([gcx - cr, gcy - cr, gcx + cr, gcy + cr], fill=(56, 198, 114, 255))
            draw_check(d, gcx, gcy, cr * 1.35, (255, 255, 255, 255), width=max(4, int(6 * scale)))
            if good_sub:
                d.text((tx, gcy - int(22 * scale)), good_txt, font=f_lg, fill=(255, 230, 0, 255), anchor="lm")
                d.text((tx, gcy + int(28 * scale)), good_sub, font=f_sm, fill=(186, 240, 206, 255), anchor="lm")
            else:
                d.text((tx, gcy), good_txt, font=f_lg, fill=(255, 230, 0, 255), anchor="lm")
        canvas.alpha_composite(fg)
        return

    if ctype == "terminal":
        draw_soft_shadow_box(
            canvas, (x0, y0, x1, y1), radius=22,
            fill=(18, 20, 26, 245), outline=(235, 87, 87, 190), outline_w=3,
            shadow_offset=(0, 12), shadow_blur=20, shadow_alpha=130,
        )
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        bar_h = int(58 * scale)
        d.rounded_rectangle([x0 + 2, y0 + 2, x1 - 2, y0 + bar_h], radius=20, fill=(32, 35, 44, 255))
        d.rectangle([x0 + 2, y0 + bar_h // 2, x1 - 2, y0 + bar_h], fill=(32, 35, 44, 255))
        for idx, col in enumerate([(255, 95, 86, 255), (255, 189, 46, 255), (39, 201, 63, 255)]):
            cx = x0 + int((36 + idx * 30) * scale)
            cy = y0 + bar_h // 2
            r = int(9 * scale)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
        title = strip_urls(card.get("title", "terminal.log"))
        d.text(((x0 + x1) // 2, y0 + bar_h // 2), title, font=f_sm_b, fill=(180, 186, 198, 255), anchor="mm")
        lines = card.get("lines", [])[:5]
        ly = y0 + bar_h + int(34 * scale)
        step = max(44, (card_h - bar_h - int(48 * scale)) // max(1, len(lines)))
        for line in lines:
            ltxt = strip_urls(str(line))
            is_err = any(k in ltxt for k in ("Error", "报错", "失败", "Fail", "ERR"))
            col = (255, 118, 118, 255) if is_err else (218, 224, 236, 255)
            d.text((x0 + int(36 * scale), ly), f"> {ltxt}", font=f_sm_b, fill=col, anchor="lm")
            ly += step
        canvas.alpha_composite(fg)
        return

    if ctype == "github":
        draw_soft_shadow_box(
            canvas, (x0, y0, x1, y1), radius=24,
            fill=(19, 24, 34, 244), outline=(96, 165, 250, 210), outline_w=3,
            shadow_offset=(0, 12), shadow_blur=20, shadow_alpha=130,
        )
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        pad = int(34 * scale)
        repo = strip_urls(card.get("repo", "github/open-source"))
        stars = strip_urls(str(card.get("stars", "12.8k")))
        badge = strip_urls(card.get("badge", "免费开源"))
        desc = strip_urls(card.get("desc", ""))
        bullets = card.get("bullets", [])[:3]

        # Top row: search icon + repo name + star pill
        top_y = y0 + int(54 * scale)
        draw_search_icon(d, x0 + pad + int(18 * scale), top_y, int(15 * scale), (96, 165, 250, 255), width=4)
        d.text((x0 + pad + int(52 * scale), top_y), repo, font=f_md, fill=(255, 255, 255, 255), anchor="lm")
        # Star pill on right
        sw = measure_text(d, stars, f_sm_b)[0] + int(62 * scale)
        px0 = x1 - pad - sw
        d.rounded_rectangle([px0, top_y - int(26 * scale), x1 - pad, top_y + int(26 * scale)],
                            radius=26, fill=(44, 38, 18, 255), outline=(255, 215, 64, 220), width=2)
        draw_star(d, px0 + int(26 * scale), top_y, int(13 * scale), (255, 215, 64, 255))
        d.text((px0 + int(48 * scale), top_y), stars, font=f_sm_b, fill=(255, 230, 100, 255), anchor="lm")

        # Badge + desc
        mid_y = top_y + int(64 * scale)
        bw = measure_text(d, badge, f_sm_b)[0] + int(34 * scale)
        d.rounded_rectangle([x0 + pad, mid_y - int(22 * scale), x0 + pad + bw, mid_y + int(22 * scale)],
                            radius=12, fill=(24, 62, 44, 255), outline=(78, 210, 130, 220), width=2)
        d.text((x0 + pad + bw // 2, mid_y), badge, font=f_sm_b, fill=(134, 239, 172, 255), anchor="mm")
        if desc:
            d.text((x0 + pad + bw + int(22 * scale), mid_y), desc, font=f_sm, fill=(200, 210, 228, 255), anchor="lm")

        # Bullets with vector green checks
        by = mid_y + int(68 * scale)
        for b in bullets:
            draw_check(d, x0 + pad + int(18 * scale), by, int(28 * scale), (78, 210, 130, 255), width=5)
            d.text((x0 + pad + int(48 * scale), by), strip_urls(str(b)), font=f_md, fill=(240, 244, 252, 255), anchor="lm")
            by += int(58 * scale)
        canvas.alpha_composite(fg)
        return

    if ctype == "stat":
        draw_soft_shadow_box(
            canvas, (x0, y0, x1, y1), radius=24,
            fill=(20, 22, 28, 242), outline=(255, 230, 0, 190), outline_w=3,
            shadow_offset=(0, 12), shadow_blur=20, shadow_alpha=125,
        )
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        pad = int(32 * scale)
        mid_x = (x0 + x1) // 2
        half_gap = int(42 * scale)
        # Left box (pain)
        d.rounded_rectangle([x0 + pad, y0 + pad, mid_x - half_gap, y1 - pad], radius=18,
                            fill=(54, 28, 32, 225), outline=(235, 87, 87, 180), width=2)
        lcx = (x0 + pad + mid_x - half_gap) // 2
        d.text((lcx, y0 + int(115 * scale)), strip_urls(card.get("left_label", "从零手写")),
               font=f_sm_b, fill=(240, 175, 175, 255), anchor="mm")
        d.text((lcx, y0 + int(220 * scale)), strip_urls(card.get("left_val", "折腾一晚上")),
               font=f_lg, fill=(255, 120, 120, 255), anchor="mm")
        # Arrow in middle
        draw_arrow_right(d, mid_x - half_gap + 10, (y0 + y1) // 2, mid_x + half_gap - 10,
                         (255, 230, 0, 255), width=max(4, int(6 * scale)), head=int(18 * scale))
        # Right box (win)
        d.rounded_rectangle([mid_x + half_gap, y0 + pad, x1 - pad, y1 - pad], radius=18,
                            fill=(22, 56, 40, 238), outline=(78, 210, 130, 220), width=3)
        rcx = (mid_x + half_gap + x1 - pad) // 2
        d.text((rcx, y0 + int(115 * scale)), strip_urls(card.get("right_label", "开源微调")),
               font=f_sm_b, fill=(175, 240, 200, 255), anchor="mm")
        d.text((rcx, y0 + int(220 * scale)), strip_urls(card.get("right_val", "十几分钟跑通")),
               font=f_lg, fill=(255, 230, 0, 255), anchor="mm")
        canvas.alpha_composite(fg)
        return

    if ctype == "formula":
        draw_soft_shadow_box(
            canvas, (x0, y0, x1, y1), radius=24,
            fill=(20, 22, 28, 244), outline=(255, 230, 0, 220), outline_w=3,
            shadow_offset=(0, 12), shadow_blur=20, shadow_alpha=130,
        )
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        badge = strip_urls(card.get("badge", "核心方法论"))
        bw = measure_text(d, badge, f_sm_b)[0] + int(48 * scale)
        bx0 = (x0 + x1 - bw) // 2
        by0 = y0 + int(28 * scale)
        d.rounded_rectangle([bx0, by0, bx0 + bw, by0 + int(52 * scale)], radius=26, fill=(255, 230, 0, 255))
        d.text(((x0 + x1) // 2, by0 + int(26 * scale)), badge, font=f_sm_b, fill=(20, 22, 28, 255), anchor="mm")

        s1 = strip_urls(card.get("step1", ""))
        s2 = strip_urls(card.get("step2", ""))
        d.text(((x0 + x1) // 2, y0 + int(165 * scale)), f"01  {s1}", font=f_lg, fill=(255, 255, 255, 255), anchor="mm")
        d.text(((x0 + x1) // 2, y0 + int(268 * scale)), f"02  {s2}", font=f_lg, fill=(255, 230, 0, 255), anchor="mm")
        canvas.alpha_composite(fg)
        return

    # Default: 'list' card (supports highlight_idx for progressive reveal!)
    draw_soft_shadow_box(
        canvas, (x0, y0, x1, y1), radius=24,
        fill=(22, 24, 30, 240), outline=(255, 230, 0, 175), outline_w=3,
        shadow_offset=(0, 12), shadow_blur=20, shadow_alpha=120,
    )
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    pad = int(34 * scale)
    title = strip_urls(card.get("title", ""))
    items = card.get("items", [])[:4]
    hi_idx = card.get("highlight_idx", -1)
    cur_y = y0 + int(50 * scale)
    if title:
        d.text((x0 + pad, cur_y), title, font=f_sm_b, fill=(255, 230, 0, 255), anchor="lm")
        cur_y += int(58 * scale)
    row_step = max(int(58 * scale), (y1 - pad - cur_y) // max(1, len(items)))
    for i, item in enumerate(items):
        active = (hi_idx == -1 or i == hi_idx)
        bg_row = (42, 46, 58, 235) if i == hi_idx else (32, 35, 44, 180)
        out_row = (255, 230, 0, 210) if i == hi_idx else (255, 255, 255, 35)
        d.rounded_rectangle([x0 + pad, cur_y - int(28 * scale), x1 - pad, cur_y + int(34 * scale)],
                            radius=14, fill=bg_row, outline=out_row, width=2)
        d.text((x0 + pad + int(22 * scale), cur_y + int(3 * scale)), f"0{i+1}",
               font=f_sm_b, fill=(255, 230, 0, 255) if active else (130, 136, 148, 255), anchor="lm")
        d.text((x0 + pad + int(82 * scale), cur_y + int(3 * scale)), strip_urls(str(item)),
               font=f_md, fill=(255, 255, 255, 255) if active else (160, 166, 178, 255), anchor="lm")
        cur_y += row_step
    canvas.alpha_composite(fg)


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 render_style1.py <plan.json>")
        sys.exit(1)

    with open(sys.argv[1], "r", encoding="utf-8") as f:
        plan = json.load(f)

    src_video = os.path.abspath(plan["video"])
    out_video = os.path.abspath(plan["output"])
    work_dir = os.path.abspath(plan.get("work_dir") or os.path.dirname(out_video))
    ov_dir = os.path.join(work_dir, "overlays_s1")
    os.makedirs(ov_dir, exist_ok=True)
    os.makedirs(os.path.dirname(out_video), exist_ok=True)

    info = probe_video(src_video)
    W, H = info["width"], info["height"]
    orig_dur = info["duration"]
    is_landscape = W > H
    speed = float(plan.get("speed", 1.0))
    volume = float(plan.get("volume", 1.25 if is_landscape else 1.3))
    out_dur = orig_dur / speed
    sub_y = plan.get("sub_y")
    card_y = plan.get("card_y")
    if sub_y is None and (not is_landscape) and plan.get("cards"):
        sub_y = int(H * 0.785)

    def sc(t):
        return max(0.0, min(out_dur, float(t) / speed))

    # Normalize all timed items onto output timeline
    subs = [(sc(s[0]), sc(s[1]), str(s[2])) for s in plan.get("subtitles", []) if sc(s[1]) > sc(s[0])]
    hooks = [{**h, "s": sc(h["start"]), "e": sc(h["end"])} for h in plan.get("hooks", []) if sc(h["end"]) > sc(h["start"])]
    caps = [{**c, "s": sc(c["start"]), "e": sc(c["end"])} for c in plan.get("capsules", []) if sc(c["end"]) > sc(c["start"])]
    imgs = [{**im, "s": sc(im["start"]), "e": sc(im["end"])} for im in plan.get("images", []) if sc(im["end"]) > sc(im["start"])]
    cards = [{**cd, "s": sc(cd["start"]), "e": sc(cd["end"])} for cd in plan.get("cards", []) if sc(cd["end"]) > sc(cd["start"])]

    # Build deduplicated event boundaries
    pts = {0.0, round(out_dur, 4)}
    for s, e, _ in subs:
        pts.add(round(s, 4))
        pts.add(round(e, 4))
    for grp in (hooks, caps, cards):
        for it in grp:
            pts.add(round(it["s"], 4))
            pts.add(round(it["e"], 4))
    for im in imgs:
        pts.add(round(im["s"], 4))
        pts.add(round(im["e"], 4))
        # For scroll_left tall images, sample 15fps slices ONLY during its active span
        if im.get("mode") == "scroll_left":
            steps = max(2, int(round((im["e"] - im["s"]) * 15)))
            for k in range(1, steps):
                pts.add(round(im["s"] + (im["e"] - im["s"]) * k / steps, 4))

    sorted_pts = sorted(pts)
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
        active_hook = next((idx for idx, h in enumerate(hooks) if h["s"] <= tm < h["e"]), -1)
        active_cap = next((idx for idx, c in enumerate(caps) if c["s"] <= tm < c["e"]), -1)
        active_img = next((idx for idx, im in enumerate(imgs) if im["s"] <= tm < im["e"]), -1)
        active_card = next((idx for idx, cd in enumerate(cards) if cd["s"] <= tm < cd["e"]), -1)

        scroll_bucket = -1
        scroll_prog = 0.0
        if active_img >= 0 and imgs[active_img].get("mode") == "scroll_left":
            im = imgs[active_img]
            scroll_prog = (tm - im["s"]) / max(0.01, im["e"] - im["s"])
            scroll_bucket = int(round(scroll_prog * 1000))

        key = (active_sub, active_hook, active_cap, active_img, active_card, scroll_bucket)
        if key not in state_cache:
            canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            if active_img >= 0:
                draw_image_broll(canvas, imgs[active_img], W, H, is_landscape, scroll_progress=scroll_prog)
            if active_card >= 0:
                draw_visual_card(canvas, cards[active_card], W, H, is_landscape, default_card_y=card_y)
            if active_cap >= 0 and is_landscape:
                draw_landscape_capsule(canvas, caps[active_cap], W, H)
            if active_hook >= 0:
                draw_hook_text(canvas, hooks[active_hook], W, H, is_landscape)
            if active_sub >= 0:
                draw_style1_subtitle(canvas, subs[active_sub][2], W, H, is_landscape, sub_y=sub_y)
            png_path = os.path.join(ov_dir, f"ov_{png_count:04d}.png")
            canvas.save(png_path, compress_level=1)
            state_cache[key] = png_path
            png_count += 1

        concat_lines.append(f"file '{state_cache[key]}'")
        concat_lines.append(f"duration {seg_d:.6f}")

    if concat_lines:
        # FFmpeg concat demuxer needs last file repeated once
        last_file = concat_lines[-2]
        concat_lines.append(last_file)

    concat_txt = os.path.join(work_dir, "overlay_s1_concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as f:
        f.write("\n".join(concat_lines) + "\n")

    # Optional subtle pop SFX on cards & image B-roll entries
    use_sfx = bool(plan.get("sfx", True)) and (len(cards) > 0 or len(imgs) > 0)
    sfx_events = []
    if use_sfx:
        for cd in cards:
            sfx_events.append((cd["s"], cd.get("sfx", "pop")))
        for im in imgs:
            if im.get("sfx"):
                sfx_events.append((im["s"], im["sfx"]))
    sfx_wav = None
    if sfx_events:
        sfx_wav = os.path.join(work_dir, "sfx_s1.wav")
        synthesize_sfx_track(sfx_events, out_dur, sfx_wav)

    # Build single-pass hardware-accelerated FFmpeg command
    cmd = [FFMPEG, "-y", "-i", src_video, "-f", "concat", "-safe", "0", "-i", concat_txt]
    if sfx_wav:
        cmd.extend(["-i", sfx_wav])

    v_pre = f"[0:v]setpts=PTS/{speed:.4f},fps=30[vbase]" if abs(speed - 1.0) > 0.001 else "[0:v]fps=30[vbase]"
    a_speed = f"atempo={speed:.4f}," if abs(speed - 1.0) > 0.001 else ""
    if sfx_wav:
        a_chain = (
            f"[0:a]{a_speed}volume={volume:.2f}[avoice];"
            f"[avoice][2:a]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95[outa]"
        )
    else:
        a_chain = f"[0:a]{a_speed}volume={volume:.2f},alimiter=limit=0.95[outa]"

    fc = f"{v_pre};[1:v]fps=30,format=rgba[ov];[vbase][ov]overlay=0:0:shortest=1:format=auto[outv];{a_chain}"
    cmd.extend([
        "-filter_complex", fc,
        "-map", "[outv]", "-map", "[outa]",
        *get_video_encoder_args("11M"),
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart", out_video,
    ])
    print(f"[Style 1] Rendering {png_count} unique PNGs -> {out_video} ({W}x{H}, speed={speed}x)...")
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    # Auto-pick 6 verification timestamps hitting cards/images/subtitles
    verify_times = []
    for cd in cards[:4]:
        verify_times.append((cd["s"] + cd["e"]) / 2.0)
    for im in imgs[:2]:
        verify_times.append((im["s"] + im["e"]) / 2.0)
    while len(verify_times) < 6:
        p = (len(verify_times) + 0.5) / 6.0
        verify_times.append(out_dur * p)
    verify_times = sorted(verify_times[:6])
    verify_jpg = os.path.join(work_dir, "verify_s1.jpg")
    make_verify_sheet(out_video, verify_times, verify_jpg, cols=3, thumb_w=440)

    size_mb = os.path.getsize(out_video) / (1024 * 1024)
    print(f"OK: Style 1 rendered -> {out_video} ({size_mb:.1f} MB, {out_dur:.1f}s)")
    print(f"Verify sheet -> {verify_jpg}")


if __name__ == "__main__":
    main()
