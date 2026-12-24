"""Local editorial review CLI and loopback web UI for Phase 9A passage annotations."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import urlparse

from passage_annotations import PILOT, content_sha256, load_pilot
from source_evidence import legge, parallel_turns, source_index
from validate_corpus import BOOKS_DIR


def load_corpus_passages() -> dict[str, dict]:
    passages = {}
    evidence = source_index()
    for path in sorted(BOOKS_DIR.glob("book-*.json")):
        book = json.loads(path.read_bytes())
        for item in book["passages"]:
            translation = legge(item)
            passages[item["id"]] = {
                "id": item["id"],
                "book": book["book"]["number"],
                "number": item["number"],
                "original": item["original"]["text"],
                "originalCitation": item["original"]["source"]["citation"],
                "translation": translation["text"],
                "translationCredit": f"{translation['translator']} · {translation['source']['citation']}",
                "evidence": evidence[item["id"]],
                "notes": [f"{c['author']} · {c['source']['citation']}" for c in item.get("commentary", [])
                          if c["kind"] == "scholarly_interpretation"],
            }
    return passages


def review_summary(path: Path = PILOT) -> dict:
    pilot = load_pilot(path)
    counts = {"draft": 0, "approved": 0, "needs_revision": 0}
    flagged = []
    for row in pilot.passages:
        counts[row.review_status] += 1
        special = [t.attribution for t in row.turns if t.attribution != "explicit"]
        if special:
            flagged.append({"passageId": row.passage_id, "attributions": sorted(set(special))})
    return {
        "total": len(pilot.passages),
        "counts": counts,
        "flaggedTurns": flagged,
    }


def apply_decision(
    passage_id: str,
    decision: str,
    reviewer: str | None = None,
    note: str | None = None,
    path: Path = PILOT,
) -> dict:
    if decision not in {"draft", "approved", "needs_revision"}:
        raise ValueError(f"Unsupported decision: {decision}")
    data = json.loads(path.read_bytes())
    target = next((row for row in data["passages"] if row["passageId"] == passage_id), None)
    if target is None:
        raise ValueError(f"Unknown annotation passageId: {passage_id}")

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    target["reviewStatus"] = decision
    target.pop("approvedSha256", None)
    if decision == "approved":
        target["approvedSha256"] = content_sha256(target)
    if decision == "draft":
        target.pop("reviewedBy", None)
        target.pop("reviewedAt", None)
        target.pop("reviewNote", None)
    else:
        clean_reviewer = (reviewer or "").strip()
        if decision == "approved" and not clean_reviewer:
            raise ValueError("Approving an annotation requires a non-empty reviewer name")
        if clean_reviewer:
            target["reviewedBy"] = clean_reviewer
        target["reviewedAt"] = now
        clean_note = (note or "").strip()
        if clean_note:
            target["reviewNote"] = clean_note
        else:
            target.pop("reviewNote", None)

    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        # Validate full invariants (SHA-256, non-overlapping spans, review metadata) before committing.
        parallel_turns(load_pilot(tmp))
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(path)
    return target


def format_passage_view(passage_id: str, path: Path = PILOT) -> str:
    pilot = load_pilot(path)
    corpus = load_corpus_passages()
    row = next((p for p in pilot.passages if p.passage_id == passage_id), None)
    if row is None:
        raise ValueError(f"Unknown annotation passageId: {passage_id}")
    src = corpus[passage_id]
    lines = [
        f"=== {row.passage_id} [{row.review_status}] ===",
        f"Original ({src['originalCitation']}): {src['original']}",
        f"Legge ({src['translationCredit']}): {src['translation']}",
        f"Themes: {', '.join(row.themes)}",
        f"Topic evidence: {src['evidence']['theme']} · {src['evidence']['quote']}",
        *(f"{label} {lang.upper()}: {getattr(value, lang)}"
          for label, value in (("Teaching", row.teaching), ("Application", row.application), ("Question", row.question))
          if value for lang in ("en", "zh")),
        f"Related: {', '.join(row.related) or '(none)'}",
        "Turns:",
    ]
    parallel = parallel_turns(pilot).get(passage_id)
    for i, turn in enumerate(row.turns, 1):
        to = f" -> {turn.addressee}" if turn.addressee else ""
        lines.append(
            f"  {i}. [{turn.start}:{turn.end}] {turn.speaker}{to} ({turn.attribution}, marker={turn.marker!r}): {turn.text}"
        )
        if turn.reported_speaker:
            lines.append(f"     Reported speaker: {turn.reported_speaker}")
        if parallel:
            match = parallel[i - 1]
            lines.append(f"     Legge ({match['basis']}): {match['english']}")
    if row.focus:
        lines.extend([f"Event: {row.focus.event.en} / {row.focus.event.zh}",
                      f"Subject: {row.focus.subject or '(none specified)'}",
                      f"Source evidence: {' | '.join(row.focus.evidence)}"])
        if row.focus.subject_title:
            lines.append(f"Subject as written in this passage: {row.focus.subject_title}")
    if row.note:
        lines.append(f"Author note: {row.note}")
    if row.reviewed_by:
        lines.append(f"Reviewed by: {row.reviewed_by} at {row.reviewed_at}")
    if row.review_note:
        lines.append(f"Review note: {row.review_note}")
    return "\n".join(lines)


REVIEW_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Mushroom Zi · Annotation Review</title>
<style>
  body { font-family: Georgia, serif; background: #faf8f4; color: #222; margin: 0; display: flex; min-height: 100vh; }
  aside { width: 270px; border-right: 1px solid #ddd6c8; padding: 16px; overflow-y: auto; }
  main { flex: 1; padding: 24px 36px; max-width: 900px; }
  h1 { font-size: 1.1rem; margin: 0 0 12px; }
  .item { display: flex; justify-content: space-between; width: 100%; text-align: left; background: none; border: 1px solid transparent; padding: 6px 8px; cursor: pointer; font-family: inherit; }
  .item.active { border-color: #8c7a5b; background: #f2ede3; }
  .badge { font-size: 0.75rem; padding: 1px 6px; border-radius: 3px; background: #e8e2d5; }
  .badge.approved { background: #d6ead7; }
  .badge.needs_revision { background: #f5d8d5; }
  .card { border: 1px solid #ddd6c8; padding: 14px 16px; margin: 12px 0; background: #fffdf9; }
  .zh { font-size: 1.35rem; line-height: 1.9; }
  .turn { border-left: 3px solid #8c7a5b; padding: 6px 10px; margin: 8px 0; background: #faf6ee; }
  .turn.contextual, .turn.reported, .turn.anonymous { border-left-color: #b45309; background: #fef7ec; }
  label { display: block; margin: 8px 0 4px; font-size: 0.9rem; }
  input, textarea { width: 100%; box-sizing: border-box; padding: 6px 8px; font-family: inherit; border: 1px solid #c9c0b0; }
  .actions { display: flex; gap: 8px; margin-top: 12px; }
  button.action { padding: 8px 14px; border: 1px solid #6b5e4c; background: #faf8f4; cursor: pointer; }
  #status { margin-top: 10px; font-size: 0.9rem; }
</style>
</head>
<body>
<aside>
  <h1>Annotation Review</h1>
  <div id="summary" style="font-size:0.85rem;margin-bottom:10px;"></div>
  <input id="filter" type="search" aria-label="Filter by passage, theme, speaker or evidence" placeholder="Try unresolved, conflict or a passage ID">
  <div id="list"></div>
</aside>
<main id="detail">Select a passage to review.</main>
<script>
let rows = [];
let selectedId = null;

function el(tag, attrs = {}, text = "") {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "className") node.className = v;
    else node.setAttribute(k, v);
  }
  if (text) node.textContent = text;
  return node;
}

async function refresh() {
  const resp = await fetch("/api/passages");
  const data = await resp.json();
  rows = [...data.passages, ...data.sourceOnly];
  const s = data.summary.counts;
  document.getElementById("summary").textContent =
    `Approved: ${s.approved} · Needs revision: ${s.needs_revision} · Draft: ${s.draft} · Source only: ${data.sourceOnly.length}`;
  renderList();
  const current = rows.find(r => r.passageId === selectedId) || rows[0];
  if (current) { selectedId = current.passageId; renderListActive(); renderDetail(current); }
}

document.getElementById("filter").oninput = renderList;
function renderList() {
  const filter = document.getElementById("filter").value.trim().toLowerCase();
  const list = document.getElementById("list");
  list.replaceChildren();
  for (const row of rows) {
    const evidence = row.source.evidence;
    const terms = [row.passageId, evidence.theme, evidence.quote, ...(row.themes || []),
      ...(row.turns || []).flatMap(t => [t.speaker, t.attribution]),
      ...(row.parallel || []).map(match => match.basis)];
    if (!terms.some(s => s.includes(filter))) continue;
    const btn = el("button", { className: "item" + (row.passageId === selectedId ? " active" : ""), type: "button" });
    btn.append(el("span", {}, row.passageId), el("span", { className: "badge " + row.reviewStatus }, row.reviewStatus));
    btn.onclick = () => { selectedId = row.passageId; renderListActive(); renderDetail(row); };
    list.append(btn);
  }
}

function renderListActive() {
  for (const btn of document.querySelectorAll("#list .item")) {
    btn.classList.toggle("active", btn.firstChild.textContent === selectedId);
  }
}

function renderDetail(row) {
  const main = document.getElementById("detail");
  main.replaceChildren();
  main.append(el("h2", {}, `${row.passageId} (${row.reviewStatus})`));

  const srcCard = el("div", { className: "card" });
  srcCard.append(
    el("div", { className: "zh", lang: "zh-Hant" }, row.source.original),
    el("p", {}, row.source.translation),
    el("small", {}, `${row.source.originalCitation} · ${row.source.translationCredit}`)
  );
  const evidence = row.source.evidence;
  srcCard.append(el("p", {}, "Draft topic · " + evidence.theme + " · “" + evidence.quote + "”"));
  if (evidence.uncertain) srcCard.append(el("p", {}, evidence.uncertain));
  if (evidence.opening) srcCard.append(el("p", {}, "Opening only · " + evidence.opening.chinese + " / " + evidence.opening.english));
  for (const note of row.source.notes) srcCard.append(el("p", {}, "Commentary reference · " + note));
  main.append(srcCard);
  if (!row.turns) {
    main.append(el("p", {}, "Source only. A complete dialogue and teaching review is pending."));
    return;
  }

  const turnsCard = el("div", { className: "card" });
  turnsCard.append(el("strong", {}, "Source-aligned turns"));
  for (const [i, t] of row.turns.entries()) {
    const div = el("div", { className: "turn " + t.attribution });
    const meta = `[${t.start}:${t.end}] ${t.speaker}${t.addressee ? " → " + t.addressee : ""} · ${t.attribution} · marker: ${t.marker}`;
    div.append(el("div", {}, meta), el("div", { lang: "zh-Hant" }, t.text));
    if (t.reportedSpeaker) div.append(el("p", {}, "Reported speaker: " + t.reportedSpeaker));
    if (t.embeddedQuote) div.append(el("p", {}, "Embedded quotation includes “" + t.embeddedQuote + "”"));
    const match = row.parallel?.[i];
    if (match) div.append(el("p", {}, `Legge · ${match.basis} · “${match.english}”`));
    turnsCard.append(div);
  }
  if (row.note) turnsCard.append(el("p", {}, `Note: ${row.note}`));
  main.append(turnsCard);

  const metaCard = el("div", { className: "card" });
  metaCard.append(
    el("p", {}, `Themes: ${row.themes.join(", ")}`),
    el("p", {}, `Related: ${row.related.join(", ") || "(none)"}`)
  );
  for (const key of ["teaching", "application", "question"]) {
    if (row[key]) metaCard.append(el("p", {}, key + " · " + row[key].en + " / " + row[key].zh));
  }
  if (row.focus) metaCard.append(
    el("p", {}, "Event: " + row.focus.event.en + " / " + row.focus.event.zh),
    el("p", {}, "Subject: " + (row.focus.subject || "(none specified)")),
    el("p", { lang: "zh-Hant" }, "Source evidence: " + row.focus.evidence.join(" | "))
  );
  if (row.focus?.subjectTitle) metaCard.append(el("p", {}, "Subject as written in this passage: " + row.focus.subjectTitle));
  main.append(metaCard);

  const formCard = el("div", { className: "card" });
  const revLabel = el("label", { for: "reviewer" }, "Reviewer");
  const revInput = el("input", { id: "reviewer", value: row.reviewedBy || localStorage.getItem("mz_reviewer") || "" });
  const noteLabel = el("label", { for: "reviewNote" }, "Review note (optional)");
  const noteInput = el("textarea", { id: "reviewNote", rows: "2" }, row.reviewNote || "");
  const actions = el("div", { className: "actions" });
  const status = el("div", { id: "status", role: "status" });
  const unresolved = row.turns.some(t => t.speaker === "unresolved");
  if (unresolved) status.textContent = "Resolve the speaker in the annotation and parallel evidence before approval.";

  async function decide(decision) {
    if (revInput.value.trim()) localStorage.setItem("mz_reviewer", revInput.value.trim());
    const resp = await fetch("/api/decide", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        passageId: row.passageId,
        decision,
        reviewer: revInput.value,
        note: noteInput.value,
      }),
    });
    const out = await resp.json();
    if (!resp.ok) { status.textContent = `Error: ${out.error}`; return; }
    status.textContent = `Saved: ${decision}`;
    await refresh();
  }

  for (const [label, val] of [["Approve", "approved"], ["Needs revision", "needs_revision"], ["Reset to draft", "draft"]]) {
    const b = el("button", { className: "action", type: "button" }, label);
    b.disabled = unresolved && val === "approved";
    b.onclick = () => decide(val);
    actions.append(b);
  }
  formCard.append(revLabel, revInput, noteLabel, noteInput, actions, status);
  main.append(formCard);
}

refresh();
</script>
</body>
</html>
"""


def make_review_server(path: Path = PILOT, port: int = 8765) -> ThreadingHTTPServer:
    corpus = load_corpus_passages()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, status: int, content_type: str, body: bytes):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def _refuse_other_sites(self) -> bool:
            # Loopback alone does not stop a website open in the same browser from sending requests here.
            port = self.server.server_address[1]
            host = self.headers.get("Host")
            if host in {f"127.0.0.1:{port}", f"localhost:{port}"} and self.headers.get("Origin") in {None, f"http://{host}"}:
                return False
            self._send(403, "application/json; charset=utf-8", b'{"error":"forbidden"}')
            return True

        def do_GET(self):
            if self._refuse_other_sites():
                return
            route = urlparse(self.path).path
            if route == "/":
                self._send(200, "text/html; charset=utf-8", REVIEW_HTML.encode("utf-8"))
                return
            if route == "/api/passages":
                raw = json.loads(path.read_bytes())
                pilot = load_pilot(path)
                aligned = parallel_turns(pilot)
                # Use the loaded status, since an edit after approval cancels it.
                enriched = [{**row, "reviewStatus": loaded.review_status, "source": corpus[row["passageId"]],
                             "parallel": aligned.get(row["passageId"])}
                            for row, loaded in zip(raw["passages"], pilot.passages)]
                included = {r["passageId"] for r in enriched}
                remaining = [{"passageId": pid, "source": src, "reviewStatus": "source only"}
                             for pid, src in corpus.items() if pid not in included]
                payload = {"summary": review_summary(path), "passages": enriched, "sourceOnly": remaining}
                self._send(200, "application/json; charset=utf-8", json.dumps(payload, ensure_ascii=False).encode("utf-8"))
                return
            self._send(404, "application/json; charset=utf-8", b'{"error":"not_found"}')

        def do_POST(self):
            if self._refuse_other_sites():
                return
            route = urlparse(self.path).path
            if route != "/api/decide":
                self._send(404, "application/json; charset=utf-8", b'{"error":"not_found"}')
                return
            length = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(length))
                updated = apply_decision(
                    passage_id=body["passageId"],
                    decision=body["decision"],
                    reviewer=body.get("reviewer"),
                    note=body.get("note"),
                    path=path,
                )
            except (KeyError, ValueError, json.JSONDecodeError) as exc:
                self._send(400, "application/json; charset=utf-8", json.dumps({"error": str(exc)}).encode("utf-8"))
                return
            self._send(200, "application/json; charset=utf-8", json.dumps(updated, ensure_ascii=False).encode("utf-8"))

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description="Review Phase 9A passage annotations against source text.")
    parser.add_argument("--path", type=Path, default=PILOT, help="Path to annotations JSON.")
    parser.add_argument("--status", action="store_true", help="Show review counts and contextual, reported or anonymous turns.")
    parser.add_argument("--show", metavar="PASSAGE_ID", help="Print side-by-side original, Legge translation, and turns.")
    parser.add_argument("--decide", metavar="PASSAGE_ID", help="Record an editorial decision for one passage.")
    parser.add_argument("--decision", choices=("draft", "approved", "needs_revision"))
    parser.add_argument("--reviewer", help="Reviewer name (required for approved).")
    parser.add_argument("--note", help="Optional editorial review note.")
    parser.add_argument("--serve", action="store_true", help="Start the local loopback HTML review UI.")
    parser.add_argument("--port", type=int, default=8765, help="Loopback port for --serve (default 8765).")
    args = parser.parse_args()

    if args.serve:
        server = make_review_server(args.path, port=args.port)
        print(f"Annotation review UI running at http://127.0.0.1:{args.port}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return

    if args.decide:
        if not args.decision:
            raise SystemExit("--decide requires --decision")
        updated = apply_decision(args.decide, args.decision, reviewer=args.reviewer, note=args.note, path=args.path)
        print(json.dumps({"passageId": updated["passageId"], "reviewStatus": updated["reviewStatus"],
                          "reviewedBy": updated.get("reviewedBy"), "reviewedAt": updated.get("reviewedAt")},
                         ensure_ascii=False))
        return

    if args.show:
        print(format_passage_view(args.show, args.path))
        return

    print(json.dumps(review_summary(args.path), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
