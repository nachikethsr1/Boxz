# Boxz website tests

Three independent neural-only `ChatEngine` sessions used the restored
`backups/live-sft5m` checkpoint, `max_new_tokens=200`, temperature 0.3,
`top_k=30`, and seed 1. The prompts and generation metadata are in
`results.json`; the exact model responses are in the `.txt` files. The `.html`
files contain only the text inside the model's code fence (or everything after
its opening fence when the output was truncated). No code was repaired.

- Portfolio: hit the 200-token cap mid-style with no closing code fence.
- Café menu: generated malformed HTML and no menu.
- Product page: generated malformed HTML with a basic text input and button,
  not a product landing page.

The human-facing `index.html` wrapper was written by the assistant. It hosts
these unmodified outputs in sandboxed iframes, displays their exact responses,
and adapts the surrounding layout to mobile. It is not Boxz-generated, and it
does not make the generated outputs into finished or mobile-ready websites.
The HTML validator reported errors in all three generated outputs; the wrapper
passed its structural check. Browser rendering may repair malformed tags.

The normal routed system was also asked for a portfolio, café website, and
product page. After clarification it produced unrelated deterministic game
projects instead, with zero neural tokens and no checked behavior. None was a
website, and those outputs are not represented as the three neural results.
