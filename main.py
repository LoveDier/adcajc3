"""Welearn Helper 统一入口。

不带参数:进入原来的交互式菜单,一行一行问你(兼容老用法)。
带参数:一次性跑完,适合脚本 / 定时任务 / GitHub Actions。

    python main.py -u 账户 -p 密码 -l 课程id -w unit     # 刷单元和小节
    python main.py -u 账户 -p 密码 -l 课程id -w task     # 做任务页签里的练习
    python main.py -h                                     # 全部参数
"""

import sys

from version import __version__

BANNER = """**********  Created By Avenshy & SSmJaE  **********
                 刷完成Version:""" + __version__ + """
         原项目作者github https://github.com/Avenshy
         更新维护者github https://github.com/YZBRH
                         https://github.com/lxbsdsg
***************************************************"""


def interactive_menu() -> None:
    """原来的菜单模式:需要有人坐在前面敲键盘,CI 里用不了。"""
    import welearn_time

    print(BANNER + "\n")
    while True:
        selected = input("1.刷学习时长并按需写入正确率\n0.退出=>")
        if selected == "1":
            welearn_time.welearn_time_run()
        else:
            break


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        interactive_menu()
        return 0
    import welearn_cli

    return welearn_cli.main(args)


if __name__ == "__main__":
    sys.exit(main())
