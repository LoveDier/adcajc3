"""参数化命令行执行:把原来那套 input() 问答改成一次跑完的 args 入口。

用法(详见 python main.py -h):

    python main.py -u 账号 -p 密码 -l 课程 -w unit
    python main.py -u 账号 -p 密码 -l 课程 -w unit -n 1,2 -s 2:1,3 -d 30 -a 100
    python main.py -u 账号 -p 密码 -l 课程 -w task -t 12345

账号/密码/课程也支持从环境变量 WELEARN_USER / WELEARN_PASSWORD / WELEARN_COURSE
读取,这样 CI(GitHub Actions 的 secrets)里不必把凭据写进命令行参数。
"""

from __future__ import annotations

import argparse
import os
import re
import signal
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import welearn_common
from welearn_common import LoginError, WelearnError
from welearn_study import (
    DEFAULT_STUDY_HOURS,
    DEFAULT_STUDY_SECONDS,
    MAX_PARALLEL_WORKERS,
    MAX_STUDY_SECONDS,
    MAX_TOTAL_SECONDS,
    describe_duration,
)
from welearn_time import TimeTask
from version import __version__

ENV_USER = "WELEARN_USER"
ENV_PASSWORD = "WELEARN_PASSWORD"
ENV_COURSE = "WELEARN_COURSE"
ENV_WORK = "WELEARN_WORK"
ENV_ACCURACY = "WELEARN_ACCURACY"
ENV_WORKERS = "WELEARN_WORKERS"
ENV_DURATION = "WELEARN_DURATION"
ENV_TOTAL = "WELEARN_TOTAL"

WORK_UNIT = "unit"      # 刷目录里的单元与小节
WORK_TASK = "task"      # 刷课程「任务」页签里的练习

# -w 允许的口语写法都收进来,免得用户还要去猜规范拼写
_WORK_ALIASES: Dict[str, str] = {
    "unit": WORK_UNIT, "units": WORK_UNIT, "section": WORK_UNIT,
    "sections": WORK_UNIT, "1": WORK_UNIT, "unit_section": WORK_UNIT,
    "单元": WORK_UNIT, "小节": WORK_UNIT, "刷单元": WORK_UNIT, "刷小节": WORK_UNIT,
    "task": WORK_TASK, "tasks": WORK_TASK, "2": WORK_TASK,
    "任务": WORK_TASK, "做任务": WORK_TASK, "刷任务": WORK_TASK,
}

MAX_STUDY_HOURS = MAX_STUDY_SECONDS // 3600   # 单节学习时长上限(小时),与内核一致
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_STOPPED = 130            # 约定俗成:被 Ctrl+C / SIGTERM 打断


def _log(message: str) -> None:
    """行缓冲输出。GitHub Actions 里也靠这个让日志按顺序出现。"""
    print(message, flush=True)


def _elapsed(started: float) -> str:
    seconds = int(max(0.0, time.time() - started))
    return f"{seconds // 60}分{seconds % 60}秒"


def _mask(text: str) -> str:
    """账号只露前两位,避免日志(尤其公开仓库的 Actions 日志)里出现完整账号。"""
    text = str(text or "")
    if len(text) <= 2:
        return "*" * len(text)
    return text[:2] + "*" * (len(text) - 2)


# ------------------------------------------------------------------ 参数解析
def parse_int_list(text: str, name: str = "编号") -> List[int]:
    """'1,2,5-7' -> [1, 2, 5, 6, 7];支持中英文逗号、空格与区间。"""
    numbers: List[int] = []
    for chunk in re.split(r"[,，\s]+", str(text or "").strip()):
        if not chunk:
            continue
        span = re.fullmatch(r"(\d+)\s*[-~]\s*(\d+)", chunk)
        try:
            if span:
                lo, hi = int(span.group(1)), int(span.group(2))
                if lo > hi:
                    raise ValueError(f"{name}区间下限大于上限: {chunk!r}")
                numbers.extend(range(lo, hi + 1))
            else:
                numbers.append(int(chunk))
        except ValueError as exc:
            if isinstance(exc, ValueError) and "下限大于上限" in str(exc):
                raise
            raise ValueError(f"{name}格式错误: {chunk!r}(示例 1 / 1,2 / 1-3)")
    return sorted(set(numbers))


def parse_unit_spec(text: Optional[str]) -> Union[int, List[int]]:
    """单元选择:空/0/all -> 0(全部);'1,2' -> [1,2]。"""
    raw = str(text if text is not None else "").strip()
    if raw in ("", "0", "all", "*", "全部"):
        return 0
    units = parse_int_list(raw, name="单元编号")
    if not units:
        return 0
    if units[0] < 1:
        raise ValueError("单元编号从 1 开始")
    return units


def parse_section_spec(specs: Optional[Sequence[str]],
                       units: Union[int, List[int]]) -> Optional[Dict[int, List[int]]]:
    """小节选择:['2:1,3;3:1'] -> {2:[1,3], 3:[1]}。

    只选了一个单元时可以省略单元前缀,直接写 '1,3'。
    """
    if not specs:
        return None
    section_map: Dict[int, List[int]] = {}
    single_unit = units[0] if isinstance(units, list) and len(units) == 1 else None
    for raw in specs:
        for part in str(raw).split(";"):
            part = part.strip().replace("：", ":")
            if not part:
                continue
            if ":" in part:
                left, right = part.split(":", 1)
                try:
                    unit_no = int(left.strip())
                except ValueError:
                    raise ValueError(f"小节格式错误: {part!r}(应为 单元:小节,如 2:1,3)")
                secs = parse_int_list(right, name="小节编号")
                if not secs:
                    raise ValueError(f"小节格式错误: {part!r}(冒号后面没有编号)")
            else:
                if single_unit is None:
                    raise ValueError(
                        f"小节格式错误: {part!r}(未指定单一单元时请写成 单元:小节,如 2:1,3)")
                unit_no = single_unit
                secs = parse_int_list(part, name="小节编号")
            if unit_no < 1:
                raise ValueError("单元编号从 1 开始")
            if secs and secs[0] < 1:
                raise ValueError("小节编号从 1 开始")
            section_map.setdefault(unit_no, []).extend(secs)
    return {unit: sorted(set(secs)) for unit, secs in section_map.items() if secs} or None


def _parse_optional_numeric(value: Any) -> Union[int, Tuple[int, int], None]:
    text = str(value if value is not None else "").strip()
    return welearn_common.parse_numeric_param(text) if text else None


def _parse_optional_duration(value: Any) -> Union[int, Tuple[int, int], None]:
    """时长输入以小时为单位('0.5' / '0.5,1'),内部换算成秒。"""
    text = str(value if value is not None else "").strip()
    return welearn_common.parse_duration_param(text) if text else None


def _validate_duration(value):
    if value is None:
        return None
    if isinstance(value, tuple):
        lo, hi = value
        if not (1 <= lo <= hi <= MAX_STUDY_SECONDS):
            raise ValueError(
                f"时长区间应在 1 秒~{MAX_STUDY_HOURS} 小时且下限不大于上限")
        return value
    if not (1 <= value <= MAX_STUDY_SECONDS):
        raise ValueError(f"学习时长应在 1 秒~{MAX_STUDY_HOURS} 小时之间")
    return value


def _validate_total(value):
    """总时长只接受单个值(小时换算后的秒数),不支持区间。"""
    if value is None:
        return None
    if isinstance(value, tuple):
        raise ValueError("总时长只接受单个数字,不支持区间(总额分配是另外一个参数)")
    if not (1 <= value <= MAX_TOTAL_SECONDS):
        raise ValueError(
            f"总时长应在 1 秒~{MAX_TOTAL_SECONDS // 3600} 小时之间")
    return value


def _validate_accuracy(value):
    if value is None:
        return None
    if isinstance(value, tuple):
        lo, hi = value
        if not (0 <= lo <= hi <= 100):
            raise ValueError("正确率区间应在 0~100 之间且下限不大于上限")
        return value
    if not (0 <= value <= 100):
        raise ValueError("正确率应在 0~100 之间")
    return value


def normalize_work(text: str) -> str:
    """把 -w 的写法归一成 unit / task。"""
    key = str(text or "").strip().lower()
    work = _WORK_ALIASES.get(key)
    if work is None:
        raise ValueError(
            f"未知任务类型 {text!r},可选 unit(刷单元和小节)或 task(做任务)")
    return work


# ------------------------------------------------------------------ 课程定位
def resolve_course(courses: List[dict], spec: str) -> Tuple[int, dict]:
    """按 cid 精确匹配 > 课程序号 > 课程名片段,返回 (序号, 课程)。"""
    text = str(spec if spec is not None else "").strip()
    if not text:
        raise ValueError("课程id不能为空(用 -l 或环境变量 " + ENV_COURSE + ")")

    for index, course in enumerate(courses, start=1):
        if str(course.get("cid", "")).strip() == text:
            return index, course

    if text.isdigit():
        index = int(text)
        if 1 <= index <= len(courses):
            return index, courses[index - 1]
        raise ValueError(f"课程序号 {index} 超出范围(当前账号共 {len(courses)} 门课程)")

    matched = [(i, c) for i, c in enumerate(courses, start=1)
               if text in str(c.get("name", ""))]
    if len(matched) == 1:
        return matched[0]
    if len(matched) > 1:
        names = "、".join(f"[{i}] {c.get('name', '')}" for i, c in matched)
        raise ValueError(f"课程名匹配到多门课程,请改用课程序号或 cid:{names}")
    raise ValueError(f"没找到课程 {text!r},可用课程序号 / 课程 cid / 课程名片段")


# ------------------------------------------------------------------ 打印辅助
def _print_courses(courses: List[dict]) -> None:
    _log("[*] 当前账号下的课程:")
    for index, course in enumerate(courses, start=1):
        _log("    [{:>2}] 完成度 {:>3}%  {}  (cid={})".format(
            index, course.get("per", 0), course.get("name", ""), course.get("cid", "")))


def _print_units(units: List[dict]) -> None:
    _log("[*] 单元列表(0=全部单元):")
    for index, unit in enumerate(units, start=1):
        _log("    [{:>2}] {}  {}".format(
            index, unit.get("unitname", ""), unit.get("name", "")))


def _normalize_task(raw: dict) -> dict:
    """把 /ajax/task.aspx 的原始条目整理成 {taskid,name,type,status,begin,end}。"""
    href = str(raw.get("TaskHref", ""))
    found = re.search(r"(\d+)", href)
    return {
        "taskid": found.group(1) if found else "",
        "name": raw.get("TaskName", ""),
        "type": raw.get("TaskTypeName", ""),
        "status": raw.get("Status", ""),
        "begin": raw.get("BeginDateStr", ""),
        "end": raw.get("EndDateStr", ""),
    }


def _print_tasks(tasks: List[dict]) -> None:
    _log("[*] 任务列表:")
    for task in tasks:
        _log("    taskid={:<10} {}  {}{}~{}".format(
            task["taskid"], task["name"], f"[{task['type']}] " if task["type"] else "",
            task["begin"], task["end"]))


def _print_result(result: Dict[str, Any]) -> None:
    if result.get("accuracy_submitted"):
        _log("[=] 方式1:成功 {} / 失败 {}".format(
            result.get("way1_succeed", 0), result.get("way1_failed", 0)))
        _log("[=] 方式2:成功 {} / 失败 {}".format(
            result.get("way2_succeed", 0), result.get("way2_failed", 0)))
    _log("[=] 共处理 {} 条,成功 {} 条,失败 {} 条,跳过 {} 条".format(
        result.get("total", 0), result.get("succeed", 0),
        result.get("failed", 0), result.get("skipped", 0)))
    for index, error in enumerate(result.get("errors") or [], start=1):
        _log(f"    第{index}个错误:{error}")


# ------------------------------------------------------------------ 信号处理
def _install_signal_handlers(stop_event: threading.Event) -> Dict[int, Any]:
    """CI 里被取消任务会收到 SIGTERM,这里让它走"停止"分支而不是硬杀在半途。"""
    previous: Dict[int, Any] = {}

    def _handler(signum, frame):
        _log("\n[!] 收到停止信号,正在结束当前条目...")
        stop_event.set()

    for name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            previous[sig] = signal.getsignal(sig)
            signal.signal(sig, _handler)
        except (ValueError, OSError, RuntimeError):
            previous.pop(sig, None)
    return previous


def _restore_signal_handlers(previous: Dict[int, Any]) -> None:
    for sig, handler in previous.items():
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError, RuntimeError):
            pass


# ------------------------------------------------------------------ 主流程
def _run_task_mode(task, args, duration, accuracy, workers,
                   stop_event: threading.Event,
                   total=None) -> int:
    try:
        raw_tasks = task.fetch_tasks()
    except (LoginError, WelearnError) as error:
        _log(f"[!] 读取任务列表失败:{error}")
        return EXIT_FAIL
    tasks = [t for t in (_normalize_task(x) for x in raw_tasks) if t["taskid"]]
    _print_tasks(tasks)
    if not tasks:
        _log("[!] 该课程没有任务页条目")
        return EXIT_OK

    if args.task:
        wanted: List[int] = []
        for spec in args.task:
            wanted.extend(parse_int_list(spec, name="任务id"))
        wanted_text = {str(x) for x in wanted}
        targets = [t for t in tasks if t["taskid"] in wanted_text]
        missing = sorted(wanted_text - {t["taskid"] for t in tasks})
        if missing:
            _log(f"[!] 这些任务id不在列表里,已忽略:{','.join(missing)}")
        if not targets:
            _log("[!] 没有匹配到任何任务")
            return EXIT_FAIL
    else:
        targets = tasks

    _log("[*] 目标:{}共 {} 条任务".format(
        "" if args.task else "全部任务,", len(targets)))
    succeed_total = failed_total = 0
    for item in targets:
        if stop_event.is_set():
            break
        _log(f"[*] ===== 任务 {item['taskid']} {item['name']} =====")
        try:
            result = task.run_task(
                item["taskid"],
                duration if duration is not None else DEFAULT_STUDY_SECONDS,
                accuracy, None, parallel_workers=workers, total=total)
        except (LoginError, WelearnError) as error:
            _log(f"[!] 任务 {item['taskid']} 跳过:{error}")
            continue
        _print_result(result)
        succeed_total += int(result.get("succeed", 0) or 0)
        failed_total += int(result.get("failed", 0) or 0)

    _log(f"[=] 汇总:成功 {succeed_total} 条,失败 {failed_total} 条")
    if stop_event.is_set():
        return EXIT_STOPPED
    return EXIT_OK if failed_total == 0 else EXIT_FAIL


def _run_unit_mode(task, args, units, sections, duration, accuracy, workers,
                   stop_event: threading.Event,
                   total=None) -> int:
    desc = "全部单元" if units == 0 else "单元 " + ",".join(str(u) for u in units)
    if sections:
        desc += " 小节 " + ";".join(
            f"{u}:" + ",".join(str(s) for s in secs) for u, secs in sorted(sections.items()))
    _log("[*] 开始:{} 时长={} 正确率={} 并发={}".format(
        desc,
        (f"总 {describe_duration(total)},按单元与条数随机分" if total is not None
         else describe_duration(duration) if duration is not None
         else "默认 20~40 秒"),
        accuracy if accuracy is not None else "保留原值",
        workers))
    try:
        result = task.run(units, duration, sections,
                          accuracy=accuracy, parallel_workers=workers,
                          total=total)
    except (LoginError, WelearnError) as error:
        _log(f"[!] 任务中断:{error}")
        return EXIT_STOPPED if stop_event.is_set() else EXIT_FAIL
    _print_result(result)
    if stop_event.is_set():
        return EXIT_STOPPED
    return EXIT_OK if int(result.get("failed", 0) or 0) == 0 else EXIT_FAIL


def _execute(args, work: str, units: Union[int, List[int]],
             sections: Optional[Dict[int, List[int]]],
             duration, accuracy, workers: int,
             task_factory: Callable[..., TimeTask] = TimeTask,
             total=None) -> int:
    stop_event = threading.Event()
    previous_handlers = _install_signal_handlers(stop_event)
    started = time.time()
    try:
        _log(f"[*] Welearn Helper {__version__}  账号={_mask(args.user)}  任务类型={work}")
        if work == WORK_TASK and (sections or units != 0):
            # 让工作流可以无脑把 -n/-s 一起传进来:task 模式下它们没有意义
            _log("[*] task 模式不使用 -n/-s,已忽略单元与小节参数")
            sections = None
            units = 0
        task = task_factory(args.user, args.password,
                            on_log=_log, stop_event=stop_event)
        try:
            task.login()
        except (LoginError, WelearnError) as error:
            _log(f"[!] 登录失败:{error}")
            return EXIT_FAIL

        try:
            courses = task.fetch_courses()
        except (LoginError, WelearnError) as error:
            _log(f"[!] 读取课程失败:{error}")
            return EXIT_FAIL
        _print_courses(courses)

        try:
            index, course = resolve_course(courses, args.course)
        except ValueError as error:
            _log(f"[!] {error}")
            return EXIT_FAIL
        _log("[*] 选中课程:[{}] {}  cid={}".format(
            index, course.get("name", ""), course.get("cid", "")))

        try:
            unit_rows = task.fetch_units(course["cid"])
        except (LoginError, WelearnError) as error:
            _log(f"[!] 读取单元列表失败:{error}")
            return EXIT_FAIL
        _print_units(unit_rows)

        all_unit_numbers = list(range(1, len(unit_rows) + 1))
        if isinstance(units, list):
            over = [u for u in units if u not in all_unit_numbers]
            if over:
                _log(f"[!] 单元 {over} 超出范围(该课程共 {len(unit_rows)} 个单元)")
                return EXIT_FAIL
        if sections:
            scope = set(units if isinstance(units, list) else all_unit_numbers)
            stray = [u for u in sections if u not in scope]
            if stray:
                _log(f"[!] 单元 {stray} 不在本次选择范围内,无法为其指定小节")
                return EXIT_FAIL

        if args.list_only:
            _log("[*] --list 只读取清单,不提交任何数据")
            if work == WORK_UNIT and isinstance(units, list):
                for unit_no in units:
                    try:
                        rows = task.fetch_sections(unit_no)
                    except (LoginError, WelearnError) as error:
                        _log(f"[!] 单元 {unit_no} 小节读取失败:{error}")
                        continue
                    _log(f"[*] 单元 {unit_no} 共 {len(rows)} 个小节:")
                    for sec_no, row in enumerate(rows, start=1):
                        _log("    [{:>2}] {}  {}".format(
                            sec_no, row.get("location", ""), row.get("iscomplete", "")))
            elif work == WORK_TASK:
                try:
                    raw_tasks = task.fetch_tasks()
                except (LoginError, WelearnError) as error:
                    _log(f"[!] 读取任务列表失败:{error}")
                    return EXIT_FAIL
                tasks = [t for t in (_normalize_task(x) for x in raw_tasks) if t["taskid"]]
                _print_tasks(tasks)
                if not tasks:
                    _log("[!] 该课程没有任务页条目")
            return EXIT_OK

        if work == WORK_TASK:
            code = _run_task_mode(task, args, duration, accuracy, workers,
                                  stop_event, total=total)
        else:
            code = _run_unit_mode(task, args, units, sections, duration, accuracy,
                                  workers, stop_event, total=total)
        _log(f"[=] 总用时 {_elapsed(started)}")
        return code
    finally:
        _restore_signal_handlers(previous_handlers)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Welearn 刷课命令行:一次性完成登录、选课、刷时长/正确率。",
        epilog=(
            "示例:\n"
            "  python main.py -u 13800000000 -p 密码 -l 1 -w unit\n"
            "  python main.py -u 13800000000 -p 密码 -l 1 -w unit -n 1,2 -s 2:1,3 -d 0.5 -a 100\n"
            "  python main.py -u 13800000000 -p 密码 -l 1 -w unit --total 4 -a 100  # 4 小时均分\n"
            "  python main.py -u 13800000000 -p 密码 -l 课程cid -w task -t 12345\n"
            "  python main.py -u 13800000000 -p 密码 -l 1 -w unit --list   # 只列清单\n"
            "\n凭据与常用开关也可走环境变量:"
            + ENV_USER + " / " + ENV_PASSWORD + " / " + ENV_COURSE
            + " / " + ENV_WORK + " / " + ENV_ACCURACY + " / " + ENV_WORKERS
            + " / " + ENV_DURATION + " / " + ENV_TOTAL +
            "\n不带任何参数运行则进入原来的交互式菜单。"),
    )
    parser.add_argument("-u", "--user", default=os.environ.get(ENV_USER),
                        help=f"账号(或环境变量 {ENV_USER})")
    parser.add_argument("-p", "--password", default=os.environ.get(ENV_PASSWORD),
                        help=f"密码(或环境变量 {ENV_PASSWORD})")
    parser.add_argument("-l", "--course", default=os.environ.get(ENV_COURSE),
                        metavar="课程id",
                        help=f"课程序号(从1开始)/ 课程 cid / 课程名片段(或环境变量 {ENV_COURSE})")
    parser.add_argument("-w", "--work", default=os.environ.get(ENV_WORK) or WORK_UNIT,
                        metavar="任务类型",
                        help=f"unit=刷单元和小节(默认),task=做任务(或环境变量 {ENV_WORK})")
    parser.add_argument("-n", "--unit", default="0", metavar="单元",
                        help="unit 模式:0=全部单元(默认),支持 1 / 1,2 / 1-3")
    parser.add_argument("-s", "--section", action="append", metavar="单元:小节",
                        help="unit 模式:只刷部分小节,如 -s 2:1,3 -s 3:1;单个单元时可写 -s 1,2")
    parser.add_argument("-t", "--task", action="append", metavar="任务id",
                        help="task 模式:指定任务id(可重复或逗号分隔);省略=该课程全部任务")
    parser.add_argument("-d", "--duration", default=None, metavar="时长",
                        help="每节学习时长(单位:小时):0.5 或 0.5,1;也可写 30m / 90s"
                             f"(默认 {DEFAULT_STUDY_HOURS},或环境变量 {ENV_DURATION})")
    parser.add_argument("-T", "--total", default=os.environ.get(ENV_TOTAL, ""),
                        metavar="总时长",
                        help="整批总学习时长(单位:小时),按单元与条数随机分配;"
                             f"与 -d 只能填一个(或环境变量 {ENV_TOTAL})")
    parser.add_argument("-a", "--accuracy", default=os.environ.get(ENV_ACCURACY, ""),
                        metavar="正确率",
                        help="提交正确率:100 或 70,100;留空=只刷时长并保留原正确率"
                             f"(或环境变量 {ENV_ACCURACY})")
    parser.add_argument("-c", "--workers", type=int,
                        default=os.environ.get(ENV_WORKERS) or 1, metavar="并发",
                        help=f"并行计时条目数 1~{MAX_PARALLEL_WORKERS}(默认 1,"
                             f"或环境变量 {ENV_WORKERS})")
    parser.add_argument("--list", action="store_true", dest="list_only",
                        help="只读取课程/单元/任务/小节清单,不提交任何数据")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Optional[Sequence[str]] = None,
         task_factory: Callable[..., TimeTask] = TimeTask) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if not args.user:
        parser.error(f"缺少账号:用 -u 指定,或设置环境变量 {ENV_USER}")
    if not args.password:
        parser.error(f"缺少密码:用 -p 指定,或设置环境变量 {ENV_PASSWORD}")
    if not args.course:
        parser.error(f"缺少课程id:用 -l 指定,或设置环境变量 {ENV_COURSE}")

    try:
        work = normalize_work(args.work)
        units = parse_unit_spec(args.unit)
        sections = parse_section_spec(args.section, units)
        duration = _validate_duration(_parse_optional_duration(
            args.duration if args.duration is not None
            else os.environ.get(ENV_DURATION) or str(DEFAULT_STUDY_HOURS)))
        total = _validate_total(_parse_optional_duration(args.total))
        if total is not None and args.duration is not None:
            raise ValueError("总时长 --total 与单条时长 -d 只能填一个")
        accuracy = _validate_accuracy(_parse_optional_numeric(args.accuracy))
        workers = int(args.workers)
        if not 1 <= workers <= MAX_PARALLEL_WORKERS:
            raise ValueError(f"并发数必须在 1~{MAX_PARALLEL_WORKERS} 之间")
    except (TypeError, ValueError) as error:
        parser.error(f"参数格式错误:{error}")

    try:
        return _execute(args, work, units, sections, duration, accuracy, workers,
                        task_factory=task_factory, total=total)
    except KeyboardInterrupt:
        _log("\n[!] 已中断")
        return EXIT_STOPPED


if __name__ == "__main__":
    sys.exit(main())
