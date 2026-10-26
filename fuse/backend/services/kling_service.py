import requests
import time
from pathlib import Path
from config import KLING_API_KEY, OUTPUTS_DIR

KLING_BASE_URL = "https://api.piapi.ai/api/kling/v1"


def generate_video(prompt: str, duration: float, job_id: str) -> dict:
    """
    Submit a Kling AI video generation request and poll until complete.
    Returns: { background_path, background_url }
    """
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    background = job_dir / "background.mp4"

    headers = {
        "x-api-key":    KLING_API_KEY,
        "Content-Type": "application/json",
    }

    # Submit generation task
    payload = {
        "prompt":         prompt,
        "negative_prompt": "people, faces, text, watermark, blurry",
        "cfg_scale":      0.5,
        "duration":       5,       # Kling supports 5s or 10s clips
        "aspect_ratio":   "9:16",
        "mode":           "std",   # "std" or "pro"
    }

    resp = requests.post(
        f"{KLING_BASE_URL}/videos/text2video",
        json=payload,
        headers=headers,
        timeout=30,
    )
    resp.raise_for_status()
    task_id = resp.json()["data"]["task_id"]

    # Poll until done (max 5 minutes)
    for _ in range(60):
        time.sleep(5)
        status_resp = requests.get(
            f"{KLING_BASE_URL}/videos/text2video/{task_id}",
            headers=headers,
            timeout=15,
        )
        status_resp.raise_for_status()
        data   = status_resp.json()["data"]
        status = data.get("task_status")

        if status == "succeed":
            video_url = data["task_result"]["videos"][0]["url"]
            break
        elif status == "failed":
            raise RuntimeError(f"Kling generation failed: {data.get('task_status_msg')}")
    else:
        raise TimeoutError("Kling video generation timed out after 5 minutes")

    # Download the generated video
    dl = requests.get(video_url, timeout=60, stream=True)
    dl.raise_for_status()
    with open(background, "wb") as f:
        for chunk in dl.iter_content(chunk_size=8192):
            f.write(chunk)

    return {
        "background_path": str(background),
        "background_url":  f"/outputs/{job_id}/background.mp4",
    }
