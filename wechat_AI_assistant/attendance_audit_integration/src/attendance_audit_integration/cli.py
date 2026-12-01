"""CLI 入口：供 Cron / 运维触发日周月审与库初始化。"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from attendance_audit_integration.audit_engine import audit_engine
from attendance_audit_integration.config import validate
from attendance_audit_integration.db import init_db
from attendance_audit_integration.logger import get_logger
from attendance_audit_integration.schemas import AuditTriggerType

logger = get_logger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="WeCom Attendance Audit Integration CLI",
        epilog="Examples: python -m attendance_audit_integration.cli daily --date 2026-07-04",
    )

    subparsers = parser.add_subparsers(dest="command", help="Sub-commands")
    subparsers.add_parser("init-db", help="Initialize PostgreSQL database tables.")
    subparsers.add_parser("sync-roster", help="Sync employees roster list from WeCom.")

    daily_parser = subparsers.add_parser("daily", help="Run Daily Audit for target date.")
    daily_parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Target date YYYY-MM-DD (Defaults to yesterday).",
    )

    subparsers.add_parser("weekly", help="Run Weekly Audit and send report.")
    subparsers.add_parser(
        "check-expiry",
        help="Scan unconsumed compensatory leaves and send overdue warnings.",
    )
    vac_parser = subparsers.add_parser(
        "vacation-audit",
        help="Sync real WeCom vacation balances (read-only) and audit backlog/leaver anomalies.",
    )
    vac_parser.add_argument(
        "--no-email",
        action="store_true",
        help="Run sync & anomaly analysis without sending alert emails.",
    )

    monthly_parser = subparsers.add_parser("monthly", help="Run Monthly Audit for payroll cycle.")
    monthly_parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Reference date YYYY-MM-DD (Defaults to today).",
    )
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

    am_parser = subparsers.add_parser(
        "agentic-monthly",
        help="Run v3 read-only Agentic Monthly Finance Audit (25th 20:00).",
    )
    am_parser.add_argument("--date", type=str, default=None, help="Reference date YYYY-MM-DD.")
    am_parser.add_argument("--force", action="store_true", help="Force run on any day of month.")
    am_parser.add_argument("--no-email", action="store_true", help="Skip sending email.")
    am_parser.add_argument("--no-llm", action="store_true", help="Disable LLM fallback mode.")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    try:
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
    except Exception as exc:
        logger.error("Error executing command '%s': %s", args.command, exc)
        sys.exit(1)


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
