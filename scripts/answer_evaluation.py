"""Score an answer against the labeled passage and required supporting words."""


def target_passage(case):
    if case.get("citation"):
        return "analects." + ".".join(part.zfill(2) for part in case["citation"].split("."))


def answer_matches(case, result):
    if not case.get("citation"):
        return result["status"] == "insufficient_evidence"
    target = target_passage(case)
    return (result["status"] == "answered" and result.get("passageId") == target
            and case["support"] in result.get("quote", ""))
