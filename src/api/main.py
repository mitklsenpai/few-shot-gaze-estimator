"""Stateless binocular gaze inference and per-viewport calibration."""
import asyncio
import os
from pathlib import Path
from threading import BoundedSemaphore
from time import perf_counter

import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

ORIGINS = os.getenv("ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
FRAME_SIZE = 2 * 36 * 60
app = FastAPI(title="GazeLab", docs_url=None, redoc_url=None,
              description="WebSocket /stream accepts the same binary frames as POST /predict. Both return vector and inference_ms. Stream responses follow input order.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_methods=["GET", "POST"], allow_headers=["Content-Type"], max_age=3600,
)
options = ort.SessionOptions()
options.intra_op_num_threads = 2
model = ort.InferenceSession(str(Path(__file__).with_name("p06.onnx")), options,
                             providers=["CPUExecutionProvider"])
slots = BoundedSemaphore(3)
VERSION = "p06-eye-v1"


@app.middleware("http")
async def limit(request: Request, call_next):
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdecimal() or len(length) > 5 or int(length) > 12000:
            return Response(status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
def health():
    return {"model": VERSION, "frame_bytes": FRAME_SIZE, "stream": "/stream"}


def predict(data):
    eyes = np.frombuffer(data, np.uint8).reshape(2, 1, 1, 36, 60).astype(np.float32) / 255
    return model.run(None, {"left": eyes[0], "right": eyes[1]})[0][0].tolist()


class Prediction(BaseModel):
    vector: tuple[float, float, float]
    inference_ms: float


def timed_predict(data):
    start = perf_counter()
    vector = predict(data)
    return {"vector": vector, "inference_ms": round((perf_counter() - start) * 1000, 3)}


async def infer_frame(data: bytes):
    if len(data) != FRAME_SIZE:
        raise HTTPException(422, "Expected two 60 × 36 grayscale images")
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Busy")
    try:
        return await run_in_threadpool(timed_predict, data)
    finally:
        slots.release()


@app.post("/predict", response_model=Prediction, openapi_extra={
    "requestBody": {"required": True, "content": {
        "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
    }}
})
async def inference(request: Request):
    """Left then right eye, each a 36 by 60 row-major uint8 grayscale image."""
    return await infer_frame(await request.body())


@app.websocket("/stream")
async def stream(socket: WebSocket):
    if socket.headers.get("origin") not in ORIGINS:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        while True:
            message = await asyncio.wait_for(socket.receive(), timeout=60)
            if message["type"] == "websocket.disconnect":
                return
            data = message.get("bytes")
            if data is None:
                await socket.close(code=1003)
                return
            await socket.send_json(await infer_frame(data))
    except WebSocketDisconnect:
        return
    except asyncio.TimeoutError:
        await socket.close(code=1001)
    except HTTPException as exc:
        await socket.close(code=1013 if exc.status_code == 429 else 1008)


class Target(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    # Median gaze slopes and iris offsets, computed locally for one target.
    features: tuple[float, float, float, float]


class Calibration(BaseModel):
    model: str
    point_count: int
    center: list[float]
    scale: list[float]
    weights: list[list[float]]
    offset: list[float]
    loo_error: float


@app.post("/calibrate", response_model=Calibration)
def calibrate(points: list[Target]):
    """Fit five or nine distinct screen targets without persisting data."""
    if len(points) not in (5, 9) or len({(p.x, p.y) for p in points}) != len(points):
        raise HTTPException(422, "Expected five or nine distinct targets")
    features = np.array([p.features for p in points])
    targets = np.array([[p.x, p.y] for p in points])
    if np.abs(features).max() > 10 or np.linalg.matrix_rank(targets - targets.mean(0)) < 2:
        raise HTTPException(422, "Invalid grid")
    center = features.mean(0)
    scale = features.std(0).clip(min=0.003)
    design = (features - center) / scale
    offset = targets.mean(0)
    # Regularized linear mapping. Leave each target out to detect flat/noisy signals.
    inverse = np.linalg.solve(design.T @ design + np.eye(4), design.T)
    weights = inverse @ (targets - offset)
    leverage = (design * inverse.T).sum(1) + 1 / len(points)
    residual = (design @ weights + offset - targets) / (1 - leverage[:, None])
    error = np.linalg.norm(residual, axis=1).mean()
    if error > 0.36:
        raise HTTPException(422, "Unstable calibration")
    return dict(model=VERSION, point_count=len(points), center=center.tolist(), scale=scale.tolist(),
                weights=weights.tolist(), offset=offset.tolist(), loo_error=float(error))
