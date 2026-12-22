"""Deterministic industrial seed data generator for EquipOps-Agent.

Usage:
    uv run python scripts/seed_data.py
    uv run python scripts/seed_data.py --database-url sqlite:///./data/local_dev.db --reset
"""

import argparse
import random
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

# Ensure repo root is importable when executed as `python scripts/seed_data.py`
_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import (
    AlertEvent,
    Base,
    BomComponent,
    Device,
    SensorTelemetry,
    SparePart,
    WorkOrder,
)
from backend.app.db.session import create_all_tables, get_engine
from scripts.fault_scenarios import FAULT_SCENARIOS, inject_fault_scenario

DEVICES_SEED: list[dict[str, Any]] = [
    {
        "id": "INV-G120-01",
        "name": "1号主风机变频器",
        "category": "变频器",
        "brand": "Siemens",
        "model": "SINAMICS G120 (CU230P-2)",
        "line_name": "A区-1号产线",
        "doc_id": "g120",
        "installed_days_ago": 820,
        "specs_json": {"rated_kw": 22.0, "rated_current_a": 45.0, "voltage_v": 380},
    },
    {
        "id": "INV-G120-02",
        "name": "2号排风变频器",
        "category": "变频器",
        "brand": "Siemens",
        "model": "SINAMICS G120 (CU230P-2)",
        "line_name": "A区-2号产线",
        "doc_id": "g120",
        "installed_days_ago": 610,
        "specs_json": {"rated_kw": 18.5, "rated_current_a": 38.0, "voltage_v": 380},
    },
    {
        "id": "INV-ACS580-01",
        "name": "冷却水泵变频器",
        "category": "变频器",
        "brand": "ABB",
        "model": "ACS580-01-046A-4",
        "line_name": "B区-公辅站",
        "doc_id": "acs580",
        "installed_days_ago": 540,
        "specs_json": {"rated_kw": 22.0, "rated_current_a": 42.0, "voltage_v": 380},
    },
    {
        "id": "INV-ACS580-02",
        "name": "循环风机变频器",
        "category": "变频器",
        "brand": "ABB",
        "model": "ACS580-01-033A-4",
        "line_name": "B区-公辅站",
        "doc_id": "acs580",
        "installed_days_ago": 490,
        "specs_json": {"rated_kw": 15.0, "rated_current_a": 32.0, "voltage_v": 380},
    },
    {
        "id": "SRV-V90-01",
        "name": "贴装轴伺服驱动器",
        "category": "伺服驱动器",
        "brand": "Siemens",
        "model": "SINAMICS V90 PTI + S-1FL6",
        "line_name": "A区-2号产线",
        "doc_id": "v90",
        "installed_days_ago": 430,
        "specs_json": {"rated_kw": 2.0, "encoder": "20-bit single-turn", "rated_rpm": 2000},
    },
    {
        "id": "SRV-V90-02",
        "name": "搬运轴伺服驱动器",
        "category": "伺服驱动器",
        "brand": "Siemens",
        "model": "SINAMICS V90 PTI + S-1FL6",
        "line_name": "A区-2号产线",
        "doc_id": "v90",
        "installed_days_ago": 395,
        "specs_json": {"rated_kw": 1.5, "encoder": "20-bit single-turn", "rated_rpm": 3000},
    },
    {
        "id": "PMP-RSY-01",
        "name": "导热油主循环泵",
        "category": "导热油泵",
        "brand": "KSB",
        "model": "Etanorm-RSY 065-050-200",
        "line_name": "C区-热工车间",
        "doc_id": "etanorm_rsy",
        "installed_days_ago": 950,
        "specs_json": {"rated_flow_m3h": 55.0, "max_temp_c": 320.0, "seal_type": "mechanical"},
    },
    {
        "id": "PMP-UPA-01",
        "name": "深井取水潜水泵",
        "category": "潜水泵",
        "brand": "KSB",
        "model": "UPA S 200",
        "line_name": "D区-给排水站",
        "doc_id": "upa",
        "installed_days_ago": 710,
        "specs_json": {"rated_flow_m3h": 42.0, "head_m": 65.0},
    },
    {
        "id": "PMP-CR-01",
        "name": "高压清洗离心泵",
        "category": "离心泵",
        "brand": "Grundfos",
        "model": "CR 32-4",
        "line_name": "D区-给排水站",
        "doc_id": "cr",
        "installed_days_ago": 620,
        "specs_json": {"rated_flow_m3h": 30.0, "head_m": 58.0},
    },
    {
        "id": "PMP-CR-02",
        "name": "锅炉补水离心泵",
        "category": "离心泵",
        "brand": "Grundfos",
        "model": "CRN 15-5",
        "line_name": "C区-热工车间",
        "doc_id": "cr",
        "installed_days_ago": 510,
        "specs_json": {"rated_flow_m3h": 17.0, "head_m": 52.0},
    },
    {
        "id": "CMP-TS20C-01",
        "name": "1号螺杆空压机",
        "category": "螺杆空压机",
        "brand": "Sullair",
        "model": "TS20C (02250184-783)",
        "line_name": "B区-动力站",
        "doc_id": "ts20c",
        "installed_days_ago": 1020,
        "specs_json": {"rated_kw": 110.0, "discharge_bar": 8.0, "manual_lang": "en"},
    },
    {
        "id": "SRV-SV660N-01",
        "name": "演示测试伺服轴",
        "category": "伺服驱动器",
        "brand": "Inovance",
        "model": "SV660N (sample)",
        "line_name": "LAB-演示台",
        "doc_id": "sv660n.sample",
        "installed_days_ago": 180,
        "specs_json": {"rated_current_a": 12.0, "bearing": "6205", "sample_mode": True},
    },
]

SPARE_PARTS_SEED: list[dict[str, Any]] = [
    ("FAN-G120-PM240", "G120 功率单元散热风扇", ["SINAMICS G120 (CU230P-2)"], 6, 2, "A1-02-01", 5, "480.00"),
    ("MOD-G120-CU230P", "G120 CU230P-2 控制单元", ["SINAMICS G120 (CU230P-2)"], 2, 1, "A1-02-05", 14, "3200.00"),
    ("PTC-TERM-100", "电机绕组温度传感器 PT100", ["SINAMICS G120", "ACS580"], 15, 5, "A1-03-08", 3, "165.00"),
    ("FAN-ACS580-R3", "ACS580 主机冷却风扇", ["ACS580-01-046A-4", "ACS580-01-033A-4"], 4, 2, "A1-04-02", 7, "520.00"),
    ("ENC-V90-CABLE", "V90 编码器屏蔽反馈电缆", ["SINAMICS V90 PTI + S-1FL6"], 5, 2, "A2-01-03", 4, "390.00"),
    ("BRG-6205-2RS", "6205 深沟球轴承", ["SV660N (sample)", "S-1FL6"], 12, 4, "B1-02-06", 2, "85.00"),
    ("CPL-V90-FLEX", "伺服弹性联轴器", ["SINAMICS V90 PTI + S-1FL6"], 3, 2, "B1-03-01", 5, "260.00"),
    ("SEAL-RSY-65", "Etanorm-RSY 65 高温机械密封", ["Etanorm-RSY 065-050-200"], 0, 2, "C1-01-04", 10, "2450.00"),
    ("IMP-UPA-200", "UPA 200 多级叶轮组件", ["UPA S 200"], 2, 1, "C1-02-02", 18, "1850.00"),
    ("SEAL-CR-32", "格兰富 CR32 集装式机封", ["CR 32-4"], 3, 1, "C1-03-01", 6, "1380.00"),
    ("FLT-TS20C-OIL", "寿力 TS20C 油过滤器滤芯", ["TS20C (02250184-783)"], 4, 2, "D1-01-07", 5, "680.00"),
    ("VLV-TS20C-THERM", "寿力 TS20C 温控阀芯套件", ["TS20C (02250184-783)"], 1, 1, "D1-01-09", 12, "1620.00"),
]

# (device_id, parent_part_code, part_code, part_name, spec, is_wear_part, replace_cycle_days, replaced_days_ago)
BOM_SEED: list[tuple[str, str | None, str, str, str, bool, int | None, int | None]] = [
    ("INV-G120-01", None, "ASM-G120-PWR", "PM240-2 功率单元总成", "22kW 380V", False, None, None),
    ("INV-G120-01", "ASM-G120-PWR", "FAN-G120-PM240", "功率单元散热风扇", "24V DC 高风量", True, 365, 420),
    ("INV-G120-01", None, "MOD-G120-CU230P", "CU230P-2 控制单元", "暖通/泵风机专用", False, None, None),
    ("INV-G120-01", "MOD-G120-CU230P", "PTC-TERM-100", "电机温度检测探头", "PT100 三线制", True, 540, 310),
    ("INV-ACS580-01", None, "ASM-ACS580-DRV", "ACS580 变频主机", "R3 机架 22kW", False, None, None),
    ("INV-ACS580-01", "ASM-ACS580-DRV", "FAN-ACS580-R3", "主机散热风扇", "24V DC", True, 365, 190),
    ("INV-ACS580-01", "ASM-ACS580-DRV", "PTC-TERM-100", "电机绕组测温探头", "PT100", True, 540, 560),
    ("SRV-V90-01", None, "ASM-V90-MOTOR", "SIMOTICS S-1FL6 伺服电机", "2.0kW 2000rpm", False, None, None),
    ("SRV-V90-01", "ASM-V90-MOTOR", "ENC-V90-CABLE", "编码器反馈电缆", "5m 双屏蔽", True, 730, 35),
    ("SRV-V90-01", "ASM-V90-MOTOR", "CPL-V90-FLEX", "弹性膜片联轴器", "Φ19×Φ24", True, 365, 385),
    ("PMP-RSY-01", None, "ASM-RSY-HYD", "导热油泵水力总成", "DN65/DN50", False, None, None),
    ("PMP-RSY-01", "ASM-RSY-HYD", "SEAL-RSY-65", "高温机械密封", "320°C 耐油型", True, 365, 390),
    ("PMP-UPA-01", None, "IMP-UPA-200", "多级叶轮组件", "不锈钢", True, 730, 290),
    ("PMP-CR-01", None, "SEAL-CR-32", "集装式机械密封", "SiC/SiC", True, 540, 220),
    ("CMP-TS20C-01", None, "ASM-TS20C-OIL", "油冷却与过滤回路", "TS20C", False, None, None),
    ("CMP-TS20C-01", "ASM-TS20C-OIL", "FLT-TS20C-OIL", "油过滤器滤芯", "Spin-on", True, 180, 195),
    ("CMP-TS20C-01", "ASM-TS20C-OIL", "VLV-TS20C-THERM", "温控阀芯套件", "82°C 开启", True, 540, 480),
    ("SRV-SV660N-01", None, "ASM-SV660-DRV", "SV660N 演示传动单元", "sample", False, None, None),
    ("SRV-SV660N-01", "ASM-SV660-DRV", "BRG-6205-2RS", "6205 深沟球轴承", "额定动载荷 14kN", True, 365, 370),
]

WORK_ORDERS_SEED: list[dict[str, Any]] = [
    {
        "device_id": "INV-G120-01",
        "fault_code": "A05000",
        "severity": "medium",
        "title": "功率单元滤网积灰导致轻微过温预警",
        "diagnosis_summary": "风道滤网堵塞导致散热效率下降，伴随 A05000 预警。",
        "action_taken": "清理控制柜滤网并吹扫散热器，温度恢复正常。",
        "spare_parts_json": [],
        "days_ago": 45,
        "status": "closed",
    },
    {
        "device_id": "SRV-V90-01",
        "fault_code": "F52984",
        "severity": "high",
        "title": "V90 上电报 F52984 未配置增量式编码器电机",
        "diagnosis_summary": "维护更换反馈线后电机 ID 参数未重新确认。",
        "action_taken": "更换 ENC-V90-CABLE 并重新核对驱动器电机参数配置，故障清除。",
        "spare_parts_json": [{"part_code": "ENC-V90-CABLE", "qty": 1}],
        "days_ago": 35,
        "status": "closed",
    },
    {
        "device_id": "PMP-RSY-01",
        "fault_code": "LEAK_MINOR",
        "severity": "medium",
        "title": "导热油泵轴封处发现轻微渗油",
        "diagnosis_summary": "机械密封接近 1 年更换周期，出现早期磨损迹象。",
        "action_taken": "紧固压盖并安排下个检修窗口更换机封。",
        "spare_parts_json": [],
        "days_ago": 28,
        "status": "closed",
    },
    {
        "device_id": "INV-ACS580-01",
        "fault_code": "COMM_FLAP",
        "severity": "low",
        "title": "PT100 测温端子松动导致读数波动",
        "diagnosis_summary": "接线盒端子受水泵振动影响产生虚接。",
        "action_taken": "重新压接端子排并加装防松垫片。",
        "spare_parts_json": [],
        "days_ago": 62,
        "status": "closed",
    },
    {
        "device_id": "CMP-TS20C-01",
        "fault_code": "OIL_DP_HIGH",
        "severity": "medium",
        "title": "TS20C 油滤压差偏高保养提醒",
        "diagnosis_summary": "运行接近保养周期，需关注冷却油路和温控阀。",
        "action_taken": "清洗散热翅片并补加冷却油。",
        "spare_parts_json": [],
        "days_ago": 20,
        "status": "closed",
    },
    {
        "device_id": "PMP-UPA-01",
        "fault_code": "FLOW_LOW",
        "severity": "medium",
        "title": "潜水泵启动后出水量下降检查",
        "diagnosis_summary": "进水滤网附着杂质，导致吸程阻力增加。",
        "action_taken": "吊泵清理进水滤网后流量恢复。",
        "spare_parts_json": [],
        "days_ago": 90,
        "status": "closed",
    },
    {
        "device_id": "PMP-CR-01",
        "fault_code": "SEAL_NOISE",
        "severity": "low",
        "title": "离心泵常规巡检发现机械密封微响",
        "diagnosis_summary": "排气不充分导致短暂干磨。",
        "action_taken": "重新执行泵体排气步骤并复测电流正常。",
        "spare_parts_json": [],
        "days_ago": 74,
        "status": "closed",
    },
    {
        "device_id": "SRV-SV660N-01",
        "fault_code": "AL.22",
        "severity": "medium",
        "title": "演示台电网波动触发 AL.22 欠压报警",
        "diagnosis_summary": "母线电压瞬间跌落。",
        "action_taken": "排查配电稳压后复位恢复运行。",
        "spare_parts_json": [],
        "days_ago": 18,
        "status": "closed",
    },
]

# Baseline metric templates per device category
CATEGORY_METRICS: dict[str, list[tuple[str, str, str, float, float, float, float]]] = {
    "变频器": [
        ("motor_temp_c", "电机绕组温度", "°C", 68.0, 4.0, 10.0, 115.0),
        ("output_current_a", "输出电流", "A", 28.0, 3.0, 0.0, 45.0),
    ],
    "伺服驱动器": [
        ("output_current_a", "伺服输出电流", "A", 9.5, 1.2, 0.0, 18.0),
        ("vibration_rms_mms", "振动有效值", "mm/s", 1.6, 0.25, 0.0, 4.5),
    ],
    "导热油泵": [
        ("flow_rate_m3h", "出口流量", "m³/h", 54.0, 2.0, 35.0, 80.0),
        ("diff_pressure_bar", "进出口压差", "bar", 3.5, 0.2, 2.2, 5.0),
    ],
    "潜水泵": [
        ("flow_rate_m3h", "出口流量", "m³/h", 41.0, 2.2, 25.0, 65.0),
        ("output_current_a", "运行电流", "A", 19.0, 1.5, 0.0, 30.0),
    ],
    "离心泵": [
        ("flow_rate_m3h", "出口流量", "m³/h", 28.5, 1.4, 15.0, 45.0),
        ("diff_pressure_bar", "进出口压差", "bar", 4.1, 0.25, 2.5, 6.0),
    ],
    "螺杆空压机": [
        ("discharge_temp_c", "排气温度", "°C", 84.0, 3.0, 40.0, 105.0),
        ("discharge_pressure_bar", "排气压力", "bar", 7.8, 0.2, 6.0, 9.0),
    ],
}


def seed_database(
    database_url: str | None = None,
    reset: bool = False,
    seed: int = 42,
) -> dict[str, int]:
    """Create tables and populate deterministic plant data + default active alerts."""
    engine = get_engine(database_url)
    if reset:
        Base.metadata.drop_all(bind=engine)
    create_all_tables(engine)

    rng = random.Random(seed)
    now = datetime.now(timezone.utc)

    with Session(engine) as session:
        # 1. Devices
        for d in DEVICES_SEED:
            if session.get(Device, d["id"]) is None:
                session.add(
                    Device(
                        id=d["id"],
                        name=d["name"],
                        category=d["category"],
                        brand=d["brand"],
                        model=d["model"],
                        line_name=d["line_name"],
                        doc_id=d["doc_id"],
                        status="normal",
                        installed_at=now - timedelta(days=d["installed_days_ago"]),
                        specs_json=d["specs_json"],
                    )
                )
        session.flush()

        # 2. Spare parts
        for code, name, models, qty, safety, loc, lead, price in SPARE_PARTS_SEED:
            if session.get(SparePart, code) is None:
                session.add(
                    SparePart(
                        part_code=code,
                        part_name=name,
                        compatible_models=models,
                        stock_qty=qty,
                        safety_stock=safety,
                        warehouse_loc=loc,
                        lead_time_days=lead,
                        unit_price_cny=Decimal(price),
                    )
                )
        session.flush()

        # 3. BOM components (only insert if empty so reruns are idempotent)
        if session.query(BomComponent).count() == 0:
            code_to_id: dict[tuple[str, str], int] = {}
            for dev_id, parent_code, part_code, part_name, spec, is_wear, cycle, rep_ago in BOM_SEED:
                parent_id = code_to_id.get((dev_id, parent_code)) if parent_code else None
                comp = BomComponent(
                    device_id=dev_id,
                    parent_id=parent_id,
                    part_code=part_code,
                    part_name=part_name,
                    spec=spec,
                    is_wear_part=is_wear,
                    replace_cycle_days=cycle,
                    last_replaced_at=(now - timedelta(days=rep_ago)) if rep_ago is not None else None,
                )
                session.add(comp)
                session.flush()
                code_to_id[(dev_id, part_code)] = comp.id

        # 4. Baseline 24h hourly telemetry (only if empty)
        if session.query(SensorTelemetry).count() == 0:
            for d in DEVICES_SEED:
                metrics = CATEGORY_METRICS.get(d["category"], [])
                for hours_ago in range(24, 2, -1):
                    ts = now - timedelta(hours=hours_ago)
                    for m_name, m_label, unit, base, jitter, low, high in metrics:
                        val = round(base + rng.uniform(-jitter, jitter), 2)
                        session.add(
                            SensorTelemetry(
                                device_id=d["id"],
                                metric_name=m_name,
                                metric_label=m_label,
                                value=val,
                                unit=unit,
                                threshold_low=low,
                                threshold_high=high,
                                ts=ts,
                            )
                        )

        # 5. Historical work orders (only if empty)
        if session.query(WorkOrder).count() == 0:
            for wo in WORK_ORDERS_SEED:
                created = now - timedelta(days=wo["days_ago"])
                session.add(
                    WorkOrder(
                        device_id=wo["device_id"],
                        fault_code=wo["fault_code"],
                        severity=wo["severity"],
                        title=wo["title"],
                        diagnosis_summary=wo["diagnosis_summary"],
                        action_taken=wo["action_taken"],
                        spare_parts_json=wo["spare_parts_json"],
                        status=wo["status"],
                        created_by="seed_history",
                        created_at=created,
                        closed_at=created + timedelta(hours=4) if wo["status"] == "closed" else None,
                    )
                )

        session.commit()

        # 6. Inject all predefined fault scenarios so alerts & curves are immediately demo-ready
        for scenario_key in FAULT_SCENARIOS:
            inject_fault_scenario(session, scenario_key, now=now)

        summary = {
            "devices": session.query(Device).count(),
            "bom_components": session.query(BomComponent).count(),
            "sensor_telemetry": session.query(SensorTelemetry).count(),
            "work_orders": session.query(WorkOrder).count(),
            "spare_parts": session.query(SparePart).count(),
            "alert_events": session.query(AlertEvent).count(),
        }

    engine.dispose()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed EquipOps-Agent database.")
    parser.add_argument(
        "--database-url",
        default=None,
        help="Override DATABASE_URL (defaults to env / .env setting).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate all tables before seeding.",
    )
    args = parser.parse_args()

    url = args.database_url or get_settings().database_url
    summary = seed_database(database_url=url, reset=args.reset)
    print(f"[seed] Completed against {url}")
    for key, count in summary.items():
        print(f"  - {key}: {count}")


if __name__ == "__main__":
    main()
