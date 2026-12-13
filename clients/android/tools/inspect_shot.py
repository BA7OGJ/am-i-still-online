#!/usr/bin/env python3
"""把截图转成文本，供没有图像输入的终端里检查视觉效果。

三个输出：

1. 关键坐标采样（顶/中/底、左右边距）；
2. 调色板命中统计（画布、玻璃、well、墨色、琥珀、雾蓝）；
3. 40×70 的亮度 ASCII 图 —— 看得出「内容在哪里、有没有叠在一起」，
   但看不出字号细节，所以还要配合 `android_ui_describe` 的元素树。

用法：
    python clients/android/tools/inspect_shot.py shots/xx.png
"""

from __future__ import annotations

import sys

from PIL import Image

# Native 设计稿的浅色调色板（偶发偏差按 ±10 容忍）
PALETTE = {
    "canvas": (246, 246, 244),
    "glass": (250, 250, 249),
    "well": (236, 236, 233),
    "hairline": (220, 220, 216),
    "ink": (17, 17, 19),
    "ink2": (110, 110, 115),
    "ink3": (180, 180, 185),
    "tint": (180, 121, 31),
    "glow": (242, 201, 122),
    "mist": (220, 229, 235),
}

RAMP = " .:-=+*#%@"


def near(pixel: tuple[int, int, int], target: tuple[int, int, int], tolerance: int = 12) -> bool:
    return all(abs(pixel[i] - target[i]) <= tolerance for i in range(3))


def main() -> int:
    if len(sys.argv) < 2:
        print("用法：inspect_shot.py <png>")
        return 2
    image = Image.open(sys.argv[1]).convert("RGB")
    width, height = image.size
    print(f"尺寸: {width}x{height}")

    points = {
        "左上(10,10)": (10, 10),
        "顶部中央(中, 30)": (width // 2, 30),
        "上部(中, 180)": (width // 2, 180),
        "中部(中, 1200)": (width // 2, 1200),
        "下部(中, 2250)": (width // 2, 2250),
        "左下(10, 2380)": (10, 2380),
        "左边距(8, 700)": (8, 700),
    }
    for label, (x, y) in points.items():
        x = min(max(x, 0), width - 1)
        y = min(max(y, 0), height - 1)
        print(f"  {label}: {image.getpixel((x, y))}")

    counts = {name: 0 for name in PALETTE}
    for y in range(0, height, 4):
        for x in range(0, width, 4):
            pixel = image.getpixel((x, y))
            for name, target in PALETTE.items():
                if near(pixel, target):
                    counts[name] += 1
                    break
    total = sum(counts.values()) or 1
    print("调色板命中（每 16 像素采样）:")
    for name, count in sorted(counts.items(), key=lambda item: -item[1]):
        print(f"  {name:9s} {count * 100.0 / total:5.1f}%")

    # 亮度 ASCII 图
    columns, rows = 40, 70
    small = image.resize((columns, rows), Image.BILINEAR)
    print("亮度图（暗=文字/图标，亮=画布）:")
    for y in range(rows):
        line = []
        for x in range(columns):
            r, g, b = small.getpixel((x, y))
            luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
            index = int((1.0 - luminance) * (len(RAMP) - 1))
            line.append(RAMP[min(max(index, 0), len(RAMP) - 1)])
        print("".join(line))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
