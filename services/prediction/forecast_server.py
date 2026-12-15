"""Private, authenticated HTTP entry point for the frozen glucose model."""

from __future__ import annotations

import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os

import torch

from final_model_adapter import FEATURES, FIXED, HISTORY, HORIZON, load_final_model, predict_parameters, simulate


MODEL_VERSION = "gru-hovorka-final-v1"


def input_tensor(value, shape):
    if not isinstance(value, list) or len(value) != shape[0]:
        raise ValueError("Unexpected model input length")
    numbers = value
    if len(shape) == 2:
        if any(not isinstance(row, list) or len(row) != shape[1] for row in value):
            raise ValueError("Unexpected model feature count")
        numbers = [item for row in value for item in row]
    if any(type(item) not in (int, float) for item in numbers):
        raise ValueError("Model values must be numbers")
    tensor = torch.tensor(value, dtype=torch.float32)
    if not torch.isfinite(tensor).all() or (tensor < 0).any():
        raise ValueError("Model values must be finite and nonnegative")
    return tensor


@torch.inference_mode()
def glucose_forecast(final, inputs):
    if not isinstance(inputs, dict):
        raise ValueError("Expected a JSON object")
    history = input_tensor(inputs.get("history"), (HISTORY + 1, len(FEATURES)))
    consumed = input_tensor(inputs.get("consumed"), (HISTORY + 1,))
    future = input_tensor(inputs.get("future"), (HORIZON, len(FEATURES) - 1))
    if (history[:, 0] <= 0).any():
        raise ValueError("Historical CGM must be positive")
    theta = predict_parameters(final, history.unsqueeze(0))
    physiology_history = history.clone()
    physiology_history[:, 3] = consumed
    values = simulate(
        physiology_history.unsqueeze(0), future.unsqueeze(0), theta,
        weight=FIXED["weight_kg"], substeps=final.checkpoint["config"]["substeps"],
    )[0]
    if not torch.isfinite(values).all() or (values <= 0).any():
        raise RuntimeError("Model returned invalid glucose values")
    return {"modelVersion": MODEL_VERSION, "checkpointVersion": final.checkpoint_sha256, "values": values.tolist()}


def handler_for(final, token):
    expected = f"Bearer {token}".encode()

    class ForecastHandler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(10)
            super().setup()

        def log_message(self, *_args):
            pass

        def reply(self, code, payload):
            body = json.dumps(payload, allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/internal/forecast":
                return self.reply(404, {"error": "Not found"})
            if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), expected):
                return self.reply(401, {"error": "Unauthorized"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 128_000:
                    return self.reply(400, {"error": "Invalid request size"})
                inputs = json.loads(self.rfile.read(length))
                result = glucose_forecast(final, inputs)
            except (ValueError, OverflowError):
                return self.reply(422, {"error": "Invalid forecast inputs"})
            except RuntimeError:
                return self.reply(503, {"error": "Forecast unavailable"})
            return self.reply(200, result)

    return ForecastHandler


def main():
    token = os.environ.get("PREDICTION_SERVICE_TOKEN", "").strip()
    if not token:
        raise SystemExit("PREDICTION_SERVICE_TOKEN is required")
    torch.set_num_threads(1)
    final = load_final_model()
    port = int(os.environ.get("PREDICTION_PORT", "8790"))
    host = os.environ.get("PREDICTION_HOST", "127.0.0.1")
    with HTTPServer((host, port), handler_for(final, token)) as server:
        print(f"Glucose forecast service listening on {host}:{port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
