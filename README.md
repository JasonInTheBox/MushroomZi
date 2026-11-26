# Mushroom Zi 蘑菇子

A bilingual reader for the *Analects*. See [`docs/product-specification.md`](docs/product-specification.md) for what it is and [`docs/architecture-decisions.md`](docs/architecture-decisions.md) for how it is built.

| Path | Contents |
|---|---|
| `content/` | The corpus: one JSON file per book, plus JSON Schemas |
| `Analects of Confucius 論語.html` | User-supplied source snapshot for provenance; not loaded by the site build |
| `scripts/` | Python corpus validator, reviewed HTML importer, local search baseline, and tests |
| `web/` | Next.js static site that renders the corpus |

## Setup

Requires Python 3.12+ and Node.js 20.9+.

```sh
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/bin/activate        # macOS / Linux
pip install -r requirements.txt
cd web && npm install
```

Keep the virtual environment active when running web commands: `npm run dev` generates local search data, and `npm run build` validates the corpus and generates production search data.
The reader uses system font stacks, so the production build does not need to fetch fonts from the network.

## Commands

| Run from | Command | Does |
|---|---|---|
| root | `python scripts/validate_corpus.py` | Check every book file against the schema and ID/placeholder rules |
| root | `python -m unittest discover -s scripts` | Run validator, importer, and local search tests |
| root | `python scripts/import_analects_html.py --report docs/superpowers/reviews/2026-11-25-analects-source-mapping-review.md` | Rebuild the source-order mapping report without changing corpus files |
| root | `python scripts/import_analects_html.py --write --overrides content/source-import-overrides.json` | Re-import the approved source mappings into the corpus |
| root | `python scripts/search_analects.py --query "學而時習" --limit 5` | Search locally and show matching evidence with its citation |
| root | `python scripts/search_analects.py --evaluate` | Measure Hit@5 and mean reciprocal rank on the reviewed query set |
| `web/` | `npm run dev` | Generate a local search index, then serve http://localhost:3000, including draft translations and notes |
| `web/` | `npm run build` | Validate, generate rights-filtered search data, and export the static site to `web/out/` |
| `web/` | `npm run lint` | ESLint |
| `web/` | `npm test` | Test UTC daily-passage selection and browser-search ranking |

CI runs the tests, lint, and build on every push and pull request (`.github/workflows/ci.yml`).

The tracked HTML snapshot currently produces 489 Classical Chinese passage records, 488 English translation blocks, 34 Muller comments, and 59 linked footnotes. One original passage has no translation in the source and is kept without an English entry; its English catalog link is omitted. The mapping report records the 54 reviewed numbering adjustments.

## Browser search

The home page searches original Chinese, simplified variants, tone-marked pinyin, translations, and attributed scholarly notes. It shows up to five passages with excerpts centered on matching text, author/translator, linked source title when available, and passage citation. Search runs in the browser; the site downloads one generated static text index on the first non-empty query, and the query itself is never sent to a service. Generated Mushroom Zi commentary is excluded.

Development includes local draft translations and scholarly notes for review. Production includes translations and scholarly notes only when their rights status is `public_domain` or `licensed`; originals and their variants remain searchable. The generated file `web/public/search-index.json` is ignored by Git and recreated by the npm lifecycle scripts.

The production index contains 1,072 records and measures **543,433 bytes raw / 105,554 bytes gzip** (Windows build, gzip level 9). Raw byte totals can vary across operating systems because generated JSON uses native line endings. Node tests compare browser ranking with the reviewed Python fixture; that ten-query set is diagnostic, not a general search-quality guarantee. The next search milestone is to expand evaluation with simplified Chinese and pinyin queries and review the known English query whose relevant passage ranks at 12.
