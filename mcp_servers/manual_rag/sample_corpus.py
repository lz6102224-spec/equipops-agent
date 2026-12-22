"""Built-in sample excerpts mirroring the real manuals from rag-maintenance-qa.

Used automatically when RAG_REPO_PATH is not configured (zero-dependency demo & test mode).
"""

from typing import Any

SAMPLE_EXCERPTS: list[dict[str, Any]] = [
    {
        "doc_id": "g120",
        "doc_name": "西门子 SINAMICS G120 (CU230P-2) 参数手册",
        "section": "4.2 故障和报警列表",
        "page": 612,
        "fault_codes": ["F07011"],
        "keywords": ["F07011", "电机过温", "绕组温度", "散热", "风扇", "滤网", "过载"],
        "norm_bboxes": [[0.09, 0.24, 0.89, 0.44]],
        "text": (
            "F07011 (A/F) 电机：过温。原因：电机温度超过故障阈值（r0035）。"
            "常见诱因包括冷却风扇停转或故障、控制柜滤网堵塞、电机持续过载或环境温度过高。"
            "排查与处置：1) 检查电机散热风扇运行及进出风道；2) 检查参数 p0601 传感器配置与实际电机温度；"
            "3) 检查输出电流是否超出额定值；4) 确认降温后执行故障应答/复位。"
        ),
    },
    {
        "doc_id": "g120",
        "doc_name": "西门子 SINAMICS G120 (CU230P-2) 参数手册",
        "section": "4.2 故障和报警列表",
        "page": 598,
        "fault_codes": ["A05000"],
        "keywords": ["A05000", "功率单元过温", "散热器", "FAN-G120-PM240", "过温预警"],
        "norm_bboxes": [[0.09, 0.50, 0.89, 0.68]],
        "text": (
            "A05000 (N) 功率单元：过温。原因：功率模块散热器温度接近限值。"
            "处置建议：1) 检查环境温度是否在允许范围内；2) 检查功率单元散热风扇（PM240-2 风扇）是否运转正常；"
            "3) 清理散热器与柜体滤网积灰；4) 必要时降低开关频率或负载。"
        ),
    },
    {
        "doc_id": "g120",
        "doc_name": "西门子 SINAMICS G120 (CU230P-2) 参数手册",
        "section": "4.2 故障和报警列表",
        "page": 640,
        "fault_codes": ["F07860"],
        "keywords": ["F07860", "外部故障", "External fault", "DI", "数字输入"],
        "norm_bboxes": [[0.09, 0.18, 0.89, 0.34]],
        "text": (
            "F07860 (A) 外部故障 1。原因：BICO 互联的外部故障信号（p2106）被触发。"
            "处置建议：排查对应数字量输入端子及外部联锁保护器件（如热继电器、急停触点）状态。"
        ),
    },
    {
        "doc_id": "v90",
        "doc_name": "西门子 SINAMICS V90 PTI + S-1FL6 操作说明",
        "section": "11.2 故障报警列表",
        "page": 342,
        "fault_codes": ["F52984"],
        "keywords": ["F52984", "编码器", "电机配置", "增量式"],
        "norm_bboxes": [[0.08, 0.31, 0.90, 0.49]],
        "text": (
            "F52984：未配置增量式编码器电机。原因：更换编码器电缆或电机后驱动器参数与实际电机不匹配。"
            "处置建议：检查编码器屏蔽反馈电缆连接可靠性，重新核对电机 ID（p29000）并保存参数后上电复位。"
        ),
    },
    {
        "doc_id": "v90",
        "doc_name": "西门子 SINAMICS V90 PTI + S-1FL6 操作说明",
        "section": "9.7 低频振动抑制",
        "page": 274,
        "fault_codes": ["VIB_LOW"],
        "keywords": ["低频振动抑制", "低速", "振动", "抖动", "共振", "联轴器", "参数"],
        "norm_bboxes": [[0.08, 0.16, 0.90, 0.42]],
        "text": (
            "9.7 低频振动抑制：当电机低速进给或末端机构刚性不足引发 1~100 Hz 抖动/振动时，"
            "先检查弹性联轴器磨损与机械同轴度，再通过启用低频振动抑制滤波器（p29240/p29241）"
            "并适当下调速度环增益（p29120）压制低频共振。"
        ),
    },
    {
        "doc_id": "acs580",
        "doc_name": "ABB ACS580 标准控制程序 固件手册",
        "section": "04 警告和故障信息",
        "page": 71,
        "fault_codes": ["05.80_CHK"],
        "keywords": ["05.80", "故障代码", "历史故障", "PT100", "传感器", "断线", "误报", "过温"],
        "norm_bboxes": [[0.10, 0.22, 0.88, 0.46]],
        "text": (
            "查看历史故障代码：在控制盘按“信息”键或查阅参数组 05.80（最新故障记录）与 04.01/04.11。"
            "若电机温度读数瞬时跳变至极值（如 +250°C 或 -99°C）而输出电流与壳体温度正常，"
            "应优先排查 PT100/PTC 测温探头断线、端子松动或屏蔽线干扰导致的误报警。"
        ),
    },
    {
        "doc_id": "etanorm_rsy",
        "doc_name": "KSB Etanorm-RSY 导热油泵安装维护手册",
        "section": "8 故障：原因和故障排除",
        "page": 48,
        "fault_codes": ["FLOW_LOW"],
        "keywords": ["流量不足", "流量太小", "压差下降", "导热油泵", "机械密封", "气蚀", "SEAL-RSY-65"],
        "norm_bboxes": [[0.08, 0.20, 0.90, 0.52]],
        "text": (
            "故障现象：泵运行但输送流量不足、出口压差下降。"
            "主要原因与排查：1) 进口管路气蚀或排气不充分；2) 机械密封磨损泄漏导致内循环与压力损失（需核查高温机械密封状态）；"
            "3) 叶轮磨损或流道局部堵塞；4) 吸入阀开度不足。若备件缺货，禁止带严重泄漏长期满载运行，应降载监测并紧急申购。"
        ),
    },
    {
        "doc_id": "upa",
        "doc_name": "KSB UPA / UPA S 潜水泵安装维护手册",
        "section": "8 故障：故障原因和故障排除",
        "page": 62,
        "fault_codes": ["NO_FLOW"],
        "keywords": ["不出水", "无流量", "滤网", "潜水泵", "叶轮"],
        "norm_bboxes": [[0.08, 0.28, 0.90, 0.48]],
        "text": (
            "故障现象：泵在转但不出水（无流量）。"
            "原因与排除：检查进水滤网是否被杂质堵塞、转向是否正确、动水位是否低于最小淹没深度，以及止回阀是否卡滞。"
        ),
    },
    {
        "doc_id": "cr",
        "doc_name": "格兰富 GRUNDFOS CR/CRI/CRN 安装和使用说明书",
        "section": "故障排除",
        "page": 24,
        "fault_codes": ["CR_NO_FLOW"],
        "keywords": ["离心泵", "干磨", "排气", "密封", "异响"],
        "norm_bboxes": [[0.10, 0.20, 0.88, 0.38]],
        "text": (
            "启动前必须注满液体并打开排气塞充分排气；若运行中机械密封发出微响或流量波动，"
            "请停机复查排气状态及吸入压力，避免密封面干磨损坏。"
        ),
    },
    {
        "doc_id": "ts20c",
        "doc_name": "Sullair TS20C Users Manual (02250184-783 R00)",
        "section": "Troubleshooting - High Discharge Temperature",
        "page": 86,
        "fault_codes": ["HI_DISCH_TEMP"],
        "keywords": [
            "TS20C", "排气温度", "high discharge temperature", "oil filter",
            "油滤", "thermal valve", "温控阀", "cooler", "冷却器",
        ],
        "norm_bboxes": [[0.09, 0.19, 0.91, 0.56]],
        "text": (
            "Symptom: High discharge air/oil temperature (exceeding 105°C / 221°F alarm setpoint). "
            "Probable Causes & Actions: 1) Low compressor fluid level; 2) Clogged oil filter element "
            "(replace FLT-TS20C-OIL if differential pressure is high); 3) Fouled air/oil cooler fins; "
            "4) Malfunctioning thermal bypass valve (check VLV-TS20C-THERM opening point ~82°C); "
            "5) High ambient room temperature or obstructed ventilation."
        ),
    },
    {
        "doc_id": "sv660n.sample",
        "doc_name": "汇川 SV660N 伺服驱动器样章（内置演示 PDF）",
        "section": "AL.21 过载报警排查",
        "page": 2,
        "fault_codes": ["AL.21"],
        "keywords": ["AL.21", "过载", "电流", "6205", "轴承", "卡阻", "sv660n"],
        "norm_bboxes": [[0.08, 0.22, 0.90, 0.48]],
        "text": (
            "AL.21 过载报警：电机输出电流持续超过额定值 150%。"
            "常见原因：1) 机械负载卡阻或导轨润滑不良；2) 传动轴承（如 6205 深沟球轴承，额定动载荷 14 kN）磨损导致振动与阻力上升；"
            "3) 加减速时间过短或增益设置过大。处置：断电盘车检查机械阻力、监测轴承振动并核查 6205 轴承备件。"
        ),
    },
    {
        "doc_id": "sv660n.sample",
        "doc_name": "汇川 SV660N 伺服驱动器样章（内置演示 PDF）",
        "section": "AL.22 欠压报警排查",
        "page": 3,
        "fault_codes": ["AL.22"],
        "keywords": ["AL.22", "欠压", "母线电压", "电网波动", "sv660n"],
        "norm_bboxes": [[0.08, 0.25, 0.90, 0.42]],
        "text": (
            "AL.22 欠压报警：直流母线电压低于欠压保护阈值。"
            "处置：检查输入三相电源电压波动、空开接触器压降及供电容量，恢复稳定后复位报警。"
        ),
    },
]
