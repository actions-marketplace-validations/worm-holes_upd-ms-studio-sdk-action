# upd-ms-studio-sdk-action

一个 GitHub Action：将 [ModelScope 魔搭](https://modelscope.cn) 指定**创空间（Studio）**的 SDK 更新到最新版本，并**深度重启**该创空间使其生效。

- 仓库地址: `worm-holes/upd-ms-studio-sdk-action`
- 运行方式: Composite（在调用方 runner 上执行，自动通过 setup-python 准备 Python 3.12 并安装依赖）
- 底层能力: 版本/镜像列表通过官方 [modelscope](https://github.com/modelscope/modelscope) / [modelscope-hub](https://github.com/modelscope/modelscope_hub) SDK 查询，设置更新复刻网页端「调整配置」接口（`PUT /api/v1/studio/{owner}/{name}`）

## 工作流程

```
┌─────────┐     ┌─────────────────────────────────────────────────────┐
│ 调用方   │     │ upd-ms-studio-sdk-action                            │
│ workflow ├────▶│ 1. upd.py     检查 gradio 版本 / 基础镜像是否最新    │
└─────────┘     │                有更新 → PUT 网页端配置接口更新设置     │
                │ 2. 有升级 → restart.py 深度重启（reset_restart）     │
                │    无升级 → 跳过重启，action 直接成功结束             │
                └─────────────────────────────────────────────────────┘
```

## 入参

| 名称        | 必填 | 说明                                                                                                                       |
| ----------- | ---- | -------------------------------------------------------------------------------------------------------------------------- |
| `ms-token`  | 是   | ModelScope 访问令牌（SDK Token），需对该创空间有写权限                                                                     |
| `studio-id` | 否   | 要操作的创空间，`owner/name` 格式，如 `worm-holes/my-app`。缺省使用当前 GitHub 仓库的 `owner/name`（即与仓库同名的创空间） |
| `restart`   | 否   | SDK（gradio 版本或基础镜像）有更新时是否深度重启创空间使其生效，默认 `true`。设为 `false` 则只更新不重启                   |

> 注意：`ms-token` 属于敏感信息，请务必存入调用方仓库的
> [Secrets](https://docs.github.com/zh/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions)
> 中引用，不要明文写入 workflow 文件。

> Composite 方式在调用方 runner 上执行（示例使用 `ubuntu-latest`，需支持 bash），
> 会自动安装 Python 3.12 与 `modelscope` 依赖，无需 Docker。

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
          ms-token: ${{ secrets.MS_TOKEN }}
          # studio-id 可省略：默认操作与本 GitHub 仓库同名的创空间 (owner/name)
          studio-id: worm-holes/my-app
          # restart 可省略：默认 true，SDK 有更新即深度重启；false 则只更新不重启
          restart: 'true'
```

## 行为说明

1. **upd.py — 检查并更新 SDK 至最新（两项检查）**
   - **gradio 版本**：查询该 `sdk_type` 可用的版本列表，与创空间当前 `sdk_version` 比较；
     目前 ModelScope 仅对 `gradio` 类型提供版本列表，`streamlit` / `docker` / `static`
     类型会提示并跳过该项检查；
   - **基础镜像**：查询平台基础镜像列表，取平台标记 `tag=default` 的最新默认镜像，
     与创空间当前 `base_image` 比较；
   - 两项中任意一项（或两项）有更新，则复刻网页端「调整配置」的调用方式，
     通过 `PUT /api/v1/studio/{owner}/{name}` 一次性提交新的 SDK 版本与
     基础镜像（`ImageId`）。openapi 的 `PATCH /studios/{owner}/{name}/settings`
     无法升级 `sdk_version`（服务端按已部署配置校验，新版本总是被判为无效），
     网页端接口则是将新版本与新镜像成对校验，可以一步到位；
     若最新 gradio 版本被服务端拒绝，会自动按版本列表从新到旧回退到
     最近一个可用的较新版本，全部被拒则保留当前版本、仅完成镜像升级；
     更新完成后以退出码 `0` 结束（表示「有升级，需要重启」）；
   - 两项均为最新时以退出码 `3` 结束（表示「已是最新，跳过重启」）；
   - 更新在深度重启后生效。

2. **restart.py — 深度重启（条件执行）**
   - 仅当 upd.py 检测到升级（退出码 `0`）且入参 `restart` 为 `true`（默认）时执行；
     无升级，或 `restart: false` 时跳过重启，action 直接成功结束；
   - 通过 SDK Token 换取登录 Cookie，调用创空间的 `reset_restart`（深度重启）接口；
   - 轮询创空间状态，直到恢复 `Running`（默认最长等待 15 分钟，失败自动重试 3 次，
     全部失败则本步骤以非零码结束）；
   - 完成后输出创空间访问地址。

## 获取 ModelScope Token

1. 登录 [modelscope.cn](https://modelscope.cn)，进入「个人中心 → 访问令牌」；
2. 新建 SDK 令牌（建议开启「允许发布模型/创空间」等写权限）；
3. 将令牌添加到调用方仓库的 `Settings → Secrets and variables → Actions`，
   命名为 `MS_TOKEN`（或任意名称，与 workflow 中引用一致即可）。

## 本地调试

脚本也支持脱离 Action 直接运行：

```bash
pip install -r requirements.txt
python upd.py     --token <your-token> [--studio-id <owner/name>]
python restart.py --token <your-token> [--repo <owner/name>]
```

## License

[Apache License 2.0](LICENSE)
