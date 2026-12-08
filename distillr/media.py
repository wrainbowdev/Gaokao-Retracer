"""在本地把长截图或 PDF 渲染为有重叠的可读片段。"""

from __future__ import annotations

import math
import threading
import uuid
from pathlib import Path

from PIL import Image, ImageOps
import pypdfium2 as pdfium

from .errors import UserError

PDF_LOCK = threading.Lock()
MAX_FRAGMENTS = 250


def transform_images(paths, output: Path, *, crop=(0, 0, 0, 0), rectangles=()):
    """按相同比例裁去边缘、遮挡指定区域；另存副本，保留原片段。"""
    from PIL import ImageDraw
    if len(crop) != 4 or any(not 0 <= v < 1 for v in crop) or crop[0] + crop[2] >= 1 or crop[1] + crop[3] >= 1:
        raise UserError("裁切范围无效，必须保留部分图片。")
    for rect in rectangles:
        if len(rect) != 4 or not (0 <= rect[0] < rect[2] <= 1 and 0 <= rect[1] < rect[3] <= 1):
            raise UserError("遮挡区域超出图片。")
    target = output / ("batch-" + uuid.uuid4().hex[:12])
    target.mkdir(parents=True, exist_ok=False)
    results = []
    try:
        for i, path in enumerate(paths):
            with Image.open(path) as source:
                image = source.convert("RGB")
            w, h = image.size
            draw = ImageDraw.Draw(image)
            for x1, y1, x2, y2 in rectangles:
                draw.rectangle((int(w*x1), int(h*y1), min(w-1, int(w*x2)), min(h-1, int(h*y2))), fill="white")
            left, top, right, bottom = crop
            box = (int(w*left), int(h*top), w-int(w*right), h-int(h*bottom))
            if box[2] <= box[0] or box[3] <= box[1]:
                raise UserError("裁切后图片过小。")
            destination = target / f"fragment-{i+1:03d}.png"
            image.crop(box).save(destination)
            results.append(destination)
    except (OSError, ValueError):
        raise UserError("无法批量处理图片，请检查选中的片段。") from None
    return results


def spans(height: int, chunk=1700, overlap=100):
    if height <= 0 or chunk <= overlap or overlap < 0:
        raise UserError("图片分段参数无效。")
    top = 0
    while top < height:
        bottom = min(height, top + chunk)
        yield top, bottom
        if bottom == height:
            break
        top = bottom - overlap


def prepare_images(path: Path, output: Path, *, width=1100, chunk=1700, overlap=100) -> list[Path]:
    output.mkdir(parents=True, exist_ok=True)
    source_id = uuid.uuid4().hex[:12]
    result = []

    def store(image: Image.Image):
        if len(result) >= MAX_FRAGMENTS:
            raise UserError("资料超过 250 个片段，请拆分文件后导入。已生成片段保留在私有工作区。")
        target = output / f"{source_id}-{len(result) + 1:03d}.png"
        image.convert("RGB").save(target, optimize=True)
        result.append(target)

    try:
        if path.suffix.lower() == ".pdf":
            # PDFium 不允许多个线程同时调用，包括不同的文档。
            with PDF_LOCK, pdfium.PdfDocument(path) as document:
                for index in range(len(document)):
                    page = document[index]
                    try:
                        page_width, page_height = page.get_size()
                        scale = min(2, width / page_width)
                        rendered_height = math.ceil(page_height * scale)
                        for top, bottom in spans(rendered_height, chunk, overlap):
                            crop = (0, max(0, page_height - bottom / scale), 0, top / scale)
                            bitmap = page.render(scale=scale, crop=crop, fill_color=(255, 255, 255, 255))
                            try:
                                store(bitmap.to_pil())
                            finally:
                                bitmap.close()
                    finally:
                        page.close()
        else:
            with Image.open(path) as source:
                source = ImageOps.exif_transpose(source)
                # 透明区统一变白，发送的图片不带原始元信息。
                if source.mode == "RGBA":
                    white = Image.new("RGB", source.size, "white")
                    white.paste(source, mask=source.getchannel("A"))
                    source = white
                if source.width > width:
                    source = source.resize((width, round(source.height * width / source.width)))
                for top, bottom in spans(source.height, chunk, overlap):
                    store(source.crop((0, top, source.width, bottom)))
    except UserError:
        raise
    except Exception:
        raise UserError("无法读取图片或 PDF。请检查文件是否损坏、加密或尺寸过大。") from None
    if not result:
        raise UserError("文件没有可处理的页面。")
    return result
