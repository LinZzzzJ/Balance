"""Validate operator-provided media directories; never fetch or execute assets."""

import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image


def check(root, complete=False):
    from fittrack.exercise_catalog import BY_ID

    root = root.resolve()
    if not root.is_dir():
        raise ValueError("素材目录不存在")
    from fittrack.paths import reject_links

    reject_links(root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != "fittrack-exercise-assets" or manifest.get("version") != 1:
        raise ValueError("素材清单版本无效")
    seen = set()
    for row in manifest["exercises"]:
        ident = row["id"]
        if ident not in BY_ID or ident in seen:
            raise ValueError("动作ID未知或重复")
        seen.add(ident)
        if complete and row.get("reviewed") is not True:
            raise ValueError(f"{ident}尚未通过人工动作与来源复核")
        for kind in ["animated", "still"]:
            if row[kind] != f"{kind}/{ident}.webp":
                raise ValueError("素材路径不符合白名单")
            path = root / row[kind]
            limit = 2 * 1024 * 1024 if kind == "animated" else 400 * 1024
            if path.stat().st_size > limit:
                raise ValueError(f"{ident}素材过大")
            if hashlib.sha256(path.read_bytes()).hexdigest() != row[kind + "_sha256"]:
                raise ValueError(f"{ident}素材哈希错误")
            with Image.open(path) as image:
                if (
                    image.format != "WEBP"
                    or image.size != (512, 512)
                    or "A" not in image.getbands()
                ):
                    raise ValueError(f"{ident}需要512px透明WebP")
                if image.convert("RGBA").getchannel("A").getextrema()[0] == 255:
                    raise ValueError(f"{ident}没有实际透明像素")
                if kind == "animated":
                    if image.n_frames < 2 or image.n_frames != row["frames"]:
                        raise ValueError(f"{ident}帧数无效")
                    duration = 0
                    for frame in range(image.n_frames):
                        image.seek(frame)
                        image.load()
                        duration += image.info.get("duration", 0)
                    if not 5900 <= duration <= 6100 or duration != row["duration_ms"]:
                        raise ValueError(f"{ident}动画不是6秒循环")
                elif getattr(image, "n_frames", 1) != 1:
                    raise ValueError(f"{ident}静态图不能含动画")
    if complete and seen != set(BY_ID):
        raise ValueError("正式素材包未覆盖64个动作")
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() not in {".json", ".webp", ".md", ".webm"}:
            raise ValueError("素材目录包含未允许文件")
    return {
        "checked": len(seen),
        "required": len(BY_ID),
        "complete": seen == set(BY_ID),
        "motion_quality": "requires-human-review",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "directory", type=Path, nargs="?", default=Path("web/public/exercise-media")
    )
    parser.add_argument("--complete", action="store_true")
    args = parser.parse_args()
    print(json.dumps(check(args.directory, args.complete), ensure_ascii=False))


if __name__ == "__main__":
    main()
