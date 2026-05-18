# rcaptcha

Captcha detector & test-mode bypass library for **authorized QA automation**.

`rcaptcha` is a Python library + CLI that helps QA engineers run automated tests against web applications protected by captchas. It is designed for use cases where you (or your client) own the target site and have legitimate need to bypass captchas in test environments.

## What it does

- **Detect** captcha types on a page (math, reCAPTCHA, hCaptcha, Turnstile, image OCR, slider)
- **Solve** simple captchas owned by the client (math expressions, custom OCR challenges)
- **Inject test sitekey tokens** for vendor captchas (reCAPTCHA / hCaptcha / Turnstile) that always pass in test mode
- **Integrate** with Playwright/Selenium test suites via a small Python API
- **Audit log** every detection and solve attempt for compliance review

## What it does NOT do

`rcaptcha` is **not** a tool to bypass captchas on third-party sites you do not own.

- It does not solve production reCAPTCHA / hCaptcha image challenges
- It does not spoof browser fingerprints or simulate human behavior to defeat anti-bot scoring
- It refuses to run against domains not listed in the client config whitelist

For real-captcha solving in legitimate end-to-end tests, an optional adapter to paid services (2Captcha / CapMonster) is provided — but you must supply your own API key and accept those vendors' terms.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium
```

## Quick start

```bash
# 1. Initialize a config for your client
rcaptcha init --client my-client

# 2. Detect captchas on a page (read-only)
rcaptcha detect https://example.local/login

# 3. Dry-run solve (does not submit forms)
rcaptcha solve https://example.local/login --dry-run

# 4. Validate config
rcaptcha validate rcaptcha.client.yml
```

## Library use

```python
from playwright.sync_api import sync_playwright
from rcaptcha import RCaptcha

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto("https://example.local/login")

    rc = RCaptcha.from_config("rcaptcha.client.yml")
    detected = rc.detect(page)
    rc.solve_all(page, detected)

    page.fill("#email", "test@example.local")
    page.click("button[type=submit]")
```

## Windows distribution

Pre-built `rcaptcha.exe` is available for Windows users who don't want to
install Python. The `.exe` is self-contained except for two large
dependencies (Chromium and Tesseract OCR) which are downloaded on first
run into the user's `%LOCALAPPDATA%`.

- **End users (Bahasa Indonesia):** see [`docs/panduan-windows.md`](docs/panduan-windows.md)
- **Developers building the .exe:** see [`build/BUILD-WINDOWS.md`](build/BUILD-WINDOWS.md)
- **Releases:** [github.com/Pyuuu-dev/rcaptcha/releases](https://github.com/Pyuuu-dev/rcaptcha/releases)

The Windows ZIP includes 6 batch wrappers (in Bahasa Indonesia) so QA
engineers can run common operations by double-clicking, including
drag-and-drop YAML scenario execution.

## Documentation

- [`docs/integration.md`](docs/integration.md) — full integration guide
  for Playwright/Selenium pytest, scenario YAML, adapter mode, and CI
- [`docs/panduan-windows.md`](docs/panduan-windows.md) — Windows user
  guide in Bahasa Indonesia
- [`build/BUILD-WINDOWS.md`](build/BUILD-WINDOWS.md) — how to build the
  Windows `.exe` distribution

## License

MIT
