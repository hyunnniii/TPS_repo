"""TPS 계산 엔진.

규칙
- 계산만 한다. streamlit / plotly 를 import 하지 않는다.
- 모든 함수는 입력 -> 출력만 있는 순수 함수로 만든다 (전역 상태, 파일 읽기 금지).
- 내부 단위는 SI (m, s, m/s, m/s², N, kg, W, J). 변수 이름에 단위를 붙인다.

train (dict) 필드
    mass_kg, gamma, length_m, max_speed_ms
    davis_A_N, davis_B, davis_C                  R = A + B·v + C·v²  (v 는 m/s)
    max_effort_N, max_power_W                    F(v) = min(최대 견인력, 출력/v)
    effort_curve                                 None 또는 {"v_ms": [...], "F_N": [...]}
    service_brake, emergency_brake               {"v_ms": [...], "F_N": [...]}
    regen_on, regen_max_N, regen_max_W, regen_cutoff_ms
    aux_power_W, efficiency (0~1)

line (dict) 필드. 모든 구간은 start_m, end_m 을 가진다.
    start_m, end_m, base_altitude_m
    curve_k_kgf_per_t                            곡선저항 = k / R  [kgf/t]
    stations      [{"position_m", "dwell_s"}]    정차역만 넣는다
    grades        [{..., "grade_permil"}]        + 가 오르막
    curves        [{..., "radius_m"}]
    tunnels       [{..., "resistance_kgf_per_t"}]
    speed_limits  [{..., "limit_ms"}]
    dead_sections [구간]                          견인·회생을 차단하는 구간

control (dict) 필드
    initial_speed_ms, target_speed_ms, max_accel_ms2, max_decel_ms2, step_m
"""

import math

import numpy as np
import pandas as pd

G_MS2 = 9.80665

# ---------------------------------------------------------------------------
# 1. 단위 변환 (입력을 받을 때와 화면에 표시할 때만 사용)
# ---------------------------------------------------------------------------


def kmh_to_ms(v_kmh):
    """km/h -> m/s"""
    return v_kmh / 3.6


def ms_to_kmh(v_ms):
    """m/s -> km/h"""
    return v_ms * 3.6


def joule_to_kwh(energy_J):
    """J -> kWh"""
    return energy_J / 3.6e6


# ---------------------------------------------------------------------------
# 2. 견인력·저항, 균형속도
# ---------------------------------------------------------------------------


def force_from_curve(v_ms, curve):
    """속도-힘 점 데이터를 직선 보간한다. 범위를 벗어나면 양 끝 값을 쓴다."""
    return float(np.interp(v_ms, curve["v_ms"], curve["F_N"]))


def traction_effort(v_ms, train):
    """해당 속도에서 낼 수 있는 최대 견인력 [N]"""
    if train["effort_curve"] is not None:
        # 곡선 데이터보다 빠른 속도에서는 견인력이 없는 것으로 본다
        if v_ms > train["effort_curve"]["v_ms"][-1]:
            return 0.0
        return force_from_curve(v_ms, train["effort_curve"])
    if v_ms <= 0:
        return train["max_effort_N"]
    return min(train["max_effort_N"], train["max_power_W"] / v_ms)


def running_resistance(v_ms, train):
    """주행저항 (데이비스식) [N]"""
    return train["davis_A_N"] + train["davis_B"] * v_ms + train["davis_C"] * v_ms**2


def specific_resistance_to_force(kgf_per_t, mass_kg):
    """톤당 저항 [kgf/t] -> 힘 [N]. 구배 1‰ 는 1 kgf/t 와 같다."""
    return mass_kg * G_MS2 * kgf_per_t / 1000


def balance_speed(train, grade_permil):
    """균형속도 [m/s] = 견인력과 저항이 같아지는 속도. 기동할 수 없으면 None."""
    grade_N = specific_resistance_to_force(grade_permil, train["mass_kg"])

    def surplus(v_ms):
        return traction_effort(v_ms, train) - running_resistance(v_ms, train) - grade_N

    if surplus(0) <= 0:
        return None

    # 0.5 m/s 씩 올리며 부호가 바뀌는 곳을 찾고, 그 안에서 이분법으로 좁힌다
    low = 0.0
    while surplus(low + 0.5) > 0:
        low += 0.5
        if low > 300:
            return None  # 저항 계수가 0 인 경우 등: 균형점이 없다
    high = low + 0.5
    for _ in range(50):
        middle = (low + high) / 2
        if surplus(middle) > 0:
            low = middle
        else:
            high = middle
    return low


# ---------------------------------------------------------------------------
# 3. 제동거리 (평탄·직선)
# ---------------------------------------------------------------------------


def braking_distance(v0_ms, train, brake_curve, max_decel_ms2=None, dv_ms=0.05):
    """v0 에서 정지할 때까지의 (거리 m, 시간 s). 공주시간은 포함하지 않는다.

    제동력이 속도에 따라 변하므로 속도를 잘게 나눠 더한다.
    """
    if v0_ms <= 0:
        return 0.0, 0.0
    inertia_kg = train["mass_kg"] * (1 + train["gamma"])
    count = max(1, math.ceil(v0_ms / dv_ms))
    dv = v0_ms / count
    distance_m = 0.0
    time_s = 0.0
    for i in range(count):
        v_mid = (i + 0.5) * dv
        force_N = force_from_curve(v_mid, brake_curve) + running_resistance(v_mid, train)
        decel = force_N / inertia_kg
        if max_decel_ms2 is not None:
            decel = min(decel, max_decel_ms2)
        if decel <= 0:
            raise ValueError("제동력이 0 이하라서 정지할 수 없습니다.")
        distance_m += v_mid * dv / decel
        time_s += dv / decel
    return distance_m, time_s


# ---------------------------------------------------------------------------
# 4. 선로 조건
# ---------------------------------------------------------------------------


def altitude_profile(positions_m, grades, base_altitude_m=0.0):
    """각 위치의 표고 [m]. 구배를 시작점부터 쌓아서 구한다."""
    positions_m = np.asarray(positions_m, dtype=float)
    altitude = np.full(len(positions_m), float(base_altitude_m))
    for zone in grades:
        passed_m = np.clip(positions_m, zone["start_m"], zone["end_m"]) - zone["start_m"]
        altitude += passed_m * zone["grade_permil"] / 1000
    return altitude


def train_average(positions_m, length_m, zones, values):
    """열차 길이(선두-길이 ~ 선두) 안에서 구간 값의 평균을 구한다."""
    front = np.asarray(positions_m, dtype=float)
    rear = front - length_m
    total = np.zeros(len(front))
    for zone, value in zip(zones, values):
        overlap_m = np.minimum(front, zone["end_m"]) - np.maximum(rear, zone["start_m"])
        total += value * np.clip(overlap_m, 0, None) / length_m
    return total


def track_resistance(positions_m, train, line):
    """구배·곡선·터널 저항 [N] 을 각각 돌려준다."""
    length_m = train["length_m"]
    grade = train_average(
        positions_m, length_m, line["grades"], [z["grade_permil"] for z in line["grades"]]
    )
    curve = train_average(
        positions_m,
        length_m,
        line["curves"],
        [line["curve_k_kgf_per_t"] / z["radius_m"] for z in line["curves"]],
    )
    tunnel = train_average(
        positions_m,
        length_m,
        line["tunnels"],
        [z["resistance_kgf_per_t"] for z in line["tunnels"]],
    )
    mass_kg = train["mass_kg"]
    return (
        specific_resistance_to_force(grade, mass_kg),
        specific_resistance_to_force(curve, mass_kg),
        specific_resistance_to_force(tunnel, mass_kg),
    )


def speed_limit_profile(positions_m, train, line, control):
    """각 위치(선두 기준)의 제한속도 [m/s].

    후미가 구간을 벗어나야 제한이 풀리므로 구간 끝을 열차 길이만큼 늘린다.
    """
    positions_m = np.asarray(positions_m, dtype=float)
    top_ms = min(train["max_speed_ms"], control["target_speed_ms"])
    limit = np.full(len(positions_m), float(top_ms))
    for zone in line["speed_limits"]:
        inside = (positions_m >= zone["start_m"]) & (
            positions_m <= zone["end_m"] + train["length_m"]
        )
        limit[inside] = np.minimum(limit[inside], zone["limit_ms"])
    return limit


# ---------------------------------------------------------------------------
# 5. 주행 시뮬레이션 (최단시간 운전)
# ---------------------------------------------------------------------------


def check_inputs(train, line, control):
    """계산할 수 없는 입력이면 ValueError 를 낸다 (Java 의 IllegalArgumentException)."""
    if line["end_m"] <= line["start_m"]:
        raise ValueError("종료 위치는 시작 위치보다 커야 합니다.")
    if control["step_m"] <= 0:
        raise ValueError("위치 적분 간격은 0보다 커야 합니다.")
    if train["mass_kg"] <= 0 or train["length_m"] <= 0:
        raise ValueError("총중량과 편성 길이는 0보다 커야 합니다.")
    if not 0 < train["efficiency"] <= 1:
        raise ValueError("추진 효율은 0% 초과 100% 이하여야 합니다.")
    if control["max_accel_ms2"] <= 0 or control["max_decel_ms2"] <= 0:
        raise ValueError("최대 가속도와 최대 감속도는 0보다 커야 합니다.")
    if min(train["max_speed_ms"], control["target_speed_ms"]) <= 0:
        raise ValueError("최고속도는 0보다 커야 합니다.")
    for name in ["grades", "curves", "tunnels", "speed_limits", "dead_sections"]:
        for zone in line[name]:
            if zone["end_m"] <= zone["start_m"]:
                raise ValueError("구간의 종료 위치는 시작 위치보다 커야 합니다.")
    if any(zone["radius_m"] <= 0 for zone in line["curves"]):
        raise ValueError("곡선 반경은 0보다 커야 합니다.")
    if any(zone["limit_ms"] <= 0 for zone in line["speed_limits"]):
        raise ValueError("제한속도는 0보다 커야 합니다.")


def make_grid(train, line, step_m):
    """계산 위치 목록. 일정 간격에 역과 구간 경계를 끼워 넣는다."""
    start_m, end_m = line["start_m"], line["end_m"]
    points = list(np.arange(start_m, end_m, step_m)) + [end_m]
    for station in line["stations"]:
        points.append(station["position_m"])
    for zone in line["speed_limits"]:
        points += [zone["start_m"], zone["end_m"] + train["length_m"]]
    for zone in line["dead_sections"]:
        points += [zone["start_m"], zone["end_m"]]
    grid = np.unique(np.round(points, 3))  # 정렬 + 중복 제거
    return grid[(grid >= start_m) & (grid <= end_m)]


def speed_envelope(limit_ms, grid_m, track_N, train, control):
    """감속 지점에서 거꾸로 제동곡선을 그려 속도 상한선을 만든다."""
    inertia_kg = train["mass_kg"] * (1 + train["gamma"])
    envelope = limit_ms.copy()
    for n in range(len(grid_m) - 2, -1, -1):
        v_next = envelope[n + 1]
        if envelope[n] <= v_next:
            continue  # 감속할 필요가 없는 구간
        force_N = (
            force_from_curve(v_next, train["service_brake"])
            + running_resistance(v_next, train)
            + track_N[n]  # 주행 계산과 같은 위치의 저항을 써야 제동력 한도를 넘지 않는다
        )
        decel = min(force_N / inertia_kg, control["max_decel_ms2"])
        if decel <= 0:
            raise ValueError(
                f"{grid_m[n]:.0f} m 부근 내리막에서 상용 제동력이 부족해 감속할 수 없습니다."
            )
        v_brake = math.sqrt(v_next**2 + 2 * decel * (grid_m[n + 1] - grid_m[n]))
        envelope[n] = min(envelope[n], v_brake)
    return envelope


def simulate_run(train, line, control):
    """노선을 주행시킨 결과를 돌려준다. 종료 위치에서는 항상 정차한다.

    반환: {"completed": bool, "message": str, "data": DataFrame}
    data 의 가속도·힘은 "그 행부터 다음 행까지" 적용된 값이다.
    """
    check_inputs(train, line, control)

    grid_m = make_grid(train, line, control["step_m"])
    grade_N, curve_N, tunnel_N = track_resistance(grid_m, train, line)
    track_N = grade_N + curve_N + tunnel_N

    # 정차역 위치의 상한속도를 0 으로 만든다. {격자 번호: 정차시간}
    dwell_at = {len(grid_m) - 1: 0.0}
    for station in line["stations"]:
        if line["start_m"] < station["position_m"] < line["end_m"]:
            index = int(np.argmin(np.abs(grid_m - station["position_m"])))
            dwell_at[index] = station["dwell_s"]
    limit_ms = speed_limit_profile(grid_m, train, line, control)
    stop_limit = limit_ms.copy()
    for index in dwell_at:
        stop_limit[index] = 0.0
    envelope = speed_envelope(stop_limit, grid_m, track_N, train, control)

    in_dead = np.zeros(len(grid_m), dtype=bool)
    for zone in line["dead_sections"]:
        in_dead |= (grid_m >= zone["start_m"]) & (grid_m < zone["end_m"])

    inertia_kg = train["mass_kg"] * (1 + train["gamma"])
    time_s = 0.0
    v_ms = min(control["initial_speed_ms"], envelope[0])
    consumed_J = 0.0
    regen_J = 0.0
    completed = True
    message = "주행 완료"
    rows = []

    def add_row(n, accel_ms2=0.0, traction_N=0.0, brake_N=0.0):
        rows.append(
            {
                "time_s": time_s,
                "position_m": grid_m[n],
                "speed_ms": v_ms,
                "limit_ms": limit_ms[n],
                "accel_ms2": accel_ms2,
                "traction_N": traction_N,
                "brake_N": brake_N,
                "running_N": running_resistance(v_ms, train),
                "grade_N": grade_N[n],
                "curve_N": curve_N[n],
                "tunnel_N": tunnel_N[n],
                "consumed_J": consumed_J,
                "regen_J": regen_J,
            }
        )

    for n in range(len(grid_m) - 1):
        # 정차역: 도착 행을 남기고 정차시간만큼 시계만 돌린다
        if n > 0 and n in dwell_at and dwell_at[n] > 0:
            add_row(n)
            time_s += dwell_at[n]
            consumed_J += train["aux_power_W"] * dwell_at[n]

        ds_m = grid_m[n + 1] - grid_m[n]
        resistance_N = running_resistance(v_ms, train) + track_N[n]
        available_N = 0.0 if in_dead[n] else traction_effort(v_ms, train)
        accel = min((available_N - resistance_N) / inertia_kg, control["max_accel_ms2"])
        v_squared = v_ms**2 + 2 * accel * ds_m

        if v_squared <= 0 and envelope[n + 1] > 0:
            completed = False
            message = f"등판 불가: {grid_m[n]:,.0f} m 지점에서 열차가 멈췄습니다."
            break

        v_next = min(math.sqrt(max(v_squared, 0.0)), envelope[n + 1])
        if v_ms + v_next <= 0:
            raise ValueError("정차역 간격이 위치 적분 간격보다 좁습니다.")
        accel = (v_next**2 - v_ms**2) / (2 * ds_m)

        # 실제로 필요한 힘: + 면 견인, - 면 제동
        needed_N = inertia_kg * accel + resistance_N
        if abs(needed_N) < 1e-3:
            needed_N = 0.0  # 타행 중 부동소수점 오차로 생기는 아주 작은 값 제거
        traction_N = max(needed_N, 0.0)
        brake_N = max(-needed_N, 0.0)
        add_row(n, accel, traction_N, brake_N)

        dt_s = 2 * ds_m / (v_ms + v_next)
        v_mean = ds_m / dt_s
        consumed_J += traction_N * ds_m / train["efficiency"] + train["aux_power_W"] * dt_s
        if train["regen_on"] and not in_dead[n] and v_mean > train["regen_cutoff_ms"]:
            electric_N = min(brake_N, train["regen_max_N"], train["regen_max_W"] / v_mean)
            regen_J += electric_N * ds_m * train["efficiency"]
        time_s += dt_s
        v_ms = v_next

    if completed:
        add_row(len(grid_m) - 1)
    else:
        v_ms = 0.0 if v_ms < 1e-9 else v_ms
        add_row(n)

    data = pd.DataFrame(rows)
    data["net_J"] = data["consumed_J"] - data["regen_J"]
    return {"completed": completed, "message": message, "data": data}


def summarize_run(data):
    """주행 결과 요약. 평균속도는 정차시간 제외, 표정속도는 정차시간 포함."""
    total_s = data["time_s"].iloc[-1]
    distance_m = data["position_m"].iloc[-1] - data["position_m"].iloc[0]
    # 위치가 그대로인데 시간만 흐른 구간 = 정차
    dwell_s = data["time_s"].diff()[data["position_m"].diff() == 0].sum()
    moving_s = total_s - dwell_s
    return {
        "total_s": total_s,
        "dwell_s": dwell_s,
        "distance_m": distance_m,
        "max_speed_ms": data["speed_ms"].max(),
        "average_speed_ms": distance_m / moving_s if moving_s > 0 else 0.0,
        "scheduled_speed_ms": distance_m / total_s if total_s > 0 else 0.0,
        "consumed_J": data["consumed_J"].iloc[-1],
        "regen_J": data["regen_J"].iloc[-1],
        "net_J": data["net_J"].iloc[-1],
    }


def summarize_sections(data, stop_positions_m):
    """정차역 사이 구간별 요약. 끝까지 주행한 결과에만 쓴다.

    - 시간과 속도는 정차시간을 제외한다 (도착 - 앞 역 출발).
    - 정차 중에 쓴 보조전력은 다음 구간에 넣는다. 그래야 구간 합계가 전체와 같다.
    """
    arrivals = []
    departures = []
    for position_m in stop_positions_m:
        # 격자를 1 mm 로 반올림하므로 정확히 같은지 대신 1 cm 이내인지 본다
        at_stop = data[(data["position_m"] - position_m).abs() < 0.01]
        arrivals.append(at_stop.iloc[0])  # 정차역은 도착 행, 출발 행 두 개가 있다
        departures.append(at_stop.iloc[-1])

    sections = []
    for n in range(len(stop_positions_m) - 1):
        distance_m = arrivals[n + 1]["position_m"] - departures[n]["position_m"]
        time_s = arrivals[n + 1]["time_s"] - departures[n]["time_s"]
        sections.append(
            {
                "distance_m": distance_m,
                "time_s": time_s,
                "speed_ms": distance_m / time_s,
                "consumed_J": arrivals[n + 1]["consumed_J"] - arrivals[n]["consumed_J"],
                "regen_J": arrivals[n + 1]["regen_J"] - arrivals[n]["regen_J"],
            }
        )
    return sections
