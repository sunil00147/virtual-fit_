import io
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

import cv2
import httpx
import numpy as np
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from google import genai
from google.genai import types
from PIL import Image
from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()
from sqlite_store import initialize, get_batch, get_items, get_dashboard_stats
from mongo_store import preview_records

from dashboard import dashboard_html

initialize()

app = FastAPI(title="Image Preprocessing Pilot")


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return dashboard_html()


@app.get("/dashboard/data")
def dashboard_data():
    return {"stats": get_dashboard_stats(), "items": get_items(0, 5000)}

CATEGORIES = ["Upper Body", "Lower Body", "Shorts", "Dress", "Swimwear"]

UPPER_BODY_NAMES = {
    "t shirt", "t-shirt", "tshirt", "shirt", "shirt top", "top", "blouse",
    "kurta", "kurti", "crop top", "hoodie", "sweatshirt", "jacket", "coat",
}

LOWER_BODY_NAMES = {
    "cargo pants", "cotton trousers", "jeans", "jogger", "legging", "palazzo",
    "pants", "skirt", "torned jeans", "track pants", "trousers",
}

SHORT_NAMES = {
    "biker shorts", "short", "track short",
}

DRESS_NAMES = {
    "aline", "anarkali", "coat model frock", "cotton frock", "dress",
    "embroidery work long frock", "feeding dress", "feeding frock",
    "feeding gown", "floral frock", "frock", "gown", "jumpsuit",
    "long frock", "long frock with dupatta", "maxi frock",
    "mul mul cotton frock", "one piece dress", "velvet frock",
    "2 piece set", "3 piece set", "3pc cotton suits", "churidar",
    "co ord set", "co-ord set", "cotton 3 piece set", "dupattas",
    "ethnic wear", "half saree", "kaftan", "kurti 3 piece set",
    "kurti set", "lehenga", "party wear", "party wear 3 piece suits",
    "salwar", "saree", "sharara", "sharara 3 piece set", "thermal wear",
    "umbrella set",
}

CATEGORY_REFERENCE_NAMES = {
    "Lower Body": sorted(LOWER_BODY_NAMES),
    "Shorts": sorted(SHORT_NAMES),
    "Dress": sorted(DRESS_NAMES),
    "Upper Body": sorted(UPPER_BODY_NAMES),
}


def normalize_category_name(value: str) -> str:
    return " ".join(str(value or "").strip().lower().replace("-", " ").replace("_", " ").split())


def resolve_catalog_category(row: dict) -> str | None:
    candidates = (
        row.get("item_name"),
        row.get("item_category"),
        row.get("product_type"),
    )
    normalized = [normalize_category_name(value) for value in candidates if value]
    for value in normalized:
        if value == "skirt":
            return "Shorts"
        if value in SHORT_NAMES:
            return "Shorts"
        if value in LOWER_BODY_NAMES:
            return "Lower Body"
        if value in DRESS_NAMES:
            return "Dress"
        if value in UPPER_BODY_NAMES:
            return "Upper Body"
    return None
class AnalyzeRequest(BaseModel):
    image_url: Optional[str] = Field(default=None)
    title: Optional[str] = Field(default=None)
    item_name: Optional[str] = Field(default=None)
    model: Optional[str] = Field(default=None)

    @classmethod
    def as_form(
        cls,
        image_url: Optional[str] = Form(default=None),
        title: Optional[str] = Form(default=None),
        item_name: Optional[str] = Form(default=None),
        model: Optional[str] = Form(default=None),
    ) -> "AnalyzeRequest":
        return cls(image_url=image_url, title=title, item_name=item_name, model=model)


class AnalyzeBatchRequest(BaseModel):
    image_urls: list[str] = Field(default_factory=list)
    model: Optional[str] = Field(default=None)


def optional_form_value(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    value = value.strip()
    if not value or value.lower() == "string":
        return None
    return value


def get_vton_status(analysis: object) -> str:
    if not isinstance(analysis, dict):
        return "rejected"

    suitability = str(analysis.get("vton_suitability", "")).lower()
    recommendation = str(analysis.get("recommendation", "")).lower()
    suitable = "suitable" in recommendation and "not suitable" not in recommendation
    not_low_suitability = suitability in ("high", "medium", "good")
    return "approved" if suitable and not_low_suitability else "rejected"


def analyze_image(content: bytes) -> dict:
    try:
        image = Image.open(io.BytesIO(content))
        image.verify()
    except Exception as exc:
        return {"corrupt": True, "error": str(exc)}

    pil_image = Image.open(io.BytesIO(content))
    image_format = pil_image.format
    pil_image = pil_image.convert("RGB")
    width, height = pil_image.size
    array = np.asarray(pil_image)
    gray = cv2.cvtColor(array, cv2.COLOR_RGB2GRAY)
    laplacian_variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    return {
        "corrupt": False,
        "format": image_format,
        "width": width,
        "height": height,
        "aspect_ratio": round(width / height, 4) if height else None,
        "sharpness_laplacian_variance": round(laplacian_variance, 4),
        "mean_brightness": round(float(gray.mean()), 4),
    }


def parse_analysis_json(text: Optional[str]) -> dict:
    if not text:
        return {"error": "Empty analysis response"}
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return {"error": "Analysis response was not valid JSON", "raw": text}


async def download_image_url(url: str) -> tuple[bytes, str]:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="image_url must be a valid HTTP(S) URL")

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                if not content:
                    raise HTTPException(status_code=400, detail="Image URL returned empty content")
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip()
                return bytes(content), content_type or "image/jpeg"
    except HTTPException:
        raise
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise HTTPException(status_code=400, detail=f"Could not download image URL: {exc}") from exc


def analyze_with_model(
    content: bytes,
    mime_type: str,
    model: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> dict:
    technical = analyze_image(content)
    analysis_result = None
    api_key = os.getenv("GEMINI_API_KEY")

    if not technical.get("corrupt") and api_key:
        client = genai.Client(api_key=api_key)
        prompt = (
            "Analyze this product garment image. "
            f"Candidate categories: {', '.join(CATEGORIES)}. "
            "Return only valid JSON with keys: "
            "predicted_category, predicted_garment, color, garment_details, confidence, "
            "metadata_matches_image, garment_visibility, cropping, occlusion, background, "
            "vton_suitability, issues, recommendation. "
            "color should be the dominant garment color. garment_details should be an "
            "object containing useful visual details such as pattern, sleeve_type, "
            "neckline, fabric_or_texture, fit, and length."
        )
        supplied_metadata = {
            key: optional_form_value(value)
            for key, value in (metadata or {}).items()
            if optional_form_value(value) is not None
        }
        if supplied_metadata:
            prompt += f" Optional supplied metadata: {json.dumps(supplied_metadata, ensure_ascii=False)}."
        selected_model = optional_form_value(model)
        if selected_model is None:
            selected_model = optional_form_value(os.getenv("GEMINI_MODEL"))
        if selected_model is None:
            selected_model = "gemini-2.5-flash"
        response = client.models.generate_content(
            model=selected_model,
            contents=[
                types.Part.from_bytes(data=content, mime_type=mime_type or "image/jpeg"),
                prompt,
            ],
        )
        analysis_result = parse_analysis_json(response.text)
        if isinstance(analysis_result, dict) and "error" not in analysis_result:
            analysis_result.setdefault("color", "Unknown")
            analysis_result.setdefault("garment_details", {})

    status = "not_run" if not api_key else ("run" if analysis_result is not None else "skipped")
    return {"technical": technical, "analysis": analysis_result, "analysis_status": status}


def parse_image_urls(raw: str) -> list[str]:
    raw = (raw or "").strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
            if not isinstance(parsed, list):
                raise HTTPException(status_code=400, detail="image_urls JSON must be a list")
            return [str(url).strip() for url in parsed if str(url).strip()]
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="image_urls must contain valid JSON or newline/comma-separated URLs") from exc
    return [url.strip() for url in raw.replace(",", "\n").splitlines() if url.strip()]


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/analyze")
async def analyze(
    image: Optional[UploadFile] = File(None),
    request: AnalyzeRequest = Depends(AnalyzeRequest.as_form),
):
    url = optional_form_value(request.image_url) or ""
    if image is not None and url:
        raise HTTPException(status_code=400, detail="Provide either image upload or image_url, not both")
    if image is None and not url:
        raise HTTPException(status_code=400, detail="Provide image upload or image_url")

    results = []
    if image is not None:
        content = await image.read()
        if not content:
            raise HTTPException(status_code=400, detail="Empty image upload")
        result = analyze_with_model(
            content,
            image.content_type or "image/jpeg",
            optional_form_value(request.model),
            {"title": optional_form_value(request.title), "item_name": optional_form_value(request.item_name)},
        )
        results.append({"source_type": "file", "filename": image.filename, **result})
    else:
        content, mime_type = await download_image_url(url)
        result = analyze_with_model(
            content,
            mime_type,
            optional_form_value(request.model),
            {"title": optional_form_value(request.title), "item_name": optional_form_value(request.item_name)},
        )
        results.append({"source_type": "url", "url": url, **result})

    primary = results[0]
    status = get_vton_status(primary["analysis"])
    return {
        "technical": primary["technical"],
        "supplied_metadata": {
            "title": optional_form_value(request.title) or "",
            "item_name": optional_form_value(request.item_name) or "",
        },
        "analysis": primary["analysis"],
        "analysis_status": primary["analysis_status"],
        "status": status,
        "source": {
            "source_type": primary["source_type"],
            **({"filename": primary["filename"]} if "filename" in primary else {}),
            **({"url": primary["url"]} if "url" in primary else {}),
        },
        "note": "Status is derived from VTON suitability and recommendation.",
    }


@app.post("/analyze/batch")
async def analyze_batch(
    files: Optional[list[UploadFile]] = File(None),
    image_urls: str = Form(""),
    model: Optional[str] = Form(None),
):
    urls = parse_image_urls(image_urls)
    if not files and not urls:
        raise HTTPException(status_code=400, detail="Provide at least one file or image URL")

    results = []
    for uploaded in files or []:
        content = await uploaded.read()
        if not content:
            results.append({"source_type": "file", "filename": uploaded.filename, "error": "Empty image upload"})
            continue
        result = analyze_with_model(content, uploaded.content_type or "image/jpeg", model)
        results.append({"source_type": "file", "filename": uploaded.filename, **result})

    for url in urls:
        try:
            content, mime_type = await download_image_url(url)
            result = analyze_with_model(content, mime_type, model)
            results.append({"source_type": "url", "url": url, **result})
        except HTTPException as exc:
            results.append({"source_type": "url", "url": url, "error": exc.detail})

    return {"count": len(results), "results": results}


@app.post("/analyze/batch/urls")
async def analyze_url_batch(request: AnalyzeBatchRequest):
    if not request.image_urls:
        raise HTTPException(status_code=400, detail="Provide at least one image URL")

    results = []
    for url in request.image_urls:
        try:
            content, mime_type = await download_image_url(url)
            result = analyze_with_model(content, mime_type, request.model)
            results.append({"source_type": "url", "url": url, **result})
        except HTTPException as exc:
            results.append({"source_type": "url", "url": url, "error": exc.detail})
    return {"count": len(results), "results": results}


@app.post("/batch/csv/local")
async def enqueue_local_csv_batch(background_tasks: BackgroundTasks, csv_file: UploadFile = File(...)):
    if not csv_file.filename or not csv_file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Upload a CSV file")

    batch_root = Path(os.getenv("BATCH_WORK_DIR", Path(__file__).resolve().parent / "batch_work"))
    batch_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="image_batch_", dir=batch_root))
    csv_path = work_dir / csv_file.filename
    with csv_path.open("wb") as target:
        shutil.copyfileobj(csv_file.file, target)

    import csv
    import uuid
    from local_batch import process_csv

    task_id = str(uuid.uuid4())
    background_tasks.add_task(process_csv, str(csv_path), task_id)
    return {"task_id": task_id, "status": "queued"}


@app.get("/batch/csv/local/{task_id}")
async def local_csv_batch_status(task_id: str):
    batch = get_batch(task_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Task not found")
    return batch


@app.post("/batch/csv/local/{task_id}/mongo-dry-run")
async def mongo_dry_run(task_id: str):
    batch = get_batch(task_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Task not found")

    records = get_items(0, 5000, task_id)
    failed_records = []
    from sqlite_store import connect
    with connect() as db:
        failed_rows = db.execute(
            "SELECT * FROM vton_item_failed WHERE batch_id=?", (task_id,)
        ).fetchall()
        failed_item_ids = {row["item_id"] for row in failed_rows}
        for row in failed_rows:
            failed = dict(row)
            failed["_failed"] = True
            failed_records.append(failed)

    records = [record for record in records if record["item_id"] not in failed_item_ids]
    return preview_records(records + failed_records)


@app.get("/batch/csv/local/{task_id}/results")
async def local_csv_batch_results(task_id: str, offset: int = 0, limit: int = 100):
    if offset < 0 or limit < 1 or limit > 1000:
        raise HTTPException(status_code=400, detail="offset must be >= 0 and limit must be between 1 and 1000")
    if not get_batch(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "task_id": task_id,
        "offset": offset,
        "limit": limit,
        "results": get_items(offset, limit, task_id),
    }
