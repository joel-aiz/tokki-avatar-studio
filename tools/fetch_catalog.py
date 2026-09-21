"""Download every asset of an avatar master catalog and write a local copy of it.

usage: python3 tools/fetch_catalog.py <master-catalog.json> [--out catalog] [--base-url URL]

The master catalog (tokki format: tabs / slots / base / layerBands /
colorBindings / rules ...) lists every item, and every item layer points at
public S3 files (svg / png / lottie). This saves each file under
<out>/assets/<folder>/<file name> (the folder is the URL's last directory,
i.e. the slot, or "base") and writes <out>/catalog.json: the same catalog with
each URL replaced by its local path (relative to <out>). Files already on disk
are skipped, so the script can simply be run again after a failure. Files that
cannot be downloaded keep their URL and are listed at the end.

Download address: AVATAR_ASSET_BASE_URL from .env.local (template:
.env.example), or --base-url. Each file is fetched from <base>/<folder>/<file>,
so switching buckets (dev / prod) needs no catalog change. Without a base URL
the catalog's own URLs are used.

Standard library only.
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env.local"
BASE_URL_VAR = "AVATAR_ASSET_BASE_URL"
DEFAULT_HOST_SUFFIX = ".amazonaws.com"  # without a base URL, only S3 buckets are fetched
TIMEOUT_S = 30
WORKERS = 8


def load_env(path=ENV_FILE):
    """KEY=VALUE lines of a .env file into os.environ (existing variables win)."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def check_base_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise SystemExit(f"{BASE_URL_VAR} must be an https URL, got: {url!r}")
    return url.rstrip("/")


def collect_urls(node, out):
    if isinstance(node, dict):
        for v in node.values():
            collect_urls(v, out)
    elif isinstance(node, list):
        for v in node:
            collect_urls(v, out)
    elif isinstance(node, str) and node.startswith("https://"):
        out.add(node)


def local_path(url):
    """assets/<slot>/<file>: keep the slot folder and the hashed file name."""
    parts = urllib.parse.urlparse(url).path.split("/")
    name = parts[-1]
    folder = parts[-2] if len(parts) >= 2 else "misc"
    if not name or ".." in name or ".." in folder or "/" in name:
        raise ValueError(f"unexpected asset path: {url}")
    return Path("assets") / folder / name


def source_url(url, base_url):
    """Where to download a catalog URL from: <base>/<folder>/<file>, or the URL itself."""
    return f"{base_url}/{local_path(url).relative_to('assets').as_posix()}" if base_url else url


def fetch(url, dest, base_url=None):
    if dest.exists() and dest.stat().st_size > 0:
        return url, "cached"
    src = source_url(url, base_url)
    host = urllib.parse.urlparse(src).hostname or ""
    allowed = urllib.parse.urlparse(base_url).hostname if base_url else None
    if (host != allowed) if allowed else not host.endswith(DEFAULT_HOST_SUFFIX):
        return url, f"skipped host {host}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(src, timeout=TIMEOUT_S) as res:
            data = res.read()
    except Exception as e:  # noqa: BLE001 - report and continue
        return url, f"failed: {e}"
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
    return url, "ok"


def rewrite(node, mapping):
    if isinstance(node, dict):
        return {k: rewrite(v, mapping) for k, v in node.items()}
    if isinstance(node, list):
        return [rewrite(v, mapping) for v in node]
    if isinstance(node, str) and node in mapping:
        return mapping[node]
    return node


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("catalog", type=Path, help="master catalog JSON")
    ap.add_argument("--out", type=Path, default=ROOT / "catalog")
    ap.add_argument("--base-url", help=f"download address (default: {BASE_URL_VAR} in .env.local)")
    args = ap.parse_args()

    load_env()
    base = args.base_url or os.environ.get(BASE_URL_VAR, "").strip()
    base_url = check_base_url(base) if base else None

    catalog = json.loads(args.catalog.read_text())
    urls = set()
    collect_urls(catalog, urls)
    print(f"catalog {catalog.get('version')}: {len(urls)} files -> {args.out}")
    print(f"downloading from {base_url or 'the URLs in the catalog'}"
          + ("" if base_url else f" (set {BASE_URL_VAR} in .env.local to choose)"))

    jobs = {url: args.out / local_path(url) for url in sorted(urls)}
    results = {}
    with ThreadPoolExecutor(WORKERS) as pool:
        for i, (url, status) in enumerate(pool.map(lambda kv: fetch(*kv, base_url), jobs.items()), 1):
            results[url] = status
            if i % 50 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)}")

    mapping = {url: jobs[url].relative_to(args.out).as_posix()
               for url, status in results.items() if status in ("ok", "cached")}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "catalog.json").write_text(json.dumps(rewrite(catalog, mapping), ensure_ascii=False, indent=1))

    failed = {u: s for u, s in results.items() if s not in ("ok", "cached")}
    counts = {}
    for s in results.values():
        key = s if s in ("ok", "cached") else "failed/skipped"
        counts[key] = counts.get(key, 0) + 1
    print("done:", counts)
    for url, status in sorted(failed.items()):
        print(f"  {status}: {url}")
    print(f"wrote {args.out / 'catalog.json'}")
    return 1 if len(failed) == len(results) else 0


if __name__ == "__main__":
    sys.exit(main())
