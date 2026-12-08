"""Build test images in memory so the suite has no fixture dependencies."""

import gzip
import importlib
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
import zlib

from PIL import Image, PngImagePlugin, features


ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("metalens_test", ROOT / "__init__.py")
PACKAGE = module_from_spec(SPEC)
sys.modules[SPEC.name] = PACKAGE
SPEC.loader.exec_module(PACKAGE)
inspect_image_bytes = importlib.import_module("metalens_test.py.parser").inspect_image_bytes
inventory = importlib.import_module("metalens_test.py.inventory")


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def png(**metadata):
    description = PngImagePlugin.PngInfo()
    for key, value in metadata.items():
        description.add_text(key, value if isinstance(value, str) else json.dumps(value))
    with BytesIO() as stream:
        Image.new("RGB", (24, 16)).save(stream, format="PNG", pnginfo=description)
        return stream.getvalue()


def stealth_png(payload, signature, row_major=False):
    channels = (3,) if signature.startswith(b"stealth_png") else (0, 1, 2)
    payload = json.dumps(payload).encode()
    if signature.endswith(b"comp"):
        payload = gzip.compress(payload)
    data = signature + struct.pack(">I", len(payload) * 8) + payload
    width, height = 96, 80
    image = Image.new("RGBA" if channels == (3,) else "RGB", (width, height), (0, 0, 0, 254) if channels == (3,) else 0)
    pixels = image.load()
    for index in range(len(data) * 8):
        pixel_index, channel_index = divmod(index, len(channels))
        if row_major:
            y, x = divmod(pixel_index, width)
        else:
            x, y = divmod(pixel_index, height)
        values = list(pixels[x, y])
        values[channels[channel_index]] |= (data[index // 8] >> (7 - index % 8)) & 1
        pixels[x, y] = tuple(values)
    with BytesIO() as stream:
        image.save(stream, format="PNG")
        return stream.getvalue()


A1111 = (
    "a lake, soft light\nsecond line\nNegative prompt: overexposed\n"
    'Steps: 28, Sampler: DPM++ 2M, Schedule type: Karras, CFG scale: 7, Seed: 42, '
    'Size: 768x512, Model: sample, Model hash: abc123, Lora hashes: "first: a, second: b"'
)


class ComfyParserTests(unittest.TestCase):
    def test_native_workflow_prompt_models_and_loras(self):
        prompt = {
            "1": node("UNETLoader", unet_name="sample.gguf", weight_dtype="default"),
            "2": node("LoraLoaderModelOnly", model=["1", 0], lora_name="style.safetensors", strength_model=0.6),
            "3": node("Lora Loader (LoraManager)", model=["2", 0], loras={"__value__": [
                {"name": "detail", "strength": 0.5, "active": True},
                {"name": "disabled", "strength": 0.4, "clipStrength": 0.2, "active": False},
            ]}, text="<lora:detail:0.5:0.8> <lora:extra:0.9>"),
            "4": node("Lora Stacker (LoraManager)", loras=[
                {"name": "light", "strength": 0.2, "clipStrength": 0.0, "active": True},
            ]),
            "5": node("WeiLinPromptUIWithoutLora", positive="a clean lake", negative="fog", temp_str="unused",
                      token_list=["widget cache"], __lm_autocomplete_meta_text="cache", **{"提示词模板": "noise"}),
            "6": node("TriggerWord Toggle (LoraManager)", toggle_trigger_words={"__value__": [
                {"text": "soft light", "active": True}, {"text": "unwanted", "active": False},
            ]}),
            "7": node("StringConcatenate", string_a=["5", 0], string_b=["6", 0], delimiter=", "),
            "8": node("CLIPTextEncode", text=["7", 0]),
            "9": node("CLIPTextEncode", text=["5", 1]),
            "10": node("ConditioningZeroOut", conditioning=["9", 0]),
            "11": node("KSampler", positive=["8", 0], negative=["10", 0]),
            "12": node("Power Lora Loader (rgthree)", lora_1={"on": True, "lora": "soft.safetensors", "strength": 0.7},
                       lora_2={"on": False, "lora": "sharp.safetensors", "strength": 0.4}),
            "13": node("DualCLIPLoader", clip_name1="clip-a.bin", clip_name2="clip-b.pt", type="flux"),
        }
        workflow = {
            "nodes": [
                {"id": 5, "type": "WeiLinPromptUIWithoutLora", "pos": [30, 40], "size": {"0": 220, "1": 120},
                 "widgets_values": ["a clean lake", {"temp_str": "remove"}, "[" + "0," * 3000 + "0]"]},
                {"id": 7, "type": "StringConcatenate", "pos": [300, 40]},
            ],
            "links": [[1, 5, 0, 7, 0, "STRING"]],
            "groups": [{"title": "Prompt", "bounding": [0, 0, 520, 200]}],
        }
        result = inspect_image_bytes(png(prompt=prompt, workflow=workflow), "synthetic.png")
        self.assertEqual(result["engine"], "comfyui")
        self.assertEqual(result["models"][0]["extra"]["weight_dtype"], "default")
        self.assertEqual([model["name"] for model in result["models"] if model["category"] == "clip"], ["clip-a.bin", "clip-b.pt"])
        loras = {item["name"]: item for item in result["loras"]}
        self.assertEqual(loras["style.safetensors"]["strength_clip"], 0.6)
        self.assertEqual(loras["detail"]["strength_clip"], 0.8)
        self.assertEqual(loras["light"]["strength_clip"], 0)
        self.assertFalse(loras["disabled"]["active"])
        self.assertFalse(loras["sharp.safetensors"]["active"])
        self.assertIn("<lora:style:0.6>", result["lora_manager_syntax"])
        self.assertIn("<lora:detail:0.5:0.8>", result["lora_manager_syntax"])
        self.assertIn("<lora:extra:0.9>", result["lora_manager_syntax"])
        self.assertNotIn("disabled", result["lora_manager_syntax"])
        self.assertEqual(result["trigger_words"], ["soft light"])
        self.assertEqual(result["positive"], "a clean lake, soft light")
        self.assertEqual(result["negative"], "fog")
        self.assertTrue(result["negative_zeroed"])
        self.assertNotIn("temp_str", json.dumps(result["raw"]))
        self.assertNotIn("提示词模板", json.dumps(result["raw"], ensure_ascii=False))
        self.assertEqual(result["graph"]["source"], "workflow")
        self.assertEqual(result["graph"]["nodes"][0]["widgets_values"], ["a clean lake", {}, "…"])
        self.assertEqual(result["graph"]["links"][0]["target"], "7")
        self.assertEqual(json.loads(result["workflow_json"]), workflow)

    def test_prompt_only_multistage_topology(self):
        prompt = {
            "22": node("SeedVR2PostProcessing", image=["21", 0]),
            "12": node("KSampler", latent_image=["10", 0], steps=25, sampler_name="euler", seed=3),
            "10": node("EmptyFlux2LatentImage", width=768, height=1024),
            "13": node("ImageScaleBy", image=["12", 0], scale_by=1.5),
            "14": node("KSampler", latent_image=["13", 0], denoise=0.3),
            "18": node("FaceDetailer", image=["14", 0], cfg=5),
            "20": node("SeedVR2Preprocess", image=["18", 0]),
            "21": node("SeedVR2Conditioning", image=["20", 0]),
            "23": node("SeedVR2LoadDiTModel", model="dit.gguf"),
            "24": node("SeedVR2LoadVAEModel", model="codec.safetensors"),
        }
        result = inspect_image_bytes(png(prompt=prompt))
        self.assertEqual([stage["node_id"] for stage in result["pipeline"]], ["10", "12", "13", "14", "18", "20", "21", "22"])
        self.assertEqual([(stage["width"], stage["height"]) for stage in result["pipeline"]][:4],
                         [(768, 1024), (768, 1024), (1152, 1536), (1152, 1536)])
        self.assertEqual({item["category"] for item in result["models"]}, {"unet", "vae"})
        self.assertEqual(result["graph"]["source"], "prompt_auto")
        positions = {node["id"]: node["pos"] for node in result["graph"]["nodes"]}
        self.assertTrue(all(positions[edge["target"]][0] > positions[edge["source"]][0] for edge in result["graph"]["links"]))
        self.assertNotIn("workflow_json", result)

    def test_custom_sampler_and_prompt_cycle(self):
        prompt = {
            "1": node("PrimitiveStringMultiline", value="blue lake"),
            "2": node("ShowText|pysssss", text=["3", 0]),
            "3": node("StringConcatenate", string_a=["1", 0], string_b=["2", 0]),
            "4": node("CLIPTextEncode", text=["3", 0]),
            "5": node("CFGGuider", positive=["4", 0], cfg=5),
            "6": node("KSamplerSelect", sampler_name="euler"),
            "7": node("BasicScheduler", steps=18, scheduler="karras", denoise=.8),
            "8": node("RandomNoise", noise_seed=2**64 - 1),
            "9": node("SamplerCustomAdvanced", guider=["5", 0], sampler=["6", 0], sigmas=["7", 0], noise=["8", 0]),
        }
        result = inspect_image_bytes(png(prompt=prompt))
        self.assertEqual(result["positive"], "blue lake")
        stage, = result["pipeline"]
        self.assertEqual((stage["sampler"], stage["scheduler"], stage["steps"], stage["seed"]),
                         ("euler", "karras", 18, str(2**64 - 1)))

    def test_qwen_moss_lumina_prompt_ports(self):
        prompt = {
            "1": node("TextEncodeQwenImage21GH", prompt="neon skyline", negative_prompt="blurry fog"),
            "2": node("BasicGuider", conditioning=["1", 0]),
            "3": node("SamplerCustomAdvanced", guider=["2", 0]),
            "4": node("TextEncodeMOSSImageEdit", prompt="crimson scarf"),
            "5": node("KSampler", positive=["4", 0]),
            "6": node("CLIPTextEncodeLumina2", user_prompt="silver wolf", system_prompt="You are an assistant"),
            "7": node("KSampler", positive=["6", 0]),
        }
        qwen_res = inspect_image_bytes(png(prompt={k: prompt[k] for k in ("1", "2", "3")}))
        self.assertEqual(qwen_res["positive"], "neon skyline")
        qwen_cfg = inspect_image_bytes(png(prompt={
            "1": prompt["1"],
            "2": node("KSampler", positive=["1", 0], negative=["1", 1]),
        }))
        self.assertEqual((qwen_cfg["positive"], qwen_cfg["negative"]), ("neon skyline", "blurry fog"))
        moss_res = inspect_image_bytes(png(prompt={k: prompt[k] for k in ("4", "5")}))
        self.assertEqual(moss_res["positive"], "crimson scarf")
        lumina_res = inspect_image_bytes(png(prompt={k: prompt[k] for k in ("6", "7")}))
        self.assertEqual(lumina_res["positive"], "silver wolf")
        self.assertNotIn("assistant", lumina_res["positive"])

    def test_switch_cr_concat_reroute_and_custom_sampler(self):
        prompt = {
            "1": node("CR Prompt Text", prompt="starlit coast"),
            "2": node("ImpactWildcardProcessor", populated_text="golden dunes", wildcard_text="__dune__"),
            "3": node("CR Text Concatenate", text1=["1", 0], text2=["2", 0], separator=", "),
            "4": node("ComfySwitchNode", switch=False, on_false=["3", 0], on_true="unused branch"),
            "5": node("Reroute", **{"": ["4", 0]}),
            "6": node("CLIPTextEncode", text=["5", 0]),
            "7": node("ClownsharKSampler_Beta", positive=["6", 0], negative="lowres"),
        }
        result = inspect_image_bytes(png(prompt=prompt))
        self.assertEqual(result["positive"], "starlit coast, golden dunes")
        self.assertNotIn("__dune__", result["positive"])
        self.assertEqual(result["negative"], "lowres")

    def test_workflow_only_and_encoder_fallback(self):
        workflow_only = {
            "nodes": [
                {"id": 1, "type": "CLIPTextEncode", "widgets_values": ["moonlit harbor"], "mode": 0},
                {"id": 2, "type": "CLIPTextEncode", "widgets_values": ["muted text"], "mode": 2},
                {"id": 3, "type": "KSampler", "inputs": [{"name": "positive", "link": 1}]},
            ],
            "links": [[1, 1, 0, 3, 0, "CONDITIONING"]],
        }
        wf_res = inspect_image_bytes(png(workflow=workflow_only))
        self.assertEqual(wf_res["positive"], "moonlit harbor")

        multi_sampler = {
            "1": node("KSampler", positive=["2", 0]),
            "2": node("CLIPTextEncode", text=""),
            "3": node("CLIPTextEncode", text="dawn mist"),
            "4": node("KSampler", positive=["3", 0]),
        }
        ms_res = inspect_image_bytes(png(prompt=multi_sampler))
        self.assertEqual(ms_res["positive"], "dawn mist")

        encoder_only = {
            "1": node("CLIPTextEncode", text="bad hands"),
            "2": node("ConditioningZeroOut", conditioning=["1", 0]),
            "3": node("CLIPTextEncode", text="forest shrine"),
        }
        enc_res = inspect_image_bytes(png(prompt=encoder_only))
        self.assertEqual(enc_res["positive"], "forest shrine")
        self.assertTrue(enc_res["negative_zeroed"])

    def test_gguf_multiclip_weilin_wlr_and_custom_sampler_pipeline(self):
        prompt = {
            "1": node("UnetLoaderGGUF", unet_name="flux.Q4_K_M.gguf"),
            "2": node("DualCLIPLoaderGGUF", clip_name1="clip_l.gguf", clip_name2="t5.gguf"),
            "3": node("TripleCLIPLoader", clip_name1="a.pt", clip_name2="b.pt", clip_name3="c.pt"),
            "4": node("WeiLinPromptUI", positive="<wlr:styleA:0.5:0.8:1> <wlr:styleB:0.3:0.3:0> sunlit meadow"),
            "5": node("CLIPTextEncode", text=["4", 0]),
            "6": node("ClownsharKSampler_Beta", positive=["5", 0], steps=20, cfg=3.5, sampler_name="euler", seed=99),
        }
        result = inspect_image_bytes(png(prompt=prompt))
        names = [m["name"] for m in result["models"]]
        self.assertIn("flux.Q4_K_M.gguf", names)
        self.assertIn("clip_l.gguf", names)
        self.assertIn("t5.gguf", names)
        self.assertIn("c.pt", names)
        loras = {item["name"]: item for item in result["loras"]}
        self.assertTrue(loras["styleA"]["active"])
        self.assertEqual((loras["styleA"]["strength_model"], loras["styleA"]["strength_clip"]), (0.5, 0.8))
        self.assertFalse(loras["styleB"]["active"])
        self.assertEqual([s["type"] for s in result["pipeline"]], ["sampler"])
        self.assertEqual(result["pipeline"][0]["steps"], 20)

    def test_swarmui_standalone_parameters(self):
        swarm = {"sui_image_params": {
            "prompt": "crystal cavern", "negativeprompt": "blur", "steps": 24, "cfgscale": 4.5,
            "seed": 123, "sampler": "dpmpp_2m", "model": "swarm_model.safetensors", "width": 832, "height": 1216,
        }}
        result = inspect_image_bytes(png(parameters=swarm))
        self.assertEqual(result["engine"], "swarmui")
        self.assertEqual((result["positive"], result["negative"]), ("crystal cavern", "blur"))
        self.assertEqual(result["models"][0]["name"], "swarm_model.safetensors")
        self.assertEqual((result["pipeline"][0]["cfg"], result["pipeline"][0]["width"]), (4.5, 832))


class ImageParserTests(unittest.TestCase):
    def test_novelai_v5_caption_coordinates(self):
        comment = {
            "v4_prompt": {"caption": {"base_caption": "watercolor", "char_captions": [
                {"char_caption": "traveler", "centers": [{"x": 0.25, "y": 0.75}]},
            ]}},
            "v4_negative_prompt": {"caption": {"base_caption": "blur"}},
            "steps": 30, "scale": 5.5, "seed": 8, "sm": False, "cfg_rescale": 0.4,
        }
        result = inspect_image_bytes(png(Source="NovelAI Diffusion V5", Software="NovelAI", Comment=comment))
        self.assertEqual(result["engine_label"], "NovelAI V5")
        self.assertEqual((result["positive"], result["negative"]), ("watercolor", "blur"))
        self.assertEqual(result["novelai"]["characters"][0]["centers"], [{"x": .25, "y": .75}])
        self.assertEqual(result["params"]["cfg"], 5.5)
        self.assertIs(result["params"]["sm"], False)

    def test_stealth_alpha_gzip_and_rgb_row_major(self):
        comment = {"prompt": "a lantern", "uc": "blur", "steps": 9}
        for signature, major in ((b"stealth_pngcomp", False), (b"stealth_rgbinfo", True),
                                 (b"stealth_pnginfo", True), (b"stealth_rgbcomp", False)):
            with self.subTest(signature=signature):
                result = inspect_image_bytes(stealth_png({"Software": "NovelAI", "Comment": json.dumps(comment)},
                                                        signature, row_major=major))
                self.assertEqual(result["positive"], "a lantern")
                self.assertEqual(result["negative"], "blur")
                self.assertEqual(result["raw"]["stealth"]["signature"], signature.decode())
                self.assertEqual(result["raw"]["stealth"]["order"], "row" if major else "column")

    def test_png_chunk_types_exif_and_trailing_bytes(self):
        meta = PngImagePlugin.PngInfo()
        meta.add_itxt("parameters", A1111.replace("lake", "湖"), zip=True)
        meta.add_text("Software", "synthetic", zip=True)
        exif = Image.Exif()
        exif[270] = "Synthetic sample"
        with BytesIO() as stream:
            Image.new("RGBA", (10, 8)).save(stream, format="PNG", pnginfo=meta, exif=exif)
            result = inspect_image_bytes(stream.getvalue() + b"tail")
        self.assertIn("湖", result["positive"])
        self.assertEqual(result["image"]["trailing_bytes"], 4)
        self.assertEqual((result["image"]["bit_depth"], result["image"]["color_type"]), (8, 6))
        self.assertEqual(set(result["image"]["png_chunks"]), {"IHDR", "iTXt", "zTXt", "eXIf", "IEND"})
        self.assertEqual(result["raw"]["exif"]["ImageDescription"], "Synthetic sample")

    def test_a1111_parameters(self):
        result = inspect_image_bytes(png(parameters=A1111))
        self.assertEqual(result["engine"], "a1111")
        self.assertEqual(result["positive"], "a lake, soft light\nsecond line")
        self.assertEqual(result["negative"], "overexposed")
        self.assertEqual(result["params"]["Lora hashes"], "first: a, second: b")
        self.assertEqual(result["params"]["Schedule type"], "Karras")

    def test_jpeg_exif_user_comment_encodings_and_com(self):
        variants = (b"ASCII\0\0\0" + A1111.encode(), b"UNICODE\0" + A1111.encode("utf-16-be"),
                    b"UNICODE\0" + A1111.encode("utf-16-le"), A1111.replace("lake", "湖").encode())
        for comment in variants:
            with self.subTest(prefix=comment[:12]), BytesIO() as stream:
                exif = Image.Exif()
                exif[34665] = {37510: comment}
                Image.new("RGB", (10, 8)).save(stream, format="JPEG", exif=exif, comment=b"JPEG comment")
                result = inspect_image_bytes(stream.getvalue())
                self.assertEqual(result["engine"], "a1111")
                self.assertEqual(result["raw"]["exif"]["JPEG_COM"], ["JPEG comment"])
                self.assertIn("Steps: 28", result["raw"]["exif"]["UserComment"])
        with BytesIO() as stream:
            Image.new("RGB", (10, 8)).save(stream, format="JPEG", comment=A1111.encode())
            self.assertEqual(inspect_image_bytes(stream.getvalue())["engine"], "a1111")

    @unittest.skipUnless(features.check("webp"), "Pillow has no WebP codec")
    def test_webp_exif_and_xmp(self):
        prompt = {"1": node("EmptyLatentImage", width=512, height=512)}
        workflow = {"nodes": [{"id": 1, "type": "EmptyLatentImage"}], "links": []}
        exif = Image.Exif()
        exif[272] = "prompt:" + json.dumps(prompt)
        xmp = '<rdf xmlns:ml="urn:meta"><ml:workflow>' + json.dumps(workflow) + '</ml:workflow></rdf>'
        with BytesIO() as stream:
            Image.new("RGB", (12, 10)).save(stream, format="WEBP", exif=exif, xmp=xmp.encode())
            result = inspect_image_bytes(stream.getvalue())
        self.assertEqual(result["image"]["format"], "WEBP")
        self.assertEqual(result["graph"]["source"], "workflow")
        self.assertEqual(result["pipeline"][0]["width"], 512)

    def test_platform_reencoded_and_invalid_image(self):
        result = inspect_image_bytes(png(), "synthetic_720.png")
        self.assertEqual(result["engine"], "none")
        self.assertEqual(result["diagnostics"][0]["cause_code"], "platform_reencoded")
        self.assertIn("原图", result["diagnostics"][0]["zh-CN"])
        with BytesIO() as stream:
            Image.new("RGB", (10, 8)).save(stream, format="JPEG")
            result = inspect_image_bytes(stream.getvalue(), "0123456789abcdef0123456789abcdef.jpg")
            self.assertEqual(result["diagnostics"][0]["cause_code"], "platform_reencoded")
        with self.assertRaises(ValueError):
            inspect_image_bytes(b"invalid image")


class InventoryTests(unittest.TestCase):
    def test_local_matches_and_cache_refresh(self):
        self.addCleanup(inventory.set_custom_roots, None)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            nested = root / "Styles"
            nested.mkdir()
            (nested / "Ink.SAFETENSORS").touch()
            inventory.set_custom_roots({"loras": [root]})
            result = inventory.annotate_models({
                "models": [{"category": "vae", "name": "codec"}],
                "loras": [{"name": "styles\\INK.pt"}, {"name": "ink"}, {"name": "absent"}],
            })
            self.assertEqual([item["local_status"] for item in result["loras"]], ["found", "found", "missing"])
            self.assertEqual(result["loras"][0]["local_path"], "Styles/Ink.SAFETENSORS")
            self.assertEqual(result["inventory_summary"], {"found": 2, "missing": 1, "unknown": 1})
            (root / "absent.gguf").touch()
            self.assertEqual(inventory.get_stats()["total"], 1)
            self.assertEqual(inventory.refresh()["total"], 2)
            self.assertEqual(inventory.annotate_models(result)["loras"][-1]["local_status"], "found")


if __name__ == "__main__":
    unittest.main()
