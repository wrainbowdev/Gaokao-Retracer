"""不记录请求正文或认证信息、不自动重试的模型接口。"""

from __future__ import annotations

import base64
import http.client
import json
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .errors import UserError
from .library import parse_json
from .fileio import bounded_read

MAX_REQUEST_BYTES = 48 * 1024 * 1024


def _encode_request(data):
    body = bytearray()
    for chunk in json.JSONEncoder(ensure_ascii=False).iterencode(data):
        encoded = chunk.encode("utf-8")
        if len(body) + len(encoded) > MAX_REQUEST_BYTES:
            raise UserError("本批图片编码后超过 48 MB，请减少片段或裁切后发送。")
        body.extend(encoded)
    return body


@dataclass
class ModelConfig:
    api_key: str = field(default="", repr=False)
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-flash"
    max_tokens: int = 16384
    thinking: bool = True
    timeout: int = 120
    reasoning_effort: str = "high"


class ModelClient:
    def __init__(self, config: ModelConfig):
        self.config = config
        self.usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        self.last_network_error = {}

    def _request(self, path: str, data=None):
        config = self.config
        self.last_network_error = {}
        if not config.api_key.strip() or any(c.isspace() for c in config.api_key):
            raise UserError("请在模型设置中输入有效 API key。")
        base = config.base_url.rstrip("/")
        url = urllib.parse.urlsplit(base)
        if (url.scheme != "https" and not
                (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"})):
            raise UserError("模型服务地址必须使用 HTTPS。")
        if not url.hostname or url.username or url.password or url.query or url.fragment:
            raise UserError("模型服务地址格式无效。")
        headers = {"Authorization": "Bearer " + config.api_key, "Content-Type": "application/json"}
        body = _encode_request(data) if data is not None else None
        request = urllib.request.Request(base + path, data=body, headers=headers,
                                         method="POST" if body is not None else "GET")
        # 禁止跳转，避免认证信息被重定向到别的服务。
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=config.timeout) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise UserError("模型响应超过本地限制，未保存该响应。")
                return parse_json(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            logger = getattr(self, "diagnostics", None)
            if logger:
                logger.event("http_failure", http_status=exc.code)
            messages = {401: "API key 无效或未获授权。", 402: "模型账户余额不足。",
                        403: "模型服务拒绝访问，请检查账号和权限。",
                        429: "请求受限，请稍后手动重试。",
                        400: "模型拒绝请求，请检查模型名称、图片支持与输出设置。",
                        404: "未找到模型接口，请检查服务地址和模型名称。",
                        407: "代理服务器要求认证，请检查系统代理。"}
            raise UserError(messages.get(exc.code, f"模型服务返回 HTTP {exc.code}，请稍后手动重试。")) from None
        except (urllib.error.URLError, OSError, http.client.IncompleteRead) as exc:
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            self.last_network_error = {"type": type(reason).__name__}
            trace = getattr(reason, "__traceback__", None)
            frames = []
            while trace is not None:
                code = trace.tb_frame.f_code
                frames.append(f"{Path(code.co_filename).name}:{trace.tb_lineno}:{code.co_name}")
                trace = trace.tb_next
            self.last_network_error["frames"] = frames[-12:]
            logger = getattr(self, "diagnostics", None)
            if logger:
                logger.event("network_failure", code="model_error", status=getattr(reason, "winerror", None) or getattr(reason, "errno", 0) or 0)
            for name in ("errno", "winerror", "verify_code"):
                value = getattr(reason, name, None)
                if isinstance(value, int):
                    self.last_network_error[name] = value
            if isinstance(reason, ssl.SSLCertVerificationError):
                message = "TLS 证书验证失败。请检查系统时间及代理证书。"
            elif isinstance(reason, ssl.SSLError):
                message = "TLS 安全连接失败。请检查系统代理和网络连接。"
            elif isinstance(reason, socket.gaierror):
                message = "无法解析服务或代理地址，请检查网络、DNS 和系统代理。"
            elif isinstance(reason, PermissionError):
                message = "网络访问被系统拒绝，请检查程序的网络访问权限和运行环境。"
            elif isinstance(reason, ConnectionRefusedError):
                message = "连接被拒绝。请检查服务地址，以及系统代理是否正在运行。"
            elif isinstance(reason, (ConnectionResetError, http.client.IncompleteRead)):
                message = "连接被服务或代理中断，请检查系统代理和网络连接。"
            elif isinstance(reason, TimeoutError):
                message = "连接超时。请检查网络和系统代理，稍后手动重试。"
            elif isinstance(reason, FileNotFoundError):
                message = "程序缺少连接所需文件，请重新解压完整程序后重试。"
            else:
                message = "连接模型服务失败，请检查服务地址、网络和系统代理。"
            raise UserError(message + "") from None
        except UnicodeError:
            raise UserError("模型服务返回了无效编码。") from None

    def list_models(self) -> list[dict]:
        result = self._request("/models")
        if not isinstance(result, dict) or not isinstance(result.get("data"), list):
            raise UserError("服务没有返回有效的模型列表。")
        return result["data"]

    def complete_json(self, system: str, user: str, *, images: list[Path] | None = None,
                      max_tokens: int | None = None) -> dict:
        content = user
        if images:
            content = [{"type": "text", "text": user}]
            if len(images) > 20:
                raise UserError("每批最多发送 20 张已预览的图片，请分批处理。")
            limit = 8 * 1024 * 1024
            # 编码前预检整批；保留足够的协议字段开销，读取时再次限界以防文件增长。
            base_size = len(json.dumps([system, user, self.config.model], ensure_ascii=False).encode("utf-8")) + 4096
            sizes = [path.stat().st_size for path in images]
            if any(size > limit for size in sizes):
                raise UserError("图片超过单张 8 MB 限制，请先分段或缩小。")
            if base_size + sum(4 * ((size + 2) // 3) + 256 for size in sizes) > MAX_REQUEST_BYTES:
                raise UserError("本批图片编码后超过 48 MB，请减少片段或裁切后发送。")
            encoded_size = base_size
            for path in images:
                raw = bounded_read(path, limit, "图片超过单张 8 MB 限制，请先分段或缩小。")
                encoded_size += 4 * ((len(raw) + 2) // 3) + 256
                if encoded_size > MAX_REQUEST_BYTES:
                    raise UserError("本批图片编码后超过 48 MB，请减少片段或裁切后发送。")
                mime = "image/png" if raw.startswith(b"\x89PNG") else "image/jpeg"
                content.append({"type": "image_url", "image_url": {
                    "url": f"data:{mime};base64," + base64.b64encode(raw).decode("ascii"),
                    "detail": "original",
                }})
        payload = {"model": self.config.model,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
                   "response_format": {"type": "json_object"},
                   "max_tokens": max_tokens or self.config.max_tokens,
                   "stream": False}
        host = urllib.parse.urlsplit(self.config.base_url).hostname or ""
        if host == "api.deepseek.com":
            payload["thinking"] = {"type": "enabled" if self.config.thinking else "disabled"}
            if self.config.thinking:
                if self.config.reasoning_effort not in {"low", "high", "max"}:
                    raise UserError("请选择 low、high 或 max 思考强度。")
                payload["reasoning_effort"] = self.config.reasoning_effort
        logger = getattr(self, "diagnostics", None)
        if logger:
            logger.event("model_request", images=len(images or []))
        try:
            result = self._request("/chat/completions", payload)
        except UserError:
            if logger:
                logger.event("model_failure", code="model_error")
            raise
        if not isinstance(result, dict):
            raise UserError("模型服务返回了无效响应。")
        usage = result.get("usage", {})
        if not isinstance(usage, dict):
            usage = {}
        self.usage["calls"] += 1
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = usage.get(key, 0)
            self.usage[key] += value if isinstance(value, int) else 0
        if logger:
            logger.event("model_response", calls=self.usage["calls"],
                         prompt_tokens=self.usage["prompt_tokens"], completion_tokens=self.usage["completion_tokens"])
        try:
            choice = result["choices"][0]
            if choice.get("finish_reason") == "length":
                raise UserError("输出达到长度上限，结果未采纳。请减少本批资料或提高输出上限后手动重试。")
            response = parse_json(choice["message"]["content"])
            if not isinstance(response, dict):
                raise UserError("模型没有返回 JSON 对象，未采纳结果。")
            return response
        except (KeyError, IndexError, TypeError):
            raise UserError("模型响应结构无效，未采纳结果。") from None
