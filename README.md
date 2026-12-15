# DanceBench · 本地 MMD 舞蹈工作台

选一段真人舞蹈和已绑定的 PMX 角色，在 Windows 上提取动作、生成视频、逐帧批注。界面和命令行调用同一套处理代码。默认先做 5 秒试片。

![DanceBench 动画生成页](studio.png)

## 怎么用

1. 双击 **Setup.cmd** 安装支持文件。首次下载需要联网。下面列出了需要用户自己完成的模型授权和运行环境选择。
2. 双击 **Start.cmd**。浏览器会打开仅监听本机的工作台。操作期间保留终端，结束后关闭终端即可停止服务。
3. 选择一个单人全身、固定镜头的 MP4，再选择角色主模型 .pmx，保留旁边的纹理目录。可用「添加封面图」绑定一张正面图，下次点击角色卡或选择同一张图片即可匹配模型。CLI 的 --model 也支持已绑定的图片，按文件内容匹配，改名不影响识别。无需三视图。只有图片时还需要先建模、绑骨和蒙皮。
4. 点 **生成动画**。新视频会转成 30 fps，经 FlowHMR 生成 SMPL-H 动作，再转换 VMD。Blender 导入 PMX、应用动作、设置全身机位、渲染，FFmpeg 合并画面和原片可用的音轨。已有配套 NPZ 时可以跳过动捕，视频须为对应的 30 fps 版本。
5. 在「工作目录」查看每次新建的工程。dance.mp4 是预览，dance.blend 可继续修改，motion.vmd 可复用。工程依赖原模型、贴图和视频，不要随意移动。scene.json 记录素材位置与有效片段。全段取实际识别出的动作和视频的共同区间。

## 首次安装

本项目以 Windows x64 为目标。使用可写、较短的目录，建议放在本地 SSD。下载 ZIP 后先完整解压。支持组件分别安装到 support 目录。安装脚本使用系统 curl、tar 和 PowerShell，下载三个固定版本的压缩包后逐一比对 SHA-256。压缩包合计约 1.09 GB，解压、运行时、动捕模型和渲染缓存另占空间。

- [FlowHMR-Windows 0.4.3](https://github.com/xiaoerofficial021-collab/FlowHMR-Windows/releases/tag/windows-v0.4.3) 提供便携 Python、动捕与 VMD 导出。Setup 默认调用它的公开模型下载程序。可选 Setup.cmd -SkipModels 先装软件。
- [Blender 4.5.17](https://download.blender.org/release/Blender4.5/) 和 [MMD Tools 4.5.14](https://github.com/MMD-Blender/blender_mmd_tools/releases/tag/v4.5.14) 使用独立的便携目录。
- 打开 support/Flow/FlowHMR/FlowHMR.exe，按显卡选择「运行环境」。本机使用 NVIDIA，其他后端未验证。按上游说明从 [MANO 下载页](https://mano.is.tue.mpg.de/download.php) 取得你有权使用的 mano_v1_2.zip 或 smplh.tar.xz。在 FlowHMR 的「模型」中导入压缩包，核对公开模型已下载。登录、同意条款和选择运行环境由用户完成。
- 已有环境可设置 FLOWHMR_HOME 指向包含 runtime 的 FlowHMR 目录，DANCEBENCH_BLENDER 指向带 portable 扩展的 blender.exe。安装离线软件包时把上述三个固定版本压缩包分别命名为 Flow.zip、Blender.zip、MMD.zip 放在 support 下，运行 Setup.cmd -Offline。仍需另备运行时和模型。
- 在 PowerShell 运行 **.\DanceBench.cmd doctor** 检查依赖文件。missing 应为空，smplh 应有值。文件齐全不代表显卡和推理环境已经通过实测。

## 审片与 AI

打开「审片批注」，选择 MP4 或在导出后点「进入审片」。拖动时间轴，使用前后帧按钮精确定位。暂停时单击标点或拖动框选，填写修改意见并保存。点击评论时间或时间轴标记跳回，支持编辑、归档、标记完成和重开。

评论和原帧截图保存在视频旁的 **视频名.mp4.review** 文件夹，需有写入权限。原片不会被涂改。对于可变帧率素材，请先转为恒定帧率再批注。建议每版使用不同文件名。点击「复制给 AI 的指令」会把待处理批注、时间和坐标复制到剪贴板。返回工作台时自动刷新评论状态。批注不自动修改模型。详见 [AI 操作说明](AI.md)。

```powershell
.\DanceBench.cmd schema
.\DanceBench.cmd doctor
.\DanceBench.cmd render --video "D:\demo\dance.mp4" --model "D:\demo\role\main.pmx" --output "D:\demo\take01" --seconds 5 --width 320
.\DanceBench.cmd comments "D:\demo\take01\dance.mp4"
.\DanceBench.cmd comments "D:\demo\take01\dance.mp4" --action add --frame 42 --box 0.30 0.24 0.13 0.16 --text "右手手腕翻转，检查前后五帧"
```

给本地 AI 的一句话：

> 按 DanceBench 的 README 和 AI.md 检查环境，用我提供的原舞 MP4 和已绑定 PMX 做 5 秒试片，读取我标记的帧、区域与截图，在副本里调整动作并导出新版，保留原文件。

需要看原始骨架或导出原舞对照时，打开 **Motion.cmd**。这是单独保留的[动捕检查工具](MOTION.md)。

## 验证与限制

- 本机短片验证包括 NVIDIA 分阶段动捕、60 帧 VMD 转换、PMX 导入、CPU 渲染、带音频 MP4 的独立合成测试以及浏览器审片测试。已用官方压缩包在独立目录测试离线解压、插件安装和缺失模型检测。联网下载全部权重及非 NVIDIA 环境未测试。全曲请先检查短片。严禁同时启动多个高负载任务。
- 自动流程适用于标准日文 MMD 骨骼，使用居中根节点、FK 腿部、简单卡通材质和固定机位。不同角色的脚底接触、指尖、裙摆、透明材质和骨骼命名需要复核。原项目的专用 FBX 绑定、裙摆碰撞修正、锁脚、口型、天台合成与歌词均未通用化。长视频尚未自动分段拼接，建议先切成短片。
- NVIDIA 路径分阶段提取，手部每两帧检测一次，渲染默认单线程，每 100 帧冷却 20 秒。其他设备调用上游默认推理程序。提取任务会在 FlowHMR/output/db_随机编号 下保存代理视频和动作文件，便于复用。批注、模型和本机绝对路径请勿提交。
- 仓库仅含工作台代码、操作说明和空白界面截图。各组件、权重、音乐、舞蹈与角色分别遵循各自许可。使用自己制作或已获授权的素材。
