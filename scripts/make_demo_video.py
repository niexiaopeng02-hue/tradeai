from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
import imageio_ffmpeg


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "artifacts" / "demo-video-assets"
OUTPUT = ROOT / "artifacts" / "TradeAI-2分钟产品演示-自然女声.mp4"
SRT_OUTPUT = ROOT / "artifacts" / "TradeAI-2分钟产品演示-自然女声.srt"
FFMPEG = Path(imageio_ffmpeg.get_ffmpeg_exe())
FPS = 30
WIDTH = 1920
HEIGHT = 1080

SEGMENTS = [
    {
        "image": "01-login.png",
        "duration": 10,
        "label": "TRADEAI · AI外贸业务自动化平台",
        "caption": "从客户询盘到报价与持续跟进，形成完整业务闭环",
        "narration": "TradeAI 是面向中小外贸企业的 AI 业务自动化平台。它不是聊天机器人，而是完整、可追踪的业务工作流。",
    },
    {
        "image": "02-dashboard.png",
        "duration": 12,
        "label": "01 · 统一业务工作台",
        "caption": "询盘、报价、客户与销售行动集中管理",
        "narration": "登录后，业务员可以在统一工作台查看今日询盘、待处理报价、活跃客户和销售指标，快速掌握当天最重要的业务行动。",
    },
    {
        "image": "03-inquiries.png",
        "duration": 16,
        "label": "02 · 询盘自动接入",
        "caption": "Gmail / Outlook 邮件自动进入询盘管理",
        "narration": "客户邮件可以通过 Gmail 或 Outlook 自动进入系统，系统保存发件人、标题、正文和附件，并自动创建客户与询盘记录。",
    },
    {
        "image": "04-inquiry-detail.png",
        "duration": 16,
        "label": "03 · Inquiry Agent",
        "caption": "自动提取产品、数量、材料、国家、交期与采购意图",
        "narration": "Inquiry Agent 自动提取产品、数量、材料、国家、交期和采购意图，输出结构化结果。右侧同时展示产品匹配证据，业务员可以审核后继续处理。",
    },
    {
        "image": "05-products.png",
        "duration": 12,
        "label": "04 · 企业RAG知识库",
        "caption": "基于企业产品资料进行可追溯匹配",
        "narration": "企业可以导入产品表和产品文档。RAG 知识库根据客户需求检索型号、规格和历史资料，让匹配结果来源清晰、可以追溯。",
    },
    {
        "image": "06-revenue.png",
        "duration": 18,
        "label": "05 · AI Revenue Engine",
        "caption": "规则计算价格，AI解释原因并预测成交概率",
        "narration": "Revenue Engine 根据基础价格、数量折扣、客户等级和历史报价计算建议价格、合理区间与成交概率。价格由规则引擎决定，AI 只负责解释原因，避免模型幻觉直接定价。",
    },
    {
        "image": "07-customers.png",
        "duration": 14,
        "label": "06 · AI CRM",
        "caption": "沉淀客户阶段、询盘、报价、邮件和AI画像",
        "narration": "询盘、报价和沟通记录都会沉淀到 CRM。系统维护客户阶段、价值等级、联系时间与 AI 画像，形成客户三百六十度视图。",
    },
    {
        "image": "08-copilot.png",
        "duration": 13,
        "label": "07 · Sales Copilot",
        "caption": "识别高价值客户，生成每日跟进任务与个性化邮件",
        "narration": "Sales Copilot 自动识别高价值客户和超时未回复机会，生成每日销售任务与个性化英文邮件。邮件必须经过业务员审核，不会自动发送。",
    },
    {
        "image": "09-settings.png",
        "duration": 9,
        "label": "08 · 企业试用交付",
        "caption": "Docker部署 · 健康检查 · 审计日志 · 数据导入导出",
        "narration": "TradeAI 支持 Docker 部署、健康检查、操作审计和数据导入导出，可直接交付给小型外贸企业试用。",
    },
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / ("msyhbd.ttc" if bold else "msyh.ttc"),
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / ("simhei.ttf" if bold else "simsun.ttc"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()


def fit_text(draw: ImageDraw.ImageDraw, text: str, max_width: int, initial: int, bold: bool = False):
    size = initial
    while size > 24:
        selected = font(size, bold)
        box = draw.textbbox((0, 0), text, font=selected)
        if box[2] - box[0] <= max_width:
            return selected
        size -= 2
    return font(size, bold)


def prepare_frame(index: int, segment: dict) -> Path:
    source = Image.open(ASSETS / segment["image"]).convert("RGB")
    canvas = ImageOps.fit(source, (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    draw.rounded_rectangle((70, 55, 780, 125), radius=24, fill=(16, 35, 30, 232))
    label_font = fit_text(draw, segment["label"], 650, 30, True)
    draw.text((98, 75), segment["label"], font=label_font, fill=(112, 221, 178, 255))

    draw.rounded_rectangle((120, 875, 1800, 1010), radius=28, fill=(10, 25, 21, 220))
    caption_font = fit_text(draw, segment["caption"], 1550, 42, True)
    bbox = draw.textbbox((0, 0), segment["caption"], font=caption_font)
    text_width = bbox[2] - bbox[0]
    draw.text(((WIDTH - text_width) / 2, 918), segment["caption"], font=caption_font, fill="white")

    if index == 0:
        draw.rounded_rectangle((1410, 55, 1800, 125), radius=24, fill=(22, 124, 90, 235))
        draw.text((1482, 74), "2分钟产品演示", font=font(28, True), fill="white")

    prepared = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    target = ASSETS / f"prepared-{index + 1:02d}.jpg"
    prepared.save(target, quality=94, subsampling=0)
    return target


def synthesize_voice(index: int, text: str) -> Path:
    output = ASSETS / f"voice-{index + 1:02d}.mp3"
    subprocess.run(
        [
            sys.executable, "-m", "edge_tts",
            "--voice", "zh-CN-XiaoxiaoNeural",
            "--rate=+15%",
            "--pitch=-2Hz",
            "--text", text,
            "--write-media", str(output),
        ],
        check=True,
    )
    return output


def make_segment(index: int, segment: dict, image: Path, voice: Path) -> Path:
    output = ASSETS / f"segment-{index + 1:02d}.mp4"
    frames = int(segment["duration"] * FPS)
    zoom = (
        f"zoompan=z='min(zoom+0.00018,1.045)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},"
        "format=yuv420p"
    )
    subprocess.run(
        [
            str(FFMPEG), "-y",
            "-loop", "1", "-i", str(image),
            "-i", str(voice),
            "-filter_complex",
            f"[0:v]{zoom},fade=t=in:st=0:d=0.45,fade=t=out:st={segment['duration'] - 0.4}:d=0.4[v];"
            f"[1:a]apad=pad_dur={segment['duration']},afade=t=in:st=0:d=0.2,"
            f"afade=t=out:st={segment['duration'] - 0.35}:d=0.35[a]",
            "-map", "[v]", "-map", "[a]",
            "-t", str(segment["duration"]),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart",
            str(output),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return output


def srt_time(seconds: float) -> str:
    milliseconds = int(round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{milliseconds:03d}"


def write_srt() -> None:
    cursor = 0.0
    blocks = []
    for index, segment in enumerate(SEGMENTS, start=1):
        end = cursor + segment["duration"]
        blocks.append(
            f"{index}\n{srt_time(cursor)} --> {srt_time(end - 0.15)}\n"
            f"{segment['narration']}\n"
        )
        cursor = end
    SRT_OUTPUT.write_text("\n".join(blocks), encoding="utf-8-sig")


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    clips = []
    for index, segment in enumerate(SEGMENTS):
        print(f"[{index + 1}/{len(SEGMENTS)}] {segment['label']}", flush=True)
        prepared = prepare_frame(index, segment)
        voice = synthesize_voice(index, segment["narration"])
        clips.append(make_segment(index, segment, prepared, voice))

    concat_file = ASSETS / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{clip.as_posix()}'" for clip in clips),
        encoding="utf-8",
    )
    subprocess.run(
        [
            str(FFMPEG), "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_file), "-c", "copy", "-movflags", "+faststart",
            str(OUTPUT),
        ],
        check=True,
    )
    write_srt()
    print(f"Video: {OUTPUT}")
    print(f"Subtitles: {SRT_OUTPUT}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(f"Video command failed: {exc}", file=sys.stderr)
        raise
