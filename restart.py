#!/usr/bin/env python3
"""深度重启 ModelScope 指定创空间（调用网页端 reset_restart 接口）。

作为 action 的第二个步骤运行：仅当 upd.py 检测到升级（退出码 0）且入参 restart
为 true（默认）时，entrypoint.sh 才会调用本脚本；无升级或 restart=false 时不会执行。

用法:
    python restart.py --token <ms-token> [--repo <owner/name>]
不传参数时从 GitHub Action 环境变量 INPUT_MS-TOKEN / INPUT_STUDIO-ID 读取，
repo 缺省为 GITHUB_REPOSITORY（即与当前 GitHub 仓库同名的创空间）。
"""

import sys
import time
import argparse
import requests
from modelscope import HubApi
from common import ActionError, get_input, get_studio_id, log

RESTART_MAX_ATTEMPTS = 3
RESTART_MAX_WAIT_SECONDS = 900


def token2ck(token: str) -> str:
    api = HubApi()
    api.login(token)
    ck_dict = api.session.cookies.get_dict()
    cookies = [f"{k}={v}" for k, v in ck_dict.items()]
    return "; ".join(cookies)


def restart_studio(
    token: str,
    repo: str,
    endpoint="https://www.modelscope.cn",
    hold=5,
    max_wait=RESTART_MAX_WAIT_SECONDS,
):
    repo_page = f"{endpoint}/studios/{repo}"
    status_api = f"{endpoint}/api/v1/studio/{repo}/status"
    reboot_api = f"{endpoint}/api/v1/studio/{repo}/reset_restart"

    header = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",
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
        token = get_input("INPUT_MS_TOKEN", args.token)
        repo = get_studio_id(args.repo)
    except ActionError as exc:
        log(f"错误: {exc}")
        return 1

    log(f"正在深度重启创空间 {repo} ...")
    for attempt in range(1, RESTART_MAX_ATTEMPTS + 1):
        try:
            restart_studio(token, repo)
            return 0
        except requests.exceptions.Timeout as exc:
            log(f"第 {attempt}/{RESTART_MAX_ATTEMPTS} 次深度重启失败（超时）: {exc}")
        except Exception as exc:
            log(f"第 {attempt}/{RESTART_MAX_ATTEMPTS} 次深度重启失败: {exc}")

    log(f"深度重启创空间 {repo} 失败")
    return 1


if __name__ == "__main__":
    sys.exit(main())
