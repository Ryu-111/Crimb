#!/usr/bin/env python3
"""Crimb Arch: one video -> wall mesh + form advice.

Usage:
    scripts/arch/analyze.py <video> <height_cm> <output_dir>

Writes <output_dir>/result.json:
    {"wall": {"vertices": [[x,y,z],...], "triangles": [[a,b,c],...]},
     "advice": [{"title": ..., "observation": ..., "startSec": <number>}, ...]}

The wall mesh comes from the experiment's wall_build.py (DA3METRIC-LARGE depth +
fitted facets). Advice comes from estimated pose/contact events. Height is
recorded with the diagnosis for later body-scale calibration.

Environment:
    CRIMB_ARCH_EXP   local experiment directory
    CRIMB_ARCH_PY    Python with cv2/onnxruntime/mediapipe/torch (default: <EXP>/.venv/bin/python)
    CRIMB_ARCH_YOLO  yolo11n-pose.onnx (default: <repo>/public/models/yolo11n-pose.onnx)
"""
import hashlib
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path

import cv2
import wallmesh


def stage(name):
    print(f"== {name}", flush=True)


def main(argv):
    if len(argv) != 4:
        sys.exit(__doc__)
    video = Path(argv[1]).expanduser().resolve()
    try:
        height_cm = float(argv[2])
    except ValueError:
        sys.exit("height_cm は数値で指定してください")
    if not 50 <= height_cm <= 250:
        sys.exit("身長を50〜250 cmで指定してください")
    out = Path(argv[3]).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    experiment = os.environ.get("CRIMB_ARCH_EXP")
    if not experiment:
        sys.exit("CRIMB_ARCH_EXP に Arch 実験ディレクトリを指定してください")
    exp = Path(experiment).expanduser().resolve()
    py = Path(os.environ.get("CRIMB_ARCH_PY", sys.executable))
    yolo = Path(os.environ.get("CRIMB_ARCH_YOLO", exp.parents[3] / "public/models/yolo11n-pose.onnx"))
    task = exp / "full.task"
    if not video.exists():
        sys.exit(f"動画がありません: {video}")
    if not (exp / "wall_build.py").exists():
        sys.exit(f"実験ディレクトリが見つかりません: {exp}")

    with video.open("rb") as stream:
        (out / "video.sha256").write_text(hashlib.file_digest(stream, "sha256").hexdigest())
    wall_dir = out / "wall"
    stage("wall")
    wall_runner = Path(__file__).with_name("wallrun.py").resolve()
    rc = subprocess.run([str(py), str(wall_runner), str(video), str(wall_dir)], cwd=str(exp)).returncode
    if rc != 0 or not (wall_dir / "geometry.json").exists():
        stage("failed wall")
        sys.exit("壁の再構築に失敗しました（wall_build のログ参照）")

    advice = []
    try:
        stage("pose")
        import pose

        fps = pose.configure_sampling(video)
        print(f"pose sampling: {fps:.3f} fps (stride {pose.STRIDE})", flush=True)
        tracks = pose.track(video, yolo)
        lm = pose.landmarks(video, tracks, task)
        pose.save_track(video, lm, fps, out / "bones.json")
        H = pose.register(video, tracks, wall_dir)
        uv = pose.to_pano(lm, H)
        pose.save_wall_bones(wall_dir, uv, lm[:, :, 2], fps, out / "wall-bones.json", lm[:, :, 3:6], height_cm)
        if abs(fps - pose.TARGET_FPS) > 0.5:
            raise ValueError("解析用の15fpsに近い間隔で抽出できないため、助言を保留します")
        pano = cv2.imread(str(wall_dir / "pano.jpg"))
        on, ids, positions = pose.contact(pano, uv, lm, wall_dir)
        pose.save_contacts(out / "wall-bones.json", wall_dir, H, on, positions)
        diag = pose.diagnose(uv, lm, on, ids, fps)
        diag["height_cm"] = height_cm
        stage("advice")
        advice = pose.build_advice(diag)
        (out / "diagnosis.json").write_text(json.dumps(diag, ensure_ascii=False, indent=1))
    except (Exception, SystemExit):
        stage("pose unavailable")
        traceback.print_exc()

    stage("mesh")
    try:
        wall = wallmesh.build(wall_dir)
    except SystemExit as e:
        stage("failed mesh")
        sys.exit(str(e))

    try:
        textured = wallmesh.texture(wall_dir, wall["box"], out / "texture.jpg")
    except Exception:  # the plain grey mesh is still usable
        traceback.print_exc()
        textured = False
    result = {
        "wall": {"vertices": wall["vertices"], "triangles": wall["triangles"],
                 **({"uv": wall["uv"], "texture": "texture.jpg"} if textured else {})},
        "advice": advice,
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    print(f"== done wall {len(wall['vertices'])} verts {len(wall['triangles'])} tris advice {len(advice)}", flush=True)


if __name__ == "__main__":
    main(sys.argv)
