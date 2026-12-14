"""Makes rich AI artwork for the channel profile picture and banner (pushed to the 'brand-art' branch)."""
import os

import yaml

from storybot import images

cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
os.makedirs("brand_art", exist_ok=True)
STYLE = ("glossy 3D animated movie still, Pixar-like, warm cinematic lighting, rich colours, high detail, "
         "family friendly, everyone fully and modestly clothed, no text, no letters, no words, no logo, no watermark")
JOBS = {
    "banner_1": (1344, 768, "Wide panoramic scene: a kind elderly South Asian grandmother in a modest shawl tells a story to "
                 "five excited village children sitting on a charpai under a huge banyan tree at dusk, glowing clay diya "
                 "lamps and hanging lanterns, fireflies, mud-brick village houses, golden sunset sky. The group sits on the "
                 "LEFT third of the picture; the middle and right of the sky are calm and empty for a title. " + STYLE),
    "banner_2": (1344, 768, "Wide panoramic magical night scene of a Pakistani village chaupal: an old wise grandfather with a white "
                 "beard and turban holds an open glowing storybook, golden light and tiny sparkles rise from the pages, "
                 "children listen in wonder, lanterns, crescent moon, starry deep blue sky. Characters on the RIGHT third, "
                 "the centre and left sky calm and empty for a title. " + STYLE),
    "dp_1": (1024, 1024, "Centred icon-like close-up: a glowing clay diya lamp resting on an open old storybook, warm golden "
             "light and magical sparkles rising from the pages, deep maroon and gold background, simple bold composition "
             "that reads well as a small round profile picture. " + STYLE),
    "dp_2": (1024, 1024, "Centred close-up portrait of a kind smiling elderly South Asian grandmother storyteller in a modest "
             "shawl, holding a glowing diya lamp near her face, warm golden light, deep maroon background, simple bold "
             "composition that reads well as a small round profile picture. " + STYLE),
}
for name, (w, h, prompt) in JOBS.items():
    images.W, images.H = w, h
    for label, fn in (("Cloudflare", images.cf_klein), ("Pollinations", images.pollinations)):
        try:
            data = fn(prompt, [], cfg)
            open(f"brand_art/{name}.png" if data[:4] == b"\x89PNG" else f"brand_art/{name}.jpg", "wb").write(data)
            print(name, "OK via", label)
            break
        except Exception as e:  # noqa: BLE001
            print(name, label, "failed:", str(e)[:150])
