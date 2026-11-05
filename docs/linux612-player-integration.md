# Linux 6.12 播放器接入记录

> 2026-11-04归档说明：早期媒体验证源码和配套构建脚本已移至 `scripts/archive/media612/`；本文相关路径已更新，历史验证结论保持原样。

当前硬件验证使用独立 VDEC/VPSS/WIN + FFmpeg 软件音频 + ALSA 客户端。
Qt 播放器的入口是 `sample/qt-player/src/core/player-controller.cpp` 中启动的
`start-media.sh`；现有 `sample/qt-player/runtime/start-media.sh` 仍加载
`hi_omxvdec` 并运行旧 GStreamer media-worker。该模块及原管线尚未验证能用于
本次 6.12 配置，不能直接将独立试播成功解释为 Qt 播放器已移植完成。

控制器通过 stdin 发送以下命令：STOP、PAUSE、PLAY、SEEK、SPEED、VOLUME、
AUDIO_SET、AUDIO_QUERY、RECT、TEXT_SET、TEXT_QUERY、SEEK_READY。
它解析 STATE、POSITION、PRESENTED、EOS、ERROR/FAILURE，以及音轨和字幕消息。
仅有可播放的视频程序仍不足以满足这一协议。

首个接入步骤在 `scripts/archive/media612/src/container-duration-play.c` 增加可选
`HISTB_CONTROL_STDIN=1`：按行接收 STOP，复用正常停止和线程 join、WIN 解绑、
VDEC 缓冲区释放、PCM 关闭路径；其他命令明确报告不支持。未设置环境变量时
不读取 stdin，保留原独立试播行为。STOP 属于中断，程序仍以非零状态退出，
不能将其当成 EOS 或自然播完。

后续接入仍需完成并分别验证：

- STATE/POSITION/PRESENTED/错误回报与 STOP 的协议退出语义。
- 暂停/恢复时同步处理音频设备、视频时钟和已排队帧。
- 跳转时刷新 demux/音频解码器、重采样器、VDEC/VPSS/WIN 队列及音画时间原点。
- 音量、选轨、字幕、矩形坐标和 Qt 图层共存。独立试播会隐藏 framebuffer，
  直接用于 Qt 会隐藏界面，需要明确 UI 图层策略。
- 全片 EOF、网络/损坏输入及解码资源不足时的清理。

现有 Qt 启动脚本和服务未被替换。192MiB MMZ 实验镜像及只读 TF 策略保持。

上板验证：分段STOP+CRLF识别及清理通过；stdin EOF后完整20秒重播通过。详情见out/hi3798mv200_6.12/control-boardtest。

### 2026-10-29：状态/进度协议与板端持久结果

container-duration-play.c新增可选HISTB_PLAYER_PROTOCOL：将原stdout诊断重定向stderr，以独立stdout回报STATE PLAYING、PRESENTED、POSITION position_ms duration_ms及STATE STOPPED。首帧信息实际可用后才回报开始；时长取容器元数据，受限片段结束不伪报全片EOS。真实失败发ERROR，主动STOP保持中断退出1。仅是Qt后端协议子集，暂停、跳转、字幕、选轨及UI图层尚未接入，现有Qt脚本/服务未替换。

新增scripts/archive/media612/src/run-duration-trial.sh，板端nohup运行，保存播放/协议、前后内核日志、内存/PCM状态及原子发布exit-status。20秒持久试播在启动SSH命令返回后独立完成，退出0；主机取回验证PLAYING/PRESENTED顺序、POSITION单调、片尾>19s、STOPPED及PCM关闭。另stdin STOP在3秒触发，stdout仅含协议、退出1，清理全0、PCM关闭。本轮没有重做5分钟验证。证据out/hi3798mv200_6.12/protocol-boardtest。

### 暂停和跳转试验（2026-10-29）

ALSA播放流新增PAUSE能力；暂停停止周期投递并调用AO Track Pause，恢复使用Track Start且保留ring位置，不走初始START的Flush/首帧重置。命令work使用READ_ONCE快照与WRITE_ONCE投递。仅声明播放流的暂停能力，录音流未启用。

板端当前手动加载 `/root/histb612-audio-test/hi_aiao-pause.ko`，旧模块保存在hi_aiao.before-pause.ko和原hi_aiao.ko。启动镜像未修改、模块未自动安装。模块不可卸载，回退需重启并重新加载旧hi_aiao.ko；192MiB池镜像保持。

`container-duration-play.c`增加PAUSE/PLAY，暂停PCM与WIN，停止后续视频接收和音频写入；暂停时继续处理控制输入。最多允许累计30秒暂停，防止试播无限挂起。正常、STOP和超时退出都先解除PCM暂停，再join线程和释放资源。原始20秒、120秒验证程序仍保留在板端。

`container-seek-play.c`在独立可执行程序中增加SEEK相对秒数（-3600..3600），相对最近一次显示进度计算，精度约1秒。停止并销毁旧会话后重新打开容器，从目标之前关键帧解码，释放目标前的视频输出并跳过目标前音频包，首个新画面后启动声音。新窗口/解码/PCM会话避免混用旧引用；任一CLEAN失败不进入下一会话。当前是受限片段播放器，不能当完整Qt后端使用，靠近文件结尾和缺失时间戳的跳转尚未验证。

验证：暂停约4秒后恢复并完成20秒；两次PAUSED音频快照间隔2秒，hw_ptr=125952、appl_ptr=133632均不变；PAUSED状态STOP正常清理退出。前跳约30秒再后退15秒，回报位置约33秒和22秒；另前跳10秒后暂停/恢复并播完20秒，960000采样帧、最大时钟采样偏差22.3ms、清理全0。未取得本轮现场暂停/跳转观感确认。

构建：`scripts/kernel612/tests/display-probe.sh aiao`，`scripts/archive/media612/build/duration-build.sh`，`scripts/archive/media612/build/seek-build.sh`。
暂停模块SHA256：196b6bc375ab8ac88674a87389699b598e027bc34dd81efddeda6743fd3f99f5。
跳转试播程序SHA256：7d9c53ca34e65cf85c2a35a74d546ed4f6c9fdcc6274c9c0d6ae8650904762de。
证据：pause-boardtest、seek-boardtest。

### 2026-10-30：五分钟持久试播完成，补齐音量控制

板端nohup独立记录的300秒Main10/AC3试播完整完成，exit-status=0，7203个唯一输出索引、14400000音频采样帧，主动丢帧0，清理全0、PCM关闭。本轮使用前述7d9c53ca...的跳转试播程序、196b6bc3...暂停模块及192MiB池。活动采样窗口最大偏差60.3ms，全300个CLOCK样本（含边界）范围-64.3..-26.3ms；均属软件时钟采样，不代表物理HDMI测量。中间CMA空闲快照76176KiB，前后状态及完整内核日志位于seek-boardtest/main10-durable-300s；未捕获新CMA分配失败。未取得本轮5分钟现场口型确认，也不能据此证明全片稳定。此前SSH截断的5分钟试验仍保留为未通过验证。

duration与seek源码增加VOLUME 0..1，使用原子固定点增益在板端软件PCM阶段调节，默认0.25；拒绝NaN、越界与无效字符串，控制帧边界生效。独立container-ui-play验证VOLUME0、恢复0.25、拒绝2/nan，随后SEEK10并完整播放20秒，960000音频采样帧、最大采样偏差41.3ms、清理全0、退出0。未请求本轮静音听感确认。最新UI控制试播程序SHA256 a919734762c3a22450435ff1d490f83ab4f967b0b8200ff6fde08e41593be860，原已验证程序保留。

Qt接入现状：板端Qt5.7.1有linuxfb平台插件，但现有启动器强制Mali/EGLFS，未发现/dev/mali或已部署的软件scenegraph插件；尚未验证Qt Quick软件显示，未修改其服务。STOP/PAUSE/PLAY/SEEK/VOLUME与状态/进度回报只是控制协议子集，尚缺选轨、字幕、变速、完整EOF及图层共存，不能声称Qt播放器已完成移植。当前新音频模块仅手动加载，重启不会自动加载；旧模块和192MiB启动镜像备份保留。最终SSH正常，PCM关闭、无残留通道节点，TF保持块级只读及ro/noload。

### 2026-10-30：GPU 与视频图层共存前置验证

Mali r8/6.12 和 Qt5.7.1 EGLFS 已上板运行，用户确认文字、卡片、移动动画正常；完整 quick-player 主界面使用隔离配置运行20秒退出0。现有 start-media.sh 仍为旧 GStreamer 管线，尚未替换或接通控制器。

seek 试播客户端新增显式 HISTB_QT_OVERLAY=1：要求原framebuffer可见，保存原HIFB色键并启用黑色色键，允许Qt黑色背景透出VDEC/WIN；退出时恢复色键，恢复失败标记cleanup_failed以阻止下一会话。默认独立试播行为保留。板端程序另名container-overlay-play，不覆盖container-ui-play。scripts/archive/media612/src/qt-overlay.qml提供黑底文字卡片和移动色块；run-gpu-window.sh qt-overlay同时运行Qt探针及20秒Main10/AC3，收集两端状态并恢复framebuffer/VT。

首轮视频/音频退出0，Qt渲染1495帧且Mali识别正确，但探针退出3。保存的截图实际含文字卡片和色块，原因是旧nonblack()只检查(5,5)像素，而该点按场景设计为黑色。已修复为检查整图，单独交叉编译探针，旧板端探针备份为scene-probe-gpu.before-overlay-check。首轮失败记录保留，不能改记为通过；修复后另行复测。硬解图层不包含在framebuffer截图中，现场叠加确认仍需用户反馈。

本地Qt产物携带原SPC060-2绝对qmake路径，现有qmake构建脚本因此失败；本次探针使用当前目录下的Qt头文件/库和SDK GCC5直接编译，命令保存于gpu-boardtest/scene-probe-direct-build.log。尚未修复整个Qt工具链的可迁移构建配置。

修复探针后的独立复测：media_status=0、gpu_status=0。Qt24.907秒1492帧、截图非黑；Main10/AC3完整20秒483个唯一输出索引、960000采样帧，软件采样最大偏差60.3ms，清理全0。证据gpu-boardtest/overlay-v4-retest及qt-overlay-v4-retest.log。最终PCM关闭、TF保持只读。现场叠加确认尚待用户回复，完整Qt控制器仍未连接此客户端。
