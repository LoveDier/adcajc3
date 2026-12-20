"""welearn_cli 的参数解析与调度测试:全部离线,不碰网络。"""
import pytest

import welearn_cli


class FakeTask:
    """复刻 TimeTask 契约:只检查 CLI 传下去的目标和参数对不对。"""

    instances = []

    def __init__(self, username, password, on_log=None, stop_event=None, session=None):
        self.username = username
        self.password = password
        self.on_log = on_log or (lambda msg: None)
        self.stop_event = stop_event
        self.units = []
        self.calls = []
        FakeTask.instances.append(self)

    def login(self):
        pass

    def fetch_courses(self):
        return [{"cid": 101, "per": 30, "name": "大学英语(一)"},
                {"cid": 202, "per": 80, "name": "大学英语(二)"}]

    def fetch_units(self, cid):
        self.units = [{"unitname": "Unit 1", "name": "校园生活"},
                      {"unitname": "Unit 2", "name": "兴趣爱好"}]
        return self.units

    def fetch_sections(self, unit_index):
        return [{"location": f"U{unit_index} > A", "iscomplete": "未完成"}]

    def fetch_tasks(self):
        return [{"TaskHref": "/student/TaskSco.aspx?taskid=12345", "TaskName": "阶段测试一",
                 "TaskTypeName": "测试", "Status": "1", "BeginDateStr": "2026-01-01",
                 "EndDateStr": "2026-12-31"},
                {"TaskHref": "/student/TaskSco.aspx?taskid=67890", "TaskName": "单元作业",
                 "TaskTypeName": "作业", "Status": "0", "BeginDateStr": "",
                 "EndDateStr": ""}]

    def run(self, units, param, sections=None, accuracy=None, parallel_workers=1,
            total=None):
        self.calls.append(("run", units, param, sections, accuracy,
                           parallel_workers, total))
        return {"total": 2, "succeed": 2, "failed": 0, "errors": [], "skipped": 0,
                "accuracy_submitted": accuracy is not None,
                "way1_succeed": 2, "way1_failed": 0,
                "way2_succeed": 2, "way2_failed": 0}

    def run_task(self, taskid, duration, accuracy=None, items=None,
                 section_gap=(0, 0), parallel_workers=1, total=None):
        self.calls.append(("run_task", taskid, duration, accuracy, items,
                           parallel_workers, total))
        return {"total": 3, "succeed": 3, "failed": 0, "errors": [], "skipped": 1,
                "accuracy_submitted": accuracy is not None,
                "way1_succeed": 3, "way1_failed": 0,
                "way2_succeed": 3, "way2_failed": 0}


@pytest.fixture(autouse=True)
def _clear_instances():
    FakeTask.instances = []
    yield
    FakeTask.instances = []


# ---------------------------------------------------------------- 纯解析
def test_parse_int_list_支持逗号与区间():
    assert welearn_cli.parse_int_list("1,3-5") == [1, 3, 4, 5]
    assert welearn_cli.parse_int_list(" 2 ，3 ") == [2, 3]


def test_parse_int_list_区间倒置报错():
    with pytest.raises(ValueError):
        welearn_cli.parse_int_list("5-1")


def test_parse_int_list_非数字报错():
    with pytest.raises(ValueError):
        welearn_cli.parse_int_list("a")


def test_parse_unit_spec_空值表示全部():
    assert welearn_cli.parse_unit_spec("") == 0
    assert welearn_cli.parse_unit_spec("0") == 0
    assert welearn_cli.parse_unit_spec(None) == 0


def test_parse_unit_spec_列表与区间():
    assert welearn_cli.parse_unit_spec("1-2") == [1, 2]
    assert welearn_cli.parse_unit_spec("2") == [2]


def test_parse_section_spec_按单元指定():
    assert welearn_cli.parse_section_spec(["2:1,3;3:1"], [2, 3]) == {2: [1, 3], 3: [1]}


def test_parse_section_spec_单单元可省略前缀():
    assert welearn_cli.parse_section_spec(["1,2"], [1]) == {1: [1, 2]}


def test_parse_section_spec_多单元必须带前缀():
    with pytest.raises(ValueError):
        welearn_cli.parse_section_spec(["1,2"], [1, 2])


def test_parse_section_spec_全角冒号也能用():
    assert welearn_cli.parse_section_spec(["2：1"], [2]) == {2: [1]}


def test_parse_section_spec_为空返回None():
    assert welearn_cli.parse_section_spec(None, [1]) is None
    assert welearn_cli.parse_section_spec([], [1]) is None


def test_normalize_work_接受口语写法():
    assert welearn_cli.normalize_work("unit") == "unit"
    assert welearn_cli.normalize_work("刷单元") == "unit"
    assert welearn_cli.normalize_work("task") == "task"
    assert welearn_cli.normalize_work("做任务") == "task"


def test_normalize_work_未知类型报错():
    with pytest.raises(ValueError):
        welearn_cli.normalize_work("homework")


def test_resolve_course_优先级():
    courses = [{"cid": 11, "name": "A"}, {"cid": 22, "name": "B"}]
    assert welearn_cli.resolve_course(courses, "22")[1]["name"] == "B"   # cid 优先
    assert welearn_cli.resolve_course(courses, "1")[1]["name"] == "A"    # 其次序号
    assert welearn_cli.resolve_course(courses, "B")[1]["cid"] == 22      # 再次名字


def test_resolve_course_序号越界报错():
    with pytest.raises(ValueError):
        welearn_cli.resolve_course([{"cid": 11, "name": "A"}], "5")


def test_resolve_course_名字重复报错():
    courses = [{"cid": 11, "name": "大学英语(一)"}, {"cid": 22, "name": "大学英语(二)"}]
    with pytest.raises(ValueError):
        welearn_cli.resolve_course(courses, "大学英语")


# ---------------------------------------------------------------- 端到端
def test_unit_模式把目标与参数传进去():
    code = welearn_cli.main(
        ["-u", "13800000000", "-p", "secret", "-l", "2", "-w", "unit",
         "-n", "2", "-s", "2:1", "-d", "0.5,1", "-a", "100", "-c", "2"],
        task_factory=FakeTask)
    assert code == 0
    assert FakeTask.instances[-1].calls[-1] == (
        "run", [2], (1800, 3600), {2: [1]}, 100, 2, None)


def test_unit_模式默认刷全部单元():
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "unit"],
                            task_factory=FakeTask)
    assert code == 0
    assert FakeTask.instances[-1].calls[-1][1] == 0


def test_task_模式按任务id过滤():
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "101", "-w", "task",
                             "-t", "12345"], task_factory=FakeTask)
    assert code == 0
    calls = FakeTask.instances[-1].calls
    assert calls == [("run_task", "12345", 1800, None, None, 1, None)]


def test_task_模式省略任务id刷全部任务():
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "task"],
                            task_factory=FakeTask)
    assert code == 0
    assert [c[1] for c in FakeTask.instances[-1].calls] == ["12345", "67890"]


def test_task_模式指定不存在的id返回失败():
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "task",
                             "-t", "999"], task_factory=FakeTask)
    assert code == welearn_cli.EXIT_FAIL


def test_list_模式不提交任何数据():
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "unit",
                             "-n", "1", "--list"], task_factory=FakeTask)
    assert code == 0
    assert FakeTask.instances[-1].calls == []


def test_单元编号超出范围返回失败():
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "unit",
                             "-n", "9"], task_factory=FakeTask)
    assert code == welearn_cli.EXIT_FAIL
    assert FakeTask.instances[-1].calls == []


def test_小节单元不在选择范围内返回失败():
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "unit",
                             "-n", "1", "-s", "2:1"], task_factory=FakeTask)
    assert code == welearn_cli.EXIT_FAIL


def test_凭据缺失时argparse报错():
    with pytest.raises(SystemExit):
        welearn_cli.main(["-u", "u", "-p", "p"], task_factory=FakeTask)


def test_凭据可来自环境变量(monkeypatch):
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(welearn_cli.ENV_USER, "envuser")
    monkeypatch.setenv(welearn_cli.ENV_PASSWORD, "envpwd")
    monkeypatch.setenv(welearn_cli.ENV_COURSE, "1")
    try:
        code = welearn_cli.main(["-w", "unit"], task_factory=FakeTask)
    finally:
        monkeypatch.undo()
    assert code == 0
    assert FakeTask.instances[-1].username == "envuser"


def test_未知任务类型被拦住():
    with pytest.raises(SystemExit):
        welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "homework"],
                         task_factory=FakeTask)


def test_并发与时长正确率越界被拦住():
    with pytest.raises(SystemExit):
        welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-c", "9"],
                         task_factory=FakeTask)
    with pytest.raises(SystemExit):
        welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-d", "0"],
                         task_factory=FakeTask)
    with pytest.raises(SystemExit):
        welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-a", "120"],
                         task_factory=FakeTask)


def test_任务类型正确率并发也可来自环境变量(monkeypatch):
    """GitHub Actions 里的用法:六个敏感项全在 Secrets(环境变量),命令行只传非敏感参数。"""
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(welearn_cli.ENV_USER, "envuser")
    monkeypatch.setenv(welearn_cli.ENV_PASSWORD, "envpwd")
    monkeypatch.setenv(welearn_cli.ENV_COURSE, "1")
    monkeypatch.setenv(welearn_cli.ENV_WORK, "task")
    monkeypatch.setenv(welearn_cli.ENV_ACCURACY, "100")
    monkeypatch.setenv(welearn_cli.ENV_WORKERS, "2")
    try:
        code = welearn_cli.main(["-d", "0.5"], task_factory=FakeTask)
    finally:
        monkeypatch.undo()
    assert code == 0
    assert FakeTask.instances[-1].calls == [
        ("run_task", "12345", 1800, 100, None, 2, None),
        ("run_task", "67890", 1800, 100, None, 2, None),
    ]


def test_环境变量里的任务类型同样做归一化(monkeypatch):
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(welearn_cli.ENV_USER, "u")
    monkeypatch.setenv(welearn_cli.ENV_PASSWORD, "p")
    monkeypatch.setenv(welearn_cli.ENV_COURSE, "1")
    monkeypatch.setenv(welearn_cli.ENV_WORK, "做任务")
    try:
        code = welearn_cli.main([], task_factory=FakeTask)
    finally:
        monkeypatch.undo()
    assert code == 0
    assert FakeTask.instances[-1].calls[0][0] == "run_task"


def test_总时长作为整批参数传下去():
    """--total 4 表示整批合计 4 小时,由内核按实际条数均分。"""
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "unit",
                             "--total", "4"], task_factory=FakeTask)
    assert code == 0
    call = FakeTask.instances[-1].calls[-1]
    assert call[0] == "run"
    assert call[6] == 4 * 3600


def test_总时长越界或写成区间被拦住():
    with pytest.raises(SystemExit):
        welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "--total", "100"],
                         task_factory=FakeTask)
    with pytest.raises(SystemExit):
        welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "--total", "1,2"],
                         task_factory=FakeTask)


def test_task_模式忽略单元与小节参数():
    """工作流会把 -n/-s 一起传进来,task 模式下不能因此报错。"""
    code = welearn_cli.main(["-u", "u", "-p", "p", "-l", "1", "-w", "task",
                             "-n", "1", "-s", "1:1", "-t", "12345"],
                            task_factory=FakeTask)
    assert code == 0
    assert FakeTask.instances[-1].calls == [("run_task", "12345", 1800, None, None, 1, None)]

