#!/usr/bin/env python3
"""检查并更新 ModelScope 指定创空间的 SDK（gradio 版本 / 基础镜像）至最新。

用法:
    python upd.py --token <ms-token> [--studio-id <owner/name>]
不传参数时从 GitHub Action 环境变量 INPUT_MS-TOKEN / INPUT_STUDIO-ID 读取，
studio-id 缺省为 GITHUB_REPOSITORY（即与当前 GitHub 仓库同名的创空间）。

退出码约定（供 action 步骤判断是否触发后续深度重启）:
    0: 检测到升级（gradio 版本或基础镜像至少一项已更新）-> 需要深度重启
    3: 已是最新，无需升级 -> 跳过深度重启
    1: 发生错误
"""

from __future__ import annotations

import re
import sys
import argparse
from typing import Optional
from modelscope_hub import HubApi
from common import (
    ActionError,
    create_api,
    get_input,
    get_studio_id,
    get_studio_payload,
    log,
    parse_studio_id,
)

EXIT_UPGRADED = 0
EXIT_UP_TO_DATE = 3
EXIT_ERROR = 1


def version_key(raw: str) -> tuple:
    """把版本号转成可比较的数字元组，缺失的段补 0。"""
    digits = [int(part) for part in re.findall(r"\d+", raw or "")]
    while len(digits) < 4:
        digits.append(0)

    return tuple(digits)


def list_sdk_versions(api: HubApi, sdk_type: str) -> list[str]:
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


def list_base_images(api: HubApi) -> list[dict]:
    """获取可用的基础镜像列表（data.base_images）。"""
    try:
        data = api.list_studio_base_images()
    except Exception as exc:
        raise ActionError(f"获取基础镜像列表失败: {exc}") from exc

    if isinstance(data, dict):
        for key in ("base_images", "items", "list"):
            if isinstance(data.get(key), list):
                data = data[key]
                break

    if not isinstance(data, list):
        return []

    return [item for item in data if isinstance(item, dict)]


def latest_base_image(api) -> str:
    """平台标记 tag=default 的镜像即最新默认镜像；无标记时退化为列表第一项。"""
    images = list_base_images(api)
    for item in images:
        if item.get("tag") == "default":
            name = item.get("name")
            if isinstance(name, str) and name:
                return name

    first = images[0] if images else {}
    name = first.get("name")
    return name if isinstance(name, str) else ""


def is_sdk_version_rejected(exc: Exception) -> bool:
    """服务端对不兼容/未开放的 sdk_version 返回 400 InputParameterError。"""
    text = str(exc).lower()
    return "sdk_version" in text and (
        "invalid" in text or "inputparametererror" in text
    )


def apply_settings(
    api: HubApi,
    studio_id: str,
    settings: dict,
    current_sdk: str,
    versions: list[str],
) -> str | None:
    """分次 PATCH 创空间设置，返回实际生效的 sdk_version（未更新 SDK 时返回 None）。

    服务端按创空间当前配置校验新 SDK 版本（新 gradio 通常要求新基础镜像），
    同一次请求同时改两者时 sdk_version 会被判为无效，因此先更新基础镜像、
    再更新 SDK 版本；最新版本被拒绝时按版本列表从新到旧回退，全部被拒则
    保留当前版本，仅完成镜像升级。
    """
    applied_sdk: str | None = None
    for key in ("base_image", "sdk_version"):
        if key not in settings:
            continue

        value = settings[key]
        log(f"正在更新创空间设置: {key}={value}")
        if key != "sdk_version":
            try:
                api.update_repo_settings(studio_id, "studio", **{key: value})
            except Exception as exc:
                raise ActionError(f"更新创空间设置失败: {exc}") from exc
            continue

        candidates = [value] + [
            v
            for v in sorted(set(versions), key=version_key, reverse=True)
            if v != value and version_key(v) > version_key(current_sdk)
        ]
        applied = False
        for candidate in candidates:
            try:
                api.update_repo_settings(studio_id, "studio", sdk_version=candidate)
                applied_sdk = candidate
                applied = True
                if candidate != value:
                    log(f"gradio 版本 {value} 被服务端拒绝，已回退使用 {candidate}")
                break
            except Exception as exc:
                if not is_sdk_version_rejected(exc):
                    raise ActionError(f"更新创空间设置失败: {exc}") from exc

        if not applied:
            if "base_image" in settings:
                log(
                    f"警告: gradio 版本 {value} 及所有较新版本均被服务端拒绝，本次仅更新基础镜像"
                )
            else:
                log(
                    f"警告: gradio 版本 {value} 及所有较新版本均被服务端拒绝，保留当前版本"
                )

    return applied_sdk


def update_to_latest(api: HubApi, studio_id: str, owner: str, name: str) -> bool:
    """检查 gradio 版本与基础镜像，任一需要升级则更新设置，返回是否发生升级。"""
    payload = get_studio_payload(api, owner, name)
    sdk_type = payload.get("sdk_type") or ""
    current_sdk = payload.get("sdk_version") or ""
    current_image = payload.get("base_image") or ""
    log(
        f"创空间 {owner}/{name}: sdk_type={sdk_type or '未知'}, "
        f"gradio 版本={current_sdk or '未知'}, 基础镜像={current_image or '未知'}"
    )
    settings: dict = {}
    versions: list[str] = []
    sdk_upgraded = False
    image_upgraded = False
    if not sdk_type:
        log("无法从创空间信息中读取 sdk_type，跳过 gradio 版本检查")
    else:
        versions = list_sdk_versions(api, sdk_type)
        if not versions:
            log(
                f"SDK 类型 {sdk_type} 没有可查询的版本列表（仅 gradio 支持），跳过 gradio 版本检查"
            )
        else:
            latest = max(versions, key=version_key)
            if current_sdk == latest:
                log(f"gradio 版本已是最新: {latest}")
            else:
                log(f"gradio 版本需要升级: {current_sdk or '未知'} -> {latest}")
                settings["sdk_version"] = latest
                sdk_upgraded = True

    latest_image = latest_base_image(api)
    if not latest_image:
        log("无法确定最新基础镜像，跳过镜像检查")
    elif current_image == latest_image:
        log(f"基础镜像已是最新: {latest_image}")
    else:
        log(f"基础镜像需要升级: {current_image or '未知'} -> {latest_image}")
        settings["base_image"] = latest_image
        image_upgraded = True

    if settings:
        applied_sdk = apply_settings(api, studio_id, settings, current_sdk, versions)
        if "sdk_version" in settings and applied_sdk is None:
            sdk_upgraded = False
        log("创空间设置已更新，将在深度重启后生效")

    return sdk_upgraded or image_upgraded


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="更新 ModelScope 创空间 SDK 至最新")
    parser.add_argument("--token", help="ModelScope 访问令牌")
    parser.add_argument("--studio-id", help="创空间 ID，owner/name 格式")
    args = parser.parse_args(argv)
    try:
        token = get_input("INPUT_MS_TOKEN", args.token)
        studio_id = get_studio_id(args.studio_id)
        owner, name = parse_studio_id(studio_id)
        api = create_api(token)
        upgraded = update_to_latest(api, studio_id, owner, name)
        if upgraded:
            log("检测到升级，需要执行深度重启")
            return EXIT_UPGRADED

        log("gradio 版本与基础镜像均为最新，无需深度重启")
        return EXIT_UP_TO_DATE

    except ActionError as exc:
        log(f"错误: {exc}")
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
