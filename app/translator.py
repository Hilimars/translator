"""翻译提示词与翻译流程（截图 → 中文；中文 → 目标语言）。"""
from __future__ import annotations

import json
import re
import unicodedata

from .llm import LLMClient, LLMError

# 截图 → 中文
SCREENSHOT_PROMPT = """你是一名游戏截图翻译助手。按从上到下的顺序读取框选范围内的文字，并翻译成简体中文。
- 聊天、提示、菜单和标签都要翻译。即使只有一个词、几个字、缩写，或没有玩家名，也要单独翻译。
- 同一条消息可能混用多种语言，甚至在一个词或短语中切换。识别每个片段，翻译所有外语片段，再按整条消息的意思组织成自然的中文。已有中文融入整句。混合语言的 language 写 mul。
- 按游戏语境翻译，保留语气、数字、时间和表情。已知专名用通行中文名。单独出现的外语人名可音译。
- 只有明确的发言者名或队伍标记才放在 speaker 里并保留原样。系统消息的 speaker 写为 [系统]。没有发言者时写空字符串。
- source 是读到的原文正文，language 是原文语言代码（如 en、ja、zh，不确定时用 und），translation 是中文译文。
- keep 列出译文中有意保留的原文标识符，例如玩家 ID、地图点位和 FPS 等通用缩写。普通词句仍要翻译。没有保留项时写空数组。
- 对外语正文给出中文含义，例如 gg → 打得好，待って → 等一下，Loading → 加载中。看不清的字用 [看不清] 标注。
只输出以下格式的 JSON，无文字时输出 {"lines":[]}。
{"lines":[{"speaker":"","source":"待って","language":"ja","translation":"等一下","keep":[]},{"speaker":"Player1","source":"先集合して then push mid","language":"mul","translation":"先集合，再推中路","keep":[]},{"speaker":"","source":"FPS drop やばい","language":"mul","translation":"FPS 掉得太厉害了","keep":["FPS"]}]}"""

_SCREENSHOT_RETRY = "\n请重新读图，逐条核对译文。同一条消息中的每个外语片段都要译成中文，包括短词和缩写。若无法按 JSON 输出，直接逐行输出简体中文译文。"

# 中文 → 目标语言
TEXT_PROMPT = """你是游戏聊天翻译。请把下面的中文翻译成地道的{lang}，要求：
- 像本地玩家在游戏里打字那样自然、简短、口语化；
- 游戏术语用该语言玩家常用的说法或缩写（例如 推塔→push，打野→jungle，集合→group up）；
- 保留数字、玩家名和表情；
- 单字、单词和短指令也要译成{lang}；
- 只输出翻译结果，不要解释，不要加引号，不要附上原文。

中文：
{zh}"""

_PREFIX_RE = re.compile(r"^\s*(?:译文|翻译|结果|translation|translated text)\s*[:：]\s*", re.IGNORECASE)
_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")
_LATIN_WORD_RE = re.compile(r"[a-zà-öø-ÿ]{2,}(?:['’][a-zà-öø-ÿ]+)*")


def clean_output(text: str) -> str:
    """去掉模型偶尔加的代码块、引号、以及「译文：」之类的前缀。"""
    if not text:
        return ""
    out = text.strip()
    if out.startswith("```"):
        out = _FENCE_RE.sub("", out).strip()
    m = _PREFIX_RE.match(out)
    if m:
        out = out[m.end():].strip()
    if len(out) >= 2 and (out[0] + out[-1]) in _QUOTE_PAIRS:
        out = out[1:-1].strip()
    return out


_QUOTE_PAIRS = ('""', "''", "“”", "‘’", "「」", "『』", "‘'", "’‘")


def _words(text: str) -> str:
    """比较正文时忽略大小写、标点、空格和全半角差异。"""
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum())


def _is_han(char: str) -> bool:
    return unicodedata.name(char, "").startswith(("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH"))


def _without_kept_identifiers(text: str, keep: list[str]) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    # 保留项按完整标识符匹配，避免从普通英语单词中误删同名缩写。
    for name in keep:
        literal = re.escape(unicodedata.normalize("NFKC", name.strip()).casefold())
        if literal:
            text = re.sub(rf"(?<![a-z0-9_]){literal}(?![a-z0-9_])", " ", text)
    return text


def _has_non_han_script(text: str) -> bool:
    return any(ch.isalpha() and not _is_han(ch) and not unicodedata.name(ch, "").startswith("LATIN ")
               for ch in text)


def _screenshot_output(raw: str) -> tuple[str, bool]:
    """返回可显示的译文和是否需要重试。"""
    text = clean_output(raw)
    try:
        response = json.loads(text)
    except ValueError:
        if text.startswith("{") or re.match(r'^\[\s*[{\"]', text) or not any(_is_han(ch) for ch in text):
            return "", True
        return text, _has_non_han_script(text)

    lines = response.get("lines") if isinstance(response, dict) else response
    if not isinstance(lines, list):
        return "", True
    if not lines:
        return "（没有检测到文字）", False

    output: list[str] = []
    needs_retry = False
    for line in lines:
        if not isinstance(line, dict):
            needs_retry = True
            continue
        translation = line.get("translation")
        if not isinstance(translation, str) or not translation.strip():
            needs_retry = True
            continue
        translation = translation.strip()
        speaker, source, language = (str(line.get(key) or "").strip() for key in ("speaker", "source", "language"))
        keep = line.get("keep", [])
        keep = [name for name in keep if isinstance(name, str)] if isinstance(keep, list) else []
        lang = language.lower().replace("_", "-").split("-", 1)[0]
        original = _without_kept_identifiers(source, keep)
        translated = _without_kept_identifiers(translation, keep)
        if not source and any(ch.isalpha() for ch in translated) and not any(_is_han(ch) for ch in translated):
            needs_retry = True
            continue
        words = _words(original)
        if words == _words(translated):
            letters = [ch for ch in words if ch.isalpha()]
            if letters and lang not in ("zh", "cmn", "yue") and (
                lang not in ("", "mul", "und") or any(not _is_han(ch) for ch in letters)
            ):
                needs_retry = True
                continue
        if set(_LATIN_WORD_RE.findall(original)).intersection(_LATIN_WORD_RE.findall(translated)) or (
            _has_non_han_script(original) and _has_non_han_script(translated)
        ):
            needs_retry = True
            if not any(_is_han(ch) for ch in translation):
                continue
        output.append(f"{speaker}：{translation}" if speaker else translation)
    return "\n".join(output), needs_retry


class Translator:
    def __init__(self, client: LLMClient):
        self.client = client

    def translate_screenshot(self, png_base64: str, model: str) -> str:
        partial = ""
        for prompt in (SCREENSHOT_PROMPT, SCREENSHOT_PROMPT + _SCREENSHOT_RETRY):
            messages = [{"role": "user", "content": self.client.image_content(prompt, png_base64)}]
            try:
                raw = self.client.chat(model, messages, temperature=0.1, max_tokens=3000)
            except LLMError:
                if partial:
                    break
                raise
            result, needs_retry = _screenshot_output(raw)
            if not needs_retry:
                if partial and result == "（没有检测到文字）":
                    break
                return result
            if result and (not partial or len(result.splitlines()) >= len(partial.splitlines())):
                partial = result
        if partial:
            return partial + "\n（部分文字可能未译）"
        raise LLMError("视觉模型未返回可用的中文译文，请重试或更换视觉模型")

    def translate_text(self, zh_text: str, lang_english: str, model: str) -> str:
        zh = (zh_text or "").strip()
        if not zh:
            return ""
        prompt = TEXT_PROMPT.format(lang=lang_english, zh=zh)
        words = _words(zh)
        has_han = any(_is_han(ch) for ch in words)
        for suffix in ("", f"\n\n请翻译上面这段文字，并确认结果使用{lang_english}。"):
            messages = [{"role": "user", "content": prompt + suffix}]
            out = clean_output(self.client.chat(model, messages, temperature=0.2, max_tokens=1000))
            if out and (_words(out) != words or not has_han):
                return out
        raise LLMError(f"模型未返回可用的{lang_english}译文，请重试或更换文字模型")
