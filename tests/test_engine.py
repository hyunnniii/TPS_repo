"""engine.py 테스트. 손계산이 가능한 케이스로 확인한다."""

import math

import pytest

import engine


def make_train(**changes):
    """저항 0, 질량 100 t 의 단순한 열차. 필요한 값만 바꿔 쓴다."""
    train = {
        "mass_kg": 100_000,
        "gamma": 0.0,
        "length_m": 100,
        "max_speed_ms": 50,
        "davis_A_N": 0,
        "davis_B": 0,
        "davis_C": 0,
        "max_effort_N": 100_000,
        "max_power_W": 1e12,
        "effort_curve": None,
        "service_brake": {"v_ms": [0], "F_N": [100_000]},
        "emergency_brake": {"v_ms": [0], "F_N": [200_000]},
        "regen_on": False,
        "regen_max_N": 1e9,
        "regen_max_W": 1e12,
        "regen_cutoff_ms": 0,
        "aux_power_W": 0,
        "efficiency": 1.0,
    }
    train.update(changes)
    return train


def make_line(**changes):
    line = {
        "start_m": 0,
        "end_m": 10_000,
        "base_altitude_m": 0,
        "curve_k_kgf_per_t": 0,
        "stations": [],
        "grades": [],
        "curves": [],
        "tunnels": [],
        "speed_limits": [],
        "dead_sections": [],
    }
    line.update(changes)
    return line


def make_control(**changes):
    control = {
        "initial_speed_ms": 0,
        "target_speed_ms": 50,
        "max_accel_ms2": 10,
        "max_decel_ms2": 10,
        "step_m": 10,
    }
    control.update(changes)
    return control


def test_unit_conversion():
    assert engine.kmh_to_ms(360) == pytest.approx(100)
    assert engine.ms_to_kmh(100) == pytest.approx(360)
    assert engine.joule_to_kwh(3.6e6) == pytest.approx(1)


def test_balance_speed_constant_power():
    # P/v = C·v²  ->  v = (P/C)^(1/3) = (1,000,000 / 8)^(1/3) = 50
    train = make_train(max_power_W=1e6, davis_C=8)
    assert engine.balance_speed(train, 0) == pytest.approx(50, rel=1e-6)


def test_balance_speed_cannot_start():
    # 200‰ 구배저항 = 100,000 × 9.80665 × 0.2 = 196 kN > 견인력 100 kN
    assert engine.balance_speed(make_train(), 200) is None


def test_braking_distance_constant_decel():
    # b = 1 m/s² : 거리 = v²/(2b) = 450 m, 시간 = v/b = 30 s
    train = make_train()
    distance_m, time_s = engine.braking_distance(30, train, train["service_brake"])
    assert distance_m == pytest.approx(450)
    assert time_s == pytest.approx(30)


def test_altitude():
    grades = [{"start_m": 1000, "end_m": 2000, "grade_permil": 10}]
    altitude = engine.altitude_profile([0, 1500, 3000], grades, 50)
    assert list(altitude) == pytest.approx([50, 55, 60])


def test_grade_is_averaged_over_train_length():
    # 100 m 열차의 절반만 구배에 들어가면 저항도 절반
    zones = [{"start_m": 1000, "end_m": 2000}]
    assert engine.train_average([1050], 100, zones, [20])[0] == pytest.approx(10)


def test_run_time_accelerate_cruise_brake():
    # 1 m/s² 로 50 m/s 까지 가속 50 s(1250 m), 제동도 동일, 정속 7500 m = 150 s
    data = engine.simulate_run(make_train(), make_line(), make_control())["data"]
    assert data["time_s"].iloc[-1] == pytest.approx(250, rel=1e-3)
    assert data["speed_ms"].iloc[-1] == 0


def test_energy_is_balanced():
    # 저항 0: 소비 = 운동에너지 ½mv², 손실이 없으면 전부 회생되어 순 에너지 0
    train = make_train(regen_on=True)
    data = engine.simulate_run(train, make_line(), make_control())["data"]
    kinetic_J = 0.5 * 100_000 * 50**2
    assert data["consumed_J"].iloc[-1] == pytest.approx(kinetic_J, rel=1e-6)
    assert data["net_J"].iloc[-1] == pytest.approx(0, abs=1)


def test_station_dwell_is_added():
    stations = [{"position_m": 5000, "dwell_s": 60}]
    result = engine.simulate_run(make_train(), make_line(stations=stations), make_control())
    # 역간 5 km: 가속 50 s + 정속 2500 m 50 s + 제동 50 s = 150 s, 두 번 + 정차 60 s
    summary = engine.summarize_run(result["data"])
    assert summary["total_s"] == pytest.approx(360, rel=1e-3)
    assert summary["dwell_s"] == pytest.approx(60)
    assert summary["average_speed_ms"] == pytest.approx(10_000 / 300, rel=1e-3)


def test_speed_limit_released_after_rear_passes():
    limits = [{"start_m": 4000, "end_m": 5000, "limit_ms": 20}]
    data = engine.simulate_run(make_train(), make_line(speed_limits=limits), make_control())["data"]
    inside = data[(data["position_m"] >= 4000) & (data["position_m"] <= 5100)]
    assert inside["speed_ms"].max() <= 20 + 1e-9
    assert data[data["position_m"] > 5110]["speed_ms"].iloc[0] > 20
    assert (data["speed_ms"] <= data["limit_ms"] + 1e-9).all()


def test_dead_section_cuts_traction():
    train = make_train(davis_A_N=10_000)
    dead = [{"start_m": 4000, "end_m": 5000}]
    data = engine.simulate_run(train, make_line(dead_sections=dead), make_control())["data"]
    inside = data[(data["position_m"] >= 4000) & (data["position_m"] < 5000)]
    assert inside["traction_N"].max() == 0
    # 타행 감속도 0.1 m/s² 로 1000 m: v = sqrt(50² - 2·0.1·1000)
    v_exit = data[data["position_m"] == 5000]["speed_ms"].iloc[0]
    assert v_exit == pytest.approx(math.sqrt(2300), rel=1e-6)


def test_stall_on_steep_grade():
    grades = [{"start_m": 2000, "end_m": 9000, "grade_permil": 200}]
    result = engine.simulate_run(make_train(), make_line(grades=grades), make_control())
    assert not result["completed"]
    assert "등판 불가" in result["message"]


def test_invalid_input():
    with pytest.raises(ValueError):
        engine.simulate_run(make_train(), make_line(end_m=0), make_control())


def test_brake_stays_within_service_brake_on_changing_grade():
    grades = [
        {"start_m": 8000, "end_m": 8500, "grade_permil": 20},
        {"start_m": 8500, "end_m": 9500, "grade_permil": -20},
    ]
    data = engine.simulate_run(make_train(), make_line(grades=grades), make_control())["data"]
    assert data["brake_N"].max() <= 100_000 * 1.001


def test_section_summary():
    # 5 km 두 구간, 중간역 60초 정차. 구간당 150 s (정차 제외), 속도 5000/150 m/s
    train = make_train(regen_on=True, aux_power_W=1000)
    line = make_line(stations=[{"position_m": 5000, "dwell_s": 60}])
    data = engine.simulate_run(train, line, make_control())["data"]
    sections = engine.summarize_sections(data, [0, 5000, 10_000])
    total = engine.summarize_run(data)
    for section in sections:
        assert section["distance_m"] == pytest.approx(5000)
        assert section["time_s"] == pytest.approx(150, rel=1e-3)
        assert section["speed_ms"] == pytest.approx(5000 / 150, rel=1e-3)
    # 구간 합 + 정차시간 = 전체, 에너지는 구간 합 = 전체
    assert sum(s["time_s"] for s in sections) + 60 == pytest.approx(total["total_s"])
    assert sum(s["consumed_J"] for s in sections) == pytest.approx(total["consumed_J"])
    assert sum(s["regen_J"] for s in sections) == pytest.approx(total["regen_J"])
