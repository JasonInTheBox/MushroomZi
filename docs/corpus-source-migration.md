# Analects source migration

**Status:** The Legge corpus has been promoted locally. All 488 reviewed translations are active. Passage 14.37 retains its attributed Muller translation while the duplicate Chinese scope remains unresolved. Hosted deployment is separate.

## Reader parity audit

The local production export has 489 English pages and 489 Chinese pages across 20 books. Both sets of IDs match the canonical JSON. Every page contains its expected Chinese original and every English page contains its eligible translation after HTML decoding and whitespace normalization. The English set contains 488 Legge translations and one by Muller. This checks text presence, not translation accuracy.

The snapshot parser counts one more English unit than Chinese in each of Books III (26/25), V (27/26), VII (37/36), VIII (21/20), XII (24/23) and XIII (30/29). Those provisional boundaries are separate from the 12 unassigned English ranges in the staging manifest.

The sole repeated Chinese pair after stripping punctuation and spacing is 14.37 and 14.38. [Legge XIV.XXXIX–XL](https://www.gutenberg.org/cache/epub/4094/pg4094.txt) separates the sayings at local lines 3184–3186 and 3190–3196. The [China Confucius Foundation bilingual edition](https://www.chinakongzi.org/eBook/analects/three/files/basic-html/page286.html) groups them under 14.38. Review a split at the second 子曰 against both locators before editing the corpus. Keep the existing IDs for saved reader state and record any revised ranges in the reviewed mapping.

## What is in the TXT

- `content/raw/analects/james-legge.txt` is 270,928 bytes, 4,876 CRLF-terminated lines, strict UTF-8 without a BOM or replacement characters. SHA-256 is `e92780d776ce096aac09e8416a70e1d421d3074de9e35c852c0565b456e42d30`. The digitizer describes converting a Big5 transcription and retaining some substituted characters. Strict UTF-8 decoding recovers those recorded characters. It does not reverse earlier substitutions.
- It identifies itself as Project Gutenberg ebook #4094, *The Chinese Classics — Volume 1: Confucian Analects*, produced by Rick Davis. The catalog release is May 1, 2003 and the file lists a December 27, 2020 update and a transcription version line. Use that digital edition/version and the exact local hash. The print edition is unverified. Record the user-supplied download URL as acquisition provenance and the Chinese Text Project (CTP) as a scholarly comparison source. [Gutenberg UTF-8 download](https://www.gutenberg.org/ebooks/4094.txt.utf-8) · [Gutenberg catalog](https://www.gutenberg.org/ebooks/4094) · [CTP Analects](https://ctext.org/analects/ens)
- Front matter contains Gutenberg metadata, digitizer notes and volume title material. Book I starts at line 91 and Book XX at 4422. The end boundary is line 4526, followed by the license. The title page mentions other works in the volume, but the file's twenty primary book headings are the Analects. Inspection found no separately headed introduction or footnote/commentary apparatus in the body. Review body anomalies and inline material before certifying coverage. Preserve any extras separately if encountered.
- Books have Chinese titles and Roman-numbered English `BOOK` headings. The smaller source units have Chinese bracketed chapter markers and English Roman headings, with numbered subparagraphs within some chapters. Source “chapter” usually corresponds to a passage-sized unit. Arabic subnumbers and Chinese `節` markers describe smaller parts and do not generate Mushroom Zi passage IDs.
- Print wraps and alternating language blocks break simple paragraph or blank-line splitting. In I.II the English starts at line 105, a Chinese continuation and later markers intervene on lines 112–115, and the English resumes on 116 before the next English heading. Keep separate language state and attach continuations to the last open unit for that language.
- A diagnostic scan found 20 book headings, 498 English chapter-heading hits with a final period after the Roman numeral, and 493 Chinese bracketed chapter markers. These are marker counts. They do not establish the number of valid bilingual units. Book II repeats XVII and skips XVIII in the English labels. Book III repeats XVII and prints XXXII out of sequence. Book VII has `CHAP. XVII` without a final period at line 1295. Books X and XX have headings without a period after `CHAP`. Book XVII includes an extra standalone `[17.1]`. Inspect book-title lines before English book headers so they cannot enter the previous unit. Some genuine Chinese markers are absent or have variant forms. Keep every uncertain boundary visible.

## Read-only extraction

Run `python scripts/parse_legge.py --summary` from the project root with the virtual environment active. Omit the flag for the full JSON on stdout. Each unit carries book number, language, printed label, occurrence within that book and language, chapter heading line, extracted text and inclusive raw line ranges. The source SHA-256 ties locations to this snapshot. Front matter, titles, empty lines and lines requiring inspection have separate classifications.

The parser removes chapter headings and surrounding line whitespace from extracted text. It keeps subsection markers, spelling, inline transcription notes and wrapped line boundaries. Two independent buffers let the English unit for I.II retain lines 105–110 and 116–118 while Chinese lines between them advance the Chinese buffer. The raw file remains the reference for exact formatting.

The full-snapshot test accounts for all 4,876 raw lines and checks the source digest. The parser recognizes 20 books and emits **493 Chinese and 499 English provisional units**. Books III, V, VII, VIII, XII and XIII have different language counts. It emits 27 diagnostics, including repeated and out-of-sequence labels, the stray marker at line 3767, and possible unmarked Chinese boundaries such as a section restart at line 494. Where a marker is missing, the Chinese text stays in the preceding provisional unit pending review. The extraction does not pair units by order or assign canonical IDs.

## Existing corpus and setup

The pre-migration corpus at Git revision `758cc67` contains 489 Chinese passages, 488 English Muller translations, 93 attributed notes and eight generated commentary items. Alignment and staging replay the pinned books from Git. The active `content/books/analects/` corpus retains the same IDs, Chinese wording and notes. Version 1 book files retain their existing source and rights fields, and the reviewed mapping file and staging manifest carry edition IDs and exact line ranges.

| Area | Reuse and change |
|---|---|
| Python corpus | The validator, search exporter and legacy importer use `content/books/analects/`. The validator and legacy writer share version 1 JSON Schema, Pydantic and corpus-wide ID checks. |
| Legacy importer | `scripts/import_analects_html.py` and `content/source-import-overrides.json` record the Muller mapping and numbering exceptions. The historical `--report` accepts an archived HTML file. Legacy writes stop when active books contain Legge translations. |
| Web | `web/src/lib/content.ts` reads the active books. The catalog, passage reader, and daily card use the first eligible English translation. Both reader views preserve paragraph breaks, and generated daily commentary stays labeled. |
| Search | Python and browser TF-IDF now rank the active English translations. Tests verify attribution for Legge and the retained Muller translation, and both rankers agree on the updated fixture. |
| Agent and plans | Keep the established stack and nested Next.js guidance. The architecture, roadmaps and this inspection own the current migration. The old source reports stay historical. |

The [historical source mapping review](superpowers/reviews/2026-11-25-analects-source-mapping-review.md) preserves the detailed numbering and edition evidence behind the current IDs. The earlier Muller translations and scholarly notes carry a user-authorized reuse assumption. Its source snapshot contains no clear independent license, so keep that basis distinct from Legge's.

The directory move initially broke corpus discovery and the historical tests depended on an absent root HTML file. Setup reconciled the paths and made the larger snapshot an optional test input. The historical search fixture is available at `758cc67:scripts/fixtures/search-evaluation.json`. See [retrieval](retrieval.md) for the active Legge fixture and historical measurements.

Local setup verification passed for all 20 books, 58 Python tests with the historical snapshot, 16 Node tests, lint and the static export. The search fixture retained Hit@5 0.90 and MRR 0.8283. The existing book records and the raw Legge checksum were verified against their baselines.

The compatibility tests round-trip all 20 active books through `BookRecord` and verify that `analects.14.28` now has the Legge translation from Book XIV, Chapter XXX. They reject missing or blank attribution, duplicate child IDs and invalid raw line ranges. The migration tests regenerate the preview to verify it matches the promoted books.

## Alignment and review

The [alignment report](legge-alignment-review.md) covers all **489 canonical passages** and accounts for **992 extracted source units**. It lists **298 direct candidates, 191 passages for review, and 0 passages without a Chinese candidate**. There are 200 source units without a proposal. Run `python scripts/align_legge.py` to reproduce it. Use `--format json` for both source and corpus fingerprints, per-unit status and links to every passage proposal.

Comparison stays within each book. It removes structural section markers, uses Unicode NFKC, retains Han characters, and folds `爲 → 為`, `説 → 說`, and `衞 → 衛` on comparison copies. A direct candidate requires one exact, non-overlapping Chinese match in consistent order and a unique agreeing chapter label in each language. Source diagnostics on those units trigger review. Adjacent exact units, repeated text and conflicting labels also require review. The report shows up to three containment or sequence-similarity suggestions between neighboring anchors. Similarity of 0.60 or higher can surface a suggestion. With no local suggestion, it searches the whole book and admits partial overlap where at least 90% of a canonical passage of at least 12 characters matches and overall similarity is at least 0.40. These weaker matches carry no English proposal.

The fallback surfaced the Chinese text for `analects.13.10` inside a unit that includes a transcription note and a neighboring saying, and `analects.17.06` outside its expected order window. The `衞 → 衛` equivalence exposed `analects.15.01` inside a longer Legge unit. All three require review. A split needs explicit section-level spans before attaching an English fragment. A merged target should retain ordered fragments and their separate locators.

- **Straightforward example:** Book I, Chapter I has the same opening Chinese passage with three English subparagraphs. The report proposes English lines 96–101 for `analects.01.01`.
- **Different numbering:** `analects.14.28` starts with `君子道者三` and ends with Zigong's reply. The same content is printed as Legge XIV.XXX on English lines 3120–3124. CTP lists the same passage as Xian Wen 28. This is a strong alignment candidate. Keep the existing ID and record the separate printed locator. Do not assign Legge XIV.XXVIII by matching the number. [CTP Xian Wen](https://ctext.org/analects/xian-wen/ens) · [CTP parallel passage 28](https://ctext.org/text.pl?if=en&node=1465&show=parallel)
- **Different boundaries:** `analects.14.26` contains two successive sayings, beginning `不在其位` and `君子思不出其位`. The TXT presents them under XIV.XXVII and XIV.XXVIII. Review the two-source-unit mapping explicitly. Books III, VII, IX, X, XI and XIV are useful stress cases for missing, repeated, or mismatched boundaries.
- Book II repeats English label XVII. The exact Chinese match for `analects.02.17` is visible, with no English assignment. Keep unmatched Chinese passages readable and publish only independently reviewed targets.

## Reviewed staging batch

Thirty-four source-to-passage decisions are recorded in [legge-reviewed-mappings.json](../content/legge-reviewed-mappings.json). They pin both the TXT digest and the canonical corpus digest. The first batch distinguished Book II's two printed XVIIs, combined two Legge units for 14.26, and resolved the change in order for 17.06 and 17.07. It also included 1.1 and 14.28.

The second batch checked the remaining 11 direct candidates in Book I against the raw Chinese, the complete English paragraph, and the printed subsections where present. Both physical English ranges are needed for I.II and I.VII. The four Book I wording exceptions remain pending at 1.6, 1.9, 1.14 and 1.15.

The third batch checked the remaining 16 direct candidates in Book II. In II.IV, the Chinese prints the fifth subsection label twice, while the English numbers all six ages separately. In II.X, the Chinese groups the repeated closing question under one subsection and the English numbers each occurrence. Both passages retain the complete English sequence. Book II's six wording or numbering exceptions remain pending at 2.1, 2.5, 2.9, 2.13, 2.19 and 2.20.

The final review checked the remaining direct candidates and worked through the earlier exceptions across all 20 books. The [review file](../content/legge-reviewed-mappings.json) records **488 accepted mappings and one unresolved passage**, accounting for all 489 canonical IDs. The original provisional alignment report remains the starting evidence for those decisions.

Run `python scripts/stage_legge.py --output artifacts/legge-stage-all-books` to reproduce the full preview. The staging validator checks all 20 books before publishing the preview directory. An identical run verifies the files without rewriting them. The manifest records the pinned digests, per-book checksums, bilingual source locators and editorial reasons.

The preview replaces 487 existing English translations and adds the first English translation for 14.28. It preserves every canonical ID, Chinese original and note. It also preserves the existing Muller translation for 14.37. That passage's Chinese repeats both sayings found in 14.38, but its existing English covers only the first. The 14.38 mapping retains both Legge sayings, and the manifest keeps 14.37 explicitly unresolved until its intended Chinese scope is decided.

Several canonical boundaries fall inside a Legge chapter. For example, the reply about military affairs belongs to 15.01, while the departure later on the same English line begins 15.02. Staging checks non-overlapping half-open character offsets into the parser's unit text, then translates those offsets back to raw line ranges. It preserves source differences such as the speaker names in XIX.XIV and XIX.XV and records them in the review reasons. Numbered paragraphs stay separate, and wrapped words keep their printed hyphens.

The manifest lists **12 unassigned English ranges** whose material has no established destination in the current IDs. One is a subsection of VII.IX and the others are complete printed units. The preview accounts for this material without inventing IDs or attaching it to neighboring passages. The local cutover promoted the same validated preview bytes to `content/books/analects/`. A subsequent build generates 978 passage pages and 1,073 search records.

## Pipeline and schema plan

```mermaid
flowchart LR
  Raw[Immutable local bilingual TXT] --> Load[Decode and verify source fingerprint]
  Load --> Parse[Parse language streams and source locators]
  Parse --> Align[Align using Chinese and reviewed overrides]
  Existing[Existing canonical Chinese JSON] --> Align
  Align --> Metadata[Attach Legge edition and rights provenance]
  Metadata --> Valid[Pydantic and corpus integrity checks]
  Valid --> Stage[Stage candidate JSON and compare]
  Stage -->|Reviewed activation| Canon[Canonical book JSON]
  Canon --> Web[Static reader and browser TF-IDF asset]
  Canon -. later .-> PG[PostgreSQL ingestion and search records]
  PG -. later .-> Retrieval[TF-IDF BM25 BGE-M3 pgvector and hybrid retrieval]
  Retrieval -. later .-> RAG[Verified citations and AI workflows]
```

Keep existing ID and text fields. An explicit schema revision introduces `chapterId` using the existing proposed book-root chapter `analects.book.NN.main` until a work needs additional subdivisions. Keep Legge's printed chapter/subsection separate. Add an edition-level source record (proposed ID `analects-legge-gutenberg-4094`) with title, translator, digital edition/revision, original download URL if confirmed, optional print edition, digest and rights basis/jurisdiction. An example translation ID is `analects.14.28.en.legge-gutenberg-4094`. Store the literal translation, source ID and printed locator plus line ranges tied to the input digest. Record CTP as reference metadata. Preserve the legacy source URL/citation where Chinese originates from the earlier edition. Track corpus release/checksum independently of the schema version. Keep normalized search/alignment representations reproducible and derived, outside the authoritative text fields.

Use Pydantic for parsed units and canonical records, and dataset-level checks for uniqueness, related IDs, complete scope, rights and explicit mapping exceptions. Keep the existing JSON Schema validator and static reader projection compatible during the transition. In later phases the same IDs become primary/foreign keys for PostgreSQL content and sources, typed frontend fields, retrieval evidence keys and citation links. Index the versioned published text plus metadata. Carry the source locator and original span through retrieval and citations. [Target data model](data-model.md)

## Implementation chunks after review

| Chunk | Files and deliverable | Verification |
|---|---|---|
| 1 · Compatibility schema, implemented | `scripts/corpus_models.py` defines typed v1 records and edition/locator models. The validator CLI and historical writer share checks. | Tests cover source-only 14.28, typed round-trip, duplicate IDs and invalid provenance. |
| 2 · Read-only extraction, implemented | `scripts/parse_legge.py` emits source units, raw line ranges and uncertainty diagnostics. | Tests cover I.II interleaving, heading variants, repeated labels, line coverage, UTF-8 errors and read-only CLI behavior. |
| 3 · Alignment and staged JSON, 20 books reviewed | The review file records 488 accepted mappings and one unresolved duplicate-scope case. The validated preview retains source offsets and unassigned English ranges. | IDs, originals and source provenance were checked. The preview retains the existing Muller translation for 14.37. |
| 4 · Reader, index and promotion, local cutover verified | The validated preview is active, including 488 Legge translations and one retained Muller translation. The local export and search fixture now use the active books. | Prior bilingual routes remain available, 14.28 adds its English route, and the active corpus matches the reproducible preview. Hosted release remains separate. |

Use a staging directory for generated candidates, keeping source snapshots outside the deployed asset directory. Document any errors with path and raw lines so editorial corrections are reviewable. The same input digest, reviewed mapping and parser version must yield the same candidate. Database ingestion, embedding generation and RAG remain in later phases.

## Release scope

The user supplied the download URL and authorized proceeding under the planned release scope. Publish the reviewed extraction with bibliographic provenance and keep the branded raw file out of public assets. The Gutenberg catalog lists U.S. public-domain status. Gutenberg's policy separately addresses branded redistribution and local law outside the U.S. [Gutenberg license](https://www.gutenberg.org/policy/license.html) · [Gutenberg permission guidance](https://www.gutenberg.org/policy/permission.html)

The raw snapshot stays Git-ignored. CI downloads those bytes from Gutenberg and verifies the digest recorded in the reviewed mappings before running the migration tests. CI publishes only the generated static site as its release artifact.

During promotion, keep unresolved mappings outside the active release until their text, source locators and existing passage IDs can be verified against edition evidence.
