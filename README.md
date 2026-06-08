# Codex 聊天导出工具

这个项目用来读取本机 Codex 保存的会话 `jsonl` 文件，并导出成可读的 Markdown。

它会做两件事：

1. 复制一份原始 `jsonl` 会话文件。
2. 提取用户和助手的消息，生成一个 `md` 文件。

现在 `Project` 字段和导出文件名前缀，都会优先读取这条对话真实的项目路径 `cwd`，不再使用“导出到哪个目录”来冒充项目名。

## 项目结构

- `codex_chat_exporter.py`：核心导出逻辑和命令行入口
- `codex_chat_exporter_gui.py`：图形界面
- `run_gui.pyw`：无命令行窗口的 GUI 启动入口
- `run_gui.bat`：方便双击启动的批处理入口

## 文件名规则

导出文件名格式是：

```text
项目文件夹名-标题.md
```

比如你选择的项目文件夹叫 `1`，标题叫 `2`，那生成结果就是：

```text
1-2.md
```

脚本会自动处理 Windows 文件名里的非法字符，也会截断过长标题，避免路径出问题。

## 运行要求

- Python 3.9 或更高版本
- 本机已经有 Codex 的本地会话数据

## 先配路径

每个人的 Codex 数据目录不一定一样，所以路径不写死在代码里。

这个项目支持 3 种配置方式，优先级从高到低如下：

1. 命令行参数 `--codex-home`
2. 项目配置文件 `codex_chat_exporter.config.json`
3. 环境变量 `CODEX_CHAT_EXPORTER_CODEX_HOME` 或 `CODEX_HOME`

如果上面都没配，脚本最后才会回退到当前用户目录下的 `~/.codex`。

### 方式 1：配置文件

项目里已经给了示例文件 [codex_chat_exporter.config.example.json](</E:/Project/CodexBackup/codex_chat_exporter.config.example.json>)。

你可以照着新建一个 `codex_chat_exporter.config.json`，内容例如：

```json
{
  "codex_home": "C:\\Users\\你的用户名\\.codex"
}
```

### 方式 2：环境变量

PowerShell 示例：

```powershell
$env:CODEX_CHAT_EXPORTER_CODEX_HOME="C:\Users\你的用户名\.codex"
```

## 图形界面怎么用

如果你不想记命令参数，直接用图形界面。

### 打开方式 1：双击，无命令行黑窗口

优先直接双击项目里的 [run_gui.pyw](</E:/Project/CodexBackup/run_gui.pyw>)。

这个入口会直接打开图形界面，不带命令行窗口。

如果你习惯双击 `bat`，也可以用 [run_gui.bat](</E:/Project/CodexBackup/run_gui.bat>)，它现在也会转到 `pythonw` 去启动。

### 打开方式 2：命令行启动

```powershell
python .\codex_chat_exporter.py gui
```

### 图形界面里怎么操作

打开后按这个顺序：

1. 在“Codex 数据目录”里填你的 `.codex` 目录，或者点“选择目录”
2. 点“保存配置”
3. 点“刷新线程列表”
4. 在中间列表里选中你要导出的那条对话
5. 在“项目导出目录”里选一个文件夹
6. 如果你想改标题，就在“标题覆盖”里输入
7. 点“导出当前选中线程”

### 线程加载条数

GUI 顶部现在有“加载条数”和“全部”两个控件：

- 默认加载 `10` 条
- 你可以改成任意数字，比如 `50`、`100`
- 如果勾选“全部”，就会加载全部线程
- 改完以后点“刷新线程列表”生效

### 图形界面里的几个按钮

- `选择目录`：选择 Codex 数据目录或项目导出目录
- `保存配置`：把当前填写的目录保存到配置文件里，下次打开继续用
- `刷新线程列表`：重新读取本机聊天线程
- `导出当前选中线程`：导出列表里当前选中的一条
- `导出最新线程`：不看选中项，直接导出最新的一条
- `打开目录`：打开你设置的项目导出目录

### 导出完成后

界面会弹窗告诉你：

- Markdown 文件保存到了哪里
- 一共导出了多少条消息
- 一共复制了多少个原始 `jsonl`

## 怎么用

### 1. 查看本机有哪些线程

```powershell
python .\codex_chat_exporter.py list
```

### 2. 导出最新线程到当前目录

```powershell
python .\codex_chat_exporter.py export
```

### 3. 导出指定线程到某个项目文件夹

```powershell
python .\codex_chat_exporter.py export --thread-id 019ea520-d2e7-7200-81ce-36a142a59e7c --project-dir E:\Project\CodexBackup\1
```

### 4. 手动指定标题

```powershell
python .\codex_chat_exporter.py export --thread-id 019ea520-d2e7-7200-81ce-36a142a59e7c --project-dir E:\Project\CodexBackup\1 --title 2
```

这样就会生成：

```text
1-2.md
```

### 5. 临时直接指定 Codex 数据目录

```powershell
python .\codex_chat_exporter.py list --codex-home D:\MyCodexData\.codex
```

## 导出后会得到什么

导出完成后，项目目录里会出现：

```text
<project-dir>\
  <项目名>-<标题>.md
  source-jsonl\
    rollout-....jsonl
```

## 脚本实际做了什么

- 读取 `session_index.jsonl`，拿到线程 ID 和标题
- 到 `sessions` 目录里找对应的 `rollout-*.jsonl`
- 把用户消息从 `event_msg.user_message` 提取出来
- 把助手消息从 `response_item.message(role=assistant)` 提取出来
- 忽略工具调用、工具输出、推理内容、开发者提示等内部噪音

## 注意

- 只能导出当前这台机器上仍然存在的本地线程。
- 如果某段对话从未落盘、已经被删掉、或者属于别的设备/账号，这里导不出来。
