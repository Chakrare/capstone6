from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from examples.seed_demo_alerts import (
	DEMO_ALERT_MESSAGES,
	cleanup_demo_alerts,
	seed_demo_alerts,
)


def test_seed_is_idempotent_and_cleanup_removes_only_demo_alerts(database_session: Session) -> None:
	device = DeviceRow(
		device_id="RTR-103",
		name="Core router",
		device_type="router",
		ip_address="192.168.1.103",
		status="online",
	)
	ordinary_alert = AlertRow(
		device_id="RTR-103",
		message="Keep this existing alert",
		timestamp=datetime(2026, 12, 2, tzinfo=timezone.utc),
	)
	database_session.add_all([device, ordinary_alert])
	database_session.flush()
	device_before = (device.name, device.device_type, device.ip_address, device.status)

	device_id, first_added = seed_demo_alerts(database_session)
	_, second_added = seed_demo_alerts(database_session)
	database_session.flush()

	assert device_id == "RTR-103"
	assert first_added == 4
	assert second_added == 0
	assert (device.name, device.device_type, device.ip_address, device.status) == device_before
	demo_alerts = database_session.scalars(
		select(AlertRow).where(AlertRow.message.in_(DEMO_ALERT_MESSAGES)).order_by(AlertRow.id)
	).all()
	assert len(demo_alerts) == 4
	assert {alert.device_id for alert in demo_alerts} == {"RTR-103"}

	analytics = SQLAlchemyDeviceRepository(database_session).get_analytics()
	assert [(row.device_id, row.alert_count) for row in analytics.repeated_alert_devices] == [
		("RTR-103", 5),
	]
	assert analytics.total_alerts == 5
	assert analytics.latest_alerts[0].message == DEMO_ALERT_MESSAGES[-1]

	assert cleanup_demo_alerts(database_session) == 4
	assert cleanup_demo_alerts(database_session) == 0
	assert database_session.scalars(select(AlertRow)).all() == [ordinary_alert]
	assert database_session.get(DeviceRow, "RTR-103") is device


def test_seed_adds_one_marked_device_only_when_database_has_none(database_session: Session) -> None:
	device_id, added = seed_demo_alerts(database_session)
	database_session.flush()

	assert device_id == "RTR-103"
	assert added == 4
	device_rows = database_session.scalars(select(DeviceRow)).all()
	assert len(device_rows) == 1
	assert device_rows[0].name == "DEMO analytics router"
	assert device_rows[0].status == "offline"
	assert cleanup_demo_alerts(database_session) == 4
	assert database_session.get(DeviceRow, "RTR-103") is not None