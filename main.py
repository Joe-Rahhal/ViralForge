import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import requests
import edge_tts
from groq import Groq

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output"
WORK_DIR = ROOT / ".work"
NASA_SEARCH = "https://images-api.nasa.gov/search"


def run(cmd):
    subprocess.run(cmd, check=True)


def require_ffmpeg():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg and ffprobe are required. Install FFmpeg and make sure both commands are on PATH.")


def groq_client():
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is missing. Add it to your .env file or environment.")
    return Groq(api_key=key)


def generate_plan(kind):
    client = groq_client()
    if kind == "short":
        scene_count = 6
        target = "a YouTube Short around 45-60 seconds"
        words = "Write about 100-140 words total across all scene narration."
    else:
        scene_count = 12
        target = "a YouTube long-form video around 6-8 minutes"
        words = "Write about 850-1,100 words total across all scene narration."

    prompt = f"""
Create an original, engaging space/astronomy video plan for {target}.
Pick one specific, fascinating topic (black holes, exoplanets, NASA discoveries,
cosmology, moons, galaxies, space missions, or cosmic mysteries). Avoid fake claims
and clearly distinguish scientific evidence from hypotheses. Do not use clickbait
that misrepresents the science.

Return ONLY valid JSON with this exact structure:
{{
  "title": "YouTube title",
  "description": "2-4 sentence video description",
  "scenes": [
    {{
      "narration": "Words that will be spoken for this scene. No stage directions.",
      "image_query": "short specific search phrase for NASA image library"
    }}
  ]
}}
Use exactly {scene_count} scenes. {words}
Make the opening immediately intriguing, keep a clear narrative arc, and end with a
memorable takeaway. Narration only: no captions, on-screen text, scene labels, or
bullet points. Keep each image_query concrete and visually distinct.
"""
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    response = client.chat.completions.create(
        model=model,
        temperature=0.7,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": "You write scientifically responsible, compelling space video scripts. Return valid JSON only."},
            {"role": "user", "content": prompt},
        ],
    )
    content = response.choices[0].message.content
    plan = json.loads(content)
    if not isinstance(plan.get("scenes"), list) or not plan["scenes"]:
        raise RuntimeError("Groq returned a plan without scenes.")
    plan["scenes"] = plan["scenes"][:scene_count]
    return plan


def nasa_items(query):
    response = requests.get(
        NASA_SEARCH,
        params={"q": query, "media_type": "image"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json().get("collection", {}).get("items", [])


def asset_image_url(item):
    href = item.get("href", "")
    if not href:
        return None
    try:
        response = requests.get(href, timeout=30)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").lower()
        if content_type.startswith("image/"):
            return href
        urls = response.json()
        if isinstance(urls, list):
            candidates = [
                u for u in urls
                if isinstance(u, str)
                and re.search(r"\.(jpg|jpeg|png)(\?|$)", u, re.I)
                and not re.search(r"~thumb|~small|~medium", u, re.I)
            ]
            if not candidates:
                candidates = [
                    u for u in urls if isinstance(u, str)
                    and re.search(r"\.(jpg|jpeg|png)(\?|$)", u, re.I)
                ]
            return candidates[0] if candidates else None
    except (requests.RequestException, ValueError):
        return None
    return None


def download_nasa_image(query, destination, used_urls):
    # Try the requested visual, then a few broad fallback searches.
    queries = [query, "NASA space astronomy", "galaxy nebula planet"]
    for search_query in queries:
        try:
            items = nasa_items(search_query)
        except requests.RequestException:
            continue
        for item in items[:12]:
            url = asset_image_url(item)
            if not url or url in used_urls:
                continue
            try:
                image_response = requests.get(url, timeout=45)
                image_response.raise_for_status()
                if not image_response.headers.get("content-type", "").lower().startswith("image/"):
                    continue
                if len(image_response.content) < 20_000:
                    continue
                destination.write_bytes(image_response.content)
                used_urls.add(url)
                meta = (item.get("data") or [{}])[0]
                return {
                    "query": search_query,
                    "source_url": url,
                    "title": meta.get("title", "NASA image"),
                    "nasa_page": item.get("href", ""),
                }
            except requests.RequestException:
                continue
    raise RuntimeError(f"Could not find a usable NASA image for: {query}")


async def make_tts(text, destination):
    voice = os.getenv("TTS_VOICE", "en-US-GuyNeural")
    communicate = edge_tts.Communicate(text=text, voice=voice)
    await communicate.save(str(destination))


def media_duration(path):
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path)
        ],
        check=True, capture_output=True, text=True
    )
    return max(1.0, float(result.stdout.strip()))


def safe_filename(text):
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", text).strip("_")
    return (cleaned[:70] or "space_video").lower()


def render_video(plan, kind):
    OUTPUT_DIR.mkdir(exist_ok=True)
    WORK_DIR.mkdir(exist_ok=True)
    for item in WORK_DIR.iterdir():
        if item.is_file():
            item.unlink()
        elif item.is_dir():
            shutil.rmtree(item)
    WORK_DIR.mkdir(exist_ok=True)

    width, height = (1080, 1920) if kind == "short" else (1920, 1080)
    used_urls = set()
    scene_files = []
    sources = []

    for index, scene in enumerate(plan["scenes"], start=1):
        print(f"[{index}/{len(plan['scenes'])}] Finding visual: {scene['image_query']}")
        image_path = WORK_DIR / f"scene_{index:02d}.jpg"
        source = download_nasa_image(scene["image_query"], image_path, used_urls)
        source["scene"] = index
        sources.append(source)

        audio_path = WORK_DIR / f"scene_{index:02d}.mp3"
        asyncio.run(make_tts(scene["narration"], audio_path))
        duration = media_duration(audio_path) + 0.15
        clip_path = WORK_DIR / f"clip_{index:02d}.mp4"
        frames = max(30, int(duration * 30))
        zoom_filter = (
            f"scale={width*2}:{height*2}:force_original_aspect_ratio=increase,"
            f"crop={width*2}:{height*2},"
            f"zoompan=z='min(zoom+0.00035,1.08)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps=30,format=yuv420p"
        )
        run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-loop", "1", "-framerate", "30", "-i", str(image_path),
            "-i", str(audio_path),
            "-vf", zoom_filter,
            "-t", f"{duration:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-shortest", "-movflags", "+faststart", str(clip_path)
        ])
        scene_files.append(clip_path)

    concat_file = WORK_DIR / "concat.txt"
    concat_file.write_text(
        "".join(f"file '{path.as_posix()}'\n" for path in scene_files),
        encoding="utf-8"
    )
    output_path = OUTPUT_DIR / f"{safe_filename(plan['title'])}_{kind}.mp4"
    run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-c", "copy", "-movflags", "+faststart", str(output_path)
    ])

    # Save source information so media provenance is not lost.
    metadata_path = output_path.with_suffix(".json")
    metadata_path.write_text(json.dumps({
        "kind": kind,
        "title": plan["title"],
        "description": plan.get("description", ""),
        "scenes": plan["scenes"],
        "visual_sources": sources,
        "note": "Review all media licensing and attribution before publishing."
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nVideo created: {output_path}")
    print(f"Title: {plan['title']}")
    print(f"Duration: {media_duration(output_path):.1f} seconds")
    print(f"Source log: {metadata_path}")
    return output_path


def main():
    parser = argparse.ArgumentParser(description="Generate a narrated, caption-free space video.")
    parser.add_argument("--type", choices=["short", "long"], default="short")
    args = parser.parse_args()
    require_ffmpeg()
    print(f"Generating a space {args.type} with Groq...")
    plan = generate_plan(args.type)
    print(f"Topic: {plan['title']}")
    render_video(plan, args.type)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(130)
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)
