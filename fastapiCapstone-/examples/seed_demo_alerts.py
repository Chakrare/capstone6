import argparse
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import AlertRow, DeviceRow


DEMO_DEVICE_ID = "RTR-103"
DEMO_ALERT_MESSAGES = (
	"DEMO: Hands-on 7 analytics v1 | alert-01 | Link health check failed",
	"DEMO: Hands-on 7 analytics v1 | alert-02 | Gateway became unreachable",
	"DEMO: Hands-on 7 analytics v1 | alert-03 | Packet loss threshold exceeded",
	"DEMO: Hands-on 7 analytics v1 | alert-04 | Connectivity check still failing",
)
DEMO_ALERT_START = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)


def seed_demo_alerts(session: Session) -> tuple[str, int]:
	"""Insert four marked alerts once, targeting an existing device when possible."""
	existing_alerts = session.scalars(
		select(AlertRow)
		.where(AlertRow.message.in_(DEMO_ALERT_MESSAGES))
		.order_by(AlertRow.id.asc())
	).all()
	if existing_alerts:
		device_id = existing_alerts[0].device_id
		if session.get(DeviceRow, device_id) is None:
			raise RuntimeError(f"Demo alert device {device_id!r} no longer exists")
	else:
		device = session.get(DeviceRow, DEMO_DEVICE_ID)
		if device is None:
			device = session.scalar(select(DeviceRow).order_by(DeviceRow.device_id.asc()).limit(1))
		if device is None:
			device = DeviceRow(
				device_id=DEMO_DEVICE_ID,
				name="DEMO analytics router",
				device_type="router",
				ip_address="192.0.2.103",
				status="offline",
			)
			session.add(device)
			session.flush()
		device_id = device.device_id

	existing_messages = {alert.message for alert in existing_alerts}
	for index, message in enumerate(DEMO_ALERT_MESSAGES):
		if message not in existing_messages:
			session.add(
				AlertRow(
					device_id=device_id,
					message=message,
					timestamp=DEMO_ALERT_START + timedelta(minutes=15 * index),
				)
			)
	session.flush()
	return device_id, len(DEMO_ALERT_MESSAGES) - len(existing_messages)


def cleanup_demo_alerts(session: Session) -> int:
	"""Delete only alerts inserted by this demo; intentionally retain devices."""
	result = session.execute(
		delete(AlertRow)
		.where(AlertRow.message.in_(DEMO_ALERT_MESSAGES))
		.execution_options(synchronize_session=False)
	)
	return result.rowcount or 0


def main() -> None:
	parser = argparse.ArgumentParser(description="Seed or remove marked Hands-on 7 demo alerts.")
	parser.add_argument(
		"--cleanup",
		action="store_true",
		help="remove only the four exact demo alert messages; retain all devices",
	)
	arguments = parser.parse_args()

	with SessionLocal() as session:
		try:
			if arguments.cleanup:
				removed = cleanup_demo_alerts(session)
				session.commit()
				print(f"Removed {removed} marked demo alerts.")
			else:
				device_id, added = seed_demo_alerts(session)
				session.commit()
				print(f"Added {added} marked demo alerts for {device_id}.")
		except Exception:
			session.rollback()
			raise


if __name__ == "__main__":
	main()