"""worm-holes/upd-ms-studio-sdk-action 公共工具模块。"""

from __future__ import annotations

import os
from typing import Optional
from modelscope_hub import HubApi

STUDIO_URL_TEMPLATE = "https://modelscope.cn/studios/{owner}/{name}"


class ActionError(RuntimeError):
    """Action 业务错误，终止当前脚本并以非零码退出。"""


def log(message: str) -> None:
    print(f"[upd-ms-studio-sdk-action] {message}", flush=True)


def get_input(env_name: str, cli_value: Optional[str] = None) -> str:
    """读取入参：优先命令行参数（本地调试），否则读取 GitHub 注入的 INPUT_* 环境变量。"""
    value = (cli_value or "").strip() or os.environ.get(env_name, "").strip()
    if not value:
        raise ActionError(f"缺少必填入参: {env_name}")
    return value


def get_space_id(cli_value: Optional[str] = None) -> str:
    """解析创空间 ID：space-id 入参 > GitHub 环境变量 GITHUB_REPOSITORY（默认与仓库同名）。"""
    value = (
        (cli_value or "").strip()
        or os.environ.get("INPUT_SPACE_ID", "").strip()
        or os.environ.get("GITHUB_REPOSITORY", "").strip()
    )
    if not value:
        raise ActionError(
            "缺少 space-id 入参（INPUT_SPACE_ID 与 GITHUB_REPOSITORY 均为空）"
        )
    return value


def parse_space_id(space_id: str) -> tuple[str, str]:
    parts = [part for part in space_id.split("/") if part]
    if len(parts) != 2:
        raise ActionError(
            f"space-id 必须为 owner/name 格式（如 worm-holes/my-app），实际值: {space_id!r}"
        )
    return parts[0], parts[1]


def create_api(token: str) -> HubApi:
    return HubApi(token=token)


def get_studio_payload(api: HubApi, owner: str, name: str) -> dict:
    data = api.openapi.get_studio(owner, name)
    if not isinstance(data, dict):
        raise ActionError(f"无法获取创空间信息: {owner}/{name}")
    return data
