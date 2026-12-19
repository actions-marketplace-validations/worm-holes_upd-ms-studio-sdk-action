#!/usr/bin/env python3
"""深度重启 ModelScope 指定创空间（调用网页端 reset_restart 接口）。

用法:
    python restart.py --token <modelscope-token> [--repo <owner/name>]
不传参数时从 GitHub Action 环境变量 INPUT_MODELSCOPE_TOKEN / INPUT_SPACE_ID 读取，
repo 缺省为 GITHUB_REPOSITORY（即与当前 GitHub 仓库同名的创空间）。
"""

import os
import sys
import time
import argparse
import requests
from modelscope import HubApi
from common import ActionError, get_input, get_space_id, log


def latest_chrome_ver(stable=True):
    ver: str = requests.get(
        "https://modelscope.cn/models/Genius-Society/syncers/resolve/master/chrome/version",
        timeout=30,
    ).text.strip()
    if stable:
        ver = ver.split(".")[0] + ".0.0.0"

    return ver


def token2ck(token: str) -> str:
    api = HubApi()
    api.login(token)
    ck_dict = api.session.cookies.get_dict()
    cookies = [f"{k}={v}" for k, v in ck_dict.items()]
    return "; ".join(cookies)


def restart_studio(
    token: str,
    repo=os.getenv("GITHUB_REPOSITORY"),
    endpoint="https://www.modelscope.cn",
    hold=5,
    max_wait=900,
):
    repo_page = f"{endpoint}/studios/{repo}"
    status_api = f"{endpoint}/api/v1/studio/{repo}/status"
    reboot_api = f"{endpoint}/api/v1/studio/{repo}/reset_restart"

    header = {
        "User-Agent": f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{latest_chrome_ver()}.0.0.0 Safari/537.36",
        "Cookie": token2ck(token),
    }

    log(f"触发深度重启: {reboot_api}")
    response = requests.put(reboot_api, headers=header, timeout=30)
    response.raise_for_status()
    time.sleep(hold)

    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        status = requests.get(status_api, headers=header, timeout=30).json()["Data"][
            "Status"
        ]
        log(f"创空间状态: {status}")
        if status == "Running":
            log(f"深度重启完成: {repo_page}")
            return
        requests.get(repo_page, headers=header, timeout=30)  # 主动访问以加速平台调度
        time.sleep(hold)

    raise TimeoutError(f"等待创空间恢复 Running 超时（{max_wait}s）")


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset restart ModelScope studio")
    parser.add_argument("--token", required=False, help="Your ModelScope Access Token")
    parser.add_argument(
        "--repo",
        required=False,
        default=None,
        help="Your ModelScope Repo Name (owner/name)",
    )
    args = parser.parse_args()

    try:
        token = get_input("INPUT_MODELSCOPE_TOKEN", args.token)
        repo = get_space_id(args.repo)
    except ActionError as exc:
        log(f"错误: {exc}")
        return 1

    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        try:
            restart_studio(token, repo)
            return 0
        except requests.exceptions.Timeout as exc:
            log(f"第 {attempt}/{max_attempts} 次深度重启失败（超时）: {exc}")
        except Exception as exc:
            log(f"第 {attempt}/{max_attempts} 次深度重启失败: {exc}")

    log(f"深度重启创空间 {repo} 失败")
    return 1


if __name__ == "__main__":
    sys.exit(main())
