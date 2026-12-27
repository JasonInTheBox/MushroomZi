# Mushroom Zi — Product Specification

**Status:** The public static reader has bilingual routes, navigation, a UTC daily card and client-side search. The reconciled local corpus contains 502 bilingual passages using reviewed James Legge translations with historical IDs preserved; the public Vercel release is updated separately after preview verification. [Live reader](https://mushroom-zi.vercel.app) · [Corpus migration](corpus-source-migration.md)

## Product overview

Mushroom Zi (蘑菇子) is a public, bilingual, interactive web application dedicated to the *Analects* (《论语》). Its name is a playful reference to 君子 (*junzi*), the exemplary person in Confucian thought, combined with a mushroom identity.

The product helps people understand the *Analects* and consider how its ideas apply to everyday life.

## Audiences and principles

- Serve readers exploring Confucian texts, whether or not they have prior knowledge.
- Be a thoughtful learning companion, not an authority that tells people what to believe.
- Explain ideas accessibly while preserving intellectual honesty, attribution, and interpretive nuance.
- Keep reading and daily lessons useful even when AI services are unavailable.

## Content requirements

- The corpus covers all 20 books of the *Analects* in per-book JSON files.
- Preserve source order and printed source labels when the HTML numbering is inconsistent; the cited mapping report and overrides record canonical IDs.
- Use reviewed English from the local Legge transcription, with the edition and original locator cited. Use the Chinese Text Project as a scholarly comparison source. [Legge transcription](https://www.gutenberg.org/ebooks/4094) · [Chinese Text Project](https://ctext.org/analects/ens)
- A passage may include:
  - Classical Chinese source text.
  - One or more English translations.
  - Clear explanations and modern everyday applications.
  - Relevant philosophical themes and concepts.
  - Multiple interpretations when reliable sources support them.
  - Translation references, source attribution, license information, and provenance.
- Distinguish source text, translations, established scholarly interpretation, and original modern or AI-generated commentary.
- Keep earlier inline comments and linked footnotes independently attributed and subject to their own rights review. Label generated Mushroom Zi commentary explicitly.
- Chinese and English are both supported. Simplified and traditional Chinese forms and pinyin may be added where useful.

## Ways to explore

1. **Traditional navigation:** browse by book and passage.
2. **Thematic exploration:** browse concepts such as learning, friendship, relationships, leadership, virtue, self-cultivation, and responsibility.
3. **Bilingual text search:** find passages by original Chinese, simplified variants, tone-marked pinyin, available translations, and attributed scholarly notes. Results show excerpts containing the matching text, the author or translator, the source title/link when available, and passage citation; generated project commentary is excluded. Search is lexical, does not promise semantic matches, and requires tone marks in pinyin queries.

## Daily passage

Provide a daily passage with the original text, attributed English translation, explanation, and a relatable modern application. Select deterministically by UTC calendar day, cycle through passages in corpus order, and refresh at UTC midnight. Only passages with a publishable English translation and both generated commentary types in English and Traditional Chinese are eligible. Thirty passages currently qualify, so the cycle repeats every 30 days. This requires neither an AI API nor a database.

## Mushroom Zi companion

Mushroom Zi is inspired by a disciple of Confucius. Its voice is curious, humble, reflective, approachable, and intellectually honest. It must not impersonate Confucius.

A private prototype answers questions about passages with a cited quote and supports follow-ups. Its [accuracy](ai-system.md#what-limits-accuracy) is not yet good enough for other readers. The other capabilities are planned.

1. **Ask Mushroom Zi:** answer questions about the text, concepts, passages, and interpretations.
2. **Situational guidance:** find teachings relevant to a personal or everyday situation.
3. **Guided reflection:** help users reason through a situation with relevant passages and reflective questions, rather than issuing absolute moral instructions.
4. **Passage assistance:** explain difficult expressions, historical context, translations, and philosophical concepts.

Responses should cite specific passages, explain why they are relevant, separate quotations from interpretation and modern application, and acknowledge uncertainty or differing interpretations.

### Structured passage knowledge

Search should recognize alternate names, the topic of a teaching and questions expressed in everyday English or Chinese. A reader asking about the eclipse comparison in 19.21 should be able to distinguish Zigong, who speaks, from the exemplary person he describes.

Keep explicit speaker markers distinct from contextual attributions and reported speech. Attribute interpretations to their sources and allow multiple readings. Generated summaries, example questions and modern scenarios are search aids. They cannot serve as quotations or establish scholarly consensus. [Phase 9A](retrieval.md#phase-9a-structured-passage-pilot) evaluates drafts offline before any reader integration.

## Public literature release scope

- A rights-reviewed projection of all 20 Analects books.
- Bilingual reading and book/passage navigation. Thematic exploration and broader Simplified Chinese coverage are planned.
- A deterministic daily passage.
- Local browser search that returns up to five passages with source attribution and citations.
- Initial reading and browser search work without an account. Accounts, bookmarks, notes and reading progress follow after the foundation.
- Core reading and daily content remain available when AI is offline. The private beta adds semantic and hybrid search, cross-language retrieval, cited question answering and interpretation comparison in stages. Learning exercises, quizzes, external MCP clients and advanced research follow the [roadmap](implementation-roadmap.md).

## Design and experience

The primary style is modern literary minimalism, with traditional Chinese ink-wash aesthetics as a secondary influence.

- Warm ivory or off-white backgrounds, readable Chinese and English typography, generous whitespace, and editorial layouts.
- Subtle black, charcoal, and muted earthy colors; restrained traditional Chinese motifs.
- Intentional transitions and occasional subtle ink-wash-inspired animation.
- A charming mushroom identity may appear if it complements the literary feel.
- Prioritize accessibility, readable typography, performance, responsiveness, and reduced-motion support.
- Avoid generic AI-startup styling, unnecessary gradients, excessive cards, overly playful UI, and distracting animation.

## Quality and trust

- The *Analects* remains the authoritative source material.
- Source attribution, translation references, licensing, and provenance must be tracked.
- Explanations should be clear and accessible without presenting a single interpretation as settled when reliable sources differ.
- AI output must be grounded in cited material and clearly identified as generated commentary where applicable.
