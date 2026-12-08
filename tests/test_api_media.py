import io
import http.client
import json
import socket
import ssl
import urllib.error
import urllib.request

import pytest
from PIL import Image

from distillr.api import ModelClient, ModelConfig
from distillr.errors import UserError
from distillr.media import prepare_images, spans


def test_long_image_has_no_gaps_and_original_unchanged(tmp_path):
    source = tmp_path / "source.png"
    image = Image.new("RGB", (500, 4700), "white")
    image.putpixel((20, 1800), (200, 0, 0))
    image.save(source)
    original = source.read_bytes()
    paths = prepare_images(source, tmp_path / "private")
    regions = list(spans(4700))
    assert len(paths) == len(regions) == 3
    assert regions[0][0] == 0 and regions[-1][1] == 4700
    assert all(right[0] < left[1] for left, right in zip(regions, regions[1:]))
    assert source.read_bytes() == original
    for path in paths:
        with Image.open(path) as part:
            assert part.height <= 1700
            assert part.width == 500


def test_api_key_not_in_config_repr():
    secret = "not-a-real-secret"
    assert secret not in repr(ModelConfig(secret))


def test_request_uses_bounded_tokens_without_thinking(monkeypatch):
    client = ModelClient(ModelConfig("not-real", thinking=False))
    captured = {}
    def response(path, data):
        captured.update(data)
        return {"choices": [{"finish_reason": "stop", "message": {"content": '{"ok":true}'}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17}}
    monkeypatch.setattr(client, "_request", response)
    assert client.complete_json("return json", "test", max_tokens=128) == {"ok": True}
    assert captured["max_tokens"] == 128
    assert captured["thinking"] == {"type": "disabled"}
    assert client.usage["total_tokens"] == 17


def test_truncated_json_not_applied(monkeypatch):
    client = ModelClient(ModelConfig("not-real"))
    monkeypatch.setattr(client, "_request", lambda *_: {
        "choices": [{"finish_reason": "length", "message": {"content": '{"incomplete":'}}]})
    with pytest.raises(UserError, match="上限"):
        client.complete_json("json", "test")


def test_auth_error_body_and_secret_not_exposed(monkeypatch):
    secret = "not-a-real-secret"
    class FailingOpener:
        def open(self, *args, **kwargs):
            raise urllib.error.HTTPError("https://api.deepseek.com", 401,
                secret, {}, io.BytesIO(secret.encode()))
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: FailingOpener())
    client = ModelClient(ModelConfig(secret))
    with pytest.raises(UserError) as caught:
        client.list_models()
    assert secret not in str(caught.value)
    assert "key" in str(caught.value)


def test_insecure_endpoint_is_rejected():
    client = ModelClient(ModelConfig("not-real", base_url="http://example.com"))
    with pytest.raises(UserError, match="HTTPS"):
        client.list_models()


def test_incomplete_response_is_reported_without_retry_or_content(monkeypatch):
    calls = []
    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self, *args):
            raise http.client.IncompleteRead(b"private-response")
    class Opener:
        def open(self, *args, **kwargs):
            calls.append(1)
            return Response()
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: Opener())
    with pytest.raises(UserError, match="中断") as caught:
        ModelClient(ModelConfig("not-real")).list_models()
    assert "private-response" not in str(caught.value)
    assert len(calls) == 1


@pytest.mark.parametrize("reason, expected", [
    (ssl.SSLCertVerificationError(1, "private-error-body"), "证书验证"),
    (socket.gaierror(-2, "private-error-body"), "DNS"),
    (PermissionError(13, "private-error-body"), "系统拒绝"),
    (ConnectionRefusedError(10061, "private-error-body"), "连接被拒绝"),
    (ConnectionResetError(10054, "private-error-body"), "中断"),
    (TimeoutError("private-error-body"), "超时"),
])
def test_network_error_is_actionable_without_exposing_details(monkeypatch, reason, expected):
    calls = []
    class FailingOpener:
        def open(self, *args, **kwargs):
            calls.append(1)
            raise urllib.error.URLError(reason)
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: FailingOpener())
    client = ModelClient(ModelConfig("not-a-real-secret"))
    with pytest.raises(UserError) as caught:
        client.list_models()
    assert expected in str(caught.value)
    assert "private-error-body" not in str(caught.value)
    assert "not-a-real-secret" not in str(caught.value)
    assert len(calls) == 1


def test_image_batch_limit_prevents_request(tmp_path, monkeypatch):
    path = tmp_path / "synthetic.png"
    Image.new("RGB", (20, 20), "white").save(path)
    client = ModelClient(ModelConfig("not-real"))
    calls = []
    monkeypatch.setattr(client, "_request", lambda *args: calls.append(args))
    with pytest.raises(UserError, match="20"):
        client.complete_json("return json", "test", images=[path] * 21)
    assert not calls
