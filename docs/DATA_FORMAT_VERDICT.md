# Data format verdict: what a "make me a snake game" example must look like

**Short answer: neither of your two options. Use the third one below.**

Both of your versions fail for a *measured* reason, not a taste reason.

---

## The one number that decides this

I wrote a real, complete snake game (HTML + CSS + JS, 1,992 chars) and ran it
through **your actual tokenizer** (`live-2048`):

```
snake game, code only            1,054 tokens   (1.89 bytes/token)
whole conversation (question+answer)  1,088 tokens
your context window                  512 tokens  ->  2.1 windows
```

**A single "make me a snake game" answer does not fit in your model's context.**
That single fact invalidates both of your proposed formats. See
[What this forces](#4-what-this-forces).

---

## 1. Why `Ai: {active coding engine} wait a minute. Take the code` is wrong

| problem | why it matters |
|---|---|
| `{active coding engine}` is a **placeholder you would not accept at inference** | the model emits literal braces and tags. It learns *malformed output*, and there is no post-processor that fills it in. |
| It implies **code execution / a separate model** | your coding engine **never executes code** — `tests/test_coding_engine.py:141` asserts exactly that. Teaching the model to "hand off" makes it promise a capability the system does not have. |
| `wait a minute` **burns trained tokens on theatre** | at 1,088 tokens per example, ~15 tokens of "wait a minute, take the code" is 1.4 % of every example spent teaching a filler phrase. Across 600M tokens that is **8.4M tokens of filler**. |
| **Promise-before-delivery is a lie about time** | the model cannot wait. Worse: if generation hits the context limit, you get the promise and *no code*. That is the worst possible failure mode. |
| No **fence** | your router extracts code by scanning ```` ``` ```` fences (`boxz/router.py` `postprocess`). No fence → the coding engine never sees the reply. |

`coding.txt` already uses fences (` ```javascript … ``` `). Your proposal
breaks that convention.

---

## 2. Why "just dump the code" alone is also not enough

The bare question/answer pair is *fine* — but only when the answer is
**complete and runnable**. Check your current data:

| measured on `Data.txt` (2,000 examples) | value |
|---|---|
| mean answer length | **215 chars** |
| median answer length | 213 chars |
| longest answer | **458 chars** |
| answers ≥ 600 chars | **0** |
| answers containing a full program | **0** |

**Your SFT data cannot produce a snake game today, at all.** The longest answer
is 458 characters. A working snake game is 1,992. You are short by **4.3×**, and
that is before adding CSS.

So the problem is not the *chat wrapper*. The problem is **answer size**.

---

## 3. The format I want

```text
<|user|>make me a snake game<|assistant|>Here is a complete snake game in one HTML file.

```html
<!DOCTYPE html>
<html>
... full working game, ~1,000 tokens, nothing elided ...
</html>
```<|end|>
```

Rules, in priority order:

1. **One short sentence of prose, then ONE complete fenced code block.** No
   "here are the steps", no "let me explain", no pseudo-code, no `// ...`.
2. **The block must be complete and runnable.** If it cannot be pasted into a
   file and opened in a browser, the example is worthless. **Never elide.**
   A truncated answer teaches the model to truncate.
3. **Language tag on the fence** (`html`, `javascript`, `css`, `python`) — the
   router uses it for language ID.
4. **`<|end|>` immediately after the closing fence.** Nothing after it. The
   stop token must be the last thing in the example, every time — this is what
   `boxz/data/instructions.py:141` up-weights via `end_weight`.
5. **No system turn in most examples.** `boxz/chat/template.py` documents that
   the bundled instruction set has no system messages. (`Data.txt` contradicts
   this by carrying a long duplicate system block in all 2,000 examples — that
   is 2,000 × ~60 tokens of the *identical string*, pure waste. Strip it, or
   keep it in ≤10 % of examples.) **Correction to flag: `template.py`'s
   docstring is stale.**
6. **No "Boxz" self-promises, no "as an AI", no motivation.** State and code only.

### Do / don't

| ✅ do | ❌ don't |
|---|---|
| `Here is a snake game in one HTML file.` + full block | `Sure! Let's build a snake game step by step` |
| full file, every line | `// ... rest of the game logic ...` |
| fence with language tag | bare code, indented code |
| `<|end|>` right after fence | trailing "Let me know if you want changes!" |
| 800–1,500 token answers | 215-token answers (today) |

---

## 4. What this forces

**You cannot train "make me a snake game" at ctx 512.** Two options, and only
one is honest right now:

| option | cost | verdict |
|---|---|---|
| **Raise context to 1,024+** | one architecture change, retrain from the 30M base with seq 1,024, attention cost ×4 | **needed if you want whole games in one answer.** This is an architecture change → requires your explicit approval, and it invalidates the current 30M run. |
| **Split the deliverable** | answer = "here is the HTML" + the JS in a second turn | **works at ctx 512 today.** Multi-turn: user asks, model gives file 1, user says "now the styling", model gives CSS. |
| Keep ctx 512 and accept partial answers | — | ❌ teaches truncation. Rejected. |

**Recommendation: build the dataset for ctx 1,024 and accept that the 30M run
at ctx 512 is a stepping stone, not the final model.** A snake game in one
answer is the product requirement; ctx 512 cannot meet it.

---

## 5. Multi-turn: yes, but structured

Your users iterate. Roughly **60 % single-turn / 40 % multi-turn**, where the
multi-turn examples are *actual follow-ups*, not re-asks:

```text
<|user|>make me a snake game<|assistant|>{full game}<|end|><|user|>add a best score that persists<|assistant|>{full game, now with localStorage}<|end|>
```

Note: **the second answer is the whole file again, updated** — not a diff, not
"change line 42". A 30M model cannot reliably apply diffs, and the user cannot
copy-paste a diff into a browser.

---

## 6. Quantity revision — this changes the 600M plan

Earlier I wrote "instructions = 10 %". **That was wrong for long-code answers.**
If each example is ~1,100 tokens:

| target | examples | take |
|---|---|---|
| 30M tokens of instructions | ~27,000 | far too few to learn game-writing |
| 105M tokens of instructions (35 % of 300M) | **~95,000** | the real number |

Revised mixture for 300M unique tokens:

| slice | share | tokens | what |
|---|---|---|---|
| **G. task → complete code** | **35 %** | 105M | ~95k examples, snake/pong/forms/animations/debugging |
| A. JavaScript | 20 % | 60M | raw JS so the *syntax* is learned |
| B. HTML + CSS | 10 % | 30M | |
| C. Python | 10 % | 30M | |
| D. docs / tutorials | 10 % | 30M | |
| E+F. config, shell, SQL | 10 % | 30M | |
| H. prose | ≤5 % | 15M | |

**The hard part is now obvious:** you already have **2,000 examples**. You need
**~95,000**. That is a **47× gap in examples**, not just tokens — and it cannot
be closed by copying one file 47 times (see §7).

---

## 7. Why the 6 templates cannot be multiplied into 95,000

`data/templates/` has 6 parameterised projects (`js_snake`, `js_pong`,
`js_click_counter`, `js_timer_app`, `canvas_particle_effect`,
`css_button_animation`). Parameterising them (`grid_size` 8–30, `cell_px`
12–40, colours) gives maybe a few hundred *token-different* variants — but they
are **near-duplicates**: the same 1,000 tokens with `15` changed to `20`.

Training on those teaches the model to reproduce `js_snake` verbatim, including
its variable names. It will memorise, not generalise, and your val loss will
look great while the model fails on any game it has not seen.

**Templates are worth ~2,000–5,000 examples (a seed), not 95,000.** The rest
must come from genuinely different source material: real repos (permissive
licence), MDN-style tutorials, and authored variations that change *structure*
(canvas vs DOM grid, class-based vs functional, requestAnimationFrame vs
setInterval).

---

## 8. Checklist a data file must pass before it enters training

| gate | rule |
|---|---|
| fence | every code answer has exactly one fenced block with a language tag |
| completeness | no `...`, `// rest`, `TODO`, `your code here`, `[omitted]` in any answer |
| length | code answers **≥ 600 tokens** (measured with `live-2048`, not chars) |
| end token | `<|end|>` is the final token, exactly once per answer |
| runs | HTML examples must load in a browser; JS must be syntax-valid per `boxz.coding.engine.validate` |
| near-duplicate | no two examples above Jaccard 0.8 on 5-gram shingles |
| tokenizer | rendered with `boxz.chat.template.render_pieces` — **never** hand-formatted |
| truncation | if an example exceeds the context, **drop it**, do not cut it |

That last row matters: `boxz/data/instructions.py` currently truncates from the
end and patches `<|end|>` back on. At 215-char answers nobody noticed. At
1,100-token answers **this silently produces code that stops mid-function with a
valid stop token** — the worst possible training signal. Fix before scaling.
