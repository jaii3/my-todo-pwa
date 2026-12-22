"""生成 demo 用的主屏幕图标 icon.png（512x512，iOS 风格圆角 + 蓝色背景 + 白色勾选）。"""
from PIL import Image, ImageDraw

SIZE = 512
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# iOS 图标圆角半径（约 22.37%）
radius = int(SIZE * 0.2237)
d.rounded_rectangle([0, 0, SIZE, SIZE], radius=radius, fill=(0, 122, 255, 255))

# 白色圆角方块底（便签感）
card_margin = SIZE * 0.24
card_r = int(SIZE * 0.08)
d.rounded_rectangle(
    [card_margin, card_margin, SIZE - card_margin, SIZE - card_margin],
    radius=card_r, fill=(255, 255, 255, 255),
)

# 勾线（两段粗白线画在蓝色背景上）
d.line([(SIZE*0.30, SIZE*0.52), (SIZE*0.45, SIZE*0.67)], fill=(0, 122, 255, 255), width=int(SIZE*0.06))
d.line([(SIZE*0.45, SIZE*0.67), (SIZE*0.72, SIZE*0.35)], fill=(0, 122, 255, 255), width=int(SIZE*0.06))

img.save("icon.png")
print("icon.png saved,", img.size)
