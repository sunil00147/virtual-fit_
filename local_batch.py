import base64
import csv
import json
import os
import re
import time
import uuid
from pathlib import Path

import httpx

from pilot import CATEGORIES, CATEGORY_REFERENCE_NAMES, analyze_image, resolve_catalog_category
from sqlite_store import create_batch, update_batch, update_mongo_batch, upsert_item, upsert_failed_item
from mongo_store import mongo_enabled, sync_record


ALLOWED_STORE_IDS = {"29", "35"}
MIN_IMAGE_WIDTH = 500
MIN_IMAGE_HEIGHT = 500
SUPPORTED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP", "BMP", "TIFF", "GIF"}


class DownloadError(RuntimeError):
    pass


class ModelError(RuntimeError):
    pass


def is_retryable_provider_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return (
        "429" in text
        or "503" in text
        or "resource exhausted" in text
        or "rate limit" in text
        or "temporarily unavailable" in text
    )


def download_image(image_url: str) -> tuple[bytes, str]:
    if not image_url:
        raise DownloadError("item_image is empty")

    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
    }
    last_error = None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=60.0, follow_redirects=True, headers=headers) as client:
                response = client.get(image_url)
                if response.status_code == 403:
                    raise DownloadError(f"Image download returned 403 Forbidden: {image_url}")
                if response.status_code >= 400:
                    raise DownloadError(f"Image download returned HTTP {response.status_code}: {image_url}")
                content = response.content
                if not content:
                    raise DownloadError("Image download returned empty content")
                mime_type = response.headers.get("content-type", "").split(";", 1)[0].strip() or "image/jpeg"
                return content, mime_type
        except DownloadError:
            raise
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 ** (attempt + 1))
    raise DownloadError(f"Image download timed out: {last_error}")


class ModelResponseError(ValueError):
    def __init__(self, message: str, raw: str):
        super().__init__(message)
        self.raw = raw


def extract_json_object(text: str) -> dict:
    cleaned = text.strip()
    if "</think>" in cleaned:
        cleaned = cleaned.rsplit("</think>", 1)[-1].strip()
    cleaned = re.sub(r"<think>.*?(?:</think>|$)", "", cleaned, flags=re.DOTALL | re.I).strip()
    cleaned = re.sub(r"```(?:json)?", "", cleaned, flags=re.I).replace("```", "").strip()

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", cleaned):
        try:
            parsed, _ = decoder.raw_decode(cleaned[match.start():])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    raise ModelResponseError("Model response did not contain a valid JSON object", text)


def generate_analysis(content: bytes, mime_type: str, row: dict) -> tuple[dict, str]:
    api_url = os.getenv("QWEN_API_URL", "http://192.168.0.56:8888/v1/chat/completions").strip()
    model = os.getenv("QWEN_MODEL", "qwen3.5-4b").strip()
    prompt = (
        "/no_think Return ONLY one valid JSON object, no markdown, no explanation, no reasoning. "
        "Analyze this product garment image. "
        f"Candidate categories: {', '.join(CATEGORIES)}. "
        "Use exactly these keys and JSON types: "
        "predicted_category(string), predicted_garment(string), color(string), "
        "garment_details(string), confidence(number), metadata_matches_image(boolean), "
        "garment_visibility(string), cropping(string), occlusion(string), "
        "background(string), vton_suitability(string), issues(array of strings), "
        "recommendation(string). predicted_category must be identified from the image "
        "and must be exactly one of: Upper Body, Lower Body, Shorts, Dress, Swimwear. "
        "vton_suitability must be high, medium, or low."
    )
    supplied = {
        key: row.get(key)
        for key in ("title", "item_name", "brand", "gender", "color", "pattern", "fabric", "fit")
        if row.get(key)
    }
    if supplied:
        prompt += f" Optional supplied metadata: {json.dumps(supplied, ensure_ascii=False)}."
    catalog_category = resolve_catalog_category(row)
    taxonomy_reference = json.dumps(CATEGORY_REFERENCE_NAMES, ensure_ascii=False)
    prompt += (
        " Category taxonomy reference (catalog/product-name mapping): "
        f"{taxonomy_reference}. "
        "Use these names as references only. Verify the catalog mapping against the actual "
        "image; do not blindly copy the catalog category. Final predicted_category must "
        "be exactly one of Upper Body, Lower Body, Shorts, Dress, Swimwear."
    )
    if catalog_category:
        prompt += (
            f" For this item's supplied/product name, catalog reference resolves to "
            f"{catalog_category}. Verify that reference from the image."
        )
    prompt += (
        " Explicit override: any catalog or supplied product name 'Skirt' is mapped to "
        "Shorts unless the image clearly shows a full-length dress/gown; in that case "
        "the image should determine the final category."
    )

    encoded = base64.b64encode(content).decode("ascii")
    payload = {
        "model": model,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}},
                {"type": "text", "text": prompt},
            ],
        }],
        "chat_template_kwargs": {"enable_thinking": False},
        "max_tokens": 3000,
        "temperature": 0,
    }
    with httpx.Client(timeout=120.0) as client:
        response = client.post(api_url, json=payload)
        if response.status_code >= 400:
            raise RuntimeError(f"Qwen API HTTP {response.status_code}: {response.text[:1000]}")
        result = response.json()

    text = result["choices"][0]["message"]["content"]
    try:
        analysis = extract_json_object(text)
    except ModelResponseError:
        raise
    if not isinstance(analysis.get("issues"), list):
        analysis["issues"] = [] if analysis.get("issues") in (None, "None", "") else [str(analysis.get("issues"))]
    if not isinstance(analysis.get("garment_details"), str):
        analysis["garment_details"] = str(analysis.get("garment_details") or "")
    return analysis, text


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

    qwen_api_url = os.getenv("QWEN_API_URL")
    qwen_model = os.getenv("QWEN_MODEL")
    if not qwen_api_url:
        qwen_api_url = "http://192.168.0.56:8888/v1/chat/completions"
    if not qwen_model:
        qwen_model = "qwen3.5-4b"
    processed = 0
    failed = 0
    mongo_synced_normal = 0
    mongo_synced_failed = 0
    mongo_sync_errors = []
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
                "category": row.get("category") or row.get("item_category") or "",
                "product_type": row.get("product_type") or row.get("item_name") or "",
                "vton_status": "pending",
            }
            record["catalog_category"] = resolve_catalog_category(row)

            failure_stage = "download"
            try:
                image_url = record["item_image"].strip()
                if not image_url:
                    raise DownloadError("item_image is empty")
                content, mime_type = download_image(image_url)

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
                    record["failure_stage"] = "technical"
                    record["failure_type"] = "technical_rejection"
                    upsert_failed_item(record)
                    mongo_result = sync_record(record, failed=True)
                    if mongo_result.get("synced") or mongo_result.get("dry_run"):
                        mongo_synced_failed += 1
                    elif mongo_result.get("enabled") is False:
                        pass
                    elif mongo_result.get("error"):
                        mongo_sync_errors.append(mongo_result["error"])
                    results.write(json.dumps(record, ensure_ascii=False) + "\n")
                    failed += 1
                    update_batch(task_id, "running", processed, failed, index, str(results_path))
                    output_rows.append({**row, "vton_status": "rejected"})
                    continue
                record["technical_status"] = "approved"
                failure_stage = "model"
                analysis = None
                if not technical.get("corrupt"):
                    last_error = None
                    for attempt in range(3):
                        try:
                            analysis, raw_model_response = generate_analysis(content, mime_type, row)
                            record["raw_model_response"] = raw_model_response
                            last_error = None
                            break
                        except Exception as exc:
                            last_error = exc
                            is_model_json_error = isinstance(exc, ModelResponseError)
                            if not (is_retryable_provider_error(exc) or is_model_json_error) or attempt == 2:
                                break
                            time.sleep(2 ** (attempt + 1))
                    if last_error is not None:
                        raise ModelError(str(last_error))

                record["analysis"] = analysis
                record["analysis_status"] = "run" if analysis is not None else "skipped"
                record["vton_status"] = derive_status(analysis)
                processed += 1
            except Exception as exc:
                failed += 1
                record["error"] = str(exc)
                if isinstance(exc, ModelResponseError):
                    record["raw_model_response"] = exc.raw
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
                record["failure_stage"] = failure_stage
                if isinstance(exc, ModelResponseError):
                    record["failure_type"] = "retryable_json"
                else:
                    record["failure_type"] = "retryable" if is_retryable_provider_error(exc) else "terminal"
                upsert_failed_item(record)
                mongo_result = sync_record(record, failed=True)
                if mongo_result.get("synced") or mongo_result.get("dry_run"):
                    mongo_synced_failed += 1
                elif mongo_result.get("enabled") is False:
                    pass
                elif mongo_result.get("error"):
                    mongo_sync_errors.append(mongo_result["error"])

            upsert_item(record)
            if (
                not record.get("error")
                and record.get("technical_status") == "approved"
                and record.get("analysis_status") == "run"
            ):
                mongo_result = sync_record(record, failed=False)
                if mongo_result.get("synced") or mongo_result.get("dry_run"):
                    mongo_synced_normal += 1
                elif mongo_result.get("enabled") is False:
                    pass
                elif mongo_result.get("error"):
                    mongo_sync_errors.append(mongo_result["error"])
            results.write(json.dumps(record, ensure_ascii=False) + "\n")
            update_batch(task_id, "running", processed, failed, index, str(results_path))
            output_rows.append({**row, "vton_status": record["vton_status"]})

    with output_csv_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=[*fieldnames, "vton_status"])
        writer.writeheader()
        writer.writerows(output_rows)

    update_batch(task_id, "success", processed, failed, len(rows), str(results_path))
    mongo_sync_error = "; ".join(mongo_sync_errors[:10]) or None
    mongo_sync_status = "disabled" if not mongo_enabled() else ("errors" if mongo_sync_error else "complete")
    update_mongo_batch(task_id, mongo_sync_status, mongo_synced_normal, mongo_synced_failed, mongo_sync_error)
    return {
        "task_id": task_id,
        "processed": processed,
        "failed": failed,
        "results_path": str(results_path),
        "csv_path": str(output_csv_path),
        "mongo_sync": {
            "status": mongo_sync_status,
            "synced_normal": mongo_synced_normal,
            "synced_failed": mongo_synced_failed,
            "error": mongo_sync_error,
        },
    }
