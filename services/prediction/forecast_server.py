"""Private, authenticated HTTP entry point for the frozen glucose model."""

from __future__ import annotations

import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import logging
import os
import sys
from time import perf_counter

import numpy as np
import torch

from final_model_adapter import FEATURES, FIXED, HISTORY, HORIZON, load_final_model, predict_parameters, simulate


MODEL_VERSION = "gru-hovorka-final-v1"
LOGGER = logging.getLogger("glucotwin.forecast")


def peak_rss_mib():
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak / (1024 * 1024 if sys.platform == "darwin" else 1024)
    except ImportError:
        return float("nan")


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
def glucose_forecast(final, inputs, r6=None):
    if not isinstance(inputs, dict):
        raise ValueError("Expected a JSON object")
    history = input_tensor(inputs.get("history"), (HISTORY + 1, len(FEATURES)))
    consumed = input_tensor(inputs.get("consumed"), (HISTORY + 1,))
    future = input_tensor(inputs.get("future"), (HORIZON, len(FEATURES) - 1))
    if (history[:, 0] <= 0).any():
        raise ValueError("Historical CGM must be positive")
    if r6 is not None:
        from r6_model import CHECKPOINT_SHA, MAX_HISTORY_STEPS, MODEL_VERSION as R6_VERSION
        # All new meals and boluses must be zero and basal is held at the
        # observed origin. A recorded event exactly at the origin is allowed.
        if (future[1:, 1:] != 0).any() or not torch.equal(future[:, 0], history[-1, 1].expand(HORIZON)):
            raise ValueError("Expected origin-held deployment controls")
        if future[0, 1] != history[-1, 2] or future[0, 2] != consumed[-1]:
            raise ValueError("Future origin events differ from history")
        past = inputs.get("personalizationHistory")
        if past is not None:
            if not isinstance(past, list) or not HISTORY + 1 <= len(past) <= MAX_HISTORY_STEPS + 1:
                raise ValueError("Invalid personalization history length")
            past = input_tensor(past, (len(past), 5))
            if not torch.equal(past[-HISTORY-1:, :4], history) or not torch.equal(past[-HISTORY-1:, 4], consumed):
                raise ValueError("Personalization history differs from current forecast history")
            past = past.numpy()
        try:
            values, detail = r6.forecast(history.numpy(), consumed.numpy(), future.numpy(), past, inputs.get("originAt"))
        except (RuntimeError, FloatingPointError, AssertionError, np.linalg.LinAlgError) as error:
            # Only numerical inference failure permits an explicitly logged A0
            # fallback. Asset/hash failures prevent startup instead.
            LOGGER.warning("R6 numerical fallback to A0: %s", type(error).__name__)
            fallback = "r6_numerical_failure"
        else:
            return {"modelVersion": R6_VERSION, "checkpointVersion": CHECKPOINT_SHA,
                    "values": values.tolist(), "personalization": detail}
    else:
        fallback = None
    theta = predict_parameters(final, history.unsqueeze(0))
    physiology_history = history.clone()
    physiology_history[:, 3] = consumed
    values = simulate(
        physiology_history.unsqueeze(0), future.unsqueeze(0), theta,
        weight=FIXED["weight_kg"], substeps=final.checkpoint["config"]["substeps"],
    )[0]
    if not torch.isfinite(values).all() or (values <= 0).any():
        raise RuntimeError("Model returned invalid glucose values")
    response = {"modelVersion": MODEL_VERSION, "checkpointVersion": final.checkpoint_sha256, "values": values.tolist()}
    if fallback:
        response["fallbackReason"] = fallback
    return response


def handler_for(final, token, r6=None):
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
                if not 0 < length <= 2_000_000:
                    return self.reply(400, {"error": "Invalid request size"})
                inputs = json.loads(self.rfile.read(length))
                start = perf_counter()
                result = glucose_forecast(final, inputs, r6)
                LOGGER.info("forecast model=%s latency_ms=%.2f peak_rss_mib=%.2f fallback=%s", result["modelVersion"],
                            (perf_counter() - start)*1000, peak_rss_mib(), result.get("fallbackReason", "none"))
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
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    final = load_final_model()
    choice = os.environ.get("PREDICTION_MODEL", "r6").strip().lower()
    if choice not in {"r6", "a0"}:
        raise SystemExit("PREDICTION_MODEL must be r6 or a0")
    r6 = None
    if choice == "r6":
        from r6_model import R6Model, MODEL_VERSION as R6_VERSION
        r6 = R6Model(final)
        LOGGER.info("Loaded %s", R6_VERSION)
        # Compile and exercise both the meal calibration and filter kernels
        # before serving requests. The synthetic warmup contains no patient data.
        past = np.zeros((313, 5), dtype=np.float32)
        past[:, 0] = 130.
        past[:, 1] = 1.
        past[288, 3:] = 40.
        past[288, 4] = 40.
        history = past[-289:, :4]
        future = np.zeros((24, 3), np.float32)
        future[:, 0] = 1.
        r6.forecast(history, past[-289:, 4], future, past)
    else:
        LOGGER.info("Loaded %s (configured fallback)", MODEL_VERSION)
    port = int(os.environ.get("PREDICTION_PORT", "8790"))
    host = os.environ.get("PREDICTION_HOST", "127.0.0.1")
    with HTTPServer((host, port), handler_for(final, token, r6)) as server:
        print(f"Glucose forecast service listening on {host}:{port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
