#!/usr/bin/env python3
"""
WSA (Website Scraper Archive) - Downloads a website's full source (HTML, CSS, JS, assets)
into a user-defined timestamped folder. Designed to run in Docker or locally.
Supports running once or on a time interval. All links are converted to relative paths.
"""

import argparse
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse


def parse_interval(value: str) -> int:
    """
    Parse an interval string into seconds.
    Examples: 3600, 30m, 1h, 2d
    """
    value = value.strip().lower()
    match = re.match(r"^(\d+)\s*(s|m|h|d)?$", value)
    if not match:
        raise argparse.ArgumentTypeError(
            f"Invalid interval '{value}'. Use a number (seconds) or e.g. 30m, 1h, 2d"
        )
    num = int(match.group(1))
    unit = match.group(2) or "s"
    multipliers = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return num * multipliers[unit]


def make_timestamped_dir(base_name: str, output_root: Path) -> Path:
    """Create a directory named {base_name}_{YYYY-MM-DD_HH-MM-SS}."""
    timestamp = datetime.utcnow().strftime("%Y-%m-%d_%H-%M-%S")
    name = f"{base_name}_{timestamp}" if base_name else timestamp
    path = output_root / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_wget(url: str, output_dir: Path, depth: int = 3, span_hosts: bool = False) -> int:
    """
    Mirror the website using wget. Downloads HTML, CSS, JS, images, and other assets.
    By default stays on the same domain only; use span_hosts=True to follow CDNs etc.
    """
    cmd = [
        "wget",
        "--page-requisites",   # get images, CSS, JS required to display the page
        "--convert-links",    # convert links for local viewing
        "--adjust-extension", # save .html with .html extension
        "--recursive",
        "--level", str(depth),
        "--no-clobber",       # don't re-download existing files
        "--no-parent",        # don't ascend to parent directory
        "--timestamping",      # only re-download if newer
        "--directory-prefix", str(output_dir),
        "--user-agent", "WSA-Tool/1.0 (Website Scraper Archive)",
        "--reject", "robots.txt",  # don't save robots.txt (avoids extra host folders with only this file)
    ]
    if span_hosts:
        cmd.append("--span-hosts")  # follow links to other hosts (e.g. CDNs)
    cmd.append(url)

    result = subprocess.run(cmd)
    return result.returncode


def _url_to_local_path(output_dir: Path, url: str) -> Path | None:
    """
    Map a http(s) or file URL to the local path under output_dir (wget layout).
    Returns None if the path is not under output_dir or cannot be resolved.
    """
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https"):
        # wget stores as output_dir / host / path
        host = parsed.netloc or "localhost"
        path = (parsed.path or "/").strip("/")
        # Strip fragment and query for file resolution
        base = output_dir / host
        if not path:
            candidate = base / "index.html"
        else:
            candidate = base / path
        # wget may save as .html or as directory/index.html
        if candidate.exists():
            return candidate
        if candidate.is_dir() and (candidate / "index.html").exists():
            return candidate / "index.html"
        html_file = candidate.with_suffix(".html")
        if html_file.exists():
            return html_file
        # Directory with index
        if (candidate.parent / (candidate.stem + "/index.html")).exists():
            return candidate.parent / candidate.stem / "index.html"
        return candidate if candidate.suffix else html_file
    if parsed.scheme == "file" and parsed.path:
        # file:///abs/path -> if under output_dir, return that path
        from urllib.request import url2pathname

        local = Path(url2pathname(parsed.path))
        try:
            local.resolve().relative_to(output_dir.resolve())
            return local
        except ValueError:
            pass
    return None


def _to_relative_path(from_file: Path, to_path: Path, output_dir: Path) -> str:
    """Return a relative path from from_file's directory to to_path, using forward slashes."""
    try:
        rel = to_path.resolve().relative_to(from_file.parent.resolve())
    except ValueError:
        return str(to_path)
    return str(rel).replace("\\", "/")


def _site_root_for_file(output_dir: Path, file_path: Path) -> Path | None:
    """Return the site root (host directory) for this file, e.g. output_dir/example.com."""
    try:
        rel = file_path.resolve().relative_to(output_dir.resolve())
    except ValueError:
        return None
    if not rel.parts:
        return None
    return output_dir / rel.parts[0]


def _root_relative_to_local_path(
    output_dir: Path, file_path: Path, root_path: str
) -> Path | None:
    """
    Resolve a root-relative path (e.g. /foo/bar) to the local path under output_dir.
    Uses the current file's site (host). Returns the target path even if it's a
    directory or doesn't exist yet, so we can always compute a relative path.
    """
    base = _site_root_for_file(output_dir, file_path)
    if not base:
        return None
    # Strip query and fragment for path resolution; they're not part of the file path
    path = root_path.strip("/").split("?")[0].split("#")[0] or ""
    if not path:
        return base / "index.html"
    candidate = base / path
    if candidate.exists():
        if candidate.is_dir() and (candidate / "index.html").exists():
            return candidate / "index.html"
        return candidate
    if candidate.suffix:
        return candidate
    # No extension: try .html or directory/index.html
    html_file = candidate.with_suffix(".html")
    if html_file.exists():
        return html_file
    idx = candidate.parent / (candidate.stem + "/index.html")
    if idx.exists():
        return idx
    return candidate


def _host_dirs(output_dir: Path) -> list[str]:
    """Top-level directory names under output_dir (wget's host folders)."""
    try:
        return [d.name for d in output_dir.iterdir() if d.is_dir()]
    except OSError:
        return []


def _output_root_relative_to_local_path(output_dir: Path, path_str: str) -> Path | None:
    """
    Resolve a path that is relative to the archive root (e.g. example.com/foo/bar.html)
    to the actual local file. wget often writes such paths; they break when opened from
    a subfolder because the browser resolves them relative to the current file's directory.
    """
    path_str = path_str.strip().lstrip("./")
    if not path_str:
        return None
    candidate = output_dir / path_str
    if candidate.exists():
        return candidate
    if candidate.is_dir() and (candidate / "index.html").exists():
        return candidate / "index.html"
    html_file = candidate.with_suffix(".html")
    if html_file.exists():
        return html_file
    if path_str:
        idx = candidate.parent / (candidate.stem + "/index.html")
        if idx.exists():
            return idx
    return candidate if candidate.suffix else html_file


# Patterns for absolute URLs in HTML/CSS/JS (capture full URL)
_HTML_ATTR_PATTERN = re.compile(
    r'\b(href|src|content|data|action)\s*=\s*["\'](https?://[^"\']+|file://[^"\']*)["\']',
    re.IGNORECASE,
)
# Root-relative paths: href="/foo/bar" or src="/images/x.png" (quoted and unquoted)
_HTML_ROOT_REL_PATTERN = re.compile(
    r'\b(href|src|content|data|action)\s*=\s*["\']?/([^\s>"\']*)["\']?',
    re.IGNORECASE,
)
_CSS_URL_PATTERN = re.compile(
    r'url\s*\(\s*["\']?(https?://[^"\')\s]+|file://[^"\')\s]*)["\']?\s*\)',
    re.IGNORECASE,
)
_CSS_ROOT_REL_PATTERN = re.compile(
    r'url\s*\(\s*["\']?/([^"\')\s]*)["\']?\s*\)',
)
_JS_URL_PATTERN = re.compile(
    r'["\'](https?://[^"\']+|file:///[^"\']*)["\']',
)


def _convert_file_links_to_relative(
    content: str, file_path: Path, output_dir: Path, host_dirs: list[str]
) -> str:
    """
    Replace all absolute, root-relative, and output-root-relative links with paths
    relative to the current file's directory (current folder), not the site root or
    archive root.
    """
    # --- 1. Output-root-relative (e.g. example.com/foo/bar) -> current-folder-relative ---
    # wget often writes these; they resolve wrong when the page is in a subfolder.
    def is_output_root_relative(value: str) -> bool:
        v = value.strip().lstrip("./")
        if not v or v.startswith("#") or v.startswith("mailto:") or v.startswith("data:"):
            return False
        for h in host_dirs:
            if v == h or v.startswith(h + "/"):
                return True
        return False

    def replace_output_root_rel(match: re.Match) -> str:
        attr = match.group(1)
        value = match.group(2)
        if not is_output_root_relative(value):
            return match.group(0)
        path_str = value.strip().lstrip("./")
        local = _output_root_relative_to_local_path(output_dir, path_str)
        if local and local.exists():
            rel = _to_relative_path(file_path, local, output_dir)
            return f'{attr}="{rel}"'
        return match.group(0)

    # Match any attr="value" where value might be output-root-relative (host/path)
    _HTML_ATTR_ANY = re.compile(
        r'\b(href|src|content|data|action)\s*=\s*["\']([^"\']*)["\']',
        re.IGNORECASE,
    )
    content = _HTML_ATTR_ANY.sub(replace_output_root_rel, content)

    def replace_css_output_root_rel(match: re.Match) -> str:
        value = match.group(1)
        if not is_output_root_relative(value):
            return match.group(0)
        path_str = value.strip().lstrip("./")
        local = _output_root_relative_to_local_path(output_dir, path_str)
        if local and local.exists():
            rel = _to_relative_path(file_path, local, output_dir)
            return f'url("{rel}")'
        return match.group(0)

    _CSS_URL_ANY = re.compile(r'url\s*\(\s*["\']?([^"\')\s]+)["\']?\s*\)')
    content = _CSS_URL_ANY.sub(replace_css_output_root_rel, content)

    # --- 2. Absolute URLs (http, https, file) -> current-folder-relative ---
    def replace_url(match: re.Match) -> str:
        attr = match.group(1)
        url = match.group(2)
        local = _url_to_local_path(output_dir, url)
        if local and local.exists():
            rel = _to_relative_path(file_path, local, output_dir)
            return f'{attr}="{rel}"'
        return match.group(0)

    content = _HTML_ATTR_PATTERN.sub(replace_url, content)

    def replace_css_url(match: re.Match) -> str:
        url = match.group(1)
        local = _url_to_local_path(output_dir, url)
        if local and local.exists():
            rel = _to_relative_path(file_path, local, output_dir)
            return f'url("{rel}")'
        return match.group(0)

    content = _CSS_URL_PATTERN.sub(replace_css_url, content)

    def replace_js_url(match: re.Match) -> str:
        url = match.group(1)
        local = _url_to_local_path(output_dir, url)
        if local and local.exists():
            rel = _to_relative_path(file_path, local, output_dir)
            return f'"{rel}"'
        return match.group(0)

    content = _JS_URL_PATTERN.sub(replace_js_url, content)

    # --- 3. Root-relative paths (/foo/bar, /assets/images) -> current-folder-relative (no leading slash) ---
    # Always replace so paths are relative to current file's directory, not site root.
    def replace_root_rel_html(match: re.Match) -> str:
        attr = match.group(1)
        path_part = match.group(2)  # may include ?query#fragment
        root_path = "/" + path_part
        local = _root_relative_to_local_path(output_dir, file_path, root_path)
        if not local:
            return match.group(0)
        rel = _to_relative_path(file_path, local, output_dir)
        # Preserve query/fragment if present (e.g. /assets/img.png?v=1)
        if "?" in path_part or "#" in path_part:
            base_path = path_part.split("?")[0].split("#")[0]
            rest = path_part[len(base_path) :]  # ?x=1 or #anchor
            rel = rel.split("?")[0].split("#")[0] + rest
        return f'{attr}="{rel}"'

    content = _HTML_ROOT_REL_PATTERN.sub(replace_root_rel_html, content)

    def replace_root_rel_css(match: re.Match) -> str:
        path_part = match.group(1)
        root_path = "/" + path_part
        local = _root_relative_to_local_path(output_dir, file_path, root_path)
        if not local:
            return match.group(0)
        rel = _to_relative_path(file_path, local, output_dir)
        if "?" in path_part or "#" in path_part:
            base_path = path_part.split("?")[0].split("#")[0]
            rest = path_part[len(base_path) :]
            rel = rel.split("?")[0].split("#")[0] + rest
        return f'url("{rel}")'

    content = _CSS_ROOT_REL_PATTERN.sub(replace_root_rel_css, content)

    return content


def convert_links_to_relative(output_dir: Path) -> None:
    """
    Walk the downloaded tree and rewrite any remaining absolute, root-relative, or
    output-root-relative links to paths relative to the current file's directory.
    """
    host_dirs = _host_dirs(output_dir)
    text_extensions = {".html", ".htm", ".css", ".js", ".svg"}
    for path in output_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in text_extensions:
            continue
        try:
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                try:
                    text = raw.decode("latin-1")
                except UnicodeDecodeError:
                    continue
        except OSError:
            continue
        new_text = _convert_file_links_to_relative(text, path, output_dir, host_dirs)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scrape a website and save all source (HTML, CSS, JS, assets) into a timestamped folder."
    )
    parser.add_argument(
        "url",
        help="URL of the website to scrape (e.g. https://example.com)",
    )
    parser.add_argument(
        "-n", "--name",
        default="scrape",
        help="User-defined name prefix for the output folder (default: scrape)",
    )
    parser.add_argument(
        "-o", "--output",
        type=Path,
        default=Path("/output"),
        help="Root directory for output folders (default: /output, use ./output for local)",
    )
    parser.add_argument(
        "-d", "--depth",
        type=int,
        default=3,
        help="Recursion depth for following links (default: 3)",
    )
    parser.add_argument(
        "--span-hosts",
        action="store_true",
        help="Follow links to other hosts (e.g. CDNs). Default: only scrape the given URL's domain.",
    )
    parser.add_argument(
        "-i", "--interval",
        type=parse_interval,
        metavar="INTERVAL",
        help="Run repeatedly at this interval (e.g. 3600, 30m, 1h, 2d). Omit for a single run.",
    )
    args = parser.parse_args()

    url = args.url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    args.output.mkdir(parents=True, exist_ok=True)

    def do_scrape() -> int:
        output_dir = make_timestamped_dir(args.name, args.output)
        print(f"Output folder: {output_dir}", flush=True)
        print(f"Fetching: {url}", flush=True)
        code = run_wget(
            url, output_dir, depth=args.depth, span_hosts=args.span_hosts
        )
        if code != 0:
            print(
                "wget finished with errors (some resources may have been skipped).",
                file=sys.stderr,
            )
        print("Converting links to relative paths...", flush=True)
        convert_links_to_relative(output_dir)
        print(f"Done. Content saved under: {output_dir}", flush=True)
        return code

    if args.interval is None:
        return do_scrape()

    # Run on interval (e.g. in Docker with a long-lived container)
    print(f"Running every {args.interval}s. Stop with Ctrl+C.", flush=True)
    while True:
        do_scrape()
        print(f"Sleeping {args.interval}s until next run...", flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
