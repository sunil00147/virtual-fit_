import csv
import json
import os
from pathlib import Path

import httpx
from google import genai
from google.genai import types

from celery_app import celery_app
from pilot import CATEGORIES, analyze_image, parse_analysis_json


MAX_IMAGE_BYTES = 20 * 1024 * 1024


@celery_app.task(bind=True)
def preprocess_csv(self, csv_path: str, output_dir: str):
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    results_path = output_path / f"{self.request.id}.jsonl"
    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL") or "gemini-2.5-flash"
    processed = 0
    failed = 0

    with open(csv_path, newline="", encoding="utf-8-sig") as source, results_path.open("w", encoding="utf-8") as results:
        reader = csv.DictReader(source)
        if not reader.fieldnames or "item_image" not in reader.fieldnames:
            raise ValueError("CSV must contain an item_image column")

        for index, row in enumerate(reader, start=1):
            record = {
                "id": row.get("_id"),
                "app_user_id": row.get("app_user_id"),
                "store_id": row.get("store_id"),
                "input": dict(row),
                "status": "rejected",
            }
            image_url = (row.get("item_image") or "").strip()
            try:
                if not image_url:
                    raise ValueError("item_image is empty")
                with httpx.Client(timeout=30.0, follow_redirects=True) as client:
                    response = client.get(image_url)
                    response.raise_for_status()
                    content = response.content
                if not content or len(content) > MAX_IMAGE_BYTES:
                    raise ValueError("Image is empty or exceeds 20 MB")

                technical = analyze_image(content)
                analysis = None
                if api_key and not technical.get("corrupt"):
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
                    mime_type = response.headers.get("content-type", "").split(";", 1)[0].strip() or "image/jpeg"
                    client = genai.Client(api_key=api_key)
                    generated = client.models.generate_content(
                        model=model,
                        contents=[types.Part.from_bytes(data=content, mime_type=mime_type), prompt],
                    )
                    analysis = parse_analysis_json(generated.text)

                record["technical"] = technical
                record["analysis"] = analysis
                record["analysis_status"] = "run" if analysis is not None else ("not_run" if not api_key else "skipped")
                if isinstance(analysis, dict):
                    suitability = str(analysis.get("vton_suitability", "")).lower()
                    recommendation = str(analysis.get("recommendation", "")).lower()
                    suitable = "suitable" in recommendation and "not suitable" not in recommendation
                    record["status"] = "approved" if suitability in ("high", "medium", "good") and suitable else "rejected"
                processed += 1
            except Exception as exc:
                failed += 1
                record["error"] = str(exc)

            results.write(json.dumps(record, ensure_ascii=False) + "\n")
            self.update_state(
                state="PROGRESS",
                meta={"processed": processed, "failed": failed, "current": index},
            )

    return {
        "processed": processed,
        "failed": failed,
        "results_path": str(results_path),
    }
