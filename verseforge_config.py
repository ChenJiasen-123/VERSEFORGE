"""Persistent non-sensitive configuration store for the `verseforge` PowerShell CLI."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "var" / "verseforge_config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "studio_port": 8765,
    "preview_port": 8766,
    "window_mode": "app",  # app | browser | none
    "auto_open": True,
    "error_window": True,
    "genre": "modern",
    "style_mode": "rpe_v6",
    "expansion_mode": "expand_v1",
    "expansion_model": "deepseek-reasoner",
    "auto_polish": False,
    "ga_generations": 3,
    "ga_population": 3,
    "voice_engine": "auto",
    "sdk_root": r"C:\Users\Linza\Documents\sdk(2)(1)\sdk",
    "body_profile": str((REPO_ROOT / "examples" / "body-profile-sdk.json").resolve()),
    "body_source": "forms",  # 默认使用真实 22 式；llm 为显式选择
    "form_catalog": "",  # 空值自动查找环境变量、poem_action_package 及 third_party/poem_action_package
    "robot_mode": "simulate",  # live | simulate | build-only
    "transport": "auto",
    "host": "",
    "user": "robot",
    "port": 22,
    "identity": "",
    "password_env": "VF_ROBOT_SSH_PASSWORD",
    "remote_sdk": "/workspace/sdk(2)(1)/sdk",
    "remote_root": "/workspace/verseforge-programs",
    "domain_id": 100,
    "dds_profile": "",
    "strict_hardware_review": False,
    "fast_simulate": False,
}

ALLOWED_CONFIG_KEYS = set(DEFAULT_CONFIG)
FORBIDDEN_SECRET_PATTERNS = ("password", "api_key", "apikey", "secret", "token", "private_key")


def _check_not_secret_key(key: str) -> None:
    lower = key.lower()
    if key == "password_env":
        return
    if any(pat in lower for pat in FORBIDDEN_SECRET_PATTERNS):
        raise ValueError(f"安全限制：不允许在配置中保存密钥或密码字段 ({key})")


def _coerce_value(key: str, raw: Any) -> Any:
    if key not in ALLOWED_CONFIG_KEYS:
        raise ValueError(f"未知配置项：{key}（可选：{', '.join(sorted(ALLOWED_CONFIG_KEYS))}）")
    default = DEFAULT_CONFIG[key]
    if isinstance(default, bool):
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"配置项 {key} 须为布尔值 (true/false)")
    if isinstance(default, int):
        val = int(raw)
        if key in ("studio_port", "preview_port", "port") and not 1 <= val <= 65535:
            raise ValueError(f"端口 {key} 须在 1—65535")
        if key == "ga_generations" and not 1 <= val <= 5:
            raise ValueError("ga_generations 须在 1—5")
        if key == "ga_population" and not 2 <= val <= 6:
            raise ValueError("ga_population 须在 2—6")
        if key == "domain_id" and not 0 <= val <= 232:
            raise ValueError("domain_id 须在 0—232")
        return val
    text = str(raw).strip()
    validators = {
        "body_source": ("forms", "llm"),
        "window_mode": ("app", "browser", "none"),
        "genre": ("auto", "modern", "gushi", "wujue", "qijue", "wulv", "qilv", "ci"),
        "style_mode": ("rpe_v6", "vfse_v2", "rpe_v4", "standard"),
        "expansion_mode": ("expand_v1", "native_studio", "none"),
        "expansion_model": ("default", "deepseek-reasoner", "deepseek-chat", "deepseek-flash"),
        "voice_engine": ("auto", "xiamu", "sapi", "mock"),
        "robot_mode": ("live", "simulate", "build-only"),
        "transport": ("auto", "native", "gateway"),
    }
    if key in validators and text not in validators[key]:
        raise ValueError(f"配置项 {key} 须为以下之一：{', '.join(validators[key])}")
    return text


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path or DEFAULT_CONFIG_PATH)
    merged = copy.deepcopy(DEFAULT_CONFIG)
    if cfg_path.is_file():
        data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            for key, val in data.items():
                if key in ALLOWED_CONFIG_KEYS:
                    try:
                        merged[key] = _coerce_value(key, val)
                    except ValueError:
                        pass
    return merged


def save_config(config: dict[str, Any], path: Path | None = None) -> Path:
    cfg_path = Path(path or DEFAULT_CONFIG_PATH)
    clean: dict[str, Any] = {}
    for key in sorted(ALLOWED_CONFIG_KEYS):
        _check_not_secret_key(key)
        clean[key] = _coerce_value(key, config.get(key, DEFAULT_CONFIG[key]))
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(cfg_path)
    return cfg_path


def update_config(assignments: list[str], path: Path | None = None) -> dict[str, Any]:
    current = load_config(path)
    for item in assignments:
        if "=" not in item:
            raise ValueError(f"配置格式须为 KEY=VALUE：{item}")
        key, raw = item.split("=", 1)
        key = key.strip()
        _check_not_secret_key(key)
        current[key] = _coerce_value(key, raw)
    save_config(current, path)
    return current


def reset_config(path: Path | None = None) -> dict[str, Any]:
    fresh = copy.deepcopy(DEFAULT_CONFIG)
    save_config(fresh, path)
    return fresh
