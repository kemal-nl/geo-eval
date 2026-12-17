from geo_eval.rules import any_item_matches, classify, matches, validate_classifier, validate_rule


def test_matches_all_any_none():
    assert matches({"all": ["449", "469"]}, "449 TL ve 469 TL")
    assert not matches({"all": ["449", "469"]}, "449 TL")
    assert matches({"any": ["a", "b"]}, "xb")
    assert not matches({"any": ["a"], "none": ["x"]}, "ax")
    assert matches({"all": ["SMS"]}, "sms")  # case-insensitive


def test_classify_first_match_wins_and_default():
    c = {"clauses": [{"label": "error", "all": ["449", "469"]}, {"label": "check", "any": ["449|469"]}],
         "default": "ok"}
    assert classify(c, "449 ... 469") == "error"
    assert classify(c, "469") == "check"
    assert classify(c, "nothing") == "ok"


def test_any_item_matches():
    assert any_item_matches({"all": ["a", "b"]}, ["a", "ab", "b"]) == ["ab"]


def test_validation_reports_problems():
    assert validate_rule({"all": ["("]}, "r")  # bad regex
    assert validate_rule({}, "r")  # empty rule
    assert validate_rule({"alll": ["x"]}, "r")  # typo
    assert validate_classifier({"clauses": [{"label": "bad", "any": ["x"]}]}, "c")
    assert validate_classifier({"clauses": [{"label": "error", "any": ["x"]}], "default": "ok"}, "c") == []
