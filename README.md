# 面向钢琴初学者的拍谱与自动指法标注工具

在本机上传单页 PNG/JPG 乐谱。Audiveris 导出 MusicXML，页面展示排版预览和逐小节识别结果。选择右手谱表和连续 4–8 小节后，PianoPlayer 原版给对应起音添加指法。可下载原版输出 MusicXML 和由这份 MusicXML 导出的 PDF。两个输出保留整页乐谱。

## Windows 启动

安装 Python 3.10+、Audiveris Windows Console 版和 MuseScore Studio 4。PianoPlayer 使用团队验证的上游提交。项目内可使用以下 PowerShell 命令安装到虚拟环境。

```powershell
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install 'git+https://github.com/marcomusy/pianoplayer@6fb0e2114d7b21f75c0be5208172e1243a57323e'
```

执行 `powershell.exe -NoProfile -File .\launch.ps1`，会打开 Edge 应用窗口并连接 `http://127.0.0.1:8765/`。桌面快捷方式可使用同一启动命令和项目工作目录。在机器上的安装路径与默认路径不同时，把以下内容保存在工作树根目录的 `launch.local.psd1`，填写实际路径。

```powershell
@{
    PYTHON_EXE      = 'C:\path\to\python.exe'
    AUDIVERIS_EXE   = 'C:\path\to\Audiveris.exe'
    PIANOPLAYER_EXE = 'C:\path\to\pianoplayer.exe'
    MUSESCORE_EXE   = 'C:\path\to\MuseScore4.exe'
}
```

各工具就绪状态独立显示。修改运行路径后，关闭原有服务进程并重新启动。日志位于 `%LOCALAPPDATA%\PianoFingeringAssistant`。本机图像、XML 和 PDF 转换使用临时目录，请求结束后清理。桌面快捷方式、环境目录、缓存及本机配置均在 Git 忽略清单中。

## 调用约定

- **A · 识谱**：接收 PNG/JPG，Audiveris CLI 使用 `-batch -export -output <目录> -- <图片>`，交付 MusicXML。工作台从 MusicXML 读取 part、staff 和小节编号。页面把实际编号显示给用户，用在 part 内从 1 开始的顺序定位选段。
- **B · 指法**：接收原始 MusicXML、从 0 开始的 part、从 1 开始的 staff 和起止小节位置。适配器把位置映射为 PianoPlayer 的数字小节号，调用已验证的原版参数 `-r --manual-routing -d 0 --hand-size M --chord-note-stagger-s 0.05 -z`，返回上游原始输出。当前只覆盖选定谱表内的单声部旋律。
- **PDF 与下载**：MusicXML 下载使用 B 的原始输出字节。PDF 导出使用完全相同的字节执行 `MuseScore4.exe -o score.pdf score.musicxml`。如果 PDF 导出失败，仍可下载已生成的 MusicXML。排版预览采用同一 MuseScore 安装生成。

初学者指法切换目前只在标明“示例”的区域出现。正式算法就绪后需接入实际生成及两种下载格式，再做对照验收。
