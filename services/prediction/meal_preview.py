"""Read-only, private meal simulation. No patient or image persistence."""
import base64
import hmac
import io
import json
import math
import os
from datetime import datetime, timedelta
from functools import cache
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image


class InvalidInput(ValueError):
    pass


@cache
def nutrition():
    from layamacro.inference import load_predictor
    return load_predictor(os.environ.get(
        "LAYAMACRO_WEIGHTS", "hf://Aquos06/LayaMacro/layamacro-laya.pt"))


def estimate(encoded):
    try:
        data = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 16000000 or getattr(image, "is_animated", False):
                raise ValueError()
            image.load()
    except (TypeError, ValueError, OSError, Image.DecompressionBombError, SyntaxError):
        raise InvalidInput("Choose a valid JPEG, PNG or WebP photo up to 16 megapixels.") from None
    predictor = nutrition()
    with TemporaryDirectory() as directory:
        path = Path(directory) / "meal"
        path.write_bytes(data)
        carbs = predictor.predict([path])[0]["carbs_g"]
    return {"carbs_g": carbs}


@cache
def twin():
    from final_model_adapter import load_final_model
    return load_final_model()


def number(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def forecast(history, meal_at, grams):
    if not number(grams):
        raise InvalidInput("Enter non-negative carbohydrate grams.")
    if len(history) != 289:
        raise InvalidInput("Need 288 completed five-minute intervals and a current CGM reading.")
    start = datetime.fromisoformat(meal_at)
    if start.tzinfo is None:
        raise InvalidInput("Meal time needs a timezone.")
    for i, row in enumerate(history):
        if datetime.fromisoformat(row["at"]) != start - timedelta(minutes=(288-i)*5):
            raise InvalidInput("Need continuous five-minute history ending at the meal boundary.")
        for key in ("cgm_mg_dl", "basal_rate_u_per_hour", "bolus_u", "carbs_g", "consumed_carbs_g"):
            if not number(row.get(key)) or (key == "cgm_mg_dl" and not row[key]):
                raise InvalidInput(f"Missing or invalid {key} in the last 24 hours.")
    if any(history[-1][key] for key in ("carbs_g", "consumed_carbs_g", "bolus_u")):
        raise InvalidInput("Meal boundary already has a meal or bolus. Wait for the next CGM reading.")

    import torch
    from final_model_adapter import FEATURES, predict_parameters
    from bolus_optimization import physiology as phys

    model = twin()
    config = model.checkpoint["config"]
    settings = dict(weight_kg=config["weight_kg"], substeps=config["substeps"])
    with torch.inference_mode():
        features = torch.tensor([[r[k] for k in FEATURES] for r in history], dtype=torch.float32)
        theta = predict_parameters(model, features.unsqueeze(0))[0]
        past = torch.tensor([[r[k] for k in phys.PHYSIOLOGICAL_INPUT_NAMES]
                             for r in history[-73:-1]], dtype=torch.float32)
        initial = phys.initialize_state(features[-73:, 0], past, theta, **settings)
        if not initial.validity.all_valid:
            raise InvalidInput("The last six hours could not initialize a valid simulation.")
        basal = history[-1]["basal_rate_u_per_hour"]
        future = torch.zeros((24, 3), dtype=torch.float32)
        future[:, 0] = basal
        future[0, phys.PHYSIOLOGICAL_INPUT_NAMES.index("consumed_carbs_g")] = grams
        result = phys.predict_from_state(initial.state, theta, future, **settings)
        if not result.validity.all_valid or not torch.isfinite(result.glucose_mg_dl).all():
            raise InvalidInput("Simulation failed validity checks.")
        return {
            "meal_at": meal_at, "confirmed_g": grams,
            "glucose_mg_dl": [history[-1]["cgm_mg_dl"], *result.glucose_mg_dl.tolist()],
            "assumptions": f"Basal stays at {basal:g} U/h. No future bolus or additional meals. "
                           "One meal at start. Fixed 70 kg model.",
        }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        token = os.environ.get("MEAL_PREVIEW_TOKEN", "")
        if len(token) < 32 or not hmac.compare_digest(
                self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()):
            return self.respond(403, {})
        self.connection.settimeout(30)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 5 * 1024 * 1024:
                return self.respond(413, {"error": "Invalid request size."})
            body = json.loads(self.rfile.read(size))
            if self.path == "/estimate":
                output = estimate(body.get("image"))
            elif self.path == "/forecast":
                output = forecast(body["history"], body["meal_at"], body["confirmed_g"])
            else:
                return self.respond(404, {})
            self.respond(200, output)
        except InvalidInput as error:
            self.respond(422, {"error": str(error)})
        except Exception as error:
            print("Meal model failure:", type(error).__name__, flush=True)
            self.respond(503, {"error": "Model unavailable. Try again later."})

    def respond(self, status, body):
        data = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    if len(os.environ.get("MEAL_PREVIEW_TOKEN", "")) < 32:
        raise SystemExit("Set a private MEAL_PREVIEW_TOKEN of at least 32 characters.")
    if os.environ.get("MEAL_PREWARM") == "1":
        nutrition()
        twin()
        print("Ready", flush=True)
    # Single worker serializes access to both cached models.
    HTTPServer(("0.0.0.0" if os.environ.get("RENDER") else "127.0.0.1", 8790), Handler).serve_forever()
