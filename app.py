"""TPS 화면 (Streamlit).

규칙
- 화면만 담당한다. 물리 계산은 여기서 하지 않고 engine 함수를 호출한다.
- 실행: streamlit run app.py

구조
1. 입력 항목 정의 (폼, 표)      <- 사양서 항목을 추가/수정할 때 여기를 고친다
2. 입력 화면 공통 함수
3. 화면 단위 -> SI 변환, 계산 실행
4. 그래프 공통 함수
5. 메뉴별 페이지 (System / Edit / Run / Output)
6. 메뉴바 구성

Streamlit 은 화면을 조작할 때마다 이 파일을 처음부터 다시 실행한다.
유지할 값은 st.session_state 에 넣는다 (React 의 전역 state 와 비슷하다).
"""

import copy
import html
import json
import time

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import engine
import sample_data

# ---------------------------------------------------------------------------
# 1. 입력 항목 정의
# ---------------------------------------------------------------------------
# 폼 한 칸 = (키, 라벨, 계산에 쓰이는지, 선택지 목록 또는 None)
# 입력칸 종류(숫자/문자/체크)는 sample_data 의 값 타입으로 정해진다.

USED = True
NOT_USED = False

CONTROL_FORM = {
    "프로젝트 / 편집 공통": [
        ("project_name", "프로젝트명", NOT_USED, None),
        ("scenario_name", "시나리오명", NOT_USED, None),
        ("unit_system", "단위계", NOT_USED, ["SI"]),
        ("direction", "운행 방향", NOT_USED, ["하행 (거리 증가)", "상행 (거리 감소)"]),
        ("start_m", "계산 시작 위치 (m)", USED, None),
        ("end_m", "계산 종료 위치 (m)", USED, None),
    ],
    "운전 제어 조건": [
        ("drive_mode", "운전 모드", NOT_USED, ["최대 성능", "정시", "에너지 절감", "사용자 정의"]),
        ("initial_speed_kmh", "초기 속도 (km/h)", USED, None),
        ("target_time_s", "목표 운행시간 (s)", NOT_USED, None),
        ("target_speed_kmh", "목표 최고속도 (km/h)", USED, None),
        ("max_accel_ms2", "최대 가속도 (m/s²)", USED, None),
        ("max_decel_ms2", "최대 감속도 (m/s²)", USED, None),
        ("max_jerk_ms3", "jerk 제한 (m/s³)", NOT_USED, None),
    ],
    "계산 정밀도": [
        ("step_m", "위치 적분 간격 (m)", USED, None),
        ("step_s", "시간 적분 간격 (s)", NOT_USED, None),
        ("tolerance", "계산 허용오차", NOT_USED, None),
    ],
}

TRAIN_FORM = {
    "차량 종류 및 편성": [
        (
            "train_type",
            "차량 종류",
            NOT_USED,
            ["EMU", "고속철도", "기관차 견인", "DMU", "트램/경전철", "기타"],
        ),
        ("model_name", "차량 모델명", NOT_USED, None),
        ("maker", "제작사", NOT_USED, None),
        ("model_code", "차량 형식", NOT_USED, None),
        ("car_count", "편성 량수 (량)", NOT_USED, None),
        ("motor_car_count", "동력차 수 (량)", NOT_USED, None),
        ("trailer_car_count", "무동력차 수 (량)", NOT_USED, None),
        ("empty_mass_t", "공차중량, 편성 합계 (ton)", NOT_USED, None),
        ("passenger_mass_t", "승객중량, 편성 합계 (ton)", NOT_USED, None),
        ("full_mass_t", "만차중량, 편성 합계 (ton)", NOT_USED, None),
        ("capacity", "승객 정원 (명)", NOT_USED, None),
        ("load_factor_pct", "적용 승차율 (%)", NOT_USED, None),
        ("applied_mass_t", "적용 총중량 (ton)", USED, None),
        ("length_m", "편성 길이 (m)", USED, None),
        ("car_length_m", "차량 길이 (m)", NOT_USED, None),
        ("axle_count", "축 수 (개)", NOT_USED, None),
        ("axle_load_t", "축중 (ton)", NOT_USED, None),
        ("gamma", "회전질량 보정계수 γ", USED, None),
    ],
    "견인 성능 (편성 기준)": [
        ("effort_method", "견인력 계산 방식", USED, ["최대 견인력 + 최대 출력", "곡선 데이터"]),
        ("max_effort_kN", "최대 견인력 (kN)", USED, None),
        ("start_effort_kN", "기동 견인력 (kN)", NOT_USED, None),
        ("rated_effort_kN", "정격 견인력 (kN)", NOT_USED, None),
        ("max_power_kW", "최대 출력 (kW)", USED, None),
        ("design_speed_kmh", "최고 설계속도 (km/h)", NOT_USED, None),
        ("max_speed_kmh", "최대 운행속도 (km/h)", USED, None),
    ],
    "제동 성능 (편성 기준)": [
        ("brake_method", "상용 제동력 방식", USED, ["일정 제동력", "곡선 데이터"]),
        ("service_brake_kN", "상용 제동력 (kN)", USED, None),
        ("emergency_brake_kN", "비상 제동력 (kN)", USED, None),
        ("emergency_decel_ms2", "비상 감속도 (m/s²)", NOT_USED, None),
        ("regen_on", "회생제동 사용", USED, None),
        ("regen_max_kN", "최대 회생제동력 (kN)", USED, None),
        ("regen_max_kW", "회생 한계 출력 (kW)", USED, None),
        ("regen_cutoff_kmh", "회생 차단 속도 (km/h)", USED, None),
    ],
    "주행 저항 (R = A + B·v + C·v²)": [
        ("davis_unit", "계수의 속도 단위", USED, ["m/s", "km/h"]),
        ("davis_A", "Davis A (N)", USED, None),
        ("davis_B", "Davis B (N/속도)", USED, None),
        ("davis_C", "Davis C (N/속도²)", USED, None),
        ("use_aero_model", "별도 공기역학 모델 사용", NOT_USED, None),
        ("drag_coefficient", "공기저항계수", NOT_USED, None),
        ("frontal_area_m2", "전면 투영면적 (m²)", NOT_USED, None),
        ("air_density", "공기밀도 (kg/m³)", NOT_USED, None),
    ],
    "보조장치 / 전력": [
        ("aux_power_kW", "보조전력 부하 (kW)", USED, None),
        ("efficiency_pct", "추진 효율 (%)", USED, None),
        ("power_factor", "역률", NOT_USED, None),
    ],
}

STATION_FORM = {
    "공통": [("dwell_method", "정차시간 산정 방식", NOT_USED, ["고정값", "승하차 시간으로 산정"])]
}
CURVE_FORM = {
    "곡선저항 (지인 확인 필요)": [("curve_k", "곡선저항 계수 k (kgf/t = k/R)", USED, None)]
}
GRADE_FORM = {"공통": [("base_altitude_m", "시작 위치 표고 (m)", USED, None)]}

# 표 한 열 = (키, 라벨, 종류, 계산에 쓰이는지)
# 종류: "number" / "text" / "check" / 선택지 목록
# required: 이 값이 모두 있어야 계산에 넣는다.
ZONE_COLUMNS = [
    ("id", "ID", "text", NOT_USED),
    ("start_m", "시작 위치 (m)", "number", USED),
    ("end_m", "종료 위치 (m)", "number", USED),
]

TABLES = {
    "drive_profile": {
        "columns": [
            ("start_m", "시작 위치 (m)", "number", NOT_USED),
            ("end_m", "종료 위치 (m)", "number", NOT_USED),
            ("command", "운전 명령", ["가속", "정속", "타행", "제동"], NOT_USED),
            ("speed_kmh", "목표속도 (km/h)", "number", NOT_USED),
        ],
        "required": ["start_m", "end_m", "command"],
    },
    "effort_curve": {
        "columns": [
            ("speed_kmh", "속도 (km/h)", "number", USED),
            ("force_kN", "견인력 (kN)", "number", USED),
            ("power_kW", "출력 (kW)", "number", NOT_USED),
        ],
        "required": ["speed_kmh", "force_kN"],
    },
    "brake_curve": {
        "columns": [
            ("speed_kmh", "속도 (km/h)", "number", USED),
            ("force_kN", "상용 제동력 (kN)", "number", USED),
            ("regen_kN", "회생제동력 (kN)", "number", NOT_USED),
        ],
        "required": ["speed_kmh", "force_kN"],
    },
    "stations": {
        "columns": [
            ("id", "역 ID", "text", NOT_USED),
            ("name", "역명", "text", USED),
            ("order", "역 순서", "number", NOT_USED),
            ("position_m", "역 위치 (m)", "number", USED),
            ("stop", "정차", "check", USED),
            ("dwell_s", "정차시간 (s)", "number", USED),
            ("tolerance_m", "정차 허용오차 (m)", "number", NOT_USED),
            ("target_m", "정차 목표 위치 (m)", "number", NOT_USED),
            ("boarding_s", "승하차 시간 (s)", "number", NOT_USED),
        ],
        "required": ["name", "position_m"],
    },
    "curves": {
        "columns": ZONE_COLUMNS
        + [
            ("radius_m", "곡선 반경 (m)", "number", USED),
            ("side", "방향", ["좌", "우"], USED),
            ("cant_mm", "캔트 (mm)", "number", NOT_USED),
            ("cant_gap_mm", "캔트 부족/초과량 (mm)", "number", NOT_USED),
            ("transition_m", "완화곡선 길이 (m)", "number", NOT_USED),
            ("kind", "곡선 종류", ["원곡선", "완화곡선"], NOT_USED),
        ],
        "required": ["start_m", "end_m", "radius_m"],
    },
    "grades": {
        "columns": ZONE_COLUMNS
        + [
            ("grade_permil", "구배 (‰, 오르막 +)", "number", USED),
            ("altitude_m", "종료 위치 표고 (m)", "number", NOT_USED),
        ],
        "required": ["start_m", "end_m", "grade_permil"],
    },
    "tunnels": {
        "columns": ZONE_COLUMNS
        + [
            ("area_m2", "단면적 (m²)", "number", NOT_USED),
            ("effective_area_m2", "유효 단면적 (m²)", "number", NOT_USED),
            ("resistance_kgf_per_t", "터널 저항 (kgf/t)", "number", USED),
            ("limit_kmh", "터널 내 제한속도 (km/h)", "number", USED),
        ],
        "required": ["start_m", "end_m"],
    },
    "speed_limits": {
        "columns": ZONE_COLUMNS
        + [
            ("limit_kmh", "제한속도 (km/h)", "number", USED),
            ("kind", "제한 유형", ["영구", "임시"], NOT_USED),
            ("direction", "적용 방향", ["양방향", "상행", "하행"], NOT_USED),
            ("condition", "유효 조건", "text", NOT_USED),
        ],
        "required": ["start_m", "end_m", "limit_kmh"],
    },
    "dead_sections": {
        "columns": ZONE_COLUMNS
        + [
            ("rule", "통과 운전 규칙", ["타행 통과", "기타"], NOT_USED),
            ("entry_kmh", "진입 속도 조건 (km/h)", "number", NOT_USED),
            ("cut_traction", "견인력 차단", "check", USED),
            ("aux_power", "보조전원 조건", ["유지", "차단"], NOT_USED),
            ("repower_m", "재가압 위치 (m)", "number", NOT_USED),
            ("recovery_s", "견인력 복귀 시간 (s)", "number", NOT_USED),
        ],
        "required": ["start_m", "end_m"],
    },
}

# ---------------------------------------------------------------------------
# 2. 입력 화면 공통 함수
# ---------------------------------------------------------------------------


def used_label(label, is_used):
    """현재 계산에 쓰이는 항목 앞에 ● 를 붙인다."""
    return f"● {label}" if is_used else label


def show_used_note():
    st.caption("● 표시 항목만 현재 계산에 반영됩니다. 나머지는 입력·저장만 됩니다.")


def show_form(section, form):
    """폼을 그리고, 입력값을 project[section] 에 저장한다.

    Streamlit 은 다른 페이지로 가면 위젯 값을 지운다. 그래서 원본은 project 에 두고,
    페이지에 다시 들어오면 project 값으로 위젯을 채운다.
    """
    values = st.session_state.project[section]
    for group_title, fields in form.items():
        st.space("small")  # 항목 제목 위 여백: "small" / "medium" / "large" 또는 픽셀 숫자
        st.markdown(f"##### {group_title}")
        columns = st.columns(4)
        for index, (name, label, is_used, options) in enumerate(fields):
            widget_key = f"form_{section}_{name}"
            if widget_key not in st.session_state:
                value = values[name]
                if options and value not in options:
                    value = options[0]
                st.session_state[widget_key] = value

            text = used_label(label, is_used)
            column = columns[index % 4]
            if options:
                values[name] = column.selectbox(text, options, key=widget_key)
            elif isinstance(values[name], bool):
                values[name] = column.toggle(text, key=widget_key)
            elif isinstance(values[name], int):
                values[name] = column.number_input(text, min_value=0, step=1, key=widget_key)
            elif isinstance(values[name], float):
                values[name] = column.number_input(text, format="%g", key=widget_key)
            else:
                values[name] = column.text_input(text, key=widget_key)


def rows_to_frame(name, rows):
    """list[dict] -> DataFrame. 빈 표에서도 열 타입이 맞게 한다."""
    columns = TABLES[name]["columns"]
    frame = pd.DataFrame(rows, columns=[column[0] for column in columns])
    for key, _, kind, _ in columns:
        if kind == "number":
            frame[key] = pd.to_numeric(frame[key])
        elif kind == "check":
            frame[key] = frame[key].fillna(False).astype(bool)
        else:
            frame[key] = frame[key].astype(object)
    return frame


def frame_to_rows(frame):
    """DataFrame -> list[dict]. 빈 칸(NaN)은 None 으로 바꾼다."""
    rows = []
    for record in frame.to_dict("records"):
        rows.append({key: None if pd.isna(value) else value for key, value in record.items()})
    return rows


def show_table(name):
    """행을 추가/삭제할 수 있는 표를 그리고 project[name] 에 저장한다."""
    editor_key = f"table_{name}"
    base_key = f"base_{name}"
    # 편집 중에는 처음 넘긴 표를 그대로 유지해야 수정 내용이 중복 적용되지 않는다
    if editor_key not in st.session_state or base_key not in st.session_state:
        st.session_state[base_key] = rows_to_frame(name, st.session_state.project[name])

    config = {}
    for key, label, kind, is_used in TABLES[name]["columns"]:
        text = used_label(label, is_used)
        if kind == "number":
            config[key] = st.column_config.NumberColumn(text, format="%g")
        elif kind == "text":
            config[key] = st.column_config.TextColumn(text)
        elif kind == "check":
            config[key] = st.column_config.CheckboxColumn(text, default=True)
        else:
            config[key] = st.column_config.SelectboxColumn(text, options=kind)

    edited = st.data_editor(
        st.session_state[base_key],
        column_config=config,
        num_rows="dynamic",
        hide_index=True,
        key=editor_key,
    )
    st.session_state.project[name] = frame_to_rows(edited)

    skipped = len(st.session_state.project[name]) - len(
        complete_rows(st.session_state.project, name)
    )
    if skipped > 0 and name != "drive_profile":
        st.warning(f"필수값이 비어 있는 {skipped}개 행은 계산에서 제외됩니다.")


def complete_rows(project, name):
    """필수값이 모두 있는 행만 돌려준다."""
    required = TABLES[name]["required"]
    return [row for row in project[name] if all(row[key] is not None for key in required)]


def merge_project(loaded):
    """불러온 JSON 을 기본 프로젝트 위에 덮어쓴다. 모르는 키는 무시한다."""
    if not isinstance(loaded, dict):
        raise ValueError("TPS 프로젝트 파일이 아닙니다.")
    project = sample_data.make_sample_project()
    if not any(name in loaded for name in project):
        raise ValueError("TPS 프로젝트 파일이 아닙니다.")
    for name, default in project.items():
        if name not in loaded:
            continue
        if isinstance(default, dict):
            for key, default_value in default.items():
                if key in loaded[name]:
                    # 기본값과 같은 타입으로 맞춘다 (예: 300 -> 300.0)
                    default[key] = type(default_value)(loaded[name][key])
        else:
            project[name] = frame_to_rows(rows_to_frame(name, loaded[name]))
    return project


# ---------------------------------------------------------------------------
# 3. 화면 단위 -> SI 변환, 계산 실행
# ---------------------------------------------------------------------------


def curve_to_si(project, name):
    """속도-힘 표 (km/h, kN) -> 엔진 형식 (m/s, N)"""
    rows = sorted(complete_rows(project, name), key=lambda row: row["speed_kmh"])
    if not rows:
        raise ValueError("곡선 데이터가 비어 있습니다.")
    return {
        "v_ms": [engine.kmh_to_ms(row["speed_kmh"]) for row in rows],
        "F_N": [row["force_kN"] * 1000 for row in rows],
    }


def make_train_input(project):
    train = project["train"]
    # 계수가 km/h 기준이면 m/s 기준으로 환산: v_kmh = 3.6 · v_ms
    factor = 3.6 if train["davis_unit"] == "km/h" else 1.0

    effort_curve = None
    if train["effort_method"] == "곡선 데이터":
        effort_curve = curve_to_si(project, "effort_curve")
    service_brake = {"v_ms": [0.0], "F_N": [train["service_brake_kN"] * 1000]}
    if train["brake_method"] == "곡선 데이터":
        service_brake = curve_to_si(project, "brake_curve")

    return {
        "mass_kg": train["applied_mass_t"] * 1000,
        "gamma": train["gamma"],
        "length_m": train["length_m"],
        "max_speed_ms": engine.kmh_to_ms(train["max_speed_kmh"]),
        "davis_A_N": train["davis_A"],
        "davis_B": train["davis_B"] * factor,
        "davis_C": train["davis_C"] * factor**2,
        "max_effort_N": train["max_effort_kN"] * 1000,
        "max_power_W": train["max_power_kW"] * 1000,
        "effort_curve": effort_curve,
        "service_brake": service_brake,
        "emergency_brake": {"v_ms": [0.0], "F_N": [train["emergency_brake_kN"] * 1000]},
        "regen_on": train["regen_on"],
        "regen_max_N": train["regen_max_kN"] * 1000,
        "regen_max_W": train["regen_max_kW"] * 1000,
        "regen_cutoff_ms": engine.kmh_to_ms(train["regen_cutoff_kmh"]),
        "aux_power_W": train["aux_power_kW"] * 1000,
        "efficiency": train["efficiency_pct"] / 100,
    }


def make_line_input(project):
    stations = []
    for row in complete_rows(project, "stations"):
        if row["stop"]:
            stations.append({"position_m": row["position_m"], "dwell_s": row["dwell_s"] or 0.0})

    speed_limits = []
    # 제한속도 표 + 터널 내 제한속도를 합친다
    for row in complete_rows(project, "speed_limits") + complete_rows(project, "tunnels"):
        if row["limit_kmh"] is not None:
            speed_limits.append(
                {
                    "start_m": row["start_m"],
                    "end_m": row["end_m"],
                    "limit_ms": engine.kmh_to_ms(row["limit_kmh"]),
                }
            )

    tunnels = []
    for row in complete_rows(project, "tunnels"):
        tunnels.append({**row, "resistance_kgf_per_t": row["resistance_kgf_per_t"] or 0.0})

    return {
        "start_m": project["control"]["start_m"],
        "end_m": project["control"]["end_m"],
        "base_altitude_m": project["grade"]["base_altitude_m"],
        "curve_k_kgf_per_t": project["curve"]["curve_k"],
        "stations": stations,
        "grades": complete_rows(project, "grades"),
        "curves": complete_rows(project, "curves"),
        "tunnels": tunnels,
        "speed_limits": speed_limits,
        "dead_sections": [
            row for row in complete_rows(project, "dead_sections") if row["cut_traction"]
        ],
    }


def make_control_input(project):
    control = project["control"]
    return {
        "initial_speed_ms": engine.kmh_to_ms(control["initial_speed_kmh"]),
        "target_speed_ms": engine.kmh_to_ms(control["target_speed_kmh"]),
        "max_accel_ms2": control["max_accel_ms2"],
        "max_decel_ms2": control["max_decel_ms2"],
        "step_m": control["step_m"],
    }


def run_simulation():
    """현재 입력값으로 계산하고 결과를 session_state 에 보관한다."""
    project = st.session_state.project
    st.session_state.result = engine.simulate_run(
        make_train_input(project), make_line_input(project), make_control_input(project)
    )
    # 나중에 "입력이 바뀌었는지" 비교하려고 계산 당시 입력을 복사해 둔다
    st.session_state.result_project = copy.deepcopy(project)


def get_result():
    """보관된 결과를 돌려준다. 아직 없으면 한 번 계산한다."""
    if "result" not in st.session_state:
        try:
            run_simulation()
        except ValueError as error:
            st.error(f"계산할 수 없습니다: {error}")
            st.stop()
    if st.session_state.result_project != st.session_state.project:
        st.warning("입력값이 바뀌었습니다. Run > Running 에서 다시 계산해야 그래프에 반영됩니다.")
    result = st.session_state.result
    if not result["completed"]:
        st.error(result["message"])
    return result


# ---------------------------------------------------------------------------
# 4. 그래프 공통 함수
# ---------------------------------------------------------------------------

BLUE = "#257de0"
ORANGE = "#f47230"
AQUA = "#00b894"
YELLOW = "#f2a600"
MAGENTA = "#ee7fac"
INK = "#191919"
GRAY = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
CHART_FONT_SIZE = 20  # 그래프 글씨 크기. 화면 글씨는 .streamlit/config.toml 의 baseFontSize


def new_figure(x_title, y_title):
    figure = go.Figure()
    axis = {"gridcolor": GRID, "linecolor": AXIS, "zerolinecolor": AXIS, "showline": True}
    figure.update_layout(
        height=680,
        margin={"l": 100, "r": 60, "t": 70, "b": 90},
        paper_bgcolor="white",
        plot_bgcolor="white",
        font={"color": GRAY, "size": CHART_FONT_SIZE},
        hoverlabel={"font": {"size": CHART_FONT_SIZE}},
        hovermode="x unified",
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0},
        xaxis={"title": x_title, **axis},
        yaxis={"title": y_title, **axis},
    )
    return figure


def add_line(figure, x, y, name, color, unit, step=False, dash=None, hidden=False):
    """선 하나를 추가한다. step=True 면 다음 점까지 값이 유지되는 계단 모양."""
    figure.add_trace(
        go.Scatter(
            x=x,
            y=y,
            name=name,
            mode="lines",
            line={"color": color, "width": 2, "dash": dash, "shape": "hv" if step else "linear"},
            hovertemplate="%{y:,.2f} " + unit,
            visible="legendonly" if hidden else True,
        )
    )


def show_figure(figure):
    # theme=None: Streamlit 기본 테마가 위에서 정한 색을 덮어쓰지 않게 한다
    st.plotly_chart(figure, theme=None, config={"displaylogo": False})


def add_stations(figure, project, scale):
    """역 위치에 세로선과 역명을 표시한다 (거리 축 그래프용)."""
    for row in complete_rows(project, "stations"):
        figure.add_vline(x=row["position_m"] * scale, line={"color": AXIS, "width": 1, "dash": "dot"})
        figure.add_annotation(
            x=row["position_m"] * scale, y=1, yref="paper", yanchor="top", xanchor="left",
            text=row["name"], showarrow=False, font={"color": INK},
        )


def add_dwell_bands(figure, data, scale):
    """정차 구간을 회색 띠로 표시한다 (시간 축 그래프용)."""
    stopped = data["position_m"].diff() == 0
    for index in data.index[stopped]:
        figure.add_vrect(
            x0=data["time_s"][index - 1] * scale,
            x1=data["time_s"][index] * scale,
            fillcolor=GRAY, opacity=0.15, line_width=0,
            annotation_text="정차", annotation_position="top left",
        )


def choose_unit(name, options):
    """축 단위 선택. 다른 그래프로 옮겨가도 선택을 유지한다."""
    saved_key = f"saved_{name}"
    widget_key = f"unit_{name}"
    if widget_key not in st.session_state:
        st.session_state[widget_key] = st.session_state.get(saved_key, options[0])
    unit = st.radio("X축 단위", options, horizontal=True, key=widget_key)
    st.session_state[saved_key] = unit
    return unit


# ---------------------------------------------------------------------------
# 5-1. System
# ---------------------------------------------------------------------------


def page_header(menu, title):
    st.markdown(f"#### {menu} › {title}")


def page_new():
    page_header("System", "New")
    st.write("현재 입력값을 버리고 예시 프로젝트로 되돌립니다. 필요하면 먼저 Save 로 저장하세요.")
    if st.button("새 프로젝트 만들기", type="primary"):
        st.session_state.project = sample_data.make_sample_project()
        st.session_state.pop("result", None)
        st.success("예시 프로젝트로 초기화했습니다.")


def page_open():
    page_header("System", "Open")
    st.warning("온라인 버전에는 실제 차량 제원이나 회사 자료를 올리지 마세요. 외부 서버로 전송됩니다.")
    uploaded = st.file_uploader("TPS 프로젝트 파일 (.json)", type="json")
    if uploaded is not None and st.button("이 파일 열기", type="primary"):
        try:
            project = merge_project(json.load(uploaded))
        except (ValueError, TypeError) as error:
            st.error(f"파일을 열 수 없습니다: {error}")
            return
        st.session_state.project = project
        st.session_state.pop("result", None)
        st.success(f"'{project['control']['project_name']}' 을(를) 열었습니다.")


def page_save():
    page_header("System", "Save")
    project = st.session_state.project
    st.write("현재 입력값 전체를 JSON 파일로 내려받습니다. Open 에서 다시 열 수 있습니다.")
    st.download_button(
        "프로젝트 저장",
        data=json.dumps(project, ensure_ascii=False, indent=2),
        file_name=f"{project['control']['project_name']}.json",
        mime="application/json",
        type="primary",
    )


# ---------------------------------------------------------------------------
# 5-2. Edit
# ---------------------------------------------------------------------------


def page_control():
    page_header("Edit", "Control")
    show_used_note()
    show_form("control", CONTROL_FORM)
    st.space("small")
    st.markdown("##### 운전 명령 프로파일 (선택)")
    show_table("drive_profile")


def page_train():
    page_header("Edit", "Train")
    show_used_note()
    show_form("train", TRAIN_FORM)
    left, right = st.columns(2)
    with left:
        st.markdown("##### 견인력-속도 / 출력-속도 곡선")
        st.caption("견인력 계산 방식이 '곡선 데이터'일 때 사용합니다.")
        show_table("effort_curve")
    with right:
        st.markdown("##### 속도별 제동력 곡선")
        st.caption("상용 제동력 방식이 '곡선 데이터'일 때 사용합니다.")
        show_table("brake_curve")


def page_station():
    page_header("Edit", "Station")
    show_used_note()
    show_form("station", STATION_FORM)
    show_table("stations")


def page_curve():
    page_header("Edit", "Curve")
    show_used_note()
    show_form("curve", CURVE_FORM)
    show_table("curves")


def page_grade():
    page_header("Edit", "Grade")
    show_used_note()
    show_form("grade", GRADE_FORM)
    show_table("grades")


def page_tunnel():
    page_header("Edit", "Tunnel")
    show_used_note()
    st.caption("터널 저항 적용 모델은 지인 확인 필요. 지금은 톤당 일정한 저항을 더합니다.")
    show_table("tunnels")


def page_speed_limit():
    page_header("Edit", "Speed Limit")
    show_used_note()
    show_table("speed_limits")


def page_dead_section():
    page_header("Edit", "Dead Section")
    show_used_note()
    show_table("dead_sections")


# ---------------------------------------------------------------------------
# 5-3. Run
# ---------------------------------------------------------------------------


# 계산은 1초도 안 걸려서, 진행 화면이 보이도록 한 칸마다 잠깐씩 멈춘다
BOARD_STEPS = 20
BOARD_STEP_S = 0.12


def get_stops(project):
    """주행 구간의 정차 지점 목록 [(이름, 위치 m)]. 시작과 끝은 항상 들어간다."""
    start_m = project["control"]["start_m"]
    end_m = project["control"]["end_m"]
    names = {start_m: "시작 위치", end_m: "종료 위치"}
    for row in complete_rows(project, "stations"):
        position_m = row["position_m"]
        is_terminal = position_m in (start_m, end_m)
        if is_terminal or (row["stop"] and start_m < position_m < end_m):
            names[position_m] = row["name"]
    return [(names[position_m], position_m) for position_m in sorted(names)]


def make_board_html(first_station, last_station, percent):
    """RUNNING INFORMATION BOARD. 역명은 사용자 입력이라 html.escape 로 감싼다."""
    return f"""
<div class="tps-screen tps-board">
  <div class="tps-title">RUNNING INFORMATION BOARD</div>
  <div class="tps-progress">
    <div class="tps-row">
      <span>NOW CARS PROGRAM RUNNING ..</span><span>{percent} % completed</span>
    </div>
    <div class="tps-bar"><div class="tps-bar-fill" style="width: {percent}%"></div></div>
  </div>
  <div class="tps-center">STATION &lt;-&gt; STATION :
    {html.escape(first_station)} &lt;———&gt; {html.escape(last_station)}</div>
  <div class="tps-motto">For the Nations,<br>For High Speed Rail Project,<br>
    We must have progressive mind.</div>
</div>
"""


def make_summary_html(project, data):
    """SUMMARY 표. 구간 행은 정차시간 제외, SUMMARY 행은 정차시간 포함."""
    stops = get_stops(project)
    sections = engine.summarize_sections(data, [position_m for _, position_m in stops])
    total = engine.summarize_run(data)

    def make_row(name, distance_m, time_s, speed_ms, consumed_J, regen_J, css_class=""):
        return (
            f'<tr class="{css_class}"><td>{html.escape(name)}</td>'
            f"<td>{distance_m / 1000:,.2f}</td>"
            f"<td>{time_s / 60:,.2f}</td>"
            f"<td>{engine.ms_to_kmh(speed_ms):,.2f}</td>"
            f"<td>{engine.joule_to_kwh(consumed_J):,.2f}</td>"
            f"<td>{engine.joule_to_kwh(regen_J):,.2f}</td></tr>"
        )

    rows = ""
    for number, section in enumerate(sections):
        name = f"{stops[number][0]} - {stops[number + 1][0]}"
        rows += make_row(
            name,
            section["distance_m"],
            section["time_s"],
            section["speed_ms"],
            section["consumed_J"],
            section["regen_J"],
        )
    rows += make_row(
        "SUMMARY",
        total["distance_m"],
        total["total_s"],
        total["scheduled_speed_ms"],
        total["consumed_J"],
        total["regen_J"],
        css_class="tps-total",
    )
    return f"""
<div class="tps-screen tps-summary">
  <div class="tps-title">SUMMARY</div>
  <div class="tps-center">&lt;&lt; ALL OUT OPERATION(Forward Direction) &gt;&gt;</div>
  <table>
    <thead><tr><th></th><th>Distance<br>[Km]</th><th>Time<br>[Min.]</th><th>Speed<br>[Km/h]</th>
      <th>Input Energy<br>[Kwh]</th><th>Regen. Energy<br>[Kwh]</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>
"""


def play_board(area, project, data):
    """진행률을 0% 부터 채운다. 등판 불가로 멈췄으면 멈춘 위치까지만 채운다."""
    stops = get_stops(project)
    start_m, end_m = stops[0][1], stops[-1][1]
    reached = (data["position_m"].iloc[-1] - start_m) / (end_m - start_m)
    for step in range(BOARD_STEPS + 1):
        percent = int(100 * reached * step / BOARD_STEPS)
        area.html(make_board_html(stops[0][0], stops[-1][0], percent))
        time.sleep(BOARD_STEP_S)


def page_running():
    page_header("Run", "Running")
    clicked = st.button("▶ 시뮬계산", type="primary")
    # 나중에 내용을 바꿔 끼울 빈 자리 (React 의 조건부 렌더링 자리와 비슷하다)
    board_area = st.empty()
    summary_area = st.empty()

    if clicked:
        summary_area.empty()  # 이전 결과를 지운다
        try:
            run_simulation()
        except ValueError as error:
            st.error(f"계산할 수 없습니다: {error}")
            return
        play_board(board_area, st.session_state.result_project, st.session_state.result["data"])

    if "result" not in st.session_state:
        st.caption("버튼을 누르면 현재 입력값으로 계산합니다.")
        return
    result = get_result()  # 등판 불가이거나 입력이 바뀌었으면 안내문도 띄운다
    if result["completed"]:
        summary_area.html(make_summary_html(st.session_state.result_project, result["data"]))
        st.caption(
            "구간별 Time·Speed는 정차시간 제외, SUMMARY 행은 정차시간 포함. "
            "정차 중 보조전력은 다음 구간의 Input Energy에 포함."
        )


def get_engine_input(make_input):
    """입력 변환 중 오류가 나면 메시지를 보여주고 멈춘다."""
    try:
        return make_input(st.session_state.project)
    except ValueError as error:
        st.error(f"입력값을 확인하세요: {error}")
        st.stop()


def page_view_effort():
    page_header("Run › Data View", "T.Effort")
    train = get_engine_input(make_train_input)
    top_kmh = int(st.session_state.project["train"]["design_speed_kmh"] * 1.2)
    speeds_kmh = list(range(0, max(top_kmh, 10) + 1, 2))
    speeds_ms = [engine.kmh_to_ms(v) for v in speeds_kmh]

    figure = new_figure("속도 (km/h)", "힘 (kN)")
    effort_kN = [engine.traction_effort(v, train) / 1000 for v in speeds_ms]
    add_line(figure, speeds_kmh, effort_kN, "견인력", BLUE, "kN")

    # 구배가 클수록 진한 주황색
    table = []
    for grade, color in [(0, "#f59a68"), (10, "#e0601f"), (20, "#b04510"), (30, "#742b07")]:
        grade_N = engine.specific_resistance_to_force(grade, train["mass_kg"])
        resist_kN = [(engine.running_resistance(v, train) + grade_N) / 1000 for v in speeds_ms]
        add_line(figure, speeds_kmh, resist_kN, f"저항 {grade}‰", color, "kN")
        figure.add_annotation(
            x=speeds_kmh[-1], y=resist_kN[-1], text=f"{grade}‰",
            showarrow=False, xanchor="left", font={"color": INK},
        )
        balance_ms = engine.balance_speed(train, grade)
        if balance_ms is None:
            table.append({"구배 (‰)": grade, "균형속도 (km/h)": "기동 불가 또는 균형점 없음"})
            continue
        balance_kmh = engine.ms_to_kmh(balance_ms)
        table.append({"구배 (‰)": grade, "균형속도 (km/h)": f"{balance_kmh:.1f}"})
        figure.add_trace(
            go.Scatter(
                x=[balance_kmh],
                y=[engine.traction_effort(balance_ms, train) / 1000],
                mode="markers",
                marker={"size": 10, "color": color, "line": {"color": "white", "width": 2}},
                showlegend=False,
                hovertemplate=f"{grade}‰ 균형속도 {balance_kmh:.1f} km/h<extra></extra>",
            )
        )
    show_figure(figure)
    st.caption("점 = 견인력과 저항이 같아지는 균형속도")
    st.dataframe(pd.DataFrame(table), hide_index=True)


def page_view_altitude():
    page_header("Run › Data View", "Altitude")
    project = st.session_state.project
    line = get_engine_input(make_line_input)
    # 구배는 구간마다 일정하므로 구간 경계점만 이으면 된다
    points = {line["start_m"], line["end_m"]}
    for zone in line["grades"]:
        points.update([zone["start_m"], zone["end_m"]])
    positions = sorted(points)
    altitude = engine.altitude_profile(positions, line["grades"], line["base_altitude_m"])

    figure = new_figure("누적거리 (km)", "표고 (m)")
    add_line(figure, [p / 1000 for p in positions], altitude, "표고", BLUE, "m")
    for zone in line["grades"]:
        middle_m = (zone["start_m"] + zone["end_m"]) / 2
        height = engine.altitude_profile([middle_m], line["grades"], line["base_altitude_m"])[0]
        figure.add_annotation(
            x=middle_m / 1000, y=height, text=f"{zone['grade_permil']:+g}‰",
            showarrow=False, bgcolor="white", font={"color": INK},
        )
    add_stations(figure, project, 1 / 1000)
    show_figure(figure)


def page_view_curve():
    page_header("Run › Data View", "Curve")
    project = st.session_state.project
    curves = [row for row in complete_rows(project, "curves") if row["radius_m"] > 0]
    figure = new_figure("누적거리 (km)", "곡률 1000/R (1/km)   우(+) / 좌(−)")
    figure.update_layout(hovermode="closest")
    signs = [-1 if row["side"] == "좌" else 1 for row in curves]
    figure.add_trace(
        go.Bar(
            x=[(row["start_m"] + row["end_m"]) / 2000 for row in curves],
            width=[(row["end_m"] - row["start_m"]) / 1000 for row in curves],
            y=[sign * 1000 / row["radius_m"] for sign, row in zip(signs, curves)],
            text=[f"R={row['radius_m']:,.0f}" for row in curves],
            textposition="outside", constraintext="none", textangle=0,
            marker={"color": BLUE},
            hovertemplate="%{x:.2f} km 중심<br>%{text} m<extra></extra>",
        )
    )
    figure.update_xaxes(range=[project["control"]["start_m"] / 1000, project["control"]["end_m"] / 1000])
    add_stations(figure, project, 1 / 1000)
    show_figure(figure)


def page_view_tunnel():
    page_header("Run › Data View", "Tunnel")
    project = st.session_state.project
    tunnels = complete_rows(project, "tunnels")
    figure = new_figure("누적거리 (km)", "터널")
    figure.update_layout(hovermode="closest", height=360)
    figure.add_trace(
        go.Bar(
            orientation="h",
            base=[row["start_m"] / 1000 for row in tunnels],
            x=[(row["end_m"] - row["start_m"]) / 1000 for row in tunnels],
            y=[row["id"] or f"{number}번" for number, row in enumerate(tunnels, start=1)],
            text=[f"{row['end_m'] - row['start_m']:,.0f} m" for row in tunnels],
            width=0.4,
            marker={"color": BLUE},
            hovertemplate="%{y}: %{base:.2f} km 부터 %{text}<extra></extra>",
        )
    )
    figure.update_xaxes(range=[project["control"]["start_m"] / 1000, project["control"]["end_m"] / 1000])
    figure.update_yaxes(type="category")
    add_stations(figure, project, 1 / 1000)
    show_figure(figure)


def page_view_rms():
    page_header("Run › Data View", "RMS")
    figure = new_figure("시간 (min)", "모터 전류 (A)")
    figure.update_xaxes(range=[0, 30])
    figure.update_yaxes(range=[0, 100], showticklabels=False)
    figure.add_annotation(
        x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False,
        text="모터 전류 특성 자료가 없어 아직 계산하지 않습니다 (지인 확인 필요)",
        font={"size": 24, "color": INK},
    )
    show_figure(figure)


def page_view_braking():
    page_header("Run › Data View", "Braking")
    train = get_engine_input(make_train_input)
    max_decel = st.session_state.project["control"]["max_decel_ms2"]
    top_kmh = int(st.session_state.project["train"]["max_speed_kmh"])
    speeds_kmh = sorted(set(range(0, top_kmh + 1, 20)) | {top_kmh})
    rows = []
    try:
        for speed in speeds_kmh:
            v_ms = engine.kmh_to_ms(speed)
            service_m, service_s = engine.braking_distance(
                v_ms, train, train["service_brake"], max_decel
            )
            emergency_m, emergency_s = engine.braking_distance(v_ms, train, train["emergency_brake"])
            rows.append([speed, service_m, service_s, emergency_m, emergency_s])
    except ValueError as error:
        st.error(f"계산할 수 없습니다: {error}")
        return
    table = pd.DataFrame(
        rows,
        columns=["초속도 (km/h)", "상용 거리 (m)", "상용 시간 (s)", "비상 거리 (m)", "비상 시간 (s)"],
    )
    figure = new_figure("제동 초속도 (km/h)", "제동거리 (m)")
    add_line(figure, table["초속도 (km/h)"], table["상용 거리 (m)"], "상용제동", BLUE, "m")
    add_line(figure, table["초속도 (km/h)"], table["비상 거리 (m)"], "비상제동", ORANGE, "m")
    show_figure(figure)
    st.caption("평탄·직선 기준, 공주거리 제외. 상용제동은 Control 의 최대 감속도를 넘지 않습니다.")
    st.dataframe(table.round(1), hide_index=True)


# ---------------------------------------------------------------------------
# 5-4. Output: 그래프 9개 = 값 5종 × X축 2종 (Distance-Distance 는 없음)
# ---------------------------------------------------------------------------


def draw_speed(figure, x, data, project):
    add_line(figure, x, engine.ms_to_kmh(data["speed_ms"]), "열차 속도", BLUE, "km/h")
    limit_kmh = engine.ms_to_kmh(data["limit_ms"])
    add_line(figure, x, limit_kmh, "제한속도", ORANGE, "km/h", step=True, dash="dash")


def draw_distance(figure, x, data, project):
    add_line(figure, x, data["position_m"] / 1000, "열차 위치", BLUE, "km")
    for row in complete_rows(project, "stations"):
        figure.add_hline(
            y=row["position_m"] / 1000,
            line={"color": AXIS, "width": 1, "dash": "dot"},
            annotation_text=row["name"],
            annotation_position="top left",
        )


def draw_energy(figure, x, data, project):
    add_line(figure, x, engine.joule_to_kwh(data["consumed_J"]), "누적 소비", BLUE, "kWh")
    add_line(figure, x, engine.joule_to_kwh(data["regen_J"]), "누적 회생", ORANGE, "kWh")
    add_line(figure, x, engine.joule_to_kwh(data["net_J"]), "순 에너지 (소비 − 회생)", AQUA, "kWh")


def draw_accel(figure, x, data, project):
    add_line(figure, x, data["accel_ms2"], "가속도", BLUE, "m/s²", step=True)
    # 위/아래 한계선을 선 하나로 그린다. 가운데 None 이 두 선을 끊어 준다
    start, end = x.iloc[0], x.iloc[-1]
    upper = project["control"]["max_accel_ms2"]
    lower = -project["control"]["max_decel_ms2"]
    add_line(
        figure,
        [start, end, None, start, end],
        [upper, upper, None, lower, lower],
        "가속도 / 감속도 한계",
        ORANGE,
        "m/s²",
        dash="dash",
    )

def draw_effort(figure, x, data, project):
    add_line(figure, x, data["traction_N"] / 1000, "견인력", BLUE, "kN", step=True)
    add_line(figure, x, -data["brake_N"] / 1000, "제동력 (−)", ORANGE, "kN", step=True)
    add_line(figure, x, data["running_N"] / 1000, "주행저항", AQUA, "kN")
    # 범례를 클릭하면 켜진다
    add_line(figure, x, data["grade_N"] / 1000, "구배저항", YELLOW, "kN", hidden=True)
    add_line(figure, x, data["curve_N"] / 1000, "곡선저항", MAGENTA, "kN", hidden=True)


# (메뉴 이름, Y축 제목, 그리는 함수, X축 종류)
OUTPUT_GRAPHS = [
    ("Speed-Time Graph", "속도 (km/h)", draw_speed, "time"),
    ("Distance-Time Graph", "누적 주행거리 (km)", draw_distance, "time"),
    ("Energy-Time Graph", "에너지 (kWh)", draw_energy, "time"),
    ("Accel-Time Graph", "가속도 (m/s²)", draw_accel, "time"),
    ("Effort-Time Graph", "견인력 / 제동력 (kN)", draw_effort, "time"),
    ("Speed-Distance Graph", "속도 (km/h)", draw_speed, "distance"),
    ("Energy-Distance Graph", "에너지 (kWh)", draw_energy, "distance"),
    ("Accel-Distance Graph", "가속도 (m/s²)", draw_accel, "distance"),
    ("Effort-Distance Graph", "견인력 / 제동력 (kN)", draw_effort, "distance"),
]


def show_output_graph(title, y_title, draw, x_kind):
    page_header("Output", title)
    result = get_result()
    data = result["data"]
    # 그래프에는 계산 당시의 입력(역, 한계선)을 표시한다
    project = st.session_state.result_project

    if x_kind == "time":
        unit = choose_unit("time", ["min", "s"])
        scale = 1 / 60 if unit == "min" else 1
        figure = new_figure(f"시간 ({unit})", y_title)
        x = data["time_s"] * scale
        add_dwell_bands(figure, data, scale)
    else:
        unit = choose_unit("distance", ["km", "m"])
        scale = 1 / 1000 if unit == "km" else 1
        figure = new_figure(f"누적 주행거리 ({unit})", y_title)
        x = data["position_m"] * scale
        add_stations(figure, project, scale)

    draw(figure, x, data, project)
    show_figure(figure)


def make_output_page(graph):
    """그래프 정의 하나로 페이지 함수를 만든다 (JavaScript 의 클로저와 같다)."""

    def page():
        show_output_graph(*graph)

    return page


# ---------------------------------------------------------------------------
# 6. 메뉴바 구성
# ---------------------------------------------------------------------------

MENU = {
    "System": [("New", page_new), ("Open", page_open), ("Save", page_save)],
    "Edit": [
        ("Control", page_control),
        ("Train", page_train),
        ("Station", page_station),
        ("Curve", page_curve),
        ("Grade", page_grade),
        ("Tunnel", page_tunnel),
        ("Speed Limit", page_speed_limit),
        ("Dead Section", page_dead_section),
    ],
    "Run": [
        ("Running", page_running),
        ("Data View: T.Effort", page_view_effort),
        ("Data View: Altitude", page_view_altitude),
        ("Data View: Curve", page_view_curve),
        ("Data View: Tunnel", page_view_tunnel),
        ("Data View: RMS", page_view_rms),
        ("Data View: Braking", page_view_braking),
    ],
    "Output": [(graph[0], make_output_page(graph)) for graph in OUTPUT_GRAPHS],
}


# 상단 메뉴바 크기. 1rem = config.toml 의 baseFontSize (22px)
# data-testid 는 Streamlit 내부 이름이라 버전을 올리면 바뀔 수 있다
PAGE_STYLE = """
<style>
[data-testid="stHeader"], [data-testid="stToolbar"] {
    height: 5rem;
    min-height: 5rem;
}
[data-testid="stTopNavSection"], [data-testid="stTopNavSection"] * {
    font-size: 1.35rem;
    line-height: 1.5;
}
[data-testid="stTopNavSection"] {
    padding: 0.5rem 0.9rem;
}
[data-testid="stTopNavDropdownLink"], [data-testid="stTopNavDropdownLink"] * {
    font-size: 1.2rem;
    line-height: 1.6;
}
[data-testid="stMainBlockContainer"] {
    padding-top: 5.75rem;
}
/* Running 화면: 기존 프로그램의 화면 구성을 따른다 */
.tps-screen {
    max-width: 60rem;
    margin: 0.5rem auto;
    padding-bottom: 1.2rem;
    border: 2px solid #1b2a4a;
    font-family: Consolas, "D2Coding", "Malgun Gothic", monospace;
}
.tps-title {
    padding: 0.4rem;
    background: #1b2a4a;
    color: white;
    text-align: center;
    font-size: 1.2rem;
    font-weight: bold;
}
.tps-center { margin: 1.2rem 1rem; text-align: center; }
.tps-board { background: #33456b; color: white; }
.tps-progress { margin: 1.2rem; padding: 1rem; border: 1px solid #a9b6d0; }
.tps-row { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 1rem; }
.tps-bar { height: 1.6rem; margin-top: 0.8rem; background: #1b2a4a; }
.tps-bar-fill { height: 100%; background: white; }
.tps-motto {
    width: fit-content;
    margin: 0 auto;
    padding: 0.8rem 1.5rem;
    border-top: 3px double white;
    border-bottom: 3px double white;
}
.tps-summary { background: #f1f3f7; color: #191919; overflow-x: auto; }
.tps-summary table { width: calc(100% - 2rem); margin: 0 1rem; border-collapse: collapse; }
.tps-summary th, .tps-summary td {
    padding: 0.35rem 0.5rem;
    border: none;
    text-align: right;
    white-space: nowrap;
}
.tps-summary th:first-child, .tps-summary td:first-child { text-align: left; }
.tps-summary thead tr { border-top: 3px double #191919; border-bottom: 3px double #191919; }
.tps-summary .tps-total { border-top: 3px double #191919; font-weight: bold; }
</style>
"""


def make_url(menu, title):
    """예: Edit, Speed Limit -> edit-speed-limit"""
    text = f"{menu}-{title}".lower()
    for mark in [": ", ".", " "]:
        text = text.replace(mark, "-")
    return text


def init_state():
    if "project" not in st.session_state:
        st.session_state.project = sample_data.make_sample_project()


def main():
    st.set_page_config(page_title="TPS 프로토타입", layout="wide")
    init_state()

    pages = {}
    for menu, items in MENU.items():
        pages[menu] = []
        for title, function in items:
            pages[menu].append(
                st.Page(
                    function,
                    title=title,
                    url_path=make_url(menu, title),
                    default=(title == "Running"),
                )
            )
    current_page = st.navigation(pages, position="top")
    st.html(PAGE_STYLE)

    st.caption(f"TPS 열차 성능 시뮬레이터 (프로토타입) · :orange[**{sample_data.EXAMPLE_NOTICE}**]")
    current_page.run()


if __name__ == "__main__":
    main()
