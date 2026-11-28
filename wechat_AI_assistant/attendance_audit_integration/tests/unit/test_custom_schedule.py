"""黑盒契约测试：员工个性化排班（如赵勇成仅周二/三/四上班，其余非节假日加班可倒休）。"""
from __future__ import annotations

from datetime import date

import pytest

from attendance_audit_integration.config import settings


@pytest.mark.unit
class TestCustomEmployeeSchedule:
    def test_zhao_yongcheng_custom_workdays_configured(self):
        assert settings.CUSTOM_WORKDAYS_BY_NAME["赵勇成"] == (1, 2, 3)

    def test_is_employee_scheduled_workday_respects_tue_wed_thu_only(self):
        from attendance_audit_integration.holiday import is_employee_scheduled_workday

        # 2026-10-26 是周一 .. 2026-11-01 是周日
        assert is_employee_scheduled_workday(date(2026, 10, 26), "赵勇成", True) is False  # 周一休
        assert is_employee_scheduled_workday(date(2026, 10, 27), "赵勇成", True) is True   # 周二班
        assert is_employee_scheduled_workday(date(2026, 10, 28), "赵勇成", True) is True   # 周三班
        assert is_employee_scheduled_workday(date(2026, 10, 29), "赵勇成", True) is True   # 周四班
        assert is_employee_scheduled_workday(date(2026, 10, 30), "赵勇成", True) is False  # 周五休
        assert is_employee_scheduled_workday(date(2026, 10, 31), "赵勇成", False) is False  # 周六休
        assert is_employee_scheduled_workday(date(2026, 11, 1), "赵勇成", False) is False   # 周日休
        # 若周二遇法定节假日（base_is_workday=False），仍免考勤
        assert is_employee_scheduled_workday(date(2026, 10, 27), "赵勇成", False) is False

    def test_regular_employee_follows_standard_workday(self):
        from attendance_audit_integration.holiday import is_employee_scheduled_workday

        assert is_employee_scheduled_workday(date(2026, 10, 26), "薛蕾", True) is True
        assert is_employee_scheduled_workday(date(2026, 10, 30), "薛蕾", True) is True
        assert is_employee_scheduled_workday(date(2026, 10, 31), "薛蕾", False) is False

    def test_non_scheduled_day_overtime_eligible_for_comp_leave_except_statutory(self):
        from attendance_audit_integration.holiday import is_employee_overtime_comp_day

        # 赵勇成周一/周五/周日（非法定节假日）加班可倒休
        assert is_employee_overtime_comp_day(date(2026, 11, 9), "赵勇成", True, False) is True   # 周一
        assert is_employee_overtime_comp_day(date(2026, 11, 13), "赵勇成", True, False) is True  # 周五
        assert is_employee_overtime_comp_day(date(2026, 11, 8), "赵勇成", False, False) is True  # 周日
        # 周二正常班次不算非排班日
        assert is_employee_overtime_comp_day(date(2026, 11, 10), "赵勇成", True, False) is False
        # 法定节假日严禁转调休（E5）
        assert is_employee_overtime_comp_day(date(2026, 10, 1), "赵勇成", False, True) is False
