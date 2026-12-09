"""Local OCR and visual comparison with Valve's TF2 inventory icons."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re

import cv2
import numpy as np
from PIL import Image, ImageOps
from rapidfuzz import fuzz, process
from market import MarketError, catalog, get
from localization import strip_quality, translations, normalize

CACHE = Path(__file__).parent / ".cache" / "icons"
COMMON = {725, 5021, 5000, 5001, 5002, 5050, 5046}


@lru_cache(maxsize=1)
def ocr_engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=2)


def read_text(image):
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((2500, 2500))
    if image.width < 600:
        scale = min(3, 600 / image.width)
        image = image.resize((round(image.width * scale), round(image.height * scale)))
    result, _ = ocr_engine()(np.array(image))
    return [entry[1] for entry in (result or []) if entry[2] >= .55]


def text_candidates(lines, items):
    names = set(i["item_name"] for i in items if i.get("item_name"))
    aliases = {}
    for name in sorted(names):
        aliases.setdefault(strip_quality(name), []).append(name)
    for german, english in translations()["aliases"].items():
        matching = [name for name in english if name in names]
        if matching:
            aliases.setdefault(strip_quality(german), []).extend(matching)
    scored = {}
    # Steam wraps long German names across two or three lines.
    spans = [" ".join(lines[i:i+n]) for n in (1,2,3) for i in range(len(lines)-n+1)]
    for line in spans:
        line = re.sub(r"^(?:The |Non-Craftable )+", "", line, flags=re.I)
        line = strip_quality(line)
        if len(line) < 4:
            continue
        for alias, score, _ in process.extract(line, aliases.keys(), scorer=fuzz.ratio, limit=3):
            if score >= 86:
                for name in aliases[alias]:
                    scored[name] = max(score, scored.get(name, 0))
    return sorted(scored, key=scored.get, reverse=True)[:6]


def icon_path(url):
    return CACHE / (sha256(url.encode()).hexdigest() + ".png")


def download_icon(url):
    path = icon_path(url)
    if not path.exists():
        response = get(url.replace("http://", "https://", 1))
        image = Image.open(BytesIO(response.content)).convert("RGBA")
        image.thumbnail((160, 160))
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        image.save(tmp, format="PNG")
        tmp.replace(path)
    return path


def build_index(progress=None):
    urls = list(dict.fromkeys(i["image_url"] for i in catalog() if i.get("image_url")))
    missing = [url for url in urls if not icon_path(url).exists()]
    failed = 0
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(download_icon, url) for url in missing]
        for done, future in enumerate(as_completed(futures), 1):
            try:
                future.result()
            except (MarketError, OSError, ValueError):
                failed += 1
            if progress:
                progress(done, len(missing))
    reference_vectors.cache_clear()
    return len(urls) - failed, failed


def foreground(image, official=False):
    rgba = np.array(image.convert("RGBA"))
    rgb = rgba[:, :, :3]
    if official and rgba[:, :, 3].min() < 200:
        mask = (rgba[:, :, 3] > 45).astype(np.uint8)
    else:
        h, w = rgb.shape[:2]
        border = max(2, round(min(w, h) * .04))
        if min(w,h) <= 2*border:
            return None
        rgb = rgb[border:h-border, border:w-border].copy()
        h, w = rgb.shape[:2]
        samples = np.concatenate((rgb[:max(1,h//8)].reshape(-1,3), rgb[-max(1,h//8):].reshape(-1,3)))
        bg = np.median(samples, axis=0)
        mask = (np.linalg.norm(rgb.astype(float) - bg, axis=2) > 32).astype(np.uint8)
        mask[round(h*.80):, round(w*.80):] = 0
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        clean = np.zeros_like(mask)
        for n in range(1, count):
            if stats[n, cv2.CC_STAT_AREA] >= max(6, h*w*.002):
                clean[labels == n] = 1
        mask = clean
    ys, xs = np.where(mask)
    if not len(xs):
        return None
    rgb = rgb[ys.min():ys.max()+1, xs.min():xs.max()+1]
    mask = mask[ys.min():ys.max()+1, xs.min():xs.max()+1]
    rgb = rgb * mask[:, :, None]
    h, w = mask.shape
    scale = 44 / max(h, w)
    nw, nh = max(1, round(w*scale)), max(1, round(h*scale))
    canvas = np.zeros((48,48,3), np.float32)
    shape = np.zeros((48,48), np.float32)
    x, y = (48-nw)//2, (48-nh)//2
    canvas[y:y+nh,x:x+nw] = cv2.resize(rgb, (nw,nh)).astype(np.float32)/255
    shape[y:y+nh,x:x+nw] = cv2.resize(mask.astype(np.float32), (nw,nh))
    vector = np.concatenate((canvas.flatten(), shape.flatten()*.65))
    return vector / max(np.linalg.norm(vector), 1e-8)


def image_regions(image):
    rgb = np.array(image.convert("RGB"))
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = ((hsv[:,:,1] > 90) & (hsv[:,:,2] > 65)).astype(np.uint8)*255
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        x,y,w,h = cv2.boundingRect(contour)
        if min(w,h) >= 25 and .70 < w/h < 1.5 and w < image.width*.98:
            if any(abs(x-a)+abs(y-b)+abs(w-c)+abs(h-d)<12 for a,b,c,d in boxes):
                continue
            boxes.append((x,y,w,h))
    regions = [image.crop((x,y,x+w,y+h)) for x,y,w,h in boxes[:60]] or [image]
    clean = []
    for region in regions:
        gray = cv2.cvtColor(np.array(region.convert("RGB")), cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(gray, 35, 100)
        rules = cv2.HoughLinesP(edges, 1, np.pi/180, threshold=40,
                                minLineLength=round(region.width*.65), maxLineGap=8)
        separators = [int((line[1]+line[3])/2) for line in rules.reshape(-1,4) if abs(line[1]-line[3])<=2
                      and region.height*.3 < line[1] < region.height*.88] if rules is not None else []
        # A Steam tooltip separates the icon from the name with a horizontal rule.
        clean.append(region.crop((0,0,region.width,min(separators))) if separators else region)
    return clean


@lru_cache(maxsize=1)
def reference_vectors():
    entries, vectors, seen = [], [], set()
    for item in catalog():
        url = item.get("image_url") or ""
        path = icon_path(url)
        if not url or url in seen or not path.exists():
            continue
        seen.add(url)
        try:
            with Image.open(path) as image:
                vec = foreground(image, official=True)
            if vec is not None:
                entries.append(item)
                vectors.append(vec)
        except OSError:
            continue
    return entries, np.array(vectors)


def recognize(image):
    items = catalog()
    lines = read_text(image)
    names = text_candidates(lines, items)
    for item in items:
        if item.get("defindex") in COMMON and item.get("image_url"):
            try:
                download_icon(item["image_url"])
            except MarketError:
                pass
    reference_vectors.cache_clear()
    entries, vectors = reference_vectors()
    matches = {}
    for region in image_regions(image):
        vector = foreground(region)
        if vector is None or not len(entries):
            continue
        scores = vectors @ vector
        order = np.argsort(scores)
        runner_up = float(scores[order[-2]]) if len(order)>1 else 0
        for index in order[-1:][::-1]:
            score = float(scores[index])
            if score >= .86 or (score >= .74 and score-runner_up >= .04):
                name = entries[index]["item_name"]
                matches[name] = max(matches.get(name,0), score)
    visual = sorted(matches, key=matches.get, reverse=True)
    return list(dict.fromkeys(names + visual))[:10], lines, matches
