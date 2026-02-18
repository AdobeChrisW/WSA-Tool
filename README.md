# WSA-Tool

WSA (Website Scraper Archive) lets you provide a website URL, scrape it, and download all source (HTML, CSS, JS, and assets) into a **user-defined timestamped folder**. It is designed to run in a Docker container or locally.

## Features

- **Full source download**: HTML, CSS, JavaScript, images, fonts, and other assets
- **Timestamped folders**: Each run creates a folder like `mysite_2025-02-18_14-30-00`
- **User-defined name**: You choose the prefix (e.g. `my-site` → `my-site_2025-02-18_14-30-00`)
- **Relative links**: All links (href, src, url()) are converted to relative paths so the archive works offline and is portable
- **Time interval**: Run once or on a schedule (e.g. every 1h, 30m, 2d)
- **Docker-ready**: Single image with Python + wget, no extra setup

## Quick start (Docker)

### Build and run

```bash
# Build the image
docker build -t wsa-tool .

# Scrape a URL (output in current directory under ./output)
docker run --rm -v "$(pwd)/output:/output" wsa-tool https://example.com

# With a custom folder name prefix (e.g. "acme" → acme_2025-02-18_12-00-00)
docker run --rm -v "$(pwd)/output:/output" wsa-tool -n acme https://example.com
```

### Using Docker Compose

```bash
# Build
docker compose build

# Scrape (writes to ./output on the host)
docker compose run --rm scraper https://example.com

# Custom name and URL
docker compose run --rm scraper -n my-archive https://example.org
```

### Scheduled runs (interval)

Run the scraper every N seconds or use `30m`, `1h`, `2d`:

```bash
# Every hour (creates a new timestamped folder each time)
docker run -d --name wsa-hourly -v "$(pwd)/output:/output" \
  wsa-tool -i 1h -n my-site https://example.com

# Every 30 minutes
docker run -d --name wsa-30m -v "$(pwd)/output:/output" \
  wsa-tool -i 30m -n news https://example.org

# With Docker Compose (runs in foreground; stop with Ctrl+C)
docker compose run --rm scraper -i 1h -n docs https://docs.python.org/3/
```

With `-i`/`--interval`, the container keeps running and scrapes at each interval. Stop with `docker stop wsa-hourly` (or Ctrl+C if run in foreground). Each run creates a new timestamped folder under `./output/`.

Output appears under `./output/<name>_<timestamp>/` (e.g. `./output/scrape_2025-02-18_14-30-00/`). Inside that folder, wget creates a subdirectory by hostname (e.g. `example.com/`) containing the mirrored site.

## Options

| Option | Description |
|--------|-------------|
| `url` | **Required.** URL to scrape (e.g. `https://example.com`). |
| `-n`, `--name` | Folder name prefix (default: `scrape`). |
| `-o`, `--output` | Root directory for output folders (default in container: `/output`). |
| `-d`, `--depth` | Recursion depth for following links (default: `3`). |
| `--span-hosts` | Follow links to other hosts (e.g. CDNs). Default: only the given URL's domain is scraped (no extra site folders or robots.txt). |
| `-i`, `--interval` | Run repeatedly at this interval (e.g. `3600`, `30m`, `1h`, `2d`). Omit for a single run. |

## Run locally (without Docker)

You need **Python 3** and **wget** installed:

```bash
# Linux (e.g. Debian/Ubuntu)
sudo apt-get install wget

# macOS
brew install wget
```

Then:

```bash
# Output to ./output (default in container is /output)
python3 scraper.py -o ./output -n my-site https://example.com

# Run every 2 hours (stop with Ctrl+C)
python3 scraper.py -o ./output -n my-site -i 2h https://example.com
```

## Example

```bash
docker run --rm -v "$(pwd)/output:/output" wsa-tool -n docs https://docs.python.org/3/
```

This creates something like:

```
output/
  docs_2025-02-18_15-22-00/
    docs.python.org/
      (HTML, CSS, JS, images...)
```

Open `output/docs_2025-02-18_15-22-00/docs.python.org/...` in a browser to view the archived site offline.

## License

MIT (or your choice).
