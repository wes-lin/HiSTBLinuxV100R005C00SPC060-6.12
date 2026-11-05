# Linux 6.12 早期媒体验证工具（归档）

归档日期：2026-11-04。当前Kodi原生海思后端已在同级HisiELEC工程维护，
此处保留早期驱动验证程序以便独立排查和复现历史问题，不属于正式构建或运行依赖。

## 目录与原位置

| 归档目录 | 原位置 | 内容 |
|---|---|---|
| `src/` | `scripts/media612/` | 19个源码、QML、板端辅助脚本及旧显示服务文件 |
| `build/` | `scripts/kernel612/tests/` 的8个脚本 | 播放器构建与video/audio阶段快照打包 |

`build/`包含：`vdec-smoke-build.sh`、`pcm-file-build.sh`、`container-build.sh`、
`sync-build.sh`、`duration-build.sh`、`seek-build.sh`、`video-package.sh`、`audio-package.sh`。
这些脚本的SDK根目录定位、源码路径和相互调用均已调整；旧路径不保留包装脚本。
19个原`media612`文件内容及执行权限保留，未改写历史播放器逻辑。

## 历史环境与复现入口

构建脚本仍从SDK定位工具链和 `out/hi3798mv200_6.12/` 中的历史依赖，
容器播放器使用隔离的Debian 9 / FFmpeg 3.2开发包和旧测试板库，
PCM测试使用单独构建的alsa-lib 1.0.28；video/audio阶段快照限定历史内核版本。
归档不包含这些编译产物或板端库，不把旧环境视为当前Debian 12的安装要求。
板端辅助脚本中的部署路径、旧服务的内核版本约束保留历史原样。

从SDK根目录可按历史环境执行，例如：

```sh
sh scripts/archive/media612/build/vdec-smoke-build.sh
sh scripts/archive/media612/build/duration-build.sh
```

以上命令会构建或更新历史试验产物，并非只读检查。
当前正式构建入口见 [Linux 6.12工具目录](../../kernel612/README.md)。

历史记录继续保留在：

- [多媒体适配记录](../../../docs/linux612-multimedia-audit.md)
- [播放器接入记录](../../../docs/linux612-player-integration.md)
- [GPU/Qt验证记录](../../../docs/linux612-gpu-bringup.md)

文档中涉及归档文件的命令已调整到新位置；原始测试结果和当时的限制没有改写。
本轮归档只验证文件完整性、脚本语法和引用路径，没有重编旧播放器或重新上板播放。
