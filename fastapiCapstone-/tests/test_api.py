import io
import json
import logging
import uuid
from collections.abc import Iterator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.main as app_main
from app.db.database import get_session
from app.db.models import AlertRow, DeviceRow
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository


@pytest.fixture
def log_output() -> io.StringIO:
	return io.StringIO()


@pytest.fixture
def client(database_engine, database_session_factory, monkeypatch, log_output) -> Iterator[TestClient]:
	app = app_main.app
	previous_overrides = app.dependency_overrides.copy()
	app_logger = logging.getLogger("app")
	monkeypatch.setattr(app_main, "engine", database_engine)
	monkeypatch.setattr(app_logger, "handlers", [logging.StreamHandler(log_output)])
	monkeypatch.setattr(app_logger, "level", app_logger.level)
	monkeypatch.setattr(app_logger, "propagate", app_logger.propagate)

	def override_get_session() -> Iterator[Session]:
		session = database_session_factory()
		try:
			yield session
			session.commit()
		except Exception:
			session.rollback()
			raise
		finally:
			session.close()

	app.dependency_overrides[get_session] = override_get_session
	try:
		with TestClient(app) as test_client:
			yield test_client
	finally:
		app.dependency_overrides.clear()
		app.dependency_overrides.update(previous_overrides)
		for handler in app_logger.handlers:
			handler.close()


@pytest.mark.parametrize("incoming_id", [None, "client-123_ID", "invalid.id", "a" * 65])
def test_request_ids_and_rendered_json(client: TestClient, log_output, incoming_id) -> None:
	headers = {} if incoming_id is None else {"X-Request-ID": incoming_id}
	response = client.get("/health?token=DEMO-DO-NOT-USE", headers=headers)

	assert response.status_code == 200
	assert response.json() == {"status": "ok"}
	request_id = response.headers["X-Request-ID"]
	if incoming_id == "client-123_ID":
		assert request_id == incoming_id
	else:
		generated = uuid.UUID(hex=request_id)
		assert generated.version == 4
		assert generated.hex == request_id
		assert request_id != incoming_id

	output = log_output.getvalue()
	events = [json.loads(line) for line in output.splitlines()]
	assert len(events) == 1
	event = events[0]
	assert event["event"] == "request_completed"
	assert event["level"] == "info"
	assert datetime.fromisoformat(event["timestamp"]).utcoffset().total_seconds() == 0
	assert event["request_id"] == request_id
	assert event["path"] == "/health"
	assert "DEMO-DO-NOT-USE" not in output


def test_registration_status_and_alert_persist_in_sqlite(
	client: TestClient, database_session_factory: sessionmaker[Session], log_output
) -> None:
	device = {
		"device_id": "router-01", "name": "Main router", "device_type": "router",
		"ip_address": "192.168.1.10", "status": "online",
	}
	registered = client.post(
		"/devices",
		json=device,
		headers={"Origin": "http://localhost:5173", "X-Request-ID": "register-1"},
	)
	assert registered.status_code == 201
	assert registered.json() == device
	assert registered.headers["X-Request-ID"] == "register-1"
	assert registered.headers["access-control-allow-origin"] == "http://localhost:5173"
	assert registered.headers["access-control-expose-headers"] == "X-Request-ID"

	updated = client.patch(
		"/devices/router-01/status", json={"status": "offline"},
		headers={"X-Request-ID": "status-1"},
	)
	assert updated.status_code == 200
	assert updated.json() == {**device, "status": "offline"}
	assert client.patch("/devices/router-01/status", json={"status": "offline"}).status_code == 200

	response = client.get("/alerts")
	assert response.status_code == 200
	alerts = response.json()
	assert len(alerts) == 1
	assert set(alerts[0]) == {"device_id", "message", "timestamp"}
	assert alerts[0]["device_id"] == "router-01"
	with database_session_factory() as session:
		persisted_alerts = session.scalars(select(AlertRow)).all()
		assert len(persisted_alerts) == 1
		assert persisted_alerts[0].device_id == "router-01"
		assert session.get(DeviceRow, "router-01").status == "offline"

	events = [json.loads(line) for line in log_output.getvalue().splitlines()]
	assert [(event["event"], event["request_id"]) for event in events if event["event"] != "request_completed"] == [
		("device_registration_requested", "register-1"),
		("device_registered", "register-1"),
		("device_status_changed", "status-1"),
		("offline_alert_created", "status-1"),
	]


def test_analytics_endpoint_is_read_only_and_preserves_request_id(
	client: TestClient, database_session_factory: sessionmaker[Session]
) -> None:
	device = {
		"device_id": "router-analytics",
		"name": "Analytics router",
		"device_type": "router",
		"ip_address": "192.168.1.20",
		"status": "online",
	}
	assert client.post("/devices", json=device).status_code == 201
	assert client.patch("/devices/router-analytics/status", json={"status": "offline"}).status_code == 200
	with database_session_factory() as session:
		devices_before = [
			(row.device_id, row.name, row.device_type, row.ip_address, row.status)
			for row in session.scalars(select(DeviceRow)).all()
		]
		alerts_before = [
			(row.id, row.device_id, row.message, row.timestamp)
			for row in session.scalars(select(AlertRow)).all()
		]

	response = client.get("/analytics/devices", headers={"X-Request-ID": "analytics-1"})

	assert response.status_code == 200
	assert response.headers["X-Request-ID"] == "analytics-1"
	analytics = response.json()
	assert analytics == {
		"total_devices": 1,
		"online_devices": 0,
		"offline_devices": 1,
		"device_type_counts": [{"device_type": "router", "count": 1}],
		"status_counts": [{"status": "offline", "count": 1}],
		"total_alerts": 1,
		"alerts_per_device": [{"device_id": "router-analytics", "alert_count": 1}],
		"repeated_alert_devices": [],
		"latest_alerts": [
			{
				"device_id": "router-analytics",
				"message": "Device router-analytics went offline.",
				"timestamp": analytics["latest_alerts"][0]["timestamp"],
			}
		],
	}
	assert (
		datetime.fromisoformat(analytics["latest_alerts"][0]["timestamp"].replace("Z", "+00:00"))
		.replace(tzinfo=None)
		== alerts_before[0][3]
	)
	with database_session_factory() as session:
		assert [
			(row.device_id, row.name, row.device_type, row.ip_address, row.status)
			for row in session.scalars(select(DeviceRow)).all()
		] == devices_before
		assert [
			(row.id, row.device_id, row.message, row.timestamp)
			for row in session.scalars(select(AlertRow)).all()
		] == alerts_before


def test_domain_errors_preserve_responses(client: TestClient) -> None:
	device = {
		"device_id": "router-01", "name": "Main router", "device_type": "router",
		"ip_address": "192.168.1.10", "status": "online",
	}
	assert client.post("/devices", json=device).status_code == 201
	duplicate = client.post("/devices", json=device)
	assert duplicate.status_code == 409
	assert duplicate.json() == {"detail": "Device 'router-01' already exists"}
	missing = client.get("/devices/missing")
	assert missing.status_code == 404
	assert missing.json() == {"detail": "Device 'missing' was not found"}


def test_list_devices_searches_and_filters_without_changing_list_response(client: TestClient) -> None:
	devices = [
		{
			"device_id": "router-02", "name": "Main router", "device_type": "router",
			"ip_address": "10.0.0.2", "status": "online",
		},
		{
			"device_id": "switch-01", "name": "Core switch", "device_type": "switch",
			"ip_address": "10.0.0.3", "status": "offline",
		},
		{
			"device_id": "server-01", "name": "Print host", "device_type": "server",
			"ip_address": "10.0.0.4", "status": "online",
		},
		{
			"device_id": "router-01", "name": "Backup router", "device_type": "router",
			"ip_address": "10.0.0.5", "status": "offline",
		},
	]
	for device in devices:
		assert client.post("/devices", json=device).status_code == 201

	all_devices = client.get("/devices")
	assert all_devices.status_code == 200
	assert isinstance(all_devices.json(), list)
	assert [device["device_id"] for device in all_devices.json()] == [
		"router-01", "router-02", "server-01", "switch-01",
	]
	assert [device["device_id"] for device in client.get("/devices?search=BACKUP").json()] == [
		"router-01",
	]
	assert [device["device_id"] for device in client.get("/devices?search=server-01").json()] == [
		"server-01",
	]
	assert [device["device_id"] for device in client.get("/devices?search=10.0.0.4").json()] == [
		"server-01",
	]
	assert [device["device_id"] for device in client.get("/devices?status=online").json()] == [
		"router-02", "server-01",
	]
	assert [device["device_id"] for device in client.get("/devices?status=offline").json()] == [
		"router-01", "switch-01",
	]
	for device_type, expected in (
		("router", ["router-01", "router-02"]),
		("switch", ["switch-01"]),
		("server", ["server-01"]),
	):
		response = client.get("/devices", params={"device_type": device_type})
		assert [device["device_id"] for device in response.json()] == expected

	combined = client.get(
		"/devices",
		params={"search": "router", "status": "offline", "device_type": "router"},
	)
	assert [device["device_id"] for device in combined.json()] == ["router-01"]
	assert client.get("/devices?search=not-found").json() == []
	assert client.get("/devices?status=unknown").status_code == 422
	assert client.get("/devices?device_type=firewall").status_code == 422


@pytest.mark.parametrize(
	("field", "value"),
	[("name", "   "), ("device_type", "firewall"), ("ip_address", "2001:db8::1")],
)
def test_registration_rejects_invalid_fields(client: TestClient, field: str, value: str) -> None:
	device = {
		"device_id": "router-01",
		"name": "Main router",
		"device_type": "router",
		"ip_address": "192.168.1.10",
	}
	device[field] = value

	response = client.post("/devices", json=device)

	assert response.status_code == 422
	assert response.json()["detail"]
	assert client.get("/devices").json() == []


def test_registration_cors_preflight(client: TestClient) -> None:
	response = client.options(
		"/devices",
		headers={
			"Origin": "http://localhost:5173",
			"Access-Control-Request-Method": "POST",
			"Access-Control-Request-Headers": "content-type,x-request-id",
		},
	)

	assert response.status_code == 200
	assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
	assert "POST" in response.headers["access-control-allow-methods"]
	assert response.headers["X-Request-ID"]


def test_failed_request_rolls_back_sqlite_session(
	client: TestClient, database_session_factory: sessionmaker[Session], monkeypatch
) -> None:
	original_add = SQLAlchemyDeviceRepository.add_device

	def fail_after_flush(repository, device):
		original_add(repository, device)
		repository._session.flush()
		raise RuntimeError("simulated failure")

	monkeypatch.setattr(SQLAlchemyDeviceRepository, "add_device", fail_after_flush)
	with pytest.raises(RuntimeError, match="simulated failure"):
		client.post("/devices", json={
			"device_id": "rollback-01", "name": "Test router", "device_type": "router",
			"ip_address": "192.168.1.10", "status": "online",
		})
	with database_session_factory() as session:
		assert session.get(DeviceRow, "rollback-01") is None