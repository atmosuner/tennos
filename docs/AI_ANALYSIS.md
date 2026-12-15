# AI analysis (Groq via the worker)

There are two features, both served through the worker `kortex-groq`. The model is set by
`MODEL` in `work/cloudflare-worker.js` (`qwen/qwen3.8-27b`; llama-3.3-70b was retired by Groq
in Dec 2026). Parameters: temperature 0.3, `reasoning_effort: "none"`. Groq free tier: 1000
requests/day and 8000 tokens/min per model (an answer is ~1700 tokens).

## Compare screen — "YZ ile yorumla" (`POST /ai/compare`)

**Request.** `cmpFacts` (index.html) sends **only numbers**, the facts the rule-based analysis
already computed. The worker cleans them (`cleanFacts`: numbers rounded, short strings stripped
of control characters and `<>\``) and builds the prompt itself (`comparePrompt`). Free text is
never forwarded, so nobody can spend the key on arbitrary prompts.

**Cache.** Answers are edge-cached for a day per SHA-256 of model + prompt. The same pair on
the same data costs one Groq call for everyone, and one pair's answer can't poison another's.

**Accuracy guard.** `cmpAiCheck` flags any number in the answer that isn't in the prompt, and
the UI shows the flag. This is the only automatic check: there is no check of reasoning or
wording, and no stored evaluation set.

**PDF.** "PDF olarak kaydet" (`cmpPdf`) opens a print-styled window (template + AI text) and
calls `print()`. There is no PDF library.

## Profile — AI evaluation (legacy `POST /`)

`analyzeWithGemini` (the name is historical) posts a client-built free-text prompt
(`window._currentAiPrompt`, up to 8000 chars, max_tokens 1500). It has no server-side prompt
control, no cache and no number check; the answer is cached in `localStorage` per player.
Rate-limited with the other POSTs (`SECURITY.md`).

## Governance rules

- **Model changes.** When changing `MODEL`, compare answers side by side on a few pairs: the
  last comparison picked qwen3.8-27b for natural Turkish, while gpt-oss-120b leaked English
  dates and did its own arithmetic. Then update this file. The cache key includes the model,
  so old answers drop out.
- **Prompt changes.** A change to `comparePrompt` changes the cache key automatically. Keep it
  numbers-in / text-out.
- **Rule-based text first.** The rule-based "Karşılaştırma analizi" (`UI.md`) is the primary
  text; AI output is an optional rewording of the same facts.
- **Recommended:** move the profile feature to a facts-only endpoint like `/ai/compare`.
