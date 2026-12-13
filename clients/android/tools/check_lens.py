#!/usr/bin/env python3
"""检查标签栏选中「透镜」的光学特征。

透镜好不好看，可以拆成四个可测的信号，比"我觉得还行"靠谱：

  1. 镜体比栏体暗一档（玻璃压在亮底上的固有反差）；
  2. 左上有一枚比镜体亮的月牙（点光源反射像），峰值接近纯白；
  3. 右下有一小片偏暖区域（焦散：R 明显高于 B）—— 这是"光穿过透镜"的证据；
  4. 上缘比下缘亮（光程差）。

标签栏是一条**浮在内容之上**的胶囊，所以它上下都有画布色的空隙。
检测就利用这一点：从底部往上找"这一行亮、再往下 6px 已经是画布"的位置，再向上走，
遇到空隙就停。这样不会把上面的内容面板误当成栏体。

用法：
    python clients/android/tools/check_lens.py shots/xx.png
"""

from __future__ import annotations

import statistics
import sys

from PIL import Image

CANVAS_TOLERANCE = 4.0
BAR_MIN_HEIGHT = 120
BAR_MAX_HEIGHT = 240
# 屏幕密度（px per pt）。本机 Pixel 8 模拟器是 420dpi → 2.625；换机时用 --density 覆盖。
DENSITY = 2.625


def luminance(pixel: tuple[int, int, int]) -> float:
    return 0.2126 * pixel[0] + 0.7152 * pixel[1] + 0.0722 * pixel[2]


def is_canvas(image: Image.Image, canvas: tuple[int, int, int], x: int, y: int) -> bool:
    pixel = image.getpixel((x, y))
    return all(abs(pixel[i] - canvas[i]) <= CANVAS_TOLERANCE for i in range(3))


def find_bar(image: Image.Image) -> tuple[int, int, int, int] | None:
    """返回胶囊的 (left, top, right, bottom)。

    下沿靠"这一行亮、再往下 8px 是画布"定位；上沿不靠内容判断 ——
    内容会滚到栏杆下面，栏体上方不一定是画布。改用几何关系：
    胶囊左右各留 20pt 页边距、高 62pt，于是 density = (屏宽 - 栏宽) / 40，
    top = bottom - 62 * density。
    """
    width, height = image.size
    canvas = image.getpixel((6, height - 30))
    # 多列探测：中线可能正好压在选中项的文字/图标上（那一列是暗的），
    # 所以铺一排探测列，取「最靠下、且下方 8px 是画布」的那条亮带 —— 它就是胶囊下沿。
    probes = [int(width * ratio) for ratio in (0.06, 0.22, 0.38, 0.5, 0.62, 0.78, 0.94)]
    bottom = None
    for y in range(height - 8, int(height * 0.72), -1):
        below = min(height - 1, y + 8)
        hit = None
        for x in probes:
            if is_canvas(image, canvas, x, y):
                continue
            if luminance(image.getpixel((x, y))) < 249:
                continue
            if is_canvas(image, canvas, x, below):
                hit = x
                break
        if hit is not None:
            bottom = y
            break
    if bottom is None:
        return None
    # 左右端在「下沿往上 60px」量：那里已经过了圆角，接近胶囊最宽处。
    row = bottom - 60
    xs = [x for x in range(0, width, 2) if luminance(image.getpixel((x, row))) > 248]
    if not xs:
        return None
    left, right = min(xs), max(xs)
    # 高度是设计规格 62pt；屏密度用 wm density（420dpi → 2.625），也可用 --density 覆盖。
    density = DENSITY
    top = bottom - round(62 * density)
    if not (BAR_MIN_HEIGHT <= bottom - top <= BAR_MAX_HEIGHT):
        return None
    return left, top, right, bottom


def mean_luminance(image: Image.Image, x0: int, y0: int, x1: int, y1: int, step: int = 3) -> float:
    values = [
        luminance(image.getpixel((x, y)))
        for y in range(y0, y1, step)
        for x in range(x0, x1, step)
    ]
    return statistics.mean(values) if values else 0.0


def main() -> int:
    global DENSITY
    args = [a for a in sys.argv[1:]]
    explicit: tuple[int, int, int, int] | None = None
    selected_tab = 0
    dark_mode = False
    for arg in list(args):
        if arg.startswith("--density="):
            DENSITY = float(arg.split("=", 1)[1])
            args.remove(arg)
        elif arg.startswith("--bar="):
            parts = [int(v) for v in arg.split("=", 1)[1].split(",")]
            if len(parts) != 4:
                print("--bar 需要四个整数：x0,y0,x1,y1")
                return 2
            explicit = (parts[0], parts[1], parts[2], parts[3])
            args.remove(arg)
        elif arg.startswith("--tab="):
            selected_tab = int(arg.split("=", 1)[1])
            args.remove(arg)
        elif arg == "--dark":
            dark_mode = True
            args.remove(arg)
    if not args:
        print("用法：check_lens.py <png> [--tab=0|1|2] [--dark] [--density=2.625] [--bar=x0,y0,x1,y1]")
        return 2
    image = Image.open(args[0]).convert("RGB")
    bar = explicit if explicit is not None else find_bar(image)
    if bar is None:
        print("没找到标签栏（截图里可能没有它，或屏幕是黑的）")
        return 1
    left, top, right, bottom = bar
    bar_h = bottom - top
    tab_w = (right - left) / 3.0
    print(f"标签栏 x {left}..{right}（宽 {right-left}）  y {top}..{bottom}（高 {bar_h}）")

    # 选中项（第一项）的范围，去掉两端圆角与内容行（图标/文字占中线）。
    x0 = int(left + tab_w * (selected_tab + 0.08))
    x1 = int(left + tab_w * (selected_tab + 0.92))
    y0 = top + int(bar_h * 0.06)
    # 药丸在栏内上下各缩进 4pt，底缘信号要量在**药丸**下沿，不是胶囊下沿。
    pill_bottom = bottom - round(4 * DENSITY)
    y1 = bottom - int(bar_h * 0.06)
    content_top = top + int(bar_h * 0.18)
    content_bottom = bottom - int(bar_h * 0.10)

    body = mean_luminance(image, x0, y0, x1, y1)
    # 参照只做参考、不作为判据：标签栏是半透明的，它下方透出的内容会改变栏体亮度，
    # 换一屏背景（比如设置页）参照就偏了。真正的判据用透镜自身的光学落差。
    ref_tab = 1 if selected_tab != 1 else 0
    ref_x0 = int(left + tab_w * (ref_tab + 0.15))
    ref_x1 = int(left + tab_w * (ref_tab + 0.85))
    ref_y0 = top + int(bar_h * 0.06)
    ref_y1 = top + int(bar_h * 0.20)
    bar_ref = mean_luminance(image, ref_x0, ref_y0, ref_x1, ref_y1)

    # ① 自身落差：顶端（受光面 + 上缘亮线）对底端（收暗面）。
    top_band = mean_luminance(image, x0, y0, x1, y0 + int(bar_h * 0.12))
    bottom_band = mean_luminance(
        image, x0, y1 - int(bar_h * 0.12), x1, y1)
    falloff = top_band - bottom_band

    # 左上象限（避开图标：只取左侧 45%，且在上半部）。
    crescent = max(
        luminance(image.getpixel((x, y)))
        for y in range(y0, content_top)
        for x in range(x0, int(x0 + (x1 - x0) * 0.45), 2)
    )

    # 右下角小片：只取右下角 18%×22%，避开文字行中部。
    wx0, wx1 = int(x0 + (x1 - x0) * 0.74), int(x0 + (x1 - x0) * 0.96)
    wy0, wy1 = int(content_bottom - (content_bottom - y0) * 0.26), content_bottom
    warm = 0.0
    warm_count = 0
    for y in range(wy0, wy1, 2):
        for x in range(wx0, wx1, 2):
            r, g, b = image.getpixel((x, y))
            warm += max(r - b, r - g)  # 琥珀靠 R-B，粉色靠 R-G
            warm_count += 1
    warm_mean = warm / max(1, warm_count)

    # 底缘：透镜主体往下越来越暗，最后 3px 是"被聚回来的光"（焦散边）。
    # 所以厚度信号 = 底缘比最暗行更亮，而不是"下缘更暗"。
    row_means = [
        (y, statistics.mean(luminance(image.getpixel((x, y))) for x in range(x0, x1, 3)))
        for y in range(y0 + 4, pill_bottom - 6, 2)
    ]
    darkest_y, darkest = min(row_means, key=lambda item: item[1])
    rim = statistics.mean(
        statistics.mean(luminance(image.getpixel((x, y))) for x in range(x0, x1, 3))
        for y in range(pill_bottom - 4, pill_bottom)
    )

    print(f"取样：镜体 x {x0}..{x1} y {y0}..{y1}；暖区 x {wx0}..{wx1} y {wy0}..{wy1}")
    ref_label = "深色栏体" if dark_mode else "未选中标签顶带"
    print(f"（参考，不作判据）{ref_label} {bar_ref:6.1f}，镜体均值 {body:6.1f}")
    print()
    print(f"① 上→下落差 {falloff:+6.1f}   顶 {top_band:5.1f} → 底 {bottom_band:5.1f}"
          f"   （浅色应 ≥ 8，深色应 ≥ 12）")
    print(f"② 左上月牙峰值 {crescent:6.1f}   （应 ≥ 252，且比镜体均值亮 ≥ 8）")
    print(f"③ 焦散强度 max(R-B,R-G) {warm_mean:+6.1f}   （1.5 ~ 12：有焦散但不脏）")
    print(f"④ 最暗行 {darkest:5.1f} @y={darkest_y}   底缘聚光 {rim:5.1f}"
          f"   （底缘应比最暗行亮 ≥ 3）")

    ok = True
    # 深色与浅色的绝对亮度不在一个量级（深色栏体 38，浅色 250），阈值分开给。
    need_falloff = 12 if dark_mode else 8
    crescent_floor = 100 if dark_mode else 252
    crescent_rise = 15 if dark_mode else 8
    caustic_floor = 0.5 if dark_mode else 1.5
    if falloff < need_falloff:
        print(f"  ✗ 上下落差不足 {need_falloff}，透镜看起来是一块平的面")
        ok = False
    if crescent < crescent_floor or crescent - body < crescent_rise:
        print("  ✗ 没看到亮月牙（或它没比镜体亮），缺少玻璃反射像")
        ok = False
    if warm_mean < caustic_floor:
        print("  ✗ 右下没有暖色焦散，缺少「光穿过透镜」的证据")
        ok = False
    if warm_mean > 12:
        print("  ✗ 焦散过头，看着会发黄发脏")
        ok = False
    if rim - darkest < 3:
        print("  ✗ 底缘没有聚光亮边，透镜缺厚度")
        ok = False
    print()
    print("结论：" + ("四项光学特征都在" if ok else "有特征缺失，需要调"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())





