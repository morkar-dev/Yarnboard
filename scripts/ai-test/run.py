"""TEMPORARY, not for merging. Re-translates a few public patterns, and reads
rendered pattern pages, with Cloudflare Workers AI models, using the app's own
prompts, glossary and answer checks. Prints everything as gzip+base64."""
import base64, gzip, html, json, os, re, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app import transcription, translation  # noqa: E402

PROD = "https://yarnboard.morkar9696.workers.dev"
DEV = "https://yarnboard-dev.morkar9696.workers.dev"
SAMPLES = [("prod", 55, "en"), ("dev", 9, "he"), ("dev", 8, "en")]
# Neurons per million input/output tokens, from Cloudflare's pricing page.
MODELS = {
    "@cf/qwen/qwen3.8-27b": (40909, 290909, "photos"),
}
BUDGET = 7000  # of the free 10,000 neurons a day; nothing else may run the same day
spent = 0.0
TOKEN, ACCOUNT = os.environ.get("CF_TOKEN"), os.environ.get("CF_ACCOUNT")
SHAPES = {
    "translation": '\nReturn JSON of this shape: {"title": string, "materials": [string], "abbreviations": [string], '
                   '"instructions": [{"heading": string, "steps": [string]}]}',
    "photos": "",
}


def ask(model, prompt, images, schema, log):
    global spent
    kind = "photos" if images else "translation"
    json_schema = translation._to_json_schema(schema or translation._RESPONSE_SCHEMA)
    formats = [
        ("json_schema", {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": json_schema}}),
    ]
    for name, response_format in formats:
        if spent > BUDGET:
            raise RuntimeError("test budget reached")
        text = prompt if name == "json_schema" else prompt + SHAPES[kind]
        content = text if not images else [{"type": "text", "text": text}] + [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}}
            for i in images
        ]
        body = {"model": model, "messages": [{"role": "user", "content": content}],
                "temperature": 0.2, "max_completion_tokens": 16000}
        if response_format:
            body["response_format"] = response_format
        if "gpt-oss" in model:
            body["reasoning_effort"] = "low"
        if "gemma" in model or "qwen" in model:  # thinking made them time out in the first run
            body["chat_template_kwargs"] = {"enable_thinking": False}
        started = time.monotonic()
        attempt = {"format": name}
        log.append(attempt)
        try:
            r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai/v1/chat/completions",
                              headers={"Authorization": f"Bearer {TOKEN}"}, json=body, timeout=100)
        except requests.RequestException as exc:
            attempt["error"] = type(exc).__name__
            continue
        attempt.update(status=r.status_code, seconds=round(time.monotonic() - started, 1))
        if not r.ok:
            attempt["error"] = r.text[:500].replace(ACCOUNT, "<account>")
            if r.status_code in (401, 403):
                raise RuntimeError("key refused")
            continue
        data = r.json()
        usage = data.get("usage") or {}
        rate = MODELS[model]
        neurons = (usage.get("prompt_tokens", 0) * rate[0] + usage.get("completion_tokens", 0) * rate[1]) / 1e6
        spent += neurons
        attempt.update(usage=usage, neurons=round(neurons, 1), finish=data["choices"][0].get("finish_reason"))
        answer = data["choices"][0]["message"].get("content")
        attempt["raw"] = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        try:
            parsed = answer if isinstance(answer, dict) else translation._parse_json_answer(answer or "")
        except ValueError as exc:
            attempt["error"] = f"not JSON: {exc}"
            continue
        if not translation._matches_schema(parsed, schema or translation._RESPONSE_SCHEMA):
            attempt["error"] = "wrong JSON shape"
            continue
        return parsed
    raise RuntimeError("no usable answer")


def fetch(site, pattern_id):
    r = requests.get(f"{PROD if site == 'prod' else DEV}/api/patterns/{pattern_id}", timeout=90)
    r.raise_for_status()
    p = r.json()
    p = p.get("pattern", p)
    assert p["is_public"]
    p["instructions"] = {k: [s["step"] for s in v] for k, v in p["instructions"].items()}
    return p


def pages(p, count, rtl):
    """The pattern as `count` photographed-looking pages, plus the text on them."""
    from PIL import Image, ImageFilter
    import numpy as np
    lines = [("h1", p["title"])]
    for part, steps in p["instructions"].items():
        lines += [("h2", part)] + [("p", s) for s in steps if s != "Advertisement"]
    total, chunks, size = sum(len(t) + 40 for _, t in lines), [[]], 0
    for kind, t in lines:
        if size > total / count and len(chunks) < count:
            chunks.append([]); size = 0
        chunks[-1].append((kind, t)); size += len(t) + 40
    out = []
    for n, chunk in enumerate(chunks):
        with tempfile.TemporaryDirectory() as d:
            body = "".join(f"<{k}>{html.escape(t)}</{k}>" for k, t in chunk)
            Path(d, "p.html").write_text(
                f'<html dir="{"rtl" if rtl else "ltr"}"><meta charset="utf-8"><style>body{{margin:70px;width:1060px;'
                f'font:25px/1.5 "Noto Sans Hebrew","Noto Sans",sans-serif}}h2{{font-size:30px}}p{{margin:9px 0}}</style>{body}',
                encoding="utf-8")
            subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--hide-scrollbars", "--window-size=1200,5000",
                            f"--screenshot={d}/p.png", f"file://{d}/p.html"], check=True, capture_output=True)
            im = Image.open(f"{d}/p.png").convert("RGB")
            dark = np.asarray(im.convert("L")).min(axis=1) < 128
            im = im.crop((0, 0, im.width, int(np.nonzero(dark)[0].max()) + 80))  # to the last line of text
        im = im.rotate([1.6, -1.2, 0.8, -1.8, 1.1][n % 5], expand=True, fillcolor=(120, 105, 90), resample=Image.BICUBIC)
        im = im.filter(ImageFilter.GaussianBlur(0.8))
        w, h = im.size
        shade = (0.72 + 0.28 * np.linspace(0, 1, w))[None, :, None]
        noise = np.random.default_rng(n).normal(0, 7, (h, w, 1))
        im = Image.fromarray((np.asarray(im) * shade + noise).clip(0, 255).astype("uint8"))
        path = Path(tempfile.gettempdir(), f"page-{p['id']}-{n}.jpg")
        im.save(path, quality=72)
        out.append(path.read_bytes())
    return out, "\n".join(t for _, t in lines), [len(c) for c in chunks]


def dump(data):
    """One line per result, as soon as it's in, so a stopped run loses nothing."""
    print("B:" + base64.b64encode(gzip.compress(json.dumps(data, ensure_ascii=False).encode())).decode(), flush=True)


def main():
    result = {"samples": [], "photos": []}
    patterns = {i: fetch(site, i) for site, i, _ in SAMPLES}
    print("patterns:", {i: p["title"] for i, p in patterns.items()})
    photo_sets = {}
    for pid, count, rtl in ((8, 5, True), (9, 4, False)):
        p = dict(patterns[pid])
        if pid == 8:
            p["instructions"] = dict(list(p["instructions"].items())[:-2])  # share buttons
        photo_sets[pid] = pages(p, count, rtl)
        print("photos", pid, photo_sets[pid][2], [len(b) for b in photo_sets[pid][0]])
        result["photos"].append({"id": pid, "truth": photo_sets[pid][1], "first": base64.b64encode(photo_sets[pid][0][0]).decode(), "runs": {}})
    global ACCOUNT
    if TOKEN and not ACCOUNT:  # Cloudflare's own build links on this repo carry the account id
        r = requests.get("https://api.github.com/repos/morkar-dev/Yarnboard/commits/c72640894d9a7acb1c2513e86c3dbe5e55e1a5de/check-runs?per_page=100",
                         headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}"}, timeout=30)
        links = " ".join(c["details_url"] or "" for c in r.json().get("check_runs", [])
                         if c["app"]["slug"] == "cloudflare-workers-and-pages")
        found = set(re.findall(r"dash\.cloudflare\.com/([0-9a-f]{32})/", links))
        print("account lookup:", r.status_code, len(found), "account(s)")
        if len(found) == 1:
            ACCOUNT = found.pop()
            print(f"::add-mask::{ACCOUNT}")
    if not (TOKEN and ACCOUNT):
        print("NO KEY YET: stopping before the AI part")
        return
    for _, pid, to in SAMPLES:
        p = patterns[pid]
        result["samples"].append({"id": pid, "to": to, "pattern": {k: p[k] for k in (
            "title", "materials", "abbreviations", "instructions", "translations")}, "runs": {}})
    local = threading.local()
    translation._call_model = transcription._call_model = (
        lambda prompt, *, images=None, schema=None: ask(local.model, prompt, images, schema, local.log))

    dump({"job": "truth", "truth": photo_sets[8][1]})

    def read(group):  # the 5-page Hebrew pattern, some pages per request
        model = local.model = "@cf/qwen/qwen3.8-27b"
        local.log, run = [], {}
        try:
            run["out"] = transcription.transcribe_pattern_photos([photo_sets[8][0][n] for n in group])
        except Exception as exc:  # noqa: BLE001
            run["error"] = f"{type(exc).__name__}: {exc}"
        run["log"] = local.log
        print(model, "pages", group, run.get("error", "ok"), [(a.get("status"), a.get("seconds"), a.get("neurons"), a.get("error", "")) for a in local.log], flush=True)
        dump({"model": model, "job": "pages", "id": group, "run": run})

    for groups in ([[0], [1], [2], [3], [4]], [[0, 1, 2], [3, 4]]):
        with ThreadPoolExecutor(5) as pool:
            list(pool.map(read, groups))


main()
