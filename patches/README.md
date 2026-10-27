# 内核补丁管理（Linux 6.12）

SDK 仓库不跟踪内核源码（`.gitignore` 中排除了 `source/kernel/linux-6.12.y/`），
内核修改通过**补丁**记录在本目录，保证可复现、可回滚。

## 仓库结构

| 位置 | 分支 | 作用 |
|------|------|------|
| SDK 仓库 | `4.4-hi3798mv200` | 4.4 基线（可编译、可烧录） |
| SDK 仓库 | `6.12-hi3798mv200` | 6.12 迁移开发分支 |
| 内核仓库 `source/kernel/linux-6.12.y` | `hi3798mv200-6.12` | 内核改动提交在这里（基于 tag `v6.12`） |
| SDK `patches/6.12/` | - | 由内核仓库导出的补丁（自动生成，纳入 SDK git） |

## 工作流

```bash
# 1. 在内核仓库里开发并提交
cd source/kernel/linux-6.12.y
git add -A
git commit -m "arm: hisi: add hi3798mv200 DT machine support"

# 2. 导出补丁到 SDK（自动更新 patches/6.12/*.patch）
./scripts/kernel612-patch.sh gen

# 3. 在 SDK 仓库提交补丁
cd ../..
git add patches/6.12
git commit -m "kernel612: export patches for xxx"
```

## 命令

```bash
./scripts/kernel612-patch.sh status   # 查看内核仓库相对 v6.12 的改动统计
./scripts/kernel612-patch.sh gen      # 导出补丁到 patches/6.12/
./scripts/kernel612-patch.sh apply    # 在干净 v6.12 上应用全部补丁（git am）
./scripts/kernel612-patch.sh reset    # 丢弃内核仓库未提交改动，回到分支 HEAD
```

## 恢复完整环境（新机器）

```bash
git clone <SDK 仓库> && cd HiSTBLinux...
git checkout 6.12-hi3798mv200

# 拉取内核源码
git clone --depth 1 --branch v6.12 \
    https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git \
    source/kernel/linux-6.12.y
cd source/kernel/linux-6.12.y
git checkout -b hi3798mv200-6.12

# 应用补丁
cd ../.. && ./scripts/kernel612-patch.sh apply

# 下载工具链（见 LINUX-6.12-PORTING.md 第一节）
```

## 注意

- 补丁目录中的 `.patch` 文件由脚本生成，**不要手工编辑**。
- 每个内核改动请保持独立、可编译（`git commit` 粒度=补丁粒度）。
- `apply` 使用 `git am`，要求工作区干净且基于 tag `v6.12`。
