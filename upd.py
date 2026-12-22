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
import requests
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

WEB_API = "https://www.modelscope.cn/api/v1"
WEB_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
)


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
    """服务端对不兼容/未开放的 sdk_version 返回参数无效类错误。"""
    text = str(exc).lower()
    return "sdk" in text and any(
        word in text
        for word in ("invalid", "unsupported", "not support", "inputparametererror")
    )


def web_headers(token: str) -> dict:
    """用 SDK Token 换取网页端登录 Cookie（与 restart.py 相同的登录方式）。"""
    api = HubApi()
    api.login(token)
    cookies = [f"{c.name}={c.value}" for c in api.get_cookies() or []]
    return {"User-Agent": WEB_UA, "Cookie": "; ".join(cookies)}


def get_web_studio(token: str, owner: str, name: str) -> dict:
    """获取网页端创空间配置（含 ImageId / Visibility 等 PUT 需要的字段）。"""
    resp = requests.get(
        f"{WEB_API}/studio/{owner}/{name}", headers=web_headers(token), timeout=30
    )
    resp.raise_for_status()
    data = resp.json()
    payload = data.get("Data") if isinstance(data, dict) else None
    if not isinstance(payload, dict) or not payload:
        raise ActionError(f"无法获取创空间网页端信息: {owner}/{name}")
    return payload


def get_web_images(token: str) -> list[dict]:
    """获取网页端基础镜像列表（DeployJsonName 与 ImageId 的映射）。"""
    resp = requests.get(
        f"{WEB_API}/studios/images", headers=web_headers(token), timeout=30
    )
    resp.raise_for_status()
    data = resp.json()
    versions = (
        (data.get("Data") or {}).get("Versions") if isinstance(data, dict) else None
    )
    if not isinstance(versions, list):
        raise ActionError("无法获取基础镜像列表（网页端）")
    return [item for item in versions if isinstance(item, dict)]


def update_studio_config(
    token: str,
    owner: str,
    name: str,
    web_data: dict,
    images: list[dict],
    current_sdk: str,
    versions: list[str],
    new_sdk: Optional[str],
    new_image_name: str,
) -> tuple[Optional[str], bool]:
    """通过网页端 PUT 一次性更新创空间 SDK 版本与基础镜像，返回 (实际 sdk 版本, 镜像是否更新)。

    openapi 的 settings 接口无法升级 sdk_version（服务端按已部署配置校验，
    新版本总是被判为无效）；网页端「调整配置」走 PUT /api/v1/studio/{owner}/{name}，
    新 SDK 版本与新基础镜像成对提交，这里复刻该调用方式。最新版本被拒绝时
    按版本列表从新到旧回退，全部被拒则保留当前版本、仅完成镜像升级。
    """
    headers = web_headers(token)
    image_by_name = {img.get("DeployJsonName"): img for img in images}
    current_image_id = web_data.get("ImageId")
    target_image = image_by_name.get(new_image_name) if new_image_name else None
    target_image_id = target_image.get("ImageId") if target_image else current_image_id
    if new_image_name and target_image is None:
        log(f"警告: 网页端镜像列表中没有 {new_image_name}，跳过基础镜像更新")

    base_payload = {
        "Path": owner,
        "Name": name,
        "SdkType": web_data.get("SdkType"),
        "InstanceTypeId": web_data.get("InstanceTypeId") or 1,
        "InstanceNumber": web_data.get("InstanceNumber") or 1,
        "Visibility": web_data.get("Visibility"),
        "ProtectedMode": web_data.get("ProtectedMode"),
        "Tags": web_data.get("Tags") or [],
        "DeployedByUser": False,
        "CoverImage": web_data.get("CoverImage"),
        "ImageId": target_image_id,
    }

    if new_sdk:
        candidates: list[Optional[str]] = [new_sdk] + [
            v
            for v in sorted(set(versions), key=version_key, reverse=True)
            if v != new_sdk and version_key(v) > version_key(current_sdk)
        ]
    else:
        candidates = [None]

    applied_sdk: Optional[str] = None
    for candidate in candidates:
        payload = dict(base_payload)
        payload["SdkVersion"] = candidate or web_data.get("SdkVersion") or current_sdk
        log(
            f"正在更新创空间设置: sdk_version={payload['SdkVersion']}, ImageId={payload['ImageId']}"
        )
        try:
            resp = requests.put(
                f"{WEB_API}/studio/{owner}/{name}",
                headers=headers,
                json=payload,
                timeout=30,
            )
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise ActionError(f"更新创空间设置失败: {exc}") from exc

        if data.get("Code") == 200:
            if candidate:
                applied_sdk = candidate
                if candidate != new_sdk:
                    log(f"gradio 版本 {new_sdk} 被服务端拒绝，已回退使用 {candidate}")
            break

        err = ActionError(f"更新创空间设置失败: {data.get('Message') or resp.text}")
        if candidate is None or not is_sdk_version_rejected(err):
            raise err

    if new_sdk and applied_sdk is None:
        if target_image_id is not None and target_image_id != current_image_id:
            log(
                f"警告: gradio 版本 {new_sdk} 及所有较新版本均被服务端拒绝，本次仅更新基础镜像"
            )
        else:
            log(
                f"警告: gradio 版本 {new_sdk} 及所有较新版本均被服务端拒绝，保留当前版本"
            )

    image_updated = bool(
        target_image_id is not None and target_image_id != current_image_id
    )
    return applied_sdk, image_updated


def update_to_latest(api: HubApi, token: str, owner: str, name: str) -> bool:
    """检查 gradio 版本与基础镜像，任一需要升级则更新设置，返回是否发生升级。"""
    payload = get_studio_payload(api, owner, name)
    sdk_type = payload.get("sdk_type") or ""
    current_sdk = payload.get("sdk_version") or ""
    current_image = payload.get("base_image") or ""
    log(
        f"创空间 {owner}/{name}: sdk_type={sdk_type or '未知'}, "
        f"gradio 版本={current_sdk or '未知'}, 基础镜像={current_image or '未知'}"
    )
    versions: list[str] = []
    new_sdk = ""
    sdk_upgraded = False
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
                new_sdk = latest
                sdk_upgraded = True

    latest_image = latest_base_image(api)
    new_image_name = ""
    image_upgraded = False
    if not latest_image:
        log("无法确定最新基础镜像，跳过镜像检查")
    elif current_image == latest_image:
        log(f"基础镜像已是最新: {latest_image}")
    else:
        log(f"基础镜像需要升级: {current_image or '未知'} -> {latest_image}")
        new_image_name = latest_image
        image_upgraded = True

    if not (new_sdk or new_image_name):
        return False

    web_data = get_web_studio(token, owner, name)
    images = get_web_images(token)
    applied_sdk, image_applied = update_studio_config(
        token,
        owner,
        name,
        web_data,
        images,
        current_sdk,
        versions,
        new_sdk or None,
        new_image_name,
    )
    if new_sdk and applied_sdk is None:
        sdk_upgraded = False
    image_upgraded = image_applied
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
        upgraded = update_to_latest(api, token, owner, name)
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
