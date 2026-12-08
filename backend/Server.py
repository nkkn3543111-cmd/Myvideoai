import asyncio, os, subprocess, textwrap, urllib.parse, urllib.request, uuid
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import edge_tts

app = FastAPI()
OUT = "videos"
os.makedirs(OUT, exist_ok=True)
app.mount("/videos", StaticFiles(directory=OUT), name="videos")

FONT = os.environ.get("FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
FONT_FILES = {
    "Bangers": "Bangers.ttf", "Bebas Neue": "BebasNeue.ttf", "Anton": "Anton.ttf",
    "Oswald": "Oswald.ttf", "Montserrat": "Montserrat.ttf", "Poppins": "Poppins.ttf",
    "Playfair Display": "Playfair.ttf", "Pacifico": "Pacifico.ttf",
}
VOICES = {
    "Urdu / Roman Urdu": "ur-PK-AsadNeural", "Hindi": "hi-IN-MadhurNeural",
    "English": "en-US-GuyNeural", "Arabic": "ar-SA-HamedNeural",
    "Korean": "ko-KR-InJoonNeural", "Portuguese": "pt-BR-AntonioNeural",
    "Turkish": "tr-TR-AhmetNeural", "Chinese": "zh-CN-YunxiNeural",
}
SIZES = {"Full 9:16": (1080, 1920), "1:1 Square": (1080, 1080), "4:5 Portrait": (1080, 1350)}


class Scene(BaseModel):
    narration: str
    visual_prompt: str


STYLES = {
    "Cinematic": "cinematic lighting, ultra detailed, film still",
    "Anime": "anime style, vibrant colors, studio quality",
    "3D Cartoon": "3d pixar style cartoon, colorful, smooth",
    "Realistic": "photorealistic, 8k, natural light",
    "Comic": "comic book art, bold ink lines, halftone",
    "Dark Horror": "dark moody horror atmosphere, fog, eerie",
}
TSTYLES = {
    "Classic": "fontcolor=white:borderw=4:bordercolor=black",
    "Neon Glow": "fontcolor=0xE6FFFF:borderw=3:bordercolor=0x00CCFF",
    "Bold Box": "fontcolor=black:box=1:boxcolor=0xFFE600:boxborderw=14",
    "Minimal": "fontcolor=white:borderw=1:bordercolor=black@0.6:shadowx=2:shadowy=2",
    "Gold Luxe": "fontcolor=0xF2C14E:borderw=3:bordercolor=0x3A2A00",
    "Aesthetic Soft": "fontcolor=0xFFF1E6:borderw=3:bordercolor=0xD98BA8",
}
FILTERS = {
    "B&W": "hue=s=0",
    "Warm": "colorbalance=rs=.2:bs=-.2",
    "Cinematic": "eq=contrast=1.15:saturation=0.9,vignette",
    "Vivid": "eq=saturation=1.5:contrast=1.1",
}


class Req(BaseModel):
    scenes: list[Scene]
    lang: str = "English"
    framing: str = "Full 9:16"
    position: str = "Bottom"
    size: float = 19
    watermark: str = ""
    opacity: float = 15
    motion: str = "Zoom In"
    transition: str = "Fade"
    filter: str = "None"
    style: str = "Cinematic"
    tstyle: str = "Classic"
    font: str = "Bangers"


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


@app.post("/render")
def render(r: Req):
    W, H = SIZES.get(r.framing, (1080, 1920))
    voice = VOICES.get(r.lang, "en-US-GuyNeural")
    job = os.path.join(OUT, uuid.uuid4().hex)
    os.makedirs(job)
    y = {"Top": "h*0.10", "Center": "(h-text_h)/2"}.get(r.position, "h*0.72")
    fs = int(r.size * 3.2)
    clips = []
    fp = os.path.join("fonts", FONT_FILES.get(r.font, ""))
    capfont = fp if os.path.isfile(fp) else FONT

    with open(f"{job}/wm.txt", "w") as f:
        f.write(r.watermark)

    for i, s in enumerate(r.scenes):
        audio, img, txt, clip = (f"{job}/{i}.mp3", f"{job}/{i}.jpg",
                                 f"{job}/{i}.txt", f"{job}/{i}.mp4")
        asyncio.run(edge_tts.Communicate(s.narration, voice).save(audio))
        url = ("https://image.pollinations.ai/prompt/"
               + urllib.parse.quote(s.visual_prompt + ", " + STYLES.get(r.style, ""))
               + f"?width={W}&height={H}&nologo=true")
        urllib.request.urlretrieve(url, img)
        with open(txt, "w") as f:
            f.write("\n".join(textwrap.wrap(s.narration, 24)))

        dur = duration(audio)
        n = int(dur * 30) + 1
        base = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
        zp = {
            "Zoom In": f"zoompan=z='min(zoom+0.0008,1.25)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps=30",
            "Zoom Out": f"zoompan=z='if(eq(on,0),1.25,max(zoom-0.0008,1.0))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps=30",
            "Pan": f"zoompan=z=1.2:x='(iw-iw/zoom)*on/{n}':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps=30",
        }.get(r.motion)
        vf = base + ("," + zp if zp else "")
        if r.filter in FILTERS:
            vf += "," + FILTERS[r.filter]
        if r.transition == "Fade":
            vf += f",fade=t=in:st=0:d=0.3,fade=t=out:st={max(dur-0.3,0):.2f}:d=0.3"
        vf += (f",drawtext=fontfile={capfont}:textfile={txt}:fontsize={fs}:"
               f"{TSTYLES.get(r.tstyle, TSTYLES['Classic'])}:x=(w-text_w)/2:y={y}")
        if r.watermark:
            vf += (f",drawtext=fontfile={FONT}:textfile={job}/wm.txt:fontsize=48:"
                   f"fontcolor=white@{r.opacity/100:.2f}:x=w-text_w-30:y=60")
        loop = [] if zp else ["-loop", "1"]
        run(["ffmpeg", "-y", *loop, "-i", img, "-i", audio,
             "-t", f"{dur:.2f}", "-vf", vf, "-r", "30",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-ar", "44100", "-ac", "2", "-shortest", clip])
        clips.append(clip)

    with open(f"{job}/list.txt", "w") as f:
        for c in clips:
            f.write(f"file '{os.path.abspath(c)}'\n")
    final = f"{job}/final.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{job}/list.txt",
         "-c", "copy", final])
    return {"url": "/" + final.replace(os.sep, "/")}
