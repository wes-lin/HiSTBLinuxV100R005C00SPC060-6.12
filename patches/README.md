# 内核补丁管理（Linux 6.12）

SDK 仓库不跟踪内核源码（`.gitignore` 中排除了 `source/kernel/linux-6.12.y/`），
内核修改通过**补丁**记录在本目录，保证可复现、可回滚。

## 仓库与分支

| 位置 | 分支/标签 | 作用 |
|------|-----------|------|
| SDK 仓库 | `6.12-hi3798mv200`（跟踪 `origin/main`） | 当前 MV200 / Linux 6.12 主线 |
| SDK 仓库 | `4.4-hi3798mv200` | 旧 4.4 基线，保留兼容 |
| 内核仓库 `source/kernel/linux-6.12.y` | `hi3798mv200-6.12`（基于标签 `v6.12`，上游 `git@github.com:wes-lin/linux-hi3798.git`） | 内核改动提交在这里 |
| SDK `patches/6.12/` | - | 由内核仓库导出的补丁（自动生成，纳入 SDK git） |

当前 `patches/6.12/` 包含 5 个补丁（`0001`–`0005`），覆盖 MV200 AArch32 首启、
媒体/GPU 平台、USB host 与默认 GPU/Wi-Fi、256 MiB 媒体池以及启动图跨交接保留。

## 工作流

在内核仓库里开发并提交：

```bash
cd source/kernel/linux-6.12.y
git add -A
git commit -m "arm64: hisi: ..."
```

在 SDK 根目录导出补丁：

```bash
./scripts/kernel612/build/patch.sh gen
```

然后在 SDK 仓库提交补丁：

```bash
git add patches/6.12
git commit -m "kernel612: export patches for ..."
```

## 命令

```bash
./scripts/kernel612/build/patch.sh status   # 查看内核仓库相对 v6.12 的改动统计与工作树状态
./scripts/kernel612/build/patch.sh gen      # 导出补丁到 patches/6.12/（format-patch）
./scripts/kernel612/build/patch.sh apply    # 在干净 v6.12 上应用全部补丁（git am）
./scripts/kernel612/build/patch.sh reset    # 丢弃内核仓库未提交改动，回到分支 HEAD
```

## 恢复完整环境（新机器）

内核仓库由工作区 `workspace.lock.json` 单独锁定，通常由 `scripts/workspace.py
bootstrap` 检出；如需手工准备：

```bash
git clone git@github.com:wes-lin/linux-hi3798.git source/kernel/linux-6.12.y
cd source/kernel/linux-6.12.y
git checkout -b hi3798mv200-6.12 origin/main
cd ../.. && ./scripts/kernel612/build/patch.sh apply
```

工具链与平台构建步骤见 [统一构建](../docs/build.md) 和 `scripts/kernel612/build/initialize.sh`。

## 注意

- 补丁目录中的 `.patch` 文件由脚本生成，**不要手工编辑**。
- 每个内核改动请保持独立、可编译（`git commit` 粒度=补丁粒度）。
- `apply` 使用 `git am`，要求内核仓库干净并基于标签 `v6.12`。
