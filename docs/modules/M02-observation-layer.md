# M02 — Observation Layer

## Purpose

`ObservationLayer(runtime).observe()` reads the active document and returns a
`PageObservation` for downstream modules.

| Field | Contents |
| --- | --- |
| `url` | Active main-frame document URL |
| `title` | Document title |
| `visible_text` | Trimmed Chromium `innerText` for the main document body, up to 12,000 UTF-16 code units |
| `interactive_elements` | Up to 100 rendered controls in document order |
| `screenshot_reference` | `None` in this implementation |
| `timestamp` | Timezone-aware UTC time assigned after the document read |

Each interactive element has a tag, role, label, optional DOM ID, disabled
state, and applicable link or form metadata. Labels use common ARIA and HTML
labeling mechanisms. Roles and labels
are a practical DOM summary. They do not represent a complete accessibility
tree. Controls below the viewport can appear in the observation. The read
excludes iframe and shadow-root controls and does not inspect live form values,
cookies, or browser storage. The result can contain page-provided text and
should be treated as untrusted data.

## Runtime integration

`BrowserRuntime.capture_page_snapshot()` is an additive typed read operation.
It captures the URL, title, text, and controls in one main-frame evaluation
under the action lock. The existing runtime timeout bounds the evaluation.
Browser failures use `BrowserRuntimeError` and task cancellation propagates.
Playwright remains internal to the Browser Runtime.

## Acceptance checks

- Use real Chromium and a localhost fixture to verify page metadata, labels,
  supported controls, disabled state, and filtering.
- Verify a fresh observation reflects an in-page change and a navigation.
- Verify visible-text and element-count limits on a larger document.
- Verify an unavailable runtime and a timed-out read return normalized errors.
- Pass the existing test suite, Ruff, and strict mypy.
- Complete M01 acceptance before merging this module.
