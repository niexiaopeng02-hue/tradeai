from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "artifacts" / "enterprise-demo-assets"
OUTPUT = ROOT / "artifacts" / "TradeAI-企业试用完整演示-中文自然配音.mp4"
SRT_OUTPUT = ROOT / "artifacts" / "TradeAI-企业试用完整演示-中文自然配音.srt"
SCRIPT_OUTPUT = ROOT / "artifacts" / "TradeAI-企业试用完整演示-旁白稿.txt"
FFMPEG = Path(imageio_ffmpeg.get_ffmpeg_exe())
FPS = 30
WIDTH = 1920
HEIGHT = 1080
VOICE = "zh-CN-YunxiNeural"


SCENES = [
    {
        "image": "01-dashboard-16x9.png",
        "label": "TRADEAI · 企业试用版",
        "caption": "从真实客户邮件，到询盘分析、知识检索、报价与客户跟进",
        "narration": (
            "你好，这里是 TradeAI 企业试用版。接下来，我会用系统里一封真实同步、"
            "但内容为测试用途的外贸询盘，完整演示从邮件接入，到分析、检索、报价和客户跟进的流程。"
        ),
    },
    {
        "image": "01-dashboard-16x9.png",
        "label": "01 · 业务工作台",
        "caption": "指标来自当前登录账户，无数据时不补默认数字",
        "narration": (
            "登录后首先看到业务工作台。询盘、报价、客户和销售任务都来自当前登录账户的真实数据。"
            "页面顶部同时显示真实 AI、邮箱配置和 RAG 连接状态，方便业务员判断当前运行环境。"
        ),
    },
    {
        "image": "09b-settings-gmail-16x9.png",
        "label": "02 · Gmail 邮箱接入",
        "caption": "OAuth 只读同步，不会自动发送或删除邮件",
        "narration": (
            "这个环境已经通过 Google OAuth 绑定 Gmail。系统按只读方式同步收件箱，"
            "获取发件人、主题、正文和附件，并自动创建客户与询盘。发送动作仍然由业务员确认。"
        ),
    },
    {
        "image": "02-inquiries-16x9.png",
        "label": "03 · 询盘自动归档",
        "caption": "测试邮件已进入询盘列表，并保留来源与处理状态",
        "narration": (
            "这里可以看到刚刚同步的测试询盘。邮件主题是 TEST AL 001 铝合金外壳询价。"
            "列表保留客户、来源、时间和处理状态，不会在接口失败时用预置结果伪装成功。"
        ),
        "test": True,
    },
    {
        "image": "03-inquiry-top-16x9.png",
        "label": "04 · Inquiry Agent",
        "caption": "结构化提取产品、数量、材料、国家、规格与交期",
        "narration": (
            "打开询盘，左侧是客户原始邮件，右侧是经过模型校验的结构化结果。"
            "本次识别出产品编码、二百五十件、铝六零六一、德国，以及二十五天内交付等关键信息。"
        ),
        "test": True,
    },
    {
        "image": "04-knowledge-search-16x9.png",
        "label": "05 · 真实 RAG 知识库",
        "caption": "文档解析、Chunk、Embedding、pgvector 检索与来源引用",
        "narration": (
            "产品资料上传后，会经过解析、清洗、切片和 Gemini Embedding，再写入 pgvector。"
            "这次语义检索返回约百分之六十九点七的直接搜索匹配，并展示真实文件名、工作表和原文片段。"
        ),
        "test": True,
    },
    {
        "image": "03b-inquiry-results-16x9.png",
        "label": "06 · 询盘匹配与可追溯证据",
        "caption": "询盘工作流匹配 80.05%，来源可核验",
        "narration": (
            "回到询盘工作流，针对完整上下文的产品匹配分数是百分之八十点零五。"
            "业务员可以核对来源后再生成报价，避免只看到一个没有证据的 AI 结论。"
        ),
        "test": True,
    },
    {
        "image": "03b-inquiry-results-16x9.png",
        "label": "07 · 报价与英文回复草稿",
        "caption": "250 件 × USD 24.80，总额 USD 6,200",
        "narration": (
            "系统生成的测试报价编号是 QT 三：数量二百五十件，单价二十四点八美元，"
            "总额六千二百美元，交期十八到二十二天。英文回复只生成草稿，必须人工审核后才能对外发送。"
        ),
        "test": True,
    },
    {
        "image": "05-quotations-16x9.png",
        "label": "08 · 报价管理",
        "caption": "正式报价、状态、版本与审计记录集中管理",
        "narration": (
            "所有报价集中进入报价管理。系统保留状态、金额和修改历史；正式报价修改会创建新版本，"
            "已接受报价不能直接覆盖。这样能让价格变化和操作责任都有记录可查。"
        ),
        "test": True,
    },
    {
        "image": "06-customers-16x9.png",
        "label": "09 · AI CRM 客户视图",
        "caption": "客户阶段、询盘、报价、联系记录与 AI 摘要关联",
        "narration": (
            "邮件、询盘和报价会沉淀到客户管理。业务员可以按阶段和等级筛选客户，"
            "查看历史沟通、报价记录、AI 客户摘要和下一步建议，形成可持续跟进的客户视图。"
        ),
    },
    {
        "image": "07-copilot-16x9.png",
        "label": "10 · Sales Copilot",
        "caption": "基于当前客户数据生成机会评分和待办建议",
        "narration": (
            "Sales Copilot 根据客户互动、询盘和报价记录生成机会评分，并整理今日待办。"
            "它可以起草跟进邮件，但建议和文本都需要业务员审核，系统不会擅自联系客户。"
        ),
    },
    {
        "image": "08-revenue-16x9.png",
        "label": "11 · Revenue Engine",
        "caption": "规则计算价格，AI 解释原因，不让模型直接定价",
        "narration": (
            "Revenue Engine 用产品基础价、数量折扣、客户等级和历史报价计算建议区间。"
            "价格由规则决定，AI 只负责解释理由和辅助分析成交概率，因此它不是自动成交保证。"
        ),
    },
    {
        "image": "09-settings-top-16x9.png",
        "label": "12 · 交付、安全与运行状态",
        "caption": "健康检查、JWT 隔离、审计、导入导出与 Docker 部署",
        "narration": (
            "设置中心可以检查数据库、向量库、模型、邮箱和文件存储状态，并管理企业默认配置。"
            "业务接口使用 JWT 和用户归属隔离，同时提供审计日志、数据导入导出和 Docker 部署能力。"
        ),
    },
    {
        "image": "01-dashboard-16x9.png",
        "label": "TRADEAI · 演示完成",
        "caption": "真实链路已经跑通，AI 结果仍需业务人员审核",
        "narration": (
            "以上就是 TradeAI 当前企业试用版的完整演示。真实邮件接入、结构化分析、"
            "RAG 来源检索、报价草稿、CRM 和销售辅助已经形成闭环。实际效果取决于企业资料和模型配置。"
        ),
    },
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    windows = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = [
        windows / ("msyhbd.ttc" if bold else "msyh.ttc"),
        windows / ("simhei.ttf" if bold else "simsun.ttc"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    return ImageFont.load_default()


def fit_font(draw: ImageDraw.ImageDraw, text: str, max_width: int, size: int, bold: bool = False):
    while size > 22:
        selected = font(size, bold)
        box = draw.textbbox((0, 0), text, font=selected)
        if box[2] - box[0] <= max_width:
            return selected
        size -= 2
    return font(size, bold)


def prepare_frame(index: int, scene: dict) -> Path:
    source = Image.open(ASSETS / scene["image"]).convert("RGB")
    source = ImageEnhance.Contrast(source).enhance(1.03)
    canvas = ImageOps.fit(source, (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle((58, 46, 920, 132), radius=26, fill=(0, 0, 0, 120))
    shadow = shadow.filter(ImageFilter.GaussianBlur(10))
    overlay = Image.alpha_composite(overlay, shadow)
    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle((66, 50, 912, 126), radius=24, fill=(14, 40, 33, 238))
    label_font = fit_font(draw, scene["label"], 770, 34, True)
    draw.text((98, 70), scene["label"], font=label_font, fill=(121, 229, 181, 255))

    if scene.get("test"):
        draw.rounded_rectangle((1640, 54, 1845, 122), radius=22, fill=(180, 83, 9, 240))
        draw.text((1681, 72), "测试数据", font=font(29, True), fill="white")

    draw.rounded_rectangle((95, 875, 1825, 1018), radius=30, fill=(7, 25, 20, 225))
    caption_font = fit_font(draw, scene["caption"], 1580, 42, True)
    bbox = draw.textbbox((0, 0), scene["caption"], font=caption_font)
    text_width = bbox[2] - bbox[0]
    draw.text(((WIDTH - text_width) / 2, 920), scene["caption"], font=caption_font, fill="white")

    frame = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    target = ASSETS / f"enterprise-prepared-{index + 1:02d}.jpg"
    frame.save(target, quality=95, subsampling=0)
    return target


def synthesize_voice(index: int, text: str) -> Path:
    output = ASSETS / f"enterprise-voice-{index + 1:02d}.mp3"
    if output.exists() and output.stat().st_size > 1024:
        return output
    for attempt in range(4):
        if output.exists():
            output.unlink()
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "edge_tts",
                "--voice",
                VOICE,
                "--rate=-4%",
                "--pitch=-3Hz",
                "--volume=+0%",
                "--text",
                text,
                "--write-media",
                str(output),
            ],
            check=False,
        )
        if result.returncode == 0 and output.exists() and output.stat().st_size > 1024:
            break
        if attempt == 3:
            raise RuntimeError(f"Voice synthesis failed after retries: scene {index + 1}")
        time.sleep(2 + attempt * 2)
    return output


def media_duration(path: Path) -> float:
    result = subprocess.run(
        [str(FFMPEG), "-hide_banner", "-i", str(path), "-f", "null", "-"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", result.stderr)
    if not match:
        raise RuntimeError(f"Unable to read duration: {path}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def make_scene(index: int, image: Path, voice: Path, duration: float) -> Path:
    output = ASSETS / f"enterprise-scene-{index + 1:02d}.mp4"
    if output.exists() and output.stat().st_size > 1024:
        return output
    frames = int(duration * FPS)
    zoom = (
        "zoompan="
        "z='min(zoom+0.00010,1.025)':"
        "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},format=yuv420p"
    )
    audio_filter = (
        "highpass=f=75,lowpass=f=12500,"
        "acompressor=threshold=-18dB:ratio=2.2:attack=18:release=160,"
        "loudnorm=I=-16:TP=-1.5:LRA=9,"
        f"apad=pad_dur=1.1,afade=t=in:st=0:d=0.18,"
        f"afade=t=out:st={duration - 0.45:.2f}:d=0.4"
    )
    subprocess.run(
        [
            str(FFMPEG),
            "-y",
            "-loop",
            "1",
            "-i",
            str(image),
            "-i",
            str(voice),
            "-filter_complex",
            f"[0:v]{zoom},fade=t=in:st=0:d=0.35,"
            f"fade=t=out:st={duration - 0.4:.2f}:d=0.4[v];[1:a]{audio_filter}[a]",
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-t",
            f"{duration:.2f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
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


def write_outputs(durations: list[float]) -> None:
    cursor = 0.0
    blocks = []
    script_lines = []
    for index, (scene, duration) in enumerate(zip(SCENES, durations, strict=True), start=1):
        end = cursor + duration
        blocks.append(
            f"{index}\n{srt_time(cursor + 0.25)} --> {srt_time(end - 0.55)}\n"
            f"{scene['narration']}\n"
        )
        script_lines.append(f"{index:02d}｜{scene['label']}\n{scene['narration']}\n")
        cursor = end
    SRT_OUTPUT.write_text("\n".join(blocks), encoding="utf-8-sig")
    SCRIPT_OUTPUT.write_text("\n".join(script_lines), encoding="utf-8-sig")


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    clips = []
    durations = []
    for index, scene in enumerate(SCENES):
        print(f"[{index + 1}/{len(SCENES)}] {scene['label']}", flush=True)
        prepared = prepare_frame(index, scene)
        voice = synthesize_voice(index, scene["narration"])
        duration = media_duration(voice) + 1.1
        durations.append(duration)
        clips.append(make_scene(index, prepared, voice, duration))

    concat_file = ASSETS / "enterprise-concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{clip.as_posix()}'" for clip in clips),
        encoding="utf-8",
    )
    subprocess.run(
        [
            str(FFMPEG),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(OUTPUT),
        ],
        check=True,
    )
    write_outputs(durations)
    print(f"Video: {OUTPUT}")
    print(f"Subtitles: {SRT_OUTPUT}")
    print(f"Script: {SCRIPT_OUTPUT}")
    print(f"Duration: {sum(durations):.2f}s")


if __name__ == "__main__":
    main()
