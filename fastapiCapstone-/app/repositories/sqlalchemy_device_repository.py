from datetime import timezone
from ipaddress import IPv4Address

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.models import (
	AlertResponse,
	DeviceAlertCount,
	DeviceAnalytics,
	DeviceResponse,
	DeviceStatus,
	DeviceStatusCount,
	DeviceType,
	DeviceTypeCount,
	StatusUpdate,
)


class SQLAlchemyDeviceRepository:
	def __init__(self, session: Session) -> None:
		self._session = session

	def add_device(self, device: DeviceResponse) -> DeviceResponse:
		row = DeviceRow(
			device_id=device.device_id,
			name=device.name,
			device_type=device.device_type,
			ip_address=str(device.ip_address),
			status=device.status,
		)
		self._session.add(row)
		return self._to_device_response(row)

	def list_devices(
		self,
		*,
		search: str | None = None,
		status: DeviceStatus | None = None,
		device_type: DeviceType | None = None,
	) -> list[DeviceResponse]:
		statement = select(DeviceRow)
		search_term = search.strip() if search is not None else ""
		if search_term:
			literal_term = search_term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
			pattern = f"%{literal_term}%"
			statement = statement.where(
				or_(
					DeviceRow.device_id.ilike(pattern, escape="\\"),
					DeviceRow.name.ilike(pattern, escape="\\"),
					DeviceRow.ip_address.ilike(pattern, escape="\\"),
				)
			)
		if status is not None:
			statement = statement.where(DeviceRow.status == status)
		if device_type is not None:
			statement = statement.where(DeviceRow.device_type == device_type)

		rows = self._session.scalars(statement.order_by(DeviceRow.device_id.asc())).all()
		return [self._to_device_response(row) for row in rows]

	def get_device(self, device_id: str) -> DeviceResponse | None:
		row = self._session.scalar(
			select(DeviceRow).where(DeviceRow.device_id == device_id)
		)
		return self._to_device_response(row) if row is not None else None

	def update_status(
		self, device_id: str, status: DeviceStatus | StatusUpdate
	) -> DeviceResponse | None:
		row = self._session.scalar(
			select(DeviceRow).where(DeviceRow.device_id == device_id)
		)
		if row is None:
			return None

		status_value = (
			status.status
			if isinstance(status, StatusUpdate)
			else StatusUpdate(status=status).status
		)
		row.status = status_value
		return self._to_device_response(row)

	def save_alert(self, alert: AlertResponse) -> AlertResponse:
		row = AlertRow(
			device_id=alert.device_id,
			message=alert.message,
			timestamp=alert.timestamp,
		)
		self._session.add(row)
		return self._to_alert_response(row)

	def list_alerts(self) -> list[AlertResponse]:
		rows = self._session.scalars(select(AlertRow)).all()
		return [self._to_alert_response(row) for row in rows]

	def get_analytics(self) -> DeviceAnalytics:
		totals = self._session.execute(
			select(
				func.count(DeviceRow.device_id),
				func.coalesce(
					func.sum(case((DeviceRow.status == "online", 1), else_=0)), 0
				),
				func.coalesce(
					func.sum(case((DeviceRow.status == "offline", 1), else_=0)), 0
				),
			)
		).one()
		device_type_counts = self._session.execute(
			select(DeviceRow.device_type, func.count(DeviceRow.device_id))
			.group_by(DeviceRow.device_type)
			.order_by(DeviceRow.device_type.asc())
		).all()
		status_counts = self._session.execute(
			select(DeviceRow.status, func.count(DeviceRow.device_id))
			.group_by(DeviceRow.status)
			.order_by(DeviceRow.status.asc())
		).all()

		valid_status = or_(DeviceRow.status == "online", DeviceRow.status == "offline")
		alert_join = and_(AlertRow.device_id == DeviceRow.device_id, valid_status)
		alerts_per_device_rows = self._session.execute(
			select(DeviceRow.device_id, func.count(AlertRow.id).label("alert_count"))
			.outerjoin(AlertRow, alert_join)
			.group_by(DeviceRow.device_id)
			.order_by(func.count(AlertRow.id).desc(), DeviceRow.device_id.asc())
		).all()
		repeated_alert_rows = self._session.execute(
			select(DeviceRow.device_id, func.count(AlertRow.id).label("alert_count"))
			.join(AlertRow, alert_join)
			.group_by(DeviceRow.device_id)
			.having(func.count(AlertRow.id) > 1)
			.order_by(func.count(AlertRow.id).desc(), DeviceRow.device_id.asc())
		).all()

		latest_alerts_subquery = (
			select(
				AlertRow.id.label("alert_id"),
				func.row_number()
				.over(
					partition_by=AlertRow.device_id,
					order_by=(AlertRow.timestamp.desc(), AlertRow.id.desc()),
				)
				.label("alert_rank"),
			)
			.subquery()
		)
		latest_alert_rows = self._session.scalars(
			select(AlertRow)
			.join(latest_alerts_subquery, AlertRow.id == latest_alerts_subquery.c.alert_id)
			.where(latest_alerts_subquery.c.alert_rank == 1)
			.order_by(AlertRow.timestamp.desc(), AlertRow.id.desc())
		).all()

		return DeviceAnalytics(
			total_devices=totals[0],
			online_devices=totals[1],
			offline_devices=totals[2],
			device_type_counts=[
				DeviceTypeCount(device_type=row[0], count=row[1])
				for row in device_type_counts
			],
			status_counts=[DeviceStatusCount(status=row[0], count=row[1]) for row in status_counts],
			total_alerts=self._session.scalar(select(func.count(AlertRow.id))) or 0,
			alerts_per_device=[
				DeviceAlertCount(device_id=row.device_id, alert_count=row.alert_count)
				for row in alerts_per_device_rows
			],
			repeated_alert_devices=[
				DeviceAlertCount(device_id=row.device_id, alert_count=row.alert_count)
				for row in repeated_alert_rows
			],
			latest_alerts=[self._to_alert_response(row) for row in latest_alert_rows],
		)

	@staticmethod
	def _to_device_response(row: DeviceRow) -> DeviceResponse:
		return DeviceResponse(
			device_id=row.device_id,
			name=row.name,
			device_type=row.device_type,
			ip_address=IPv4Address(row.ip_address),
			status=row.status,
		)

	@staticmethod
	def _to_alert_response(row: AlertRow) -> AlertResponse:
		timestamp = row.timestamp
		if timestamp.tzinfo is None:
			timestamp = timestamp.replace(tzinfo=timezone.utc)
		return AlertResponse(
			device_id=row.device_id,
			message=row.message,
			timestamp=timestamp,
		)