"""app.py 화면 테스트. 브라우저 없이 모든 페이지가 오류 없이 열리는지 확인한다."""

import json

import pytest
from streamlit.testing.v1 import AppTest

import app
import engine
import sample_data

ALL_PAGES = [(menu, i) for menu, items in app.MENU.items() for i in range(len(items))]


def open_page(menu, index):
    script = f"import app\napp.init_state()\napp.MENU[{menu!r}][{index}][1]()"
    return AppTest.from_string(script, default_timeout=60).run()


def test_main_runs():
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not at.exception
    assert not at.error
    assert "result" not in at.session_state  # 버튼을 누르기 전에는 계산하지 않는다

    at.button[0].click().run()
    assert not at.exception
    assert not at.error
    assert at.session_state["result"]["completed"]


def test_summary_table():
    project = sample_data.make_sample_project()
    project["stations"][1]["name"] = "<b>역"
    data = engine.simulate_run(
        app.make_train_input(project), app.make_line_input(project), app.make_control_input(project)
    )["data"]
    text = app.make_summary_html(project, data)
    assert "서울역 - &lt;b&gt;역" in text  # 역명에 든 태그는 글자로만 보여야 한다
    assert "&lt;b&gt;역 - 둔촌역" in text
    assert "60.00" in text


def test_passing_station_is_not_a_stop():
    project = sample_data.make_sample_project()
    project["stations"][1]["stop"] = False
    assert app.get_stops(project) == [("서울역", 0.0), ("둔촌역", 60000.0)]


@pytest.mark.parametrize("menu, index", ALL_PAGES)
def test_page_opens(menu, index):
    at = open_page(menu, index)
    assert not at.exception
    assert not at.error


def test_opening_edit_page_does_not_change_project():
    for index in range(len(app.MENU["Edit"])):
        at = open_page("Edit", index)
        assert at.session_state["project"] == sample_data.make_sample_project()


def test_edit_is_saved_to_project():
    at = open_page("Edit", 1)
    at.number_input(key="form_train_applied_mass_t").set_value(500.0).run()
    assert at.session_state["project"]["train"]["applied_mass_t"] == 500.0


def test_units_are_converted_to_si():
    project = sample_data.make_sample_project()
    project["train"]["davis_unit"] = "km/h"
    train = app.make_train_input(project)
    assert train["mass_kg"] == 400_000
    assert train["max_speed_ms"] == pytest.approx(300 / 3.6)
    # 속도 10 m/s = 36 km/h : A + B·36 + C·36²
    assert engine.running_resistance(10, train) == pytest.approx(4000 + 60 * 36 + 6 * 36**2)


def test_save_and_open_round_trip():
    project = sample_data.make_sample_project()
    project["train"]["length_m"] = 123.0
    project["curves"] = []
    assert app.merge_project(json.loads(json.dumps(project))) == project


def test_open_rejects_other_json():
    with pytest.raises(ValueError):
        app.merge_project({"hello": 1})
