from app.eval.runner import cache_key


def test_cache_key_changes_with_prompt_version() -> None:
    a = cache_key(model="m", prompt_version="v1", messages=[{"role": "user", "content": "hi"}], thinking="enabled")
    b = cache_key(model="m", prompt_version="v2", messages=[{"role": "user", "content": "hi"}], thinking="enabled")
    assert a != b


def test_cache_key_changes_with_thinking() -> None:
    a = cache_key(model="m", prompt_version="v1", messages=[], thinking="enabled")
    b = cache_key(model="m", prompt_version="v1", messages=[], thinking="disabled")
    assert a != b
