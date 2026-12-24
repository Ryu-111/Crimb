"""Per-frame focal length from Depth Anything 3 (DA3-SMALL, Apache-2.0, multi-view).

Run with the Arch experiment directory as the working directory (it holds
da3/src and DA3-SMALL/model.safetensors). Works for a fixed, panning or walking
camera, and for zoom, because the network predicts intrinsics for every view.

Usage: python da3cal.py <video> <out.json> [frames]
"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
sys.path.insert(0, "da3/src")
import cv2  # noqa: E402
import numpy as np  # noqa: E402

FRAME = (900, 1600)          # the portrait size wall_build works in


def sample(path, count):
    cap = cv2.VideoCapture(str(path))
    try:
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        ids = np.linspace(0, n - 1, min(count, n), dtype=int)
        frames = []
        for i in ids:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
            ok, frame = cap.read()
            if not ok:
                raise ValueError(f"decode failed: {i}")
            size = FRAME if frame.shape[0] >= frame.shape[1] else FRAME[::-1]
            frames.append(cv2.cvtColor(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB))
        return frames, ids
    finally:
        cap.release()


def focal_lengths(frames):
    import torch
    from safetensors.torch import load_file
    from depth_anything_3.cfg import create_object, load_config
    from depth_anything_3.registry import MODEL_REGISTRY
    from depth_anything_3.utils.io.input_processor import InputProcessor

    images, _, _ = InputProcessor()(frames, process_res=280)
    model = create_object(load_config(MODEL_REGISTRY["da3-small"]))
    weights = load_file("DA3-SMALL/model.safetensors")
    for i in range(1, 4):  # DualDPT shares this LayerNorm; safetensors stores it once
        for param in ("weight", "bias"):
            prefix = "model.head.scratch.output_conv2_aux"
            weights[f"{prefix}.{i}.2.{param}"] = weights[f"{prefix}.0.2.{param}"]
    model.load_state_dict({k.removeprefix("model."): v for k, v in weights.items()})
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    model.eval().to(device)
    with torch.inference_mode():
        result = model(images[None].to(device))
    K = result["intrinsics"][0].cpu().numpy()
    h, w = images.shape[-2:]
    H, W = frames[0].shape[:2]
    # processed images keep the aspect ratio; scale focal lengths back to the frame size
    fx = K[:, 0, 0] * W / w
    fy = K[:, 1, 1] * H / h
    return np.sqrt(fx * fy)


def main():
    video, out = Path(sys.argv[1]), Path(sys.argv[2])
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 24
    frames, ids = sample(video, count)
    f = focal_lengths(frames)
    if not np.isfinite(f).all() or (f <= 0).any():
        raise SystemExit("DA3 returned invalid intrinsics")
    out.write_text(json.dumps({"ids": ids.tolist(), "f": [round(float(v), 1) for v in f],
                               "frame": list(frames[0].shape[1::-1])}))
    print(f"da3cal median f {np.median(f):.0f} px (min {f.min():.0f}, max {f.max():.0f})", flush=True)


if __name__ == "__main__":
    main()
