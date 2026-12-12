"""配置：默认值、JSON 持久化、语言表。"""
from __future__ import annotations

import json
import logging
import ntpath
import os
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

log = logging.getLogger("translator.config")

# (代码, 中文名, 英文名) —— 英文名用于提示词
LANGUAGES: list[tuple[str, str, str]] = [
    ("en", "英语", "English"),
    ("ja", "日语", "Japanese"),
    ("ko", "韩语", "Korean"),
    ("es", "西班牙语", "Spanish"),
    ("pt", "葡萄牙语", "Portuguese"),
    ("pt-BR", "葡萄牙语（巴西）", "Brazilian Portuguese"),
    ("fr", "法语", "French"),
    ("de", "德语", "German"),
    ("ru", "俄语", "Russian"),
    ("th", "泰语", "Thai"),
    ("vi", "越南语", "Vietnamese"),
    ("id", "印尼语", "Indonesian"),
    ("ms", "马来语", "Malay"),
    ("tr", "土耳其语", "Turkish"),
    ("it", "意大利语", "Italian"),
    ("pl", "波兰语", "Polish"),
    ("ar", "阿拉伯语", "Arabic"),
]
LANGUAGE_BY_CODE: dict[str, tuple[str, str]] = {c: (zh, en) for c, zh, en in LANGUAGES}

# 输入方式：(代码, 显示名, 说明)
INPUT_MODES: list[tuple[str, str, str]] = [
    ("paste", "剪贴板粘贴（推荐）", "通过 Ctrl+V 瞬间输入到文本框/聊天框，支持任意语言；译文同时保留在剪贴板，若反作弊游戏拦截可直接手动 Ctrl+V"),
    ("type", "模拟键入", "逐字模拟键盘输入，适合禁用 Ctrl+V 粘贴的游戏"),
    ("msg", "窗口消息（WM_CHAR）", "直接向目标焦点输入框投递字符消息，不走模拟键盘，适合屏蔽 SendInput 的部分窗口/游戏"),
    ("copy", "仅复制", "只复制到剪贴板并切回目标窗口，由你按 Ctrl+V 粘贴（反作弊游戏最稳、零风险）"),
]

PET_SIZES = (("small", "小", 120), ("medium", "中", 160), ("large", "大", 208))

DEFAULTS: dict[str, Any] = {
    "api": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "api_key": "",
        "vision_model": "glm-4.6v-flash",
        "text_model": "glm-4.5-flash",
        "extra_body": {"thinking": {"type": "disabled"}},
        "timeout": 60,
    },
    "hotkeys": {
        "capture": "alt+t",
        "input": "alt+e",
        "recapture": "alt+s",
    },
    "target_language": "en",
    "auto_copy": True,               # Alt+E 翻译完成后自动复制到剪贴板，切回游戏直接 Ctrl+V
    "input_mode": "copy",
    "pre_enter": False,
    "auto_send": False,
    "restore_clipboard": False,
    "input_popup_no_focus": False,   # 输入弹窗不抢游戏焦点（实验性，见 winutil.FocusBinding）
    "upscale": 2,
    "font_size": 13,
    "auto_refresh": 0,  # 秒；0 = 关闭
    "last_region": None,  # [x, y, w, h]
    "show_tray_message": True,
    "pet": {"enabled": True, "size": "medium", "animated": True, "position": None, "hidden_apps": []},
}


def pet_hidden_apps(value: Any) -> list[str]:
    """读取去重后的 Windows 应用路径，保留路径原本的大小写。"""
    if not isinstance(value, list):
        return []
    paths = {ntpath.normcase(path): path for path in value if isinstance(path, str) and path}
    return list(paths.values())


def app_dir() -> Path:
    """程序所在目录（打包后的 exe 目录，或源码根目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def user_config_dir() -> Path:
    """跨版本持久化的本地配置目录（更新/替换程序文件夹后设置依然保留）。"""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
        return base / "GameTranslator"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "GameTranslator"


def _low_integrity_config_dir() -> Path:
    """受限权限（Low 完整性）下可写的持久化目录（AppData\\LocalLow）。"""
    return Path.home() / "AppData" / "LocalLow" / "GameTranslator"


def _is_dir_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".write_probe_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _config_score(path: Path) -> tuple[int, float]:
    """给旧配置打分：优先保留已填写 API Key 的文件，其次按最后修改时间最新。"""
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            return -1, 0.0
        api = raw.get("api")
        has_key = 1 if isinstance(api, dict) and bool((api.get("api_key") or "").strip()) else 0
        return has_key, path.stat().st_mtime
    except (OSError, ValueError):
        return -1, 0.0


def _migrate_config(src: Path, dst: Path) -> bool:
    """把旧配置文件原子复制到持久化路径，保留全部用户设置。"""
    try:
        content = src.read_text(encoding="utf-8-sig")
        json.loads(content)  # 确认旧文件是合法 JSON，不把坏文件拷过去
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(dst.suffix + f".{os.getpid()}.tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, dst)
        log.info("已从 %s 读取并迁移本地设置到 %s", src, dst)
        return True
    except (OSError, ValueError) as e:
        log.warning("迁移配置文件 %s -> %s 失败：%s", src, dst, e)
        return False


def _legacy_config_candidates(exclude: Path) -> list[Path]:
    """按优先级列出旧版本或受限模式下可能存在的配置文件。"""
    raw: list[Path] = [app_dir() / "config.json"]
    if sys.platform == "win32":
        raw.append(_low_integrity_config_dir() / "config.json")
    raw.append(Path.home() / ".gametranslator" / "config.json")
    seen: set[Path] = set()
    try:
        ex_res = exclude.resolve()
    except OSError:
        ex_res = exclude
    out: list[Path] = []
    for p in raw:
        try:
            res = p.resolve()
        except OSError:
            res = p
        if res == ex_res or res in seen:
            continue
        seen.add(res)
        out.append(p)
    return out


def _best_existing_config(candidates: list[Path]) -> Path | None:
    scored: list[tuple[tuple[int, float], Path]] = []
    for p in candidates:
        if p.is_file():
            score = _config_score(p)
            if score[0] >= 0:
                scored.append((score, p))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[0][1]


def default_config_path() -> Path:
    """返回本地持久化配置文件路径，并在首次切换时自动迁移旧版配置。

    默认保存到系统用户配置目录（Windows 为 ``%APPDATA%\\GameTranslator\\config.json``），
    程序升级、解压到新文件夹或重新打包都不会丢失 ``base_url``、``api_key`` 等任何设置。
    """
    env = os.environ.get("GAMETRANSLATOR_CONFIG")
    if env:
        return Path(env).expanduser().resolve()

    primary = user_config_dir() / "config.json"
    if _is_dir_writable(primary.parent):
        if not primary.exists():
            legacy = _best_existing_config(_legacy_config_candidates(primary))
            if legacy is not None:
                _migrate_config(legacy, primary)
        return primary

    # 主配置目录不可写（例如受限/低完整性进程无法写 %APPDATA%）：
    # 依次退回 LocalLow（仍跨版本保留）和程序目录；若主目录已有配置（Low 可读），同步过来。
    fallbacks: list[Path] = []
    if sys.platform == "win32":
        fallbacks.append(_low_integrity_config_dir() / "config.json")
    fallbacks.append(app_dir() / "config.json")

    chosen = fallbacks[-1]
    for fb in fallbacks:
        if _is_dir_writable(fb.parent):
            chosen = fb
            break

    if primary.is_file():
        need_sync = not chosen.exists()
        if not need_sync:
            try:
                need_sync = primary.stat().st_mtime > chosen.stat().st_mtime
            except OSError:
                need_sync = False
        if need_sync:
            _migrate_config(primary, chosen)
    elif not chosen.exists():
        legacy = _best_existing_config(_legacy_config_candidates(chosen))
        if legacy is not None:
            _migrate_config(legacy, chosen)

    log.warning("默认用户配置目录 %s 不可写，配置改用 %s", primary.parent, chosen)
    return chosen


class Config:
    """带点路径访问的配置对象：cfg["api.api_key"]。"""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else default_config_path()
        self.data: dict[str, Any] = deepcopy(DEFAULTS)
        self.load()

    # ---- 持久化 ----
    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            # utf-8-sig：兼容记事本/PowerShell 保存的带 BOM 文件
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            log.error("配置文件 %s 无法读取，使用默认配置：%s", self.path, e)
            return
        if isinstance(raw, dict):
            self._merge(raw, self.data)

    @staticmethod
    def _merge(src: dict, dst: dict, depth: int = 0) -> None:
        """旧配置与默认值合并：只递归一层（各分组），分组内部的值整体覆盖。

        这样新增的默认分组/字段会自动补齐，而像 ``api.extra_body`` 这种用户显式填写的对象
        不会被和默认值搅在一起。
        """
        for k, v in src.items():
            if depth == 0 and isinstance(v, dict) and isinstance(dst.get(k), dict):
                Config._merge(v, dst[k], depth + 1)
            else:
                dst[k] = v

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---- 访问 ----
    def __getitem__(self, key: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def __setitem__(self, key: str, value: Any) -> None:
        parts = key.split(".")
        node = self.data
        for part in parts[:-1]:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[parts[-1]] = value

    def setdefault_key(self, key: str, value: Any) -> None:
        if key not in self:  # type: ignore[arg-type]
            self[key] = value

    def __contains__(self, key: str) -> bool:
        node: Any = self.data
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return False
            node = node[part]
        return True

    # ---- 便捷属性 ----
    def language_name(self, code: str | None = None) -> str:
        code = code or self["target_language"]
        return LANGUAGE_BY_CODE.get(code, (code, code))[1]

    def reset(self) -> None:
        self.data = deepcopy(DEFAULTS)
