"""Predefined realistic industrial fault injection scenarios.

Every scenario maps directly to one of the real manuals in rag-maintenance-qa
(g120, v90, etanorm_rsy, acs580, ts20c) plus the built-in sv660n.sample manual.
"""

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import AlertEvent, Device, SensorTelemetry

FAULT_SCENARIOS: dict[str, dict[str, Any]] = {
    "g120_motor_overtemp": {
        "device_id": "INV-G120-01",
        "doc_id": "g120",
        "fault_code": "F07011",
        "severity": "critical",
        "title": "1号主风机 G120 报 F07011 电机过温故障（伴随 A05000）",
        "symptom_prompt": (
            "1号产线排风变频器 INV-G120-01 突然报 F07011 并伴随 A05000 功率单元过温预警，"
            "请结合近24小时遥测数据、历史维修记录与维修手册排查根因，检查散热风扇备件并决定是否创建停机检修工单。"
        ),
        "device_status": "critical",
        "telemetry_overrides": [
            {
                "metric_name": "motor_temp_c",
                "metric_label": "电机绕组温度",
                "unit": "°C",
                "threshold_low": 10.0,
                "threshold_high": 115.0,
                "values": [82.4, 88.1, 96.5, 105.2, 114.8, 121.3, 127.6, 132.1],
            },
            {
                "metric_name": "output_current_a",
                "metric_label": "输出电流",
                "unit": "A",
                "threshold_low": 0.0,
                "threshold_high": 45.0,
                "values": [32.0, 34.5, 37.2, 40.8, 43.9, 46.2, 48.5, 49.8],
            },
        ],
    },
    "v90_low_speed_vibration": {
        "device_id": "SRV-V90-01",
        "doc_id": "v90",
        "fault_code": "F52984",
        "severity": "high",
        "title": "贴装轴 V90 低速运行振动飙升（历史曾报 F52984）",
        "symptom_prompt": (
            "2号产线精密贴装伺服 SRV-V90-01 低速进给时抖动明显加剧，振动传感器报警，"
            "且上月维修记录曾处理过 F52984 编码器配置问题。请结合手册 9.7 节低频振动抑制与历史工单分析原因并给出参数及检修建议。"
        ),
        "device_status": "warning",
        "telemetry_overrides": [
            {
                "metric_name": "vibration_rms_mms",
                "metric_label": "振动有效值",
                "unit": "mm/s",
                "threshold_low": 0.0,
                "threshold_high": 4.5,
                "values": [1.8, 2.2, 2.9, 3.8, 4.7, 5.9, 6.8, 7.9],
            },
        ],
    },
    "rsy_pump_low_flow_stockout": {
        "device_id": "PMP-RSY-01",
        "doc_id": "etanorm_rsy",
        "fault_code": "FLOW_LOW",
        "severity": "high",
        "title": "导热油循环泵 Etanorm-RSY 流量压差骤降（机械密封缺货）",
        "symptom_prompt": (
            "热工车间导热油泵 PMP-RSY-01 运转正常但输送流量明显不足、压差下降，"
            "请结合手册排查原因并核查机械密封 SEAL-RSY-65 库存；若缺货请给出临时处置方案与采购周期。"
        ),
        "device_status": "warning",
        "telemetry_overrides": [
            {
                "metric_name": "flow_rate_m3h",
                "metric_label": "出口流量",
                "unit": "m³/h",
                "threshold_low": 35.0,
                "threshold_high": 80.0,
                "values": [52.0, 49.5, 44.2, 38.6, 31.4, 26.8, 22.1, 19.0],
            },
            {
                "metric_name": "diff_pressure_bar",
                "metric_label": "进出口压差",
                "unit": "bar",
                "threshold_low": 2.2,
                "threshold_high": 5.0,
                "values": [3.4, 3.2, 2.9, 2.5, 2.0, 1.7, 1.5, 1.3],
            },
        ],
    },
    "acs580_sensor_false_alarm": {
        "device_id": "INV-ACS580-01",
        "doc_id": "acs580",
        "fault_code": "05.80_CHK",
        "severity": "medium",
        "title": "冷却水泵变频器 ACS580 温度瞬时跳变疑似传感器断线误报",
        "symptom_prompt": (
            "ABB 变频器 INV-ACS580-01 刚上报电机超温报警，但现场摸外壳并不烫手。"
            "请分析电流与温度曲线判断是真实过温还是传感器断线误报，并说明如何在 ACS580 参数中查看历史故障代码。"
        ),
        "device_status": "warning",
        "telemetry_overrides": [
            {
                "metric_name": "motor_temp_c",
                "metric_label": "电机温度传感器",
                "unit": "°C",
                "threshold_low": 5.0,
                "threshold_high": 110.0,
                "values": [58.2, 58.5, 58.1, 250.0, -99.0, 250.0, 58.3, 250.0],
            },
            {
                "metric_name": "output_current_a",
                "metric_label": "输出电流",
                "unit": "A",
                "threshold_low": 0.0,
                "threshold_high": 42.0,
                "values": [22.1, 22.3, 21.9, 22.0, 22.2, 22.1, 21.8, 22.0],
            },
        ],
    },
    "ts20c_compressor_discharge_high": {
        "device_id": "CMP-TS20C-01",
        "doc_id": "ts20c",
        "fault_code": "HI_DISCH_TEMP",
        "severity": "high",
        "title": "寿力螺杆空压机 TS20C 排气温度持续超限（英文手册跨语言排查）",
        "symptom_prompt": (
            "动力站螺杆空压机 CMP-TS20C-01 排气温度升至 112°C 超过报警阈值 105°C，"
            "请检索寿力 TS20C 英文手册 Troubleshooting 章节，用中文总结排查步骤并检查油滤/温控阀备件库存。"
        ),
        "device_status": "critical",
        "telemetry_overrides": [
            {
                "metric_name": "discharge_temp_c",
                "metric_label": "排气温度",
                "unit": "°C",
                "threshold_low": 40.0,
                "threshold_high": 105.0,
                "values": [88.5, 92.0, 96.4, 100.8, 104.9, 107.6, 110.2, 112.4],
            },
        ],
    },
    "sv660n_sample_overload": {
        "device_id": "SRV-SV660N-01",
        "doc_id": "sv660n.sample",
        "fault_code": "AL.21",
        "severity": "high",
        "title": "汇川 SV660N 演示轴报 AL.21 过载（零外部依赖样章闭环）",
        "symptom_prompt": (
            "演示设备 SRV-SV660N-01 报 AL.21 过载报警且电机电流超出额定 150%，"
            "请查阅 sv660n.sample 手册排查原因，核对 6205 轴承库存并给出检修工单建议。"
        ),
        "device_status": "critical",
        "telemetry_overrides": [
            {
                "metric_name": "output_current_a",
                "metric_label": "伺服输出电流",
                "unit": "A",
                "threshold_low": 0.0,
                "threshold_high": 18.0,
                "values": [10.2, 11.4, 13.8, 16.5, 19.2, 22.8, 25.4, 27.9],
            },
            {
                "metric_name": "vibration_rms_mms",
                "metric_label": "轴承振动",
                "unit": "mm/s",
                "threshold_low": 0.0,
                "threshold_high": 4.5,
                "values": [1.5, 1.8, 2.3, 3.1, 3.9, 4.8, 5.4, 6.1],
            },
        ],
    },
}


def inject_fault_scenario(
    session: Session,
    scenario_key: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Inject a predefined fault scenario's telemetry spike and active alert."""
    if scenario_key not in FAULT_SCENARIOS:
        raise ValueError(
            f"Unknown scenario_key={scenario_key!r}. Available: {sorted(FAULT_SCENARIOS)}"
        )

    cfg = FAULT_SCENARIOS[scenario_key]
    ref_time = now or datetime.now(timezone.utc)

    device = session.get(Device, cfg["device_id"])
    if device is None:
        raise ValueError(f"Device {cfg['device_id']!r} not found. Run seed_data.py first.")

    device.status = cfg["device_status"]

    inserted_points = 0
    for metric in cfg["telemetry_overrides"]:
        values = metric["values"]
        n = len(values)
        for i, val in enumerate(values):
            ts = ref_time - timedelta(minutes=(n - 1 - i) * 15)
            session.add(
                SensorTelemetry(
                    device_id=device.id,
                    metric_name=metric["metric_name"],
                    metric_label=metric["metric_label"],
                    value=float(val),
                    unit=metric["unit"],
                    threshold_low=metric["threshold_low"],
                    threshold_high=metric["threshold_high"],
                    ts=ts,
                )
            )
            inserted_points += 1

    existing = session.scalar(
        select(AlertEvent).where(AlertEvent.scenario_key == scenario_key)
    )
    if existing is None:
        alert = AlertEvent(
            scenario_key=scenario_key,
            device_id=device.id,
            fault_code=cfg["fault_code"],
            severity=cfg["severity"],
            title=cfg["title"],
            symptom_prompt=cfg["symptom_prompt"],
            status="active",
            triggered_at=ref_time,
        )
        session.add(alert)
    else:
        existing.status = "active"
        existing.triggered_at = ref_time
        existing.title = cfg["title"]
        existing.symptom_prompt = cfg["symptom_prompt"]
        existing.severity = cfg["severity"]
        existing.fault_code = cfg["fault_code"]
        alert = existing

    session.commit()
    session.refresh(alert)

    return {
        "scenario_key": scenario_key,
        "device_id": device.id,
        "doc_id": device.doc_id,
        "fault_code": cfg["fault_code"],
        "severity": cfg["severity"],
        "device_status": device.status,
        "inserted_telemetry_points": inserted_points,
        "alert_id": alert.id,
        "title": cfg["title"],
        "symptom_prompt": cfg["symptom_prompt"],
    }
