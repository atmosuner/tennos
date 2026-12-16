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

## Profile — AI evaluation (`POST /ai/profile`)

`analyzeWithGemini` (the name is historical) posts only `{id}`. The worker reads the player
from D1 with the dbcore `player` route and builds the prompt with `work/web/aiprompt.js`
(`buildProfilePrompt`, max_tokens 1500). The browser loads the same file to show the prompt
under "Promptu Kopyala", so the shown prompt equals the one sent (same data version and day).
- **Evidence-labelled prompt (F-106, Dec 2026).** Only cleaned numbers go in: no player,
  opponent or club names, no match list. Facts: level (Elo, ±RD, yaşıt %, category rank, age
  growth), 3 / 12 months and last 10 (G–M, Elo from matches only), opponent level ±80 by
  match-day Elo, deciding sets and 7-6 sets. Each line carries `n` and the A-00 label
  (`KxAiPrompt.confLabel`, mirrored from `KxM.conf`, tested); lines with n < 5 say "yetersiz
  veri — bulgu yapma". Output: exactly **Gözlenen · İstatistiksel bulgu · Yorum · Öneri ·
  Güven**; no level label; suggestions only about tournament choice, volume and targets.
- **Guards in the UI (`aiProfileCheck`).** Numbers in the answer (before Öneri, which holds
  targets) that are not in the prompt are flagged, as on compare (`cmpAiCheck`); missing
  sections are flagged.
- The answer is edge-cached for a day per hash of model + prompt (= per player per data
  version and day), and in `localStorage['ai_analysis2_<id>']` (the key changed with the
  format, so old-format answers are not shown).
- **Local testing.** On localhost the page posts to serve.py `/api/ai/profile`, which builds
  the same prompt (node + aiprompt.js) from the local DB, or the worker's `/db/player` if the
  local DB is older, and calls Groq with the key in the git-ignored `work/web/config.js` and
  the worker's `MODEL`. The worker picks up a prompt change only when main deploys it.
- The profile card ("AI Değerlendirmesi", collapsed) had been hidden since June 2026; it is
  visible again with F-106.
- Until Dec 2026 this was a free-text `POST /` that forwarded any client prompt; it was
  removed because anyone could spend the Groq key with it.
- Changing the prompt: edit `aiprompt.js`, bump its `?v=` in index.html; CI redeploys the
  worker (`deploy-worker.yml` watches the file).

## Governance rules

- **Model changes.** When changing `MODEL`, compare answers side by side on a few pairs: the
  last comparison picked qwen3.8-27b for natural Turkish, while gpt-oss-120b leaked English
  dates and did its own arithmetic. Then update this file. The cache key includes the model,
  so old answers drop out.
- **Prompt changes.** A change to `comparePrompt` changes the cache key automatically. Keep it
  numbers-in / text-out.
- **Rule-based text first.** The rule-based "Karşılaştırma analizi" (`UI.md`) is the primary
  text; AI output is an optional rewording of the same facts.
- The profile prompt is facts-only since F-106 (built in the worker from D1, numbers only).
