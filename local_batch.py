import csv
import json
import os
import time
import uuid
from pathlib import Path

import httpx
from google import genai
from google.genai import types

from pilot import CATEGORIES, analyze_image, parse_analysis_json
from sqlite_store import create_batch, update_batch, upsert_item


ALLOWED_STORE_IDS = {"29", "35"}
MIN_IMAGE_WIDTH = 500
MIN_IMAGE_HEIGHT = 500
SUPPORTED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP", "BMP", "TIFF", "GIF"}


def is_retryable_provider_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "429" in text or "resource exhausted" in text or "rate limit" in text


def generate_analysis(content: bytes, mime_type: str, row: dict, api_key: str, model: str) -> dict:
    prompt = (
        "Analyze this product garment image. "
        f"Candidate categories: {', '.join(CATEGORIES)}. "
        "Return only valid JSON with keys: "
        "predicted_category, predicted_garment, color, garment_details, confidence, "
        "metadata_matches_image, garment_visibility, cropping, occlusion, background, "
        "vton_suitability, issues, recommendation."
    )
    supplied = {
        key: row.get(key)
        for key in ("title", "item_name", "brand", "gender", "color", "pattern", "fabric", "fit")
        if row.get(key)
    }
    if supplied:
        prompt += f" Optional supplied metadata: {json.dumps(supplied, ensure_ascii=False)}."

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=[types.Part.from_bytes(data=content, mime_type=mime_type), prompt],
    )
    return parse_analysis_json(response.text)


def derive_status(analysis: dict | None) -> str:
    if not isinstance(analysis, dict):
        return "rejected"
    suitability = str(analysis.get("vton_suitability", "")).lower()
    recommendation = str(analysis.get("recommendation", "")).lower()
    negative_suitability = (
        suitability in ("low", "not suitable", "unsuitable", "no", "false")
        or suitability.startswith("low ")
    )
    negative_recommendation = any(
        phrase in recommendation
        for phrase in ("not suitable", "unsuitable", "do not use", "not recommended", "reject")
    )
    positive_suitability = (
        suitability.startswith("high")
        or suitability.startswith("medium")
        or suitability.startswith("good")
        or ("suitable" in suitability and "not suitable" not in suitability)
    )
    if negative_suitability or negative_recommendation:
        return "rejected"
    if positive_suitability:
        return "approved"
    return "rejected"


def technical_rejection(technical: dict) -> str | None:
    if technical.get("corrupt"):
        return str(technical.get("error") or "Corrupt image")

    image_format = str(technical.get("format") or "").upper()
    if image_format not in SUPPORTED_IMAGE_FORMATS:
        return f"Unsupported image format: {image_format or 'unknown'}"

    width = int(technical.get("width") or 0)
    height = int(technical.get("height") or 0)
    if width < MIN_IMAGE_WIDTH or height < MIN_IMAGE_HEIGHT:
        return (
            f"Image is below minimum size {MIN_IMAGE_WIDTH}x{MIN_IMAGE_HEIGHT}: "
            f"{width}x{height}"
        )
    return None


def technical_rejection_analysis(reason: str) -> dict:
    return {
        "technical_rejection": True,
        "vton_suitability": "not suitable",
        "issues": [reason],
        "rejection_reason": reason,
        "recommendation": "Upload a valid supported image with both dimensions at least 500px.",
    }


def process_csv(csv_path: str, task_id: str | None = None) -> dict:
    task_id = task_id or str(uuid.uuid4())
    csv_path_obj = Path(csv_path)
    output_dir = csv_path_obj.parent / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    results_path = output_dir / f"{task_id}.jsonl"
    output_csv_path = output_dir / f"{task_id}.csv"

    with csv_path_obj.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        rows = [
            row for row in reader
            if (row.get("store_id") or "").strip() in ALLOWED_STORE_IDS
        ]
        fieldnames = reader.fieldnames or []

    if not fieldnames or "item_image" not in fieldnames:
        raise ValueError("CSV must contain an item_image column")

    create_batch(task_id, str(csv_path_obj), len(rows))
    update_batch(task_id, "running", 0, 0, 0, str(results_path))

    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL") or "gemini-2.5-flash"
    processed = 0
    failed = 0
    output_rows = []

    with results_path.open("w", encoding="utf-8") as results:
        for index, row in enumerate(rows, start=1):
            record = {
                "batch_id": task_id,
                "item_id": row.get("_id", ""),
                "app_user_id": row.get("app_user_id", ""),
                "store_id": row.get("store_id", ""),
                "title": row.get("title", ""),
                "item_name": row.get("item_name", ""),
                "brand": row.get("brand", ""),
                "gender": row.get("gender", ""),
                "color": row.get("color", ""),
                "pattern": row.get("pattern", ""),
                "fabric": row.get("fabric", ""),
                "fit": row.get("fit", ""),
                "item_image": row.get("item_image", ""),
                "lifecycle_status": row.get("status", ""),
                "vton_status": "pending",
            }

            try:
                image_url = record["item_image"].strip()
                if not image_url:
                    raise ValueError("item_image is empty")
                with httpx.Client(timeout=30.0, follow_redirects=True) as client:
                    response = client.get(image_url)
                    response.raise_for_status()
                    content = response.content
                    mime_type = response.headers.get("content-type", "").split(";", 1)[0].strip() or "image/jpeg"
                if not content:
                    raise ValueError("Image is empty")

                technical = analyze_image(content)
                record["technical"] = technical
                rejection_reason = technical_rejection(technical)
                if rejection_reason:
                    record["technical_status"] = "rejected"
                    record["rejection_reason"] = rejection_reason
                    record["error"] = rejection_reason
                    record["vton_status"] = "rejected"
                    record["analysis_status"] = "skipped"
                    record["analysis"] = technical_rejection_analysis(rejection_reason)
                    upsert_item(record)
                    results.write(json.dumps(record, ensure_ascii=False) + "\n")
                    failed += 1
                    update_batch(task_id, "running", processed, failed, index, str(results_path))
                    output_rows.append({**row, "vton_status": "rejected"})
                    continue
                record["technical_status"] = "approved"
                analysis = None
                if api_key and not technical.get("corrupt"):
                    last_error = None
                    for attempt in range(3):
                        try:
                            analysis = generate_analysis(content, mime_type, row, api_key, model)
                            last_error = None
                            break
                        except Exception as exc:
                            last_error = exc
                            if not is_retryable_provider_error(exc) or attempt == 2:
                                break
                            time.sleep(2 ** (attempt + 1))
                    if last_error is not None:
                        raise last_error
                elif not api_key:
                    record["error"] = "Analysis API key is not configured"

                record["analysis"] = analysis
                record["analysis_status"] = "run" if analysis is not None else ("not_run" if not api_key else "skipped")
                record["vton_status"] = derive_status(analysis)
                processed += 1
            except Exception as exc:
                failed += 1
                record["error"] = str(exc)
                if not record.get("rejection_reason"):
                    record["rejection_reason"] = str(exc)
                if "below minimum size" in str(exc).lower() or "corrupt image" in str(exc).lower():
                    record["analysis_status"] = "skipped"
                    record["analysis"] = {
                        "technical_rejection": True,
                        "vton_suitability": "not suitable",
                        "issues": [record["rejection_reason"]],
                        "rejection_reason": record["rejection_reason"],
                        "recommendation": "Upload an image with both dimensions at least 500px.",
                    }
                else:
                    record["analysis_status"] = "error"
                record["vton_status"] = "pending" if is_retryable_provider_error(exc) else "rejected"

            upsert_item(record)
            results.write(json.dumps(record, ensure_ascii=False) + "\n")
            update_batch(task_id, "running", processed, failed, index, str(results_path))
            output_rows.append({**row, "vton_status": record["vton_status"]})

    with output_csv_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=[*fieldnames, "vton_status"])
        writer.writeheader()
        writer.writerows(output_rows)

    update_batch(task_id, "success", processed, failed, len(rows), str(results_path))
    return {
        "task_id": task_id,
        "processed": processed,
        "failed": failed,
        "results_path": str(results_path),
        "csv_path": str(output_csv_path),
    }
