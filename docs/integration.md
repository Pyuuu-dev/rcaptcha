# Integrating rcaptcha with your test suite

This guide shows how to drop `rcaptcha` into a Playwright or Selenium pytest
project so captchas stop blocking your end-to-end tests.

> **Pengguna Windows yang non-technical:** lihat
> [`panduan-windows.md`](panduan-windows.md) untuk instruksi
> pemakaian `rcaptcha.exe` dalam Bahasa Indonesia.

The rcaptcha philosophy: **never bypass production captchas**. Use one of these
modes instead, depending on what the client owns:

| Mode | When to use | What rcaptcha does |
|---|---|---|
| `staging` | Client deploys captchas with **vendor test sitekeys** in their staging environment | Inject the public test token; vendor accepts it as passing |
| `testkey` | Identical to `staging` but explicit | Same as above |
| `adapter` | End-to-end tests need to traverse a **production** sitekey, with the client's permission and account | Forward the challenge to 2Captcha or CapMonster, paid for by the client |

---

## Project layout

```
your-project/
├── pyproject.toml                # add rcaptcha as a dev dependency
├── rcaptcha.client.yml           # client config (commit this)
├── tests/
│   ├── conftest.py
│   └── e2e/
│       ├── test_login.py
│       └── scenarios/
│           └── login.yml
└── reports/                      # JUnit XML output for CI
```

```toml
# pyproject.toml (excerpt)
[project.optional-dependencies]
e2e = [
    "rcaptcha>=0.3",
    "pytest>=8",
    "pytest-playwright>=0.5",
]
```

```bash
pip install -e ".[e2e]"
playwright install chromium
```

---

## 1. Initialize a client config

```bash
rcaptcha init --client acme-staging
```

Edit `rcaptcha.client.yml`:

```yaml
client: "acme-staging"
mode: "staging"

allowed_domains:
  - "staging.acme.local"
  - "*.acme-staging.local"

testkeys:
  recaptcha_v2: "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"
  hcaptcha:     "10000000-ffff-ffff-ffff-000000000001"
  turnstile:    "1x00000000000000000000AA"

audit:
  log_file: "reports/rcaptcha-audit.jsonl"
  redact_inputs: true
```

`allowed_domains` is a hard safety net — rcaptcha refuses to act on URLs that
don't match.

---

## 2. Pytest + Playwright

```python
# tests/conftest.py
import pytest
from playwright.sync_api import sync_playwright
from rcaptcha import RCaptcha


@pytest.fixture(scope="session")
def rc() -> RCaptcha:
    return RCaptcha.from_config("rcaptcha.client.yml")


@pytest.fixture
def browser():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    page = browser.new_page()
    yield page
    page.close()
```

```python
# tests/e2e/test_login.py
def test_login_with_captcha(page, rc):
    page.goto("https://staging.acme.local/login", wait_until="domcontentloaded")

    # Detect + solve in two lines.
    detected = rc.detect(page)
    rc.solve_all(page, detected)

    page.fill("#email", "qa@acme.local")
    page.fill("#password", "TestPass123!")
    page.click("button[type=submit]")
    page.wait_for_url("**/dashboard")
```

That's it. `rc.detect()` walks the DOM, `rc.solve_all()` runs every detected
captcha through its strategy (math evaluator, OCR, slider, or test-key
injector). Failures raise — call `rc.solve_all(..., dry_run=True)` if you want
to skip side effects.

---

## 3. Pytest + Selenium

The library accepts any object that exposes Playwright's `Page` interface, so
for Selenium you wrap the WebDriver into a `StaticHtmlPage` for detection and
fall back to Selenium APIs for filling.

```python
# tests/e2e/test_selenium_login.py
from selenium import webdriver
from selenium.webdriver.common.by import By

from rcaptcha import RCaptcha
from rcaptcha.core.browser import StaticHtmlPage


def test_login_with_math_captcha():
    driver = webdriver.Chrome()
    try:
        rc = RCaptcha.from_config("rcaptcha.client.yml")
        driver.get("https://staging.acme.local/login")

        # Detection only needs HTML; pass it through StaticHtmlPage.
        snapshot = StaticHtmlPage(driver.page_source, url=driver.current_url)
        detected = rc.detect(snapshot)

        for info in detected:
            if info.type.value == "math":
                # Evaluate the expression with rcaptcha's safe AST evaluator.
                from rcaptcha.solvers.math_solver import safe_eval_arithmetic

                answer = safe_eval_arithmetic(info.metadata["expression"])
                driver.find_element(By.CSS_SELECTOR, info.selector).send_keys(str(answer))

        driver.find_element(By.ID, "email").send_keys("qa@acme.local")
        driver.find_element(By.ID, "password").send_keys("TestPass123!")
        driver.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
    finally:
        driver.quit()
```

For Selenium with vendor captchas (reCAPTCHA / hCaptcha / Turnstile), inject
the test token directly:

```python
driver.execute_script(
    "document.querySelector('[name=\"g-recaptcha-response\"]').value = arguments[0];",
    "rcaptcha-test-token",
)
```

The `solve` CLI command works against any browser-renderable URL, so for
Selenium projects you can also drive the test loop through `rcaptcha test-run
scenarios/*.yml` and skip Playwright fixtures entirely.

---

## 4. YAML scenarios for non-Python QA

If your QA team works in CI without writing Python, point them at the
`test-run` command:

```yaml
# tests/e2e/scenarios/login.yml
name: "Login flow"
target: "https://staging.acme.local/login"
timeout_ms: 30000
steps:
  - action: goto
    url: "{{ target }}"
  - action: detect_captcha
    expect_types: [math]
  - action: fill
    selector: "#email"
    value: "{{ env.TEST_EMAIL }}"
  - action: fill
    selector: "#password"
    value: "{{ env.TEST_PASSWORD }}"
  - action: solve_captcha
  - action: click
    selector: "button[type=submit]"
  - action: assert_url
    contains: "/dashboard"
```

```bash
TEST_EMAIL=qa@acme.local TEST_PASSWORD='TestPass123!' \
  rcaptcha test-run tests/e2e/scenarios/login.yml \
    --junit reports/junit.xml \
    --json  reports/result.json
```

The JUnit XML drops straight into GitHub Actions, GitLab, Jenkins, or any CI
that consumes JUnit.

---

## 5. Adapter mode (real solver, with client's permission)

Some end-to-end smoke tests need to hit production reCAPTCHA. Only use the
adapter mode when the client approves and supplies the API key:

```yaml
# rcaptcha.client.yml
client: "acme-prod-smoke"
mode: "adapter"

allowed_domains:
  - "acme.com"

adapter:
  provider: "2captcha"        # or "capmonster"
  api_key_env: "TWOCAPTCHA_API_KEY"
  timeout_seconds: 120
```

```bash
export TWOCAPTCHA_API_KEY="<client-supplied-key>"
rcaptcha adapter ping        # health check + balance
rcaptcha test-run scenarios/prod-smoke.yml
```

What changes under the hood:

- The `RCaptcha` facade swaps the test-key injectors for `AdapterSolver`
  instances at construction time.
- For each detected reCAPTCHA / hCaptcha / Turnstile, rcaptcha forwards the
  `sitekey` and page URL to the configured provider, polls until a token is
  ready, and injects it into the page.
- Math, OCR, and slider captchas continue to use the built-in solvers.

The adapter never sees the client's password or session cookies — only the
captcha challenge metadata.

---

## 6. CI: GitHub Actions example

```yaml
# .github/workflows/e2e.yml
name: E2E

on: [push, pull_request]

jobs:
  rcaptcha:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - run: pip install -e ".[e2e]"
      - run: playwright install chromium
      - run: |
          rcaptcha test-run tests/e2e/scenarios/*.yml \
            --junit reports/junit.xml \
            --json  reports/result.json
        env:
          TEST_EMAIL: ${{ secrets.TEST_EMAIL }}
          TEST_PASSWORD: ${{ secrets.TEST_PASSWORD }}
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: rcaptcha-reports
          path: reports/
```

For tests that use adapter mode, add the API key:

```yaml
        env:
          TWOCAPTCHA_API_KEY: ${{ secrets.TWOCAPTCHA_API_KEY }}
```

---

## 7. Auditing what rcaptcha did

Every detect / solve attempt is logged to JSONL. Inspect the log with the CLI:

```bash
rcaptcha audit tail   --since 1h --client acme-staging
rcaptcha audit summary --since 7d
```

Inputs are redacted by default (`audit.redact_inputs: true`). Set it to
`false` only for short-term debugging, never in production CI.

---

## Troubleshooting

**`DomainNotAllowedError`**
The URL isn't in `allowed_domains`. Add the host (or a wildcard) and try again.

**`No solver registered for type ...`**
The detector found something the registry doesn't know about. File an issue or
register a custom solver: `rc.registry.register(MyCustomSolver())`.

**OCR returns garbled text**
Tesseract struggles with low-contrast or heavily distorted captchas. Try
`digits_only=True` in the detector metadata, or fall back to adapter mode for
that particular endpoint.

**Adapter timeout**
Increase `adapter.timeout_seconds` in your config, or switch providers.
2Captcha typically resolves reCAPTCHA v2 in 15–30 seconds; CapMonster Cloud is
usually faster for hCaptcha.

**Slider solver drags too far / not far enough**
Tune the `x_correction` parameter when constructing `SliderSolver` in your
custom registry. Default is `-6` pixels (leftward).
