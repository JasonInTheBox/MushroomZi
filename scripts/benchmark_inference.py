"""Compare installed local Ollama models over a loopback SSH tunnel."""
import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path
from statistics import median

from search_analects import BOOKS_DIR, build_records


FIXTURE = Path(__file__).resolve().parents[1] / "evaluations" / "inference.json"
OPEN_FIXTURE = FIXTURE.with_name("open-inference.json")
OPTIONS = dict(temperature=0, seed=42, num_ctx=4096, num_predict=192)
CLIENT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
INSTRUCTIONS = """Use only the two supplied excerpts from the Analects.
Return a JSON object with four string fields:
answer: A, B, C, or unknown if the excerpts do not establish any option.
citation: the single supporting excerpt number exactly as given, without brackets.
quote: copy the relevant complete clause verbatim, preserving characters and punctuation.
explanation: one short sentence in the language of the question, explaining your choice.
For unknown use empty strings for citation and quote. Never guess."""
OPEN_INSTRUCTIONS = """Use only the two supplied Analects excerpts. Return a JSON object with four string fields:
answer: supported if the excerpts answer the question, otherwise unknown.
explanation: answer in one or two sentences in {language}. For unknown, explain what is missing.
Attribute claims to the correct speaker. Label any modern example as your own application.
citation: the single supporting excerpt number exactly as given, without brackets.
quote: a complete supporting clause copied verbatim with original characters and punctuation.
For unknown use empty strings for citation and quote. Never invent facts or sources."""


def load_cases(path=FIXTURE, *, reverse=False):
    originals = {}
    for record in build_records(BOOKS_DIR, publishable_only=True):
        if record.field == "classical_chinese_original":
            _, book, passage = record.passage_id.split(".")
            originals[f"{int(book)}.{int(passage)}"] = record.text
    cases = json.loads(path.read_text(encoding="utf-8"))
    for case in cases:
        sources = reversed(case["sources"]) if reverse else case["sources"]
        case["texts"] = {key: originals[key] for key in sources}
    return cases


def prompt(case, mode=None):
    instructions = INSTRUCTIONS
    if mode:
        language = "the language of the question"
        if mode == "explicit":
            language = {"en": "English", "zh": "modern Chinese"}[case["language"]]
        instructions = OPEN_INSTRUCTIONS.format(language=language)
    texts = "\n".join(f"[{key}] {text}" for key, text in case["texts"].items())
    return f"{instructions}\n{texts}\n{case['question']}"


def evaluate(case, response):
    try:
        data = json.loads(response)
    except json.JSONDecodeError:
        data = None
    fields = {"answer", "citation", "quote", "explanation"}
    valid = (isinstance(data, dict) and set(data) == fields
             and all(isinstance(v, str) for v in data.values()) and bool(data["explanation"].strip()))
    if not valid:
        data = {}
    answer = data.get("answer") == case["answer"]
    citation = data.get("citation") == case.get("citation", "")
    if case["answer"] == "unknown":
        quote = data.get("quote") == ""
    else:
        text = case["texts"][case["citation"]]
        quote = case["support"] in data.get("quote", "") and data["quote"] in text
    return dict(valid=valid, answer=answer, citation=citation, quote=quote,
                passed=valid and answer and citation and quote)


def api(port, path, body=None):
    payload = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/{path}", data=payload,
                                     headers={"Content-Type": "application/json"})
    return CLIENT.open(request, timeout=240)


def read_stream(lines, start):
    parts, first = [], None
    for line in lines:
        event = json.loads(line)
        if event.get("error"):
            raise RuntimeError(event["error"])
        if event.get("response"):
            if first is None:
                first = time.perf_counter() - start
            parts.append(event["response"])
        if event.get("done"):
            if event.get("done_reason") not in ("stop", "length") or not parts:
                raise RuntimeError(f"Incomplete response: {event.get('done_reason')}")
            return dict(response="".join(parts), truncated=event["done_reason"] == "length",
                        first_s=first, total_s=time.perf_counter() - start,
                        tokens=event["eval_count"], tokens_s=event["eval_count"] * 1e9 / event["eval_duration"],
                        load_s=event["load_duration"] / 1e9)
    raise RuntimeError("Incomplete stream")


def benchmark(model, port, cases, mode=None):
    def active():
        with api(port, "ps") as stream:
            return json.load(stream)["models"]

    def generate(text):
        body = dict(model=model, prompt=text, format="json", options=OPTIONS, stream=True, keep_alive="5m")
        if model.startswith("qwen3:"):
            body["think"] = False
        start = time.perf_counter()
        with api(port, "generate", body) as stream:
            return read_stream(stream, start)

    expected_digest = model_info_digest(port, model)
    if active():
        raise RuntimeError("Start with all models unloaded for an isolated run")
    try:
        cold = generate('Return only this JSON object: {"ready":true}')
        loaded, = active()
        if loaded["digest"] != expected_digest:
            raise RuntimeError("Unexpected loaded model")
        rows = []
        for case in cases:
            print(model, case["id"], file=sys.stderr, flush=True)
            result = generate(prompt(case, mode))
            checks = evaluate(case, "" if result["truncated"] else result["response"])
            rows.append(dict(id=case["id"], language=case["language"], **result, **checks))
        return dict(model=loaded, cold=cold, rows=rows,
                    passed=sum(row["passed"] for row in rows),
                    medians={k: median(row[k] for row in rows) for k in ("first_s", "total_s", "tokens_s")})
    finally:
        with api(port, "generate", dict(model=model, keep_alive=0)) as stream:
            json.load(stream)
        for _ in range(30):
            if not active():
                break
            time.sleep(1)
        else:
            raise RuntimeError("Model did not unload")


def model_info_digest(port, name):
    with api(port, "tags") as stream:
        for item in json.load(stream)["models"]:
            if item["name"] == name:
                return item["digest"]
    raise ValueError(f"Local model missing: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=["qwen3:8b", "llama3.1:8b", "gemma2:9b-instruct-q4_K_M"])
    parser.add_argument("--port", type=int, default=21434)
    parser.add_argument("--open-ended", choices=["implicit", "explicit"],
                        help="ask free-response questions with inferred or named output language")
    parser.add_argument("--reverse-evidence", action="store_true", help="swap the two displayed excerpts")
    args = parser.parse_args()
    cases = load_cases(OPEN_FIXTURE if args.open_ended else FIXTURE, reverse=args.reverse_evidence)
    with api(args.port, "version") as stream:
        version = json.load(stream)["version"]
    instructions = OPEN_INSTRUCTIONS if args.open_ended else INSTRUCTIONS
    fingerprint = hashlib.sha256(json.dumps([instructions, cases], sort_keys=True).encode()).hexdigest()
    report = benchmark(args.model, args.port, cases, args.open_ended)
    print(json.dumps(dict(ollama=version, fixture_sha256=fingerprint, options=OPTIONS,
                          open_ended=args.open_ended, reverse_evidence=args.reverse_evidence, **report), indent=2))


if __name__ == "__main__":
    main()
