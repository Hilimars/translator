"""OpenAI 兼容接口的大模型客户端。

智谱（open.bigmodel.cn）、OpenAI、DeepSeek、通义千问、SiliconFlow 等任何
提供 `/chat/completions` 的服务都可以直接用。
"""
from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # 仅用于类型标注；运行时延迟导入
    import requests

log = logging.getLogger("translator.llm")

_requests: Any = None


def _get_requests() -> Any:
    """延迟导入 requests（连同 urllib3 / charset_normalizer / certifi），启动时省下约 0.1–0.3 秒。"""
    global _requests
    if _requests is None:
        import requests  # noqa: WPS433

        _requests = requests
    return _requests


class LLMError(Exception):
    """对用户友好的错误信息。"""


def extract_text(content: Any) -> str:
    """不同厂商 content 可能是字符串或分段数组，统一取出文本。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    return "" if content is None else str(content)


class LLMClient:
    def __init__(self, base_url: str = "", api_key: str = "", timeout: float = 60,
                 extra_body: dict[str, Any] | None = None):
        self._session: Any = None  # 首次请求时才创建
        self.configure(base_url, api_key, timeout, extra_body)

    @property
    def session(self) -> Any:
        if self._session is None:
            self._session = _get_requests().Session()
        return self._session

    @session.setter
    def session(self, value: Any) -> None:
        self._session = value

    def configure(self, base_url: str, api_key: str, timeout: float = 60,
                  extra_body: dict[str, Any] | None = None) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.timeout = max(5.0, float(timeout or 60))
        self.extra_body: dict[str, Any] = dict(extra_body or {})

    @property
    def chat_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    # ------------------------------------------------------------------
    def chat(self, model: str, messages: list[dict[str, Any]], *, temperature: float = 0.3,
             max_tokens: int | None = None) -> str:
        if not self.base_url:
            raise LLMError("没有填写接口地址（Base URL）")
        if not self.api_key:
            raise LLMError("没有填写 API Key，请在「设置」里填写")
        if not model:
            raise LLMError("没有填写模型名")

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens
        if self.extra_body:
            payload.update(self.extra_body)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        requests = _get_requests()
        exceptions = requests.exceptions

        last_error: Exception | None = None
        for attempt in range(2):  # 网络/限流/服务端错误自动重试一次
            try:
                resp = self.session.post(self.chat_url, headers=headers, json=payload,
                                         timeout=self.timeout)
            except exceptions.Timeout:
                last_error = LLMError(f"请求超时（{int(self.timeout)} 秒），可尝试调大超时或更换更快的模型")
            except exceptions.ProxyError:
                last_error = LLMError("代理连接失败，请检查系统代理/VPN 设置")
            except exceptions.SSLError:
                last_error = LLMError("证书校验失败，请检查网络或代理是否劫持了 HTTPS")
            except exceptions.ConnectionError:
                last_error = LLMError(f"无法连接到 {self.chat_url}，请检查网络和接口地址")
            else:
                if resp.status_code == 200:
                    return self._parse_ok(resp)
                err = self._parse_http_error(resp)
                if resp.status_code not in (408, 409, 425, 429) and resp.status_code < 500:
                    raise err  # 参数/鉴权类错误重试也没用
                last_error = err
                log.warning("接口返回 %s（第 %s 次）：%s", resp.status_code, attempt + 1, err)
            if attempt == 0:
                time.sleep(1.0)
        raise last_error or LLMError("请求失败")

    def _parse_ok(self, resp: requests.Response) -> str:
        try:
            data = resp.json()
        except ValueError as e:
            raise LLMError(f"接口返回的不是 JSON：{resp.text[:200]}") from e
        try:
            choice = data["choices"][0]
            message = choice.get("message") or {}
            text = extract_text(message.get("content"))
            if not text and isinstance(choice.get("text"), str):  # 旧版 completions 格式
                text = choice["text"]
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMError(f"接口返回格式异常：{str(data)[:200]}") from e
        if not text.strip():
            raise LLMError("模型返回了空内容，请重试或更换模型")
        return text

    @staticmethod
    def _parse_http_error(resp: requests.Response) -> LLMError:
        detail = ""
        try:
            body = resp.json()
            err = body.get("error") or {}
            if isinstance(err, dict):
                detail = str(err.get("message") or err.get("code") or "")
            if not detail:
                detail = str(body.get("message") or "")
        except ValueError:
            detail = resp.text[:300]
        code = resp.status_code
        hint = {
            400: "请求参数有误（模型名不支持该参数？可清空「附加参数」试试）",
            401: "API Key 无效或已过期",
            403: "没有权限访问该模型",
            404: "接口地址或模型名不存在，请检查 Base URL 和模型名",
            429: "请求过于频繁或额度不足，稍后再试",
        }.get(code, f"服务端错误 {code}")
        return LLMError(f"{hint}" + (f"：{detail}" if detail else ""))

    # ------------------------------------------------------------------
    @staticmethod
    def image_content(prompt: str, png_base64: str, mime: str = "image/png") -> list[dict[str, Any]]:
        return [
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{png_base64}"}},
            {"type": "text", "text": prompt},
        ]

    def ping(self, model: str, *, with_image: bool = False, png_base64: str = "") -> tuple[bool, str]:
        """设置页「测试连接」用。返回 (是否成功, 模型回复或错误信息)。"""
        try:
            if with_image:
                content = self.image_content(
                    "This is a connectivity test. Reply with exactly: OK", png_base64)
                messages = [{"role": "user", "content": content}]
            else:
                messages = [{"role": "user", "content": "This is a connectivity test. Reply with exactly: OK"}]
            text = self.chat(model, messages, temperature=0)
            return True, text.strip()[:80]
        except LLMError as e:
            return False, str(e)
        except Exception as e:  # 兜底
            log.exception("测试连接失败")
            return False, f"{type(e).__name__}: {e}"
