"""worm-holes/upd-ms-studio-sdk-action 公共工具模块。"""

from __future__ import annotations

import os
from typing import Optional
from modelscope_hub import HubApi


class ActionError(RuntimeError):
    """Action 业务错误，终止当前脚本并以非零码退出。"""


def log(message: str) -> None:
    print(f"[upd-ms-studio-sdk-action] {message}", flush=True)


def get_input(env_name: str, cli_value: Optional[str] = None) -> str:
    """读取入参：优先命令行参数（本地调试），否则读取 GitHub 注入的 INPUT_* 环境变量。

    action.yml 已把入参 token / studio_id 显式映射为 INPUT_TOKEN / INPUT_STUDIO_ID；
    这里仍兼容 GitHub 默认注入规则（输入名转大写，空格换下划线，连字符保持原样，
    即 INPUT_MS-TOKEN 这类历史写法）。
    """
    value = (cli_value or "").strip()
    if not value:
        # GitHub 只把输入名转大写并将空格换成下划线，连字符保持原样：
        # 历史入参 ms-token 会注入为 INPUT_MS-TOKEN。这里同时兼容下划线写法，
        # 仅转换 INPUT_ 前缀之后的部分（前缀本身的下划线要保留）。
        alt_name = "INPUT_" + env_name[len("INPUT_") :].replace("_", "-")
        for name in (env_name, alt_name):
            value = os.environ.get(name, "").strip()
            if value:
                break
    if not value:
        raise ActionError(f"缺少必填入参: {env_name}")

    return value


def get_studio_id(cli_value: Optional[str] = None) -> str:
    """解析创空间 ID：studio_id 入参 > GitHub 环境变量 GITHUB_REPOSITORY（默认与仓库同名）。"""
    value = (
        (cli_value or "").strip()
        or os.environ.get("INPUT_STUDIO_ID", "").strip()
        or os.environ.get("INPUT_STUDIO-ID", "").strip()
        or os.environ.get("GITHUB_REPOSITORY", "").strip()
    )
    if not value:
        raise ActionError(
            "缺少 studio_id 入参（INPUT_STUDIO_ID 与 GITHUB_REPOSITORY 均为空）"
        )

    return value


def parse_studio_id(studio_id: str) -> tuple[str, str]:
    parts = [part for part in studio_id.split("/") if part]
    if len(parts) != 2:
        raise ActionError(
            f"studio_id 必须为 owner/name 格式（如 worm-holes/my-app），实际值: {studio_id!r}"
        )

    return parts[0], parts[1]


def create_api(token: str) -> HubApi:
    return HubApi(token=token)


def get_studio_payload(api: HubApi, owner: str, name: str) -> dict:
    data = api.openapi.get_studio(owner, name)
    if not isinstance(data, dict):
        raise ActionError(f"无法获取创空间信息: {owner}/{name}")

    return data
