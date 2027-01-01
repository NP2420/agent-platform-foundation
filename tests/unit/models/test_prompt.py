from agent_platform.models.prompt import PROMPT_VERSION, SEARCH_VERSION


def test_the_prompt_changes_only_on_purpose() -> None:
    # Any change to the wording, the layout, or the reply format lands here. Update it in the
    # same PR as a new baseline run, because older runs no longer compare.
    assert PROMPT_VERSION == "7f131b18a5eb"
    assert SEARCH_VERSION == "df88585a320f"
