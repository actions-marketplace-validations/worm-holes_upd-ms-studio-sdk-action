#!/usr/bin/env python3
"""将 ModelScope 指定创空间的 SDK 更新至最新版本。

用法:
    python upd.py --token <modelscope-token> [--space-id <owner/name>]
不传参数时从 GitHub Action 环境变量 INPUT_MODELSCOPE_TOKEN / INPUT_SPACE_ID 读取，
space-id 缺省为 GITHUB_REPOSITORY（即与当前 GitHub 仓库同名的创空间）。
"""

from __future__ import annotations

import re
import sys
import argparse
from typing import Optional
from common import (
    ActionError,
    create_api,
    get_input,
    get_space_id,
    get_studio_payload,
    log,
    parse_space_id,
)


def version_key(raw: str) -> tuple:
    """把版本号转成可比较的数字元组，缺失的段补 0。"""
    digits = [int(part) for part in re.findall(r"\d+", raw or "")]
    while len(digits) < 4:
        digits.append(0)
    return tuple(digits)


def list_sdk_versions(api, sdk_type: str) -> list[str]:
    """获取指定 SDK 类型可用的版本列表（目前仅 gradio 返回非空）。"""
    try:
        data = api.list_studio_sdk_versions(sdk_type=sdk_type)
    except Exception as exc:
        raise ActionError(f"获取 {sdk_type} SDK 版本列表失败: {exc}") from exc

    if isinstance(data, dict):
        for key in ("sdk_versions", "items", "list"):
            if isinstance(data.get(key), list):
                data = data[key]
                break

    versions: list[str] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                versions.append(item)
            elif isinstance(item, dict):
                value = (
                    item.get("version") or item.get("sdk_version") or item.get("name")
                )
                if isinstance(value, str):
                    versions.append(value)
    return versions


def update_sdk_to_latest(api, space_id: str, owner: str, name: str) -> None:
    payload = get_studio_payload(api, owner, name)
    sdk_type = payload.get("sdk_type") or ""
    current = payload.get("sdk_version") or ""
    log(
        f"创空间 {owner}/{name}: sdk_type={sdk_type or '未知'}, 当前 SDK 版本={current or '未知'}"
    )

    if not sdk_type:
        raise ActionError("无法从创空间信息中读取 sdk_type，终止更新")

    versions = list_sdk_versions(api, sdk_type)
    if not versions:
        log(
            f"SDK 类型 {sdk_type} 没有可查询的版本列表（仅 gradio 支持），跳过 SDK 更新"
        )
        return

    latest = max(versions, key=version_key)
    if current == latest:
        log(f"SDK 已是最新版本 {latest}，无需更新")
        return

    log(f"正在将 SDK 版本从 {current or '未知'} 更新至 {latest} ...")
    try:
        api.update_repo_settings(space_id, "studio", sdk_version=latest)
    except Exception as exc:
        raise ActionError(f"更新 SDK 版本失败: {exc}") from exc
    log(f"SDK 版本已更新为 {latest}，将在后续部署（深度重启）时生效")


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="将 ModelScope 创空间 SDK 更新至最新")
    parser.add_argument("--token", help="ModelScope 访问令牌")
    parser.add_argument("--space-id", help="创空间 ID，owner/name 格式")
    args = parser.parse_args(argv)

    try:
        token = get_input("INPUT_MODELSCOPE_TOKEN", args.token)
        space_id = get_space_id(args.space_id)
        owner, name = parse_space_id(space_id)
        api = create_api(token)
        update_sdk_to_latest(api, space_id, owner, name)
        return 0
    except ActionError as exc:
        log(f"错误: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
