# 声明

本项目原作者为https://github.com/Avenshy

原项目已停止更新维护,无法直接使用,现进行修正调整后已恢复其原功能

该脚本版权归于原作者,本项目仅进行修复与优化

目前维护者：

- [YZBRH](https://github.com/YZBRH/)
- [lxbsdsg](https://github.com/lxbsdsg/)

# 功能

- 刷学习时长与正确率：合并为一个入口，每个练习先学习指定时长（单位为**小时**，如 `1` 或 `0.5,1`），完成后再按需提交正确率
- 时长可固定或随机：默认固定 `0.5` 小时/节，单节上限 8 小时；超过 30 分钟的部分自动按 30 分钟一段拆开提交
- 支持按**总时长**分配：只填整批总时长（如 `4` 小时），程序先扫出这一批实际要刷的单元与条数，再**两级随机分配**——单元之间先各分一份（±25%），单元内部再拆到每个小节（±25%），各节相加恰好等于总时长；总时长上限 48 小时
- 正确率可选：填写固定正确率（如 100）或随机区间（如 70,100）；留空则只刷时长并保留已有正确率、完成状态
- 兼容原正确率模式：只填写正确率、时长留空时，继续使用原来的 20–40 秒默认学习时长与 4–10 秒间隔
- 可配置并行计时：支持同时为 1–4 个小节计时，网络提交仍串行保护；默认 1，并发越高越容易触发平台风控
- 正确率稳健写入：先在完整学习时长后提交正确率、完成状态和学习时长，避免零时长记录被服务端后续清空
- 统一学习内核：心跳计时、CMI 读取、停止处理和提交协议只维护一份
- Web 图形界面：任务在后台线程运行不卡顿、可随时停止、日志实时滚动
- 支持多选单元、单元内多选小节（不勾选小节 = 刷整个单元）
- 保留命令行入口

## 本仓库追加的能力（桌面版）

在原有 Web 界面上增加了一层桌面壳与若干功能，业务逻辑仍复用上游：

- **桌面窗口**：`desktop.py` 用 WebView2 承载原 Flask 界面，无黑框控制台、无浏览器标签页；单实例（重复双击只把已有窗口提到前台），关窗即退出。
- **账号记忆**：登录后可勾选「记住账号」，账号密码与登录 Cookie 用 Windows DPAPI 加密存在 `%LOCALAPPDATA%\WelearnHelper\profile.bin`，只有当前 Windows 用户能解开；下次打开自动填充并尝试免登录。
- **任务页刷课**：课程主页「任务」页签里的练习不在目录树中，程序可单独读取并刷（`/ajax/task.aspx` → `TaskSco.aspx`）。任务条目与目录小节使用同一套 SCORM 提交接口。
- **定时刷课**：设定开始/结束时间，到点自动开刷、到点自动停，可仅一次或每天重复；窗口最小化照常运行。勾选范围会存成快照，之后改勾选不影响已排定的那次。
- **学习概况**：已完成练习 / 累计时长 / 平均正确率 / 本周努力值（积分），并显示与班级同学的对比与排名；努力值可展开查看分项构成。
- **界面可折叠**：每个面板可点击标题折叠，折叠状态与参数设置记在 localStorage，跨次保留。
- **参数记忆**：时长与正确率各自支持「固定 / 随机」两种形态，两种形态的值分别保存，切换不互相覆盖。

可选环境变量：

- `WELEARN_PORT`：主界面端口（默认 17777）
- `WELEARN_DEVTOOLS=1`：启用本地调试接口（默认关闭，仅排障时使用）

# 使用

## 环境准备

以下路径是原作者机器上的 Python，换成你自己的即可（在 PATH 里的话直接写 `python`）：

```
python -m pip install -r requirement.txt
```

## 图形界面(推荐)

双击 一键启动.bat，或手动运行：

```
python -u web_gui.py
```

启动后自动打开浏览器 http://127.0.0.1:17777/ ，按 Ctrl+C 退出。

操作流程：输入账号密码并登录 → 选择课程 → 勾选单元（或勾选“全部单元”）→ 可展开单元勾选小节 → 填写学习时长、可选正确率和并发计时数 → 开始任务。任务运行中可随时点击“停止”。

学习时长以**小时**为单位，默认填 `0.5`，即每个练习先学半小时；想要固定值就填一个数（如 `1`、`1.5`），想要随机就切到「随机」并填区间（如 `0.5,1`，界面也会显示成 `0.5~1`）。单节上限 8 小时，超过 30 分钟的部分会按 30 分钟一段拆开提交。正确率留空时不会修改已有正确率。只刷正确率时把时长留空即可，此时沿用 20–40 秒的兜底学习时长。

时长还有一种「总量」形态：点选「总量」后只填整批总共要刷多少小时（默认 4，上限 48）。程序会先扫出这一批实际要刷的单元和条数（时长留空时已完成、未开放的条目会被跳过），再**两级随机分配**：先给每个单元分一份（在该单元的平均份额上下 25% 浮动，所以单元之间长短不一），再在单元内部拆到各个小节（同样上下 25% 浮动）。除不尽的秒数按区间随机吸收，各条相加恰好等于总时长。总量与单条时长只能填一个。

可选环境变量：

- `WELEARN_PORT`：修改监听端口（默认 17777）
- `WELEARN_NO_OPEN=1`：跳过自动打开浏览器（适合无桌面/远程环境）

## 打包 / 使用 Windows 可执行文件

从 GitHub Release 下载 `WelearnHelper.exe` 后直接双击运行，无需安装 Python；程序会在本机启动 Web 图形界面并自动打开浏览器。

本仓库维护者可重新打包：

```
python -m pip install -r requirement.txt -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File scripts/build_exe.ps1
```

打包产物为 `dist/WelearnHelper.exe`。推送 `v*` 标签后，GitHub Actions 会运行测试、打包并把 EXE 与 SHA-256 校验文件上传到 GitHub Release。

## 命令行

双击 命令行启动.bat 或不带参数运行，进入原来的菜单模式：

```
python -u main.py
```

带参数运行则一次性跑完，适合脚本、定时器与 CI：

```
python main.py -u 账户 -p 密码 -l 课程id -w 任务类型 [其它选项]
```

- `-u/--user`：账号（也可用环境变量 `WELEARN_USER`）
- `-p/--password`：密码（也可用环境变量 `WELEARN_PASSWORD`）
- `-l/--course`：课程id，支持课程序号（从 1 开始）、课程 cid 或课程名片段（也可用环境变量 `WELEARN_COURSE`）
- `-w/--work`：任务类型，`unit` = 刷单元和小节，`task` = 做「任务」页签里的练习（也可用环境变量 `WELEARN_WORK`）

其它选项：

| 选项 | 说明 | 可用的环境变量 |
| --- | --- | --- |
| `-n/--unit` | unit 模式的单元范围：`0` 全部（默认）、`1`、`1,2`、`1-3` | — |
| `-s/--section` | unit 模式只刷部分小节：`2:1,3`、多段用 `;` 分隔；只选一个单元时可简写 `1,2` | — |
| `-t/--task` | task 模式指定任务 id，可重复或逗号分隔；省略则跑该课程全部任务 | — |
| `-d/--duration` | 每节学习时长，单位**小时**：`0.5`（默认）或 `0.5,1`；精确到分/秒可写 `30m` / `90s` | `WELEARN_DURATION` |
| `-T/--total` | 整批总学习时长（单位**小时**，单值 `4`），按实际条数自动均分；与 `-d` 只能填一个 | `WELEARN_TOTAL` |
| `-a/--accuracy` | 提交正确率：`100` 或 `70,100`；留空只刷时长、保留原正确率 | `WELEARN_ACCURACY` |
| `-c/--workers` | 并行计时条目数 1~4（默认 1） | `WELEARN_WORKERS` |
| `--list` | 只读取课程/单元/任务/小节清单，不提交任何数据（排障用） | — |

上表这六个（账号、密码、课程、任务类型、正确率、并发）都能用环境变量代替命令行参数——命令行参数会留在 `ps` 与 shell 历史里，CI 场景建议走环境变量。task 模式会忽略 `-n/-s`，所以同一套参数可以复用。


示例：

```
# 刷第 1 门课程的全部单元，每节半小时（默认），保留原正确率
python main.py -u 13800000000 -p 密码 -l 1 -w unit

# 只刷单元 1、2 的第一小节，每节 1 小时并写入 100% 正确率
python main.py -u 13800000000 -p 密码 -l 1 -w unit -n 1,2 -s 1:1 -d 1 -a 100

# 整批共刷 4 小时，按实际条数自动均分（20 条 → 每条 12 分钟）
python main.py -u 13800000000 -p 密码 -l 1 -w unit --total 4 -a 100

# 做任务页签里指定的两个任务（做任务建议带 -a，否则只加时长不改完成状态）
python main.py -u 13800000000 -p 密码 -l 课程cid -w task -t 12345,67890 -a 100

# 先确认账号、课程、任务都能读到，不提交
python main.py -u 13800000000 -p 密码 -l 1 -w task --list
```

退出码：`0` 全部成功、`1` 有失败或被参数校验拦住、`130` 被 Ctrl+C / SIGTERM 打断（收到停止信号会先收尾当前条目）。


## Docker

仓库自带 Dockerfile（命令行模式，无需本机安装 Python）：

```
docker build -t welearn-helper .
docker run -it --rm welearn-helper
```

带参数跑一次（凭据用环境变量传，不进命令行参数）：

```
docker run --rm -e WELEARN_USER=账号 -e WELEARN_PASSWORD=密码 -e WELEARN_COURSE=1 welearn-helper python main.py -w unit
```

## GitHub Actions（云端定时刷课）

工作流文件：`.github/workflows/welearn.yml`。**六个敏感项全部走仓库 Secrets**，既不写进代码，也不出现在命令行参数与 Run workflow 表单里：

1. 仓库 → Settings → Secrets and variables → Actions → New repository secret，添加：

   | Secret | 是否必填 | 说明 | 示例 |
   | --- | --- | --- | --- |
   | `WELEARN_USER` | 必填 | 账号 | `13800000000` |
   | `WELEARN_PASSWORD` | 必填 | 密码 | — |
   | `WELEARN_COURSE` | 必填 | 课程id：课程序号 / cid / 课程名片段 | `2386` |
   | `WELEARN_WORK` | 选填 | 任务类型：`unit` 或 `task`，留空＝`unit` | `unit` |
   | `WELEARN_ACCURACY` | 选填 | 提交正确率：`100` / `70,100`，留空＝保留原正确率 | `100` |
   | `WELEARN_WORKERS` | 选填 | 并行计时条目数 1~4，留空＝`1` | `1` |

2. 仓库 → Actions → 「Welearn 自动刷课」→ Run workflow，表单里只剩非敏感参数：`unit`（单元范围）、`section`（小节）、`task`（任务 id）、`duration`（每节时长）、`total`（整批总时长）、`list_only`（只读排障）。
   - 想按总时长跑就在 `total` 填小时数（如 `4`），`duration` 保持默认留空即可；两个都填时工作流只认 `total` 并给出一条 warning，CLI 层面则是直接报错。
   - `total` 受本 job 的 `timeout-minutes: 350` 限制，超过约 5 小时会被工作流提前拦下（续跑不了，只能本地跑或调大 timeout）。
   - 定时任务（`schedule`）读不到表单输入，可在仓库 Settings → Secrets and variables → Actions → **Variables** 里设 `WELEARN_TOTAL`（或 `WELEARN_DURATION`），工作流会用它兜底。
3. 需要每天自动跑：编辑 `.github/workflows/welearn.yml`，把文件末尾 `schedule` 的注释去掉并改成想要的 UTC 时间（`0 23 * * *` = 北京时间 07:00）。

说明：

- 六个 `WELEARN_*` 都以环境变量注入 job，CLI 直接从环境读，所以 `ps`、启动参数、日志里都不会出现明文；GitHub 还会对 Secrets 值自动打码。
- `WELEARN_ACCURACY`、`WELEARN_WORKERS`、`WELEARN_WORK` 允许留空，留空时按默认值走（保留原正确率 / 1 / unit）。
- 工作流会把 `-n`/`-s` 无条件传给 CLI；task 模式会自动忽略这两个参数，因此同一份 Secrets 可以在两种模式间切换。
- 运行结束会把最后 40 行写进 job 的 Summary，完整日志作为 artifact `welearn-log-*` 保留 7 天。
- 公共仓库请注意：Actions 的日志与 artifact 对所有人可见，先跑一次 `list_only` 确认输出里没有你不想公开的信息。
- 云端出口 IP 与校园网不同，触发平台风控的概率更高；建议并发保持 `1`，时长不要违背常理。

### 长时长接力：`.github/workflows/welearn-long.yml`

GitHub 单个 job 硬上限 6 小时，这个工作流用「分段串行」绕过去，同时支持两种用法：

| 用法 | 怎么触发 | 参数 |
| --- | --- | --- |
| **每天自动接力**（默认） | `schedule` 每天 UTC 01:00（北京 09:00）自动跑一次 | `per_hours=4.5`、`segments=1`，一周左右凑满 30 小时 |
| **一次连跑** | 手动 Run workflow | `per_hours=5`、`segments=6` → `5 × 6 = 30 小时` |

表单字段：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `per_hours` | `4.5` | 每段学习时长（小时），上限 5（给 350 分钟 timeout 留余量） |
| `segments` | `1` | 本次跑几段，1~6；6 个槽位之外的在 gate 步骤里直接跳过 |
| `unit` / `section` / `task` | `0` / 空 / 空 | 与普通工作流一致 |

- 每段都是 `python main.py -T <per_hours>`，已完成条目自动跳过，所以第 2 段起只刷剩下的
- `max-parallel: 1` 保证同一时刻只有一段在跑；两个工作流共用 `concurrency: welearn-helper`，不会同时登录同一账号
- `fail-fast: false`：某段超时或失败不会影响后面的段继续接力
- 每段日志单独存 artifact `welearn-long-log-<run>-seg<N>`
- **定时触发读不到表单默认值**（`schedule` 的 `inputs` 是空的），时长靠 `env` 里的 `|| '4.5'` 兜底，改默认值要同时改这两处
- 长时间没提交代码，GitHub 会在 60 天后自动停用 `schedule`，需要去 Actions 页面点一下重新启用
- **代价**：私有仓库按分钟计费，4.5 小时 = 270 分钟/天，Free 计划 2000 分钟/月 ≈ 一周就用完；连续 30 小时不间断也不符合真人学习节奏，风控风险高于「每天 4.5 小时 × 7 天」

# 更新日志

完整变更记录见 [CHANGELOG.md](CHANGELOG.md)。

当前版本 0.5.0-beta 的新增与修复见该文件开头。
