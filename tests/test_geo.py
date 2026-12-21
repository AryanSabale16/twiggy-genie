import pytest

from app.services.geo import eta_minutes, haversine_km


def test_same_point_is_zero_distance():
    assert haversine_km(18.5, 73.8, 18.5, 73.8) == 0


def test_one_degree_of_longitude_at_equator():
    assert haversine_km(0, 0, 0, 1) == pytest.approx(111.19, abs=0.5)


def test_distance_is_symmetric():
    a = haversine_km(18.5, 73.8, 19.0, 72.8)
    b = haversine_km(19.0, 72.8, 18.5, 73.8)
    assert a == pytest.approx(b)


def test_eta_adds_prep_and_travel():
    assert eta_minutes(20, 5) == 35
    assert eta_minutes(20, 0) == 20


def test_eta_rounds_travel_up():
    assert eta_minutes(10, 1.1) == 14