# upd-ms-studio-sdk-action

一个 GitHub Action：将 [ModelScope 魔搭](https://modelscope.cn) 指定**创空间（Studio）**的 SDK 更新到最新版本，并**深度重启**该创空间使其生效。

- 仓库地址: `worm-holes/upd-ms-studio-sdk-action`
- 运行方式: Docker（无需在调用方 runner 上预装 Python）
- 底层能力: 基于官方 [modelscope](https://github.com/modelscope/modelscope) / [modelscope-hub](https://github.com/modelscope/modelscope_hub) SDK

## 工作流程

```
┌─────────┐     ┌────────────────────────────────────────────┐
│ 调用方   │     │ upd-ms-studio-sdk-action                   │
│ workflow ├────▶│ 1. upd.py     将创空间 SDK 更新至最新版本   │
└─────────┘     │ 2. restart.py 深度重启创空间                │
                │    (reset_restart → 轮询状态直至 Running)    │
                └────────────────────────────────────────────┘
```

## 入参

| 名称               | 必填 | 说明                                                                                                                       |
| ------------------ | ---- | -------------------------------------------------------------------------------------------------------------------------- |
| `modelscope-token` | 是   | ModelScope 访问令牌（SDK Token），需对该创空间有写权限                                                                     |
| `space-id`         | 否   | 要操作的创空间，`owner/name` 格式，如 `worm-holes/my-app`。缺省使用当前 GitHub 仓库的 `owner/name`（即与仓库同名的创空间） |

> 注意：`modelscope-token` 属于敏感信息，请务必存入调用方仓库的
> [Secrets](https://docs.github.com/zh/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions)
> 中引用，不要明文写入 workflow 文件。

## 使用示例

在任意仓库中添加 `.github/workflows/upd-ms-studio.yml`：

```yaml
name: Update ModelScope Studio SDK

on:
  workflow_dispatch:      # 手动触发
  schedule:
    - cron: '0 2 * * 1'   # 可选：每周一 02:00 自动执行

jobs:
  update:
    runs-on: ubuntu-latest
    steps:
      - name: 更新创空间 SDK 并深度重启
        uses: worm-holes/upd-ms-studio-sdk-action@main
        with:
          modelscope-token: ${{ secrets.MODELSCOPE_TOKEN }}
          # space-id 可省略：默认操作与本 GitHub 仓库同名的创空间 (owner/name)
          space-id: worm-holes/my-app
```

## 行为说明

1. **upd.py — 更新 SDK 至最新**
   - 读取创空间当前的 `sdk_type` 与 `sdk_version`；
   - 查询该 SDK 类型可用的版本列表并选出最新版本；
   - 若已是最新则跳过；否则通过官方 SDK（`PATCH /studios/{owner}/{name}/settings`）更新 `sdk_version`；
   - 新 SDK 版本在下次部署时生效（由第 2 步的深度重启完成）。
   - 注意：目前 ModelScope 仅对 `gradio` 类型提供版本列表，`streamlit` / `docker` /
     `static` 类型会提示并跳过更新，不影响后续重启。

2. **restart.py — 深度重启**
   - 通过 SDK Token 换取登录 Cookie，调用创空间的 `reset_restart`（深度重启）接口；
   - 轮询创空间状态，直到恢复 `Running`（默认最长等待 15 分钟，超时重试 3 次）；
   - 完成后输出创空间访问地址。

## 获取 ModelScope Token

1. 登录 [modelscope.cn](https://modelscope.cn)，进入「个人中心 → 访问令牌」；
2. 新建 SDK 令牌（建议开启「允许发布模型/创空间」等写权限）；
3. 将令牌添加到调用方仓库的 `Settings → Secrets and variables → Actions`，
   命名为 `MODELSCOPE_TOKEN`（或任意名称，与 workflow 中引用一致即可）。

## 本地调试

脚本也支持脱离 Action 直接运行：

```bash
pip install -r requirements.txt
python upd.py     --token <your-token> [--space-id <owner/name>]
python restart.py --token <your-token> [--repo <owner/name>]
```

## License

[Apache License 2.0](LICENSE)
