from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository


def add_device(
	session: Session,
	device_id: str,
	device_type: str = "router",
	status: str = "online",
) -> None:
	session.add(
		DeviceRow(
			device_id=device_id,
			name=f"{device_id} device",
			device_type=device_type,
			ip_address="192.168.1.10",
			status=status,
		)
	)


def add_alert(session: Session, device_id: str, message: str, timestamp: datetime) -> None:
	session.add(AlertRow(device_id=device_id, message=message, timestamp=timestamp))


def test_analytics_groups_totals_and_keeps_devices_without_alerts(database_session: Session) -> None:
	add_device(database_session, "router-01", "router", "online")
	add_device(database_session, "switch-01", "switch", "offline")
	add_device(database_session, "server-01", "server", "online")
	base_time = datetime(2026, 12, 1, tzinfo=timezone.utc)
	add_alert(database_session, "router-01", "First alert", base_time)
	add_alert(database_session, "router-01", "Second alert", base_time + timedelta(minutes=1))
	add_alert(database_session, "switch-01", "Switch alert", base_time + timedelta(minutes=2))
	database_session.flush()

	analytics = SQLAlchemyDeviceRepository(database_session).get_analytics()

	assert analytics.total_devices == 3
	assert analytics.online_devices == 2
	assert analytics.offline_devices == 1
	assert [(row.device_type, row.count) for row in analytics.device_type_counts] == [
		("router", 1), ("server", 1), ("switch", 1),
	]
	assert [(row.status, row.count) for row in analytics.status_counts] == [
		("offline", 1), ("online", 2),
	]
	assert analytics.total_alerts == 3
	assert [(row.device_id, row.alert_count) for row in analytics.alerts_per_device] == [
		("router-01", 2), ("switch-01", 1), ("server-01", 0),
	]


def test_analytics_uses_inner_join_and_having_for_repeated_alerts(database_session: Session) -> None:
	add_device(database_session, "router-01")
	add_device(database_session, "router-02")
	base_time = datetime(2026, 12, 1, tzinfo=timezone.utc)
	add_alert(database_session, "router-01", "First alert", base_time)
	add_alert(database_session, "router-01", "Second alert", base_time + timedelta(minutes=1))
	add_alert(database_session, "router-02", "Single alert", base_time + timedelta(minutes=2))
	database_session.flush()

	analytics = SQLAlchemyDeviceRepository(database_session).get_analytics()

	assert [(row.device_id, row.alert_count) for row in analytics.repeated_alert_devices] == [
		("router-01", 2),
	]


def test_analytics_returns_latest_alert_per_device_in_descending_order(
	database_session: Session,
) -> None:
	add_device(database_session, "router-01")
	add_device(database_session, "switch-01", "switch", "offline")
	base_time = datetime(2026, 12, 1, tzinfo=timezone.utc)
	add_alert(database_session, "router-01", "Old router alert", base_time)
	add_alert(database_session, "router-01", "Latest router alert", base_time + timedelta(minutes=2))
	add_alert(database_session, "switch-01", "Latest switch alert", base_time + timedelta(minutes=1))
	database_session.flush()

	analytics = SQLAlchemyDeviceRepository(database_session).get_analytics()

	assert [(alert.device_id, alert.message) for alert in analytics.latest_alerts] == [
		("router-01", "Latest router alert"),
		("switch-01", "Latest switch alert"),
	]
	assert all(alert.timestamp.utcoffset() == timedelta(0) for alert in analytics.latest_alerts)


def test_analytics_is_zeroed_for_an_empty_database(database_session: Session) -> None:
	analytics = SQLAlchemyDeviceRepository(database_session).get_analytics()

	assert analytics.model_dump() == {
		"total_devices": 0,
		"online_devices": 0,
		"offline_devices": 0,
		"device_type_counts": [],
		"status_counts": [],
		"total_alerts": 0,
		"alerts_per_device": [],
		"repeated_alert_devices": [],
		"latest_alerts": [],
	}