"""Trains the treasure detector on a Colab GPU. `s960` is the model in models/treasure.xml (exported to OpenVINO, FP16).

Needs `pip install ultralytics` and /content/treasure_train.zip with images/train and labels/train in the Ultralytics pose
format: classes treasure, spark, beam; a beam has two keypoints (top, foot). Run: python train_treasure.py [output folder]
"""
import os, sys, shutil, zipfile
from ultralytics import YOLO, settings
import torch

settings.update({"sync": False})
assert torch.cuda.is_available(), "No GPU: Runtime > Change runtime type > T4 / L4 / A100"
HERE = "/content"
OUT = sys.argv[1] if len(sys.argv) > 1 else HERE + "/runs"      # a Drive folder survives a disconnect
if not os.path.isdir(HERE + "/treasure"):
    zipfile.ZipFile(HERE + "/treasure_train.zip").extractall(HERE + "/treasure")
with open(HERE + "/treasure/data.yaml", "w") as h:
    # The held-out bases are not in the zip; scoring happens at home. val only has to exist.
    h.write("path: /content/treasure\ntrain: images/train\nval: images/train\n"
            "kpt_shape: [2, 3]\nflip_idx: [0, 1]\nnames: {0: treasure, 1: spark, 2: beam}\n")
gb = torch.cuda.get_device_properties(0).total_memory / 2**30
print(torch.cuda.get_device_name(0), f"{gb:.0f} GB", flush=True)

EPOCHS = 100
for name, model, size, batch in (("n960", "yolo26n-pose.pt", 960, 16), ("s960", "yolo26s-pose.pt", 960, 16),
                                 ("s1280", "yolo26s-pose.pt", 1280, 8)):
    done, last = f"{OUT}/{name}.pt", f"{OUT}/{name}/weights/last.pt"
    if os.path.exists(done):
        print("already trained", name, flush=True)
        continue
    if os.path.exists(last):
        YOLO(last).train(resume=True)
    else:
        YOLO(model).train(
            data=HERE + "/treasure/data.yaml", epochs=EPOCHS, imgsz=size, batch=batch * (2 if gb > 20 else 1),
            device=0, workers=min(os.cpu_count(), 8), val=False, project=OUT, name=name, exist_ok=True,
            hsv_h=0.03, hsv_s=0.6, hsv_v=0.5, scale=0.4, translate=0.1, degrees=0, fliplr=0.5,
            mosaic=0.7, close_mosaic=15, plots=False, seed=0, cache="ram")
    shutil.copy(last, done)
    print("DONE", name, flush=True)
print("ALL DONE", flush=True)
