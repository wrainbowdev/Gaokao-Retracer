"""只请求模型列表的连接诊断；不生成内容，不输出密钥或异常正文。"""

import argparse
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from distillr.api import ModelClient, ModelConfig
from distillr.errors import UserError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    key = args.key_file.read_text(encoding="utf-8-sig").strip()
    report = {"kind": "models-only-connection-diagnostic", "generation_requests": 0,
              "tls_verification": True, "proxy": {}}
    for scheme, value in urllib.request.getproxies().items():
        if scheme not in {"http", "https"}:
            continue
        try:
            parsed = urllib.parse.urlsplit(value if "://" in value else "http://" + value)
            report["proxy"][scheme] = {"loopback": parsed.hostname in {"127.0.0.1", "localhost", "::1"},
                                       "port": parsed.port}
        except ValueError:
            report["proxy"][scheme] = {"invalid": True}
    report["ca_certificates"] = ssl.create_default_context().cert_store_stats()
    original = urllib.request.OpenerDirector.open

    def traced(opener, *a, **kw):
        try:
            return original(opener, *a, **kw)
        except Exception as exc:
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            report["error_type"] = type(exc).__name__
            report["reason_type"] = type(reason).__name__
            for name in ("errno", "winerror", "verify_code"):
                value = getattr(reason, name, None)
                if isinstance(value, int):
                    report[name] = value
            if isinstance(exc, urllib.error.HTTPError):
                report["http_status"] = exc.code
            raise

    urllib.request.OpenerDirector.open = traced
    try:
        client = ModelClient(ModelConfig(key, timeout=20))
        models = client.list_models()
        report.update(success=True, configured_model_available=any(m.get("id") == client.config.model for m in models))
    except UserError as exc:
        report.update(success=False, message=str(exc))
    finally:
        urllib.request.OpenerDirector.open = original
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
