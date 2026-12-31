# 《明日方舟：终末地》官网干员资源提取工具

轻量化 Windows 桌面端工具，直连官网静态资源（无需浏览器内核），支持全量干员与时装的**高清静态立绘**、**3D 立绘视频（3840×1080 左右分屏 `enter` / `idle`）**、**半身像**与**头像**下载，并内置 FFmpeg 支持一键合成带 Alpha 透明通道的 1920×1080 VP9 `.webm` 视频。

---

## 一、快速使用（打包成品）

1. 将 `dist\EndfieldOperatorDownloader.exe` 复制到任意干净目录，双击启动（无终端黑框）。
2. 启动后自动在后台检测官网数据：
   - 本地缓存清单保存于 `.exe` 同级目录的 `cache/manifest.json`。
   - 若官网新增干员或时装，顶部横幅会自动高亮提示。
3. 在左侧选择干员（支持中/英文模糊搜索）与外观/时装，在右侧勾选需要下载的资源，点击 **开始下载**。
4. 所有下载结果均保存于 `.exe` 同级目录的 `output/` 下：
   ```text
   output/
   └── <干员名>_<key>/
       ├── 默认外观/
       │   ├── <干员名>_默认外观_立绘.png
       │   ├── <干员名>_默认外观_3D_enter.mp4
       │   ├── <干员名>_默认外观_3D_idle.mp4
       │   └── ...
       └── 时装_<时装名>/
           ├── <干员名>_<时装名>_立绘.png
           └── <干员名>_<时装名>_3D_idle.mp4
   ```

---

## 二、开发环境搭建

- **Python 版本**：推荐 Python 3.11+（已在 Python 3.12.4 验证）
- **安装依赖**：
  ```powershell
  pip install -r requirements.txt
  ```
- **源码运行 GUI**：
  ```powershell
  python main.py
  ```
- **命令行验证工具（无 GUI）**：
  ```powershell
  python cli_verify.py --operator perlica --appearance all --with-transparent
  ```

---

## 三、模块化架构与二次开发指南

项目严格分离**核心业务层 (`core/`)** 与 **GUI 表现层 (`gui/`)**，方便后续迭代增删功能：

```text
endfield-operator-3dvideo-downloader/
├── main.py                     # GUI 启动入口（高 DPI 与应用图标配置）
├── cli_verify.py               # 命令行测试/下载脚本
├── assets/
│   └── app_icon.ico            # 软件图标（桌面端窗口与 .exe 文件图标）
├── core/
│   ├── version.py              # 版本号与 GitHub 仓库元数据
│   ├── paths.py                # 统一路径解析（兼容源码与 PyInstaller sys.frozen）
│   ├── models.py               # 数据结构定义（OperatorInfo / SkinInfo / AssetType / UpdateDiff）
│   ├── scraper.py              # 官网 HTML + JS Chunk 动态解析器
│   ├── manifest.py             # 本地 manifest.json 缓存读写与新增干员/时装 diff
│   ├── downloader.py           # 任务规划、流式下载、Range 断点续传、去重跳过与重试
│   ├── video_processor.py      # FFmpeg 3840x1080 左右分屏合成透明视频模块
│   ├── updater.py              # GitHub Releases 自更新检测、下载与自动覆盖重启模块
│   └── service.py              # 统一业务门面（GUI 与 CLI 均只调用此层）
├── gui/
│   ├── workers.py              # QThread 后台线程（同步与下载）
│   ├── widgets.py              # 可搜索干员下拉框等自定义控件
│   └── app.py                  # 主窗口布局、交互联动与事件处理
├── endfield_downloader.spec    # PyInstaller 打包配置（已内置 FFmpeg 并裁剪无用 Qt 模块）
└── build.bat                   # Windows 一键重新打包脚本
```

### 常见扩展改造位置

| 想扩展/修改的功能 | 修改位置 |
| :--- | :--- |
| 官网前端改版后适配解析规则 | `core/scraper.py` |
| 新增可下载资源类型（如语音、背景图、WebP 立绘） | `core/models.py` (`AssetType`) → `core/downloader.py` (`build_download_tasks`) → `gui/app.py` (增加复选框) |
| 修改 `output/` 目录或文件命名规则 | `core/models.py` (`OperatorInfo.folder_name`) 与 `core/downloader.py` (`build_download_tasks`) |
| 增加透明视频输出格式（如 ProRes 4444 `.mov`）或调整画质 CRF | `core/video_processor.py` (`synthesize_transparent_video`) |
| 调整界面布局、新增批量全员下载或立绘预览 | `gui/app.py` / `gui/widgets.py`（通过 `core/service.py` 调用核心能力） |

---

## 四、重新打包为 `.exe`

修改代码后，直接双击或命令行运行：

```powershell
.\build.bat
```

或手动执行：

```powershell
pyinstaller --clean --noconfirm endfield_downloader.spec
```

- 打包产物位于 `dist\EndfieldOperatorDownloader.exe`。
- 如需排查运行期报错，可将 `endfield_downloader.spec` 顶部的 `CONSOLE_MODE = False` 改为 `True` 后重新打包，即可显示调试终端。
