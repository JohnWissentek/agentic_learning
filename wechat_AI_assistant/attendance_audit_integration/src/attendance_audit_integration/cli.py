"""CLI 入口：供 Cron / 运维触发日周月审与库初始化。"""
from __future__ import annotations

import argparse

# region 【标准库速记】import argparse 是什么？干嘛用的？
# ==============================================================================
# 1. 是 Python 自带的库吗？
#    - 是！它是 Python 官方「标准库（Standard Library）」内置模块，装完 Python 就有，
#      不需要用 pip / uv 额外安装。名字由 arg（参数）+ parse（解析）拼成，直译“参数解析器”。
#
# 2. 为什么要开发这个库？（解决什么痛点？）
#    - 在终端或定时任务里敲命令时，传给 Python 的原始输入其实只是一串裸文字（放在 sys.argv 里）。
#    - 如果每个程序都手写一堆 if 去拆字符串、检查有没有拼错、自己拼 --help 帮助文档，极易出错。
#    - Python 官方因此造了 argparse，把“命令行接单前台”做成全行业统一的标准零件。
#
# 3. 它主要包含哪 4 大核心功能？（在下面 main() 里全用到了）
#    (1) 立菜单：创建解析器（ArgumentParser）、挂子命令（add_subparsers）、登记选项与开关（add_argument）。
#    (2) 自动拆包与转换：parse_args() 把终端文字自动拆进 `args` 盒子，并按声明自动补默认值、转类型（如 str/int）。
#    (3) 自动生成说明书：把写好的 description / epilog / help 自动排版成标准 `-h / --help` 帮助文档。
#    (4) 自动拦错防呆：用户敲错命令名、传了不认识的开关或漏填值时，自动给出清晰报错提示并拦回。
# ==============================================================================
# endregion

import sys
from datetime import date, timedelta

from attendance_audit_integration.audit_engine import audit_engine
from attendance_audit_integration.config import validate
from attendance_audit_integration.db import init_db
from attendance_audit_integration.logger import get_logger
from attendance_audit_integration.schemas import AuditTriggerType

logger = get_logger(__name__)

# region 【语法与工程习惯速记】logger = get_logger(__name__) 详解
# ==============================================================================
# 1. 这行代码是干嘛用的？（模块级日志器 / Module-level Logger）
#    - 你的判断完全正确：`get_logger` 是上面从本项目 `logger.py` 导入的。
#    - `logger` 就是发给本文件的一本“运行黑匣子 / 值班记录本”：
#      * 为什么不用 `print()`？`print()` 只在屏幕一闪而过，半夜定时任务跑完就查不到了；
#      * `logger` 会把信息同时写两份：一份打到屏幕，一份带时间戳/级别/文件名/行号写入
#        `logs/app.log`（每 5MB 自动切分轮转、最多保留 5 份，不会撑爆硬盘）；
#      * 还能分轻重缓急：`logger.info(...)` 记正常进度，`logger.error(...)` 记异常报错，
#        并且 `logger.py` 已顺手屏蔽底层网络库的明文 URL 日志，防止密钥泄漏。
#
# 2. 括号里为什么传 `__name__`？（和底部 `if __name__ == "__main__":` 是同一个 `__name__`！）
#    - `__name__` 是 Python 自动发给每个 `.py` 文件的“模块身份证”：
#      * 把它传给 `get_logger(__name__)`，相当于给这本值班记录本贴上本文件的工牌名
#        （被导入时叫 `"attendance_audit_integration.cli"`，直接运行时叫 `"__main__"`）。
#    - 这样全项目所有文件统一写这一句一模一样的代码，既不用手编名字，日志系统也能天然按
#      模块分清“哪句话是谁记的”，并能单独给某个吵闹模块静音（例如屏蔽 `httpx` 调试日志）。
#
# 3. 它在哪里被调用了？（全文件一共被调用 18 次，都在 `main()` 的 [3/4] 和 [4/4] 段里）
#    - 正常派活时调用 17 次 `logger.info(...)`（记录各命令开始与完成结果）；
#    - 出错兜底时调用 1 次 `logger.error(...)`（记录失败命令名和错误原因）。
#    - 【查用法小绝招】以后看不到某个变量在哪被用，直接鼠标右键点它 ->
#      选「Find All References / 查找所有引用」，编辑器会直接列出全部调用点，点哪条跳哪条
#      （哪怕代码块折起来了也会自动帮你展开跳过去）。
# ==============================================================================
# endregion


def main() -> None:
    # 本函数共分 4 段（顶部菜单「View/查看 -> Command Palette/命令面板」搜「Fold All Regions / 折叠所有区域」可一键收成目录）：
    #   [1/4] 立菜单：登记 10 个命令行子命令与各自可选开关
    #   [2/4] 接单与空单拦回：解析终端输入的参数，未输入命令则打印帮助并退出
    #   [3/4] 安检与按单派活：先校验环境配置，再按命令名分发给 audit_engine 执行
    #   [4/4] 出错兜底：统一拦截异常、记错误日志并以失败退出码 1 退出

    # region [1/4] 立菜单：登记 10 个命令行子命令与各自可选开关
    # 阅读小贴士（看懂下面 10 组只需记住 2 条规矩）：
    #   1. 圆括号 `(...)` 里的换行纯粹是为了不超屏幕宽度（单行写和多行折着写意思完全一样）。
    #   2. 每组都以 `subparsers.add_parser("命令名", ...)` 开头：
    #      - 如果命令没有额外 `--开关`，直接登记完就结束（不用存变量）；
    #      - 如果命令需要挂 `--开关`，就先存进 `xxx_parser` 变量，紧接着用 `xxx_parser.add_argument(...)` 挂开关。
    parser = argparse.ArgumentParser(
        description="WeCom Attendance Audit Integration CLI",
        epilog="Examples: python -m attendance_audit_integration.cli daily --date 2026-07-04",
    )
    subparsers = parser.add_subparsers(dest="command", help="Sub-commands")

    # --- 命令 1/10：init-db（初始化 PostgreSQL 表结构，无额外开关）---
    subparsers.add_parser("init-db", help="Initialize PostgreSQL database tables.")

    # --- 命令 2/10：sync-roster（同步企微通讯录花名册，无额外开关）---
    subparsers.add_parser("sync-roster", help="Sync employees roster list from WeCom.")

    # --- 命令 3/10：daily（传统日审，支持 --date 指定日期）---
    daily_parser = subparsers.add_parser("daily", help="Run Daily Audit for target date.")
    daily_parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Target date YYYY-MM-DD (Defaults to yesterday).",
    )

    # --- 命令 4/10：weekly（传统周审汇总，无额外开关）---
    subparsers.add_parser("weekly", help="Run Weekly Audit and send report.")

    # --- 命令 5/10：check-expiry（调休即将过期催用巡检，无额外开关）---
    subparsers.add_parser(
        "check-expiry",
        help="Scan unconsumed compensatory leaves and send overdue warnings.",
    )

    # --- 命令 6/10：vacation-audit（企微假期余额与堆积审计，支持 --no-email）---
    vac_parser = subparsers.add_parser(
        "vacation-audit",
        help="Sync real WeCom vacation balances (read-only) and audit backlog/leaver anomalies.",
    )
    vac_parser.add_argument(
        "--no-email",
        action="store_true",
        help="Run sync & anomaly analysis without sending alert emails.",
    )

    # --- 命令 7/10：monthly（传统月审，支持 --date / --final / --sync）---
    monthly_parser = subparsers.add_parser("monthly", help="Run Monthly Audit for payroll cycle.")
    monthly_parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Reference date YYYY-MM-DD (Defaults to today).",
    )
    monthly_parser.add_argument(
        "--final",
        action="store_true",
        help="Perform final locking audit (otherwise runs preliminary).",
    )
    monthly_parser.add_argument(
        "--sync",
        action="store_true",
        help="Pre-sync cycle approvals, journal reports, and vacation balances from WeCom.",
    )

    # --- 命令 8/10：expense-cross（二期 F15 金蝶报销交叉审计，支持 --date）---
    expense_parser = subparsers.add_parser(
        "expense-cross",
        help="Run Kingdee travel-subsidy cross audit (F15, read-only) for payroll cycle.",
    )
    expense_parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Reference date YYYY-MM-DD (Defaults to today; cycle = prev 26th to 25th).",
    )

    # --- 命令 9/10：agentic-weekly（★现役主力：v3 智能体周审，5 个开关）---
    aw_parser = subparsers.add_parser(
        "agentic-weekly",
        help="Run v3 read-only Agentic Weekly Audit (Monday 09:00 / holiday auto-shift).",
    )
    aw_parser.add_argument("--date", type=str, default=None, help="Reference date YYYY-MM-DD.")
    aw_parser.add_argument(
        "--auto-holiday-shift",
        action="store_true",
        help="Only run on Monday or first non-holiday workday of the week.",
    )
    aw_parser.add_argument("--force", action="store_true", help="Force run regardless of weekday.")
    aw_parser.add_argument("--no-email", action="store_true", help="Skip sending email.")
    aw_parser.add_argument("--no-llm", action="store_true", help="Disable LLM fallback mode.")

    # --- 命令 10/10：agentic-monthly（★现役主力：v3 智能体月审，4 个开关）---
    am_parser = subparsers.add_parser(
        "agentic-monthly",
        help="Run v3 read-only Agentic Monthly Finance Audit (25th 20:00).",
    )
    am_parser.add_argument("--date", type=str, default=None, help="Reference date YYYY-MM-DD.")
    am_parser.add_argument("--force", action="store_true", help="Force run on any day of month.")
    am_parser.add_argument("--no-email", action="store_true", help="Skip sending email.")
    am_parser.add_argument("--no-llm", action="store_true", help="Disable LLM fallback mode.")
    # endregion

    # region [2/4] 接单与空单拦回：解析终端输入的参数，未输入命令则打印帮助并退出
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)
    # endregion

    try:
        # region [3/4] 安检与按单派活：先校验环境配置，再按命令名分发给 audit_engine 执行
        if args.command != "init-db":
            validate()

        if args.command == "init-db":
            init_db()
            logger.info("init-db completed")
        elif args.command == "sync-roster":
            audit_engine.sync_employee_roster()
            logger.info("sync-roster completed")
        elif args.command == "daily":
            target_date = (
                date.fromisoformat(args.date) if args.date else date.today() - timedelta(days=1)
            )
            logger.info("Executing daily audit for %s", target_date)
            result = audit_engine.run_daily_audit(target_date)
            logger.info("Daily audit complete: %s", result)
        elif args.command == "weekly":
            logger.info("Executing weekly audit")
            audit_engine.run_weekly_audit()
            logger.info("Weekly audit complete")
        elif args.command == "check-expiry":
            logger.info("Executing compensatory leave expiry scan")
            count = audit_engine.check_compensatory_leave_expiry()
            logger.info("Expiry scan complete, warnings_sent=%s", count)
        elif args.command == "vacation-audit":
            logger.info("Executing WeCom vacation balance & backlog audit")
            vac_result = audit_engine.run_vacation_balance_audit(
                send_email=not bool(args.no_email)
            )
            logger.info("Vacation audit complete: %s", vac_result)
        elif args.command == "monthly":
            target_date = date.fromisoformat(args.date) if args.date else date.today()
            is_final = bool(args.final)
            if bool(args.sync):
                logger.info("Pre-syncing cycle approvals, reports and vacation balances...")
                sync_res = audit_engine.sync_monthly_period_data(target_date)
                logger.info("Monthly pre-sync complete: %s", sync_res)
            logger.info(
                "Executing monthly audit reference=%s final=%s",
                target_date,
                is_final,
            )
            audit_engine.run_monthly_audit(target_date, is_final=is_final)
            logger.info("Monthly audit complete")
        elif args.command == "expense-cross":
            from attendance_audit_integration.audit_engine import (
                get_monthly_cycle_range,
                run_expense_cross_audit,
            )

            reference_date = date.fromisoformat(args.date) if args.date else date.today()
            cycle_start, cycle_end, _ = get_monthly_cycle_range(reference_date)
            logger.info(
                "Executing Kingdee expense cross audit cycle=%s~%s", cycle_start, cycle_end
            )
            cross_result = run_expense_cross_audit(cycle_start, cycle_end)
            logger.info("Expense cross audit complete: %s", cross_result)
        elif args.command in ("agentic-weekly", "agentic-monthly"):
            trig = (
                AuditTriggerType.WEEKLY_MONDAY
                if args.command == "agentic-weekly"
                else AuditTriggerType.MONTHLY_25TH
            )
            ref_d = date.fromisoformat(args.date) if args.date else date.today()
            res = audit_engine.run_live_agentic_audit(
                trigger_type=trig,
                reference_date=ref_d,
                force_run=bool(args.force),
                send_email=not bool(args.no_email),
                use_llm=not bool(args.no_llm),
            )
            logger.info(
                "%s complete: skipped=%s md=%s xlsx=%s",
                args.command,
                res.get("skipped"),
                res.get("markdown_path"),
                res.get("excel_path"),
            )
        # endregion
    except Exception as exc:
        # region [4/4] 出错兜底：统一拦截异常、记错误日志并以失败退出码 1 退出
        logger.error("Error executing command '%s': %s", args.command, exc)
        sys.exit(1)
        # endregion


if __name__ == "__main__":
    main()

# region 【语法与工程习惯速记】if __name__ == "__main__": 详解
# ==============================================================================
# 【语法与工程习惯速记】

# 上面两行 `if __name__ == "__main__":` 到底是什么意思？
# 行业标准称呼：主入口守卫（Entrypoint Guard）
#
# `__name__`：Python 解释器自动发给每个 `.py` 文件的内置隐藏变量（专业称 “模块特殊属性 / 双下划线属性”）。你不用自己定义，Python 加载文件时会自动赋值。
# `"__main__"`：固定字符串，意思是“本次启动流程的唯一主角（主程序）”。
#
# 为什么需要这句判断？（用“单机运行 vs 子模块待命”理解）：

# Python 不管是直接运行文件，还是被别的文件 `import` 导入，都会把文件从头扫一遍：
# - 遇到 `def xxx():` 只是登记功能，不会立刻执行；但末尾若裸写函数调用就会当场执行。
# - 把文件想象成一台设备：
#   1. 直接运行它（如 `python -m ...cli`）→ 相当于「单机独立运行模式」，Python 自动设
#      `__name__ = "__main__"` → 条件成立，按预设流程启动入口函数；
#   2. 被别的文件 `import` 接入 → 相当于「子模块待命模式」，Python 把 `__name__` 设为
#      真实模块名（如 `"attendance_audit_integration.cli"`）→ 条件不成立，只登记函数、
#      绝不擅自开机，等主程序明确点名调用才干活。
#
# 写法与命名习惯（区分“语法死规定”和“人类默契”）：
# 1. `"__main__"` 是语法写死的唯一主角代号，全世界所有 Python 文件都一字不改，跟文件名、
#    函数名毫无关系（就算文件叫 `play.py`、函数叫 `play()`，这里也永远是 `"__main__"`）。
# 2. `def main():` 不是语法固定要求！你可以起名叫 `def calculus():` 或 `def play():`，
#    只要上面定义的函数名和 `if __name__ == "__main__":` 下面调用的函数名前后对应即可。
# 3. 大家仍习惯起名叫 `def main():`，只是行业默契（一眼认出这是负责解析参数、安检、
#    派单的“启动入口”，而真正算账的业务代码放在 `services/` 里由它调用，避免在顶层裸跑）。
# 4. 读码习惯：拿到陌生 Python 项目，全局搜 `if __name__ == "__main__":`，
#    1 秒就能锁定所有可直接运行的程序入口。
# ==============================================================================
# endregion
