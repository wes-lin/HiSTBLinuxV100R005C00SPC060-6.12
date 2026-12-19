# 统一系统构建已迁入 histb-workspace

在工作区根目录使用 `make menuconfig`、`make plan`、`make`。
调度器、构建菜单和系统配置由工作区版本管理，SDK 只生产平台包及公共镜像工具。
SDK 的 `build.sh` 和 `Makefile.systems` 是兼容转发入口。

详见工作区 `README.md` 和 `docs/build.md`。
平台专用构建仍使用本 SDK 的 `Makefile.6.12`、`scripts/kernel612/`。
