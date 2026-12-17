"""가상 예시 제원·노선.

주의: 실제 차량 제원, 실제 노선 데이터, 회사 자료는 절대 넣지 않는다.
아래 숫자는 모두 화면 확인용으로 만든 예시값이다.
단위는 화면 입력 단위(km/h, kN, ton, ‰)이며, SI 변환은 app.py 가 한다.
"""

# 화면에 항상 표시하는 안내 문구
EXAMPLE_NOTICE = "예시값 — 실제 제원 아님"


def make_sample_project():
    """새 프로젝트 데이터. 호출할 때마다 새 dict 를 만든다 (원본 오염 방지)."""
    return {
        "control": {
            # 프로젝트 / 편집 공통
            "project_name": "예시 프로젝트",
            "scenario_name": "시나리오 1",
            "unit_system": "SI",
            "direction": "하행 (거리 증가)",
            "start_m": 0.0,
            "end_m": 60000.0,
            # 운전 제어 조건
            "drive_mode": "최대 성능",
            "initial_speed_kmh": 0.0,
            "target_time_s": 1500.0,
            "target_speed_kmh": 300.0,
            "max_accel_ms2": 0.8,
            "max_decel_ms2": 0.6,
            "max_jerk_ms3": 0.5,
            "step_s": 1.0,
            "step_m": 20.0,
            "tolerance": 0.001,
        },
        "drive_profile": [
            {"start_m": None, "end_m": None, "command": None, "speed_kmh": None},
        ],
        "train": {
            # 차량 종류 및 편성
            "train_type": "고속철도",
            "model_name": "가상 열차 A",
            "maker": "예시 제작사",
            "model_code": "EX-01",
            "car_count": 8,
            "motor_car_count": 4,
            "trailer_car_count": 4,
            "empty_mass_t": 360.0,
            "passenger_mass_t": 40.0,
            "full_mass_t": 400.0,
            "capacity": 500,
            "load_factor_pct": 100.0,
            "applied_mass_t": 400.0,
            "length_m": 200.0,
            "car_length_m": 25.0,
            "axle_count": 32,
            "axle_load_t": 12.5,
            "gamma": 0.08,
            # 견인 성능
            "effort_method": "최대 견인력 + 최대 출력",
            "max_effort_kN": 250.0,
            "start_effort_kN": 250.0,
            "rated_effort_kN": 200.0,
            "max_power_kW": 8000.0,
            "design_speed_kmh": 330.0,
            "max_speed_kmh": 300.0,
            # 제동 성능
            "brake_method": "일정 제동력",
            "service_brake_kN": 220.0,
            "emergency_brake_kN": 400.0,
            "emergency_decel_ms2": 0.9,
            "regen_on": True,
            "regen_max_kN": 180.0,
            "regen_max_kW": 7000.0,
            "regen_cutoff_kmh": 10.0,
            # 주행 저항
            "davis_unit": "m/s",
            "davis_A": 4000.0,
            "davis_B": 60.0,
            "davis_C": 6.0,
            "use_aero_model": False,
            "drag_coefficient": 1.0,
            "frontal_area_m2": 10.0,
            "air_density": 1.225,
            # 보조장치 / 전력
            "aux_power_kW": 300.0,
            "efficiency_pct": 85.0,
            "power_factor": 0.95,
        },
        "effort_curve": [
            {"speed_kmh": 0.0, "force_kN": 250.0, "power_kW": 0.0},
            {"speed_kmh": 115.0, "force_kN": 250.0, "power_kW": 7986.0},
            {"speed_kmh": 150.0, "force_kN": 192.0, "power_kW": 8000.0},
            {"speed_kmh": 200.0, "force_kN": 144.0, "power_kW": 8000.0},
            {"speed_kmh": 250.0, "force_kN": 115.2, "power_kW": 8000.0},
            {"speed_kmh": 300.0, "force_kN": 96.0, "power_kW": 8000.0},
            {"speed_kmh": 350.0, "force_kN": 82.3, "power_kW": 8000.0},
        ],
        "brake_curve": [
            {"speed_kmh": 0.0, "force_kN": 220.0, "regen_kN": 0.0},
            {"speed_kmh": 150.0, "force_kN": 220.0, "regen_kN": 168.0},
            {"speed_kmh": 300.0, "force_kN": 180.0, "regen_kN": 84.0},
        ],
        "station": {"dwell_method": "고정값"},
        "stations": [
            {"id": "ST1", "name": "서울역", "order": 1, "position_m": 0.0, "stop": True,
             "dwell_s": 0.0, "tolerance_m": 1.0, "target_m": 0.0, "boarding_s": None},
            {"id": "ST2", "name": "건대역", "order": 2, "position_m": 25000.0, "stop": True,
             "dwell_s": 60.0, "tolerance_m": 1.0, "target_m": 25000.0, "boarding_s": 40.0},
            {"id": "ST3", "name": "둔촌역", "order": 3, "position_m": 60000.0, "stop": True,
             "dwell_s": 0.0, "tolerance_m": 1.0, "target_m": 60000.0, "boarding_s": None},
        ],
        # 곡선저항 계수 k: 적용 기준 미정. 600 은 "예시"이며 지인 확인 필요
        "curve": {"curve_k": 600.0},
        "curves": [
            {"id": "C1", "start_m": 3000.0, "end_m": 4500.0, "radius_m": 3000.0, "side": "좌",
             "cant_mm": 100.0, "cant_gap_mm": 50.0, "transition_m": 200.0, "kind": "원곡선"},
            {"id": "C2", "start_m": 21000.0, "end_m": 22500.0, "radius_m": 2000.0, "side": "우",
             "cant_mm": 120.0, "cant_gap_mm": 60.0, "transition_m": 150.0, "kind": "원곡선"},
            {"id": "C3", "start_m": 42000.0, "end_m": 45000.0, "radius_m": 5000.0, "side": "좌",
             "cant_mm": 80.0, "cant_gap_mm": 40.0, "transition_m": 300.0, "kind": "원곡선"},
        ],
        "grade": {"base_altitude_m": 50.0},
        "grades": [
            {"id": "G1", "start_m": 5000.0, "end_m": 9000.0, "grade_permil": 10.0, "altitude_m": 90.0},
            {"id": "G2", "start_m": 15000.0, "end_m": 18000.0, "grade_permil": -8.0, "altitude_m": 66.0},
            {"id": "G3", "start_m": 32000.0, "end_m": 37000.0, "grade_permil": 20.0, "altitude_m": 166.0},
            {"id": "G4", "start_m": 46000.0, "end_m": 51000.0, "grade_permil": -15.0, "altitude_m": 91.0},
        ],
        # 터널저항: 적용 모델 미정. 1.0 kgf/t 는 "예시"이며 지인 확인 필요
        "tunnels": [
            {"id": "T1", "start_m": 33000.0, "end_m": 38000.0, "area_m2": 90.0,
             "effective_area_m2": 80.0, "resistance_kgf_per_t": 1.0, "limit_kmh": None},
        ],
        "speed_limits": [
            {"id": "L1", "start_m": 0.0, "end_m": 1500.0, "limit_kmh": 130.0,
             "kind": "영구", "direction": "양방향", "condition": ""},
            {"id": "L2", "start_m": 20500.0, "end_m": 27000.0, "limit_kmh": 200.0,
             "kind": "영구", "direction": "양방향", "condition": ""},
            {"id": "L3", "start_m": 52000.0, "end_m": 54000.0, "limit_kmh": 230.0,
             "kind": "임시", "direction": "양방향", "condition": ""},
        ],
        "dead_sections": [
            {"id": "D1", "start_m": 12000.0, "end_m": 12500.0, "rule": "타행 통과",
             "entry_kmh": None, "cut_traction": True, "aux_power": "유지",
             "repower_m": None, "recovery_s": None},
            {"id": "D2", "start_m": 40000.0, "end_m": 40500.0, "rule": "타행 통과",
             "entry_kmh": None, "cut_traction": True, "aux_power": "유지",
             "repower_m": None, "recovery_s": None},
        ],
    }
