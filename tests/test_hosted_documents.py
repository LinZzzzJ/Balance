import importlib.util
from pathlib import Path


def test_all_64_prompts_are_reproducible_and_catalogued():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "prompt_generator", root / "scripts/generate_exercise_prompts.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    text, entries = module.build()
    assert (root / "docs/exercise_asset_prompts.md").read_text(encoding="utf-8") == text
    assert len(entries) == 64
    assert len({x["id"] for x in entries}) == 64
    from fittrack.exercise_catalog import BY_ID

    assert set(BY_ID) == {x["id"] for x in entries}
    assert text.count("**完整视频提示词，可直接复制：**") == 64
    assert all(x["id"] in text and x["action"] in text for x in entries)


def test_missing_assets_are_reported_instead_of_faked(tmp_path):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "asset_checker", root / "scripts/media/check_exercise_media.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.check(root / "web/public/exercise-media")
    assert result["checked"] == 0
    assert result["required"] == 64
    assert result["complete"] is False
