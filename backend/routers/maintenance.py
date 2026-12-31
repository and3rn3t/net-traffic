"""Maintenance, search, and data export endpoints."""

import csv
import logging
from datetime import datetime
from io import StringIO

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

import state
from models.auth import User
from utils.auth_dependencies import get_current_active_user, require_operator_or_admin
from utils.constants import ErrorMessages
from utils.error_handler import handle_endpoint_error_call
from utils.validators import LimitQuery, validate_string_param, validate_time_range

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["maintenance"])

VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


@router.post("/maintenance/log-level")
async def set_log_level(
    level: str = Query(..., pattern="^(?i)(debug|info|warning|error|critical)$"),
    current_user: User = Depends(get_current_active_user),
):
    """Change the root log level at runtime, without a service restart.

    Useful for turning on DEBUG mid-incident and reverting once done.
    """
    level = level.upper()
    if level not in VALID_LOG_LEVELS:
        raise HTTPException(
            status_code=400, detail=f"level must be one of {sorted(VALID_LOG_LEVELS)}"
        )
    previous_level = logging.getLevelName(logging.getLogger().getEffectiveLevel())
    logging.getLogger().setLevel(level)
    # WARNING (not DEBUG/INFO) so the change is visible regardless of the new level.
    logging.getLogger(__name__).warning(
        f"Log level changed: {previous_level} -> {level} (by {current_user.username})"
    )
    return {"previous_level": previous_level, "level": level}


@router.post("/maintenance/cleanup", dependencies=[Depends(require_operator_or_admin)])
async def trigger_cleanup(days: int | None = Query(None, ge=1, le=365)):
    """Manually trigger data cleanup (operator or admin)."""
    if not state.storage:
        raise HTTPException(status_code=503, detail="Storage service not initialized")
    from utils.config import config

    retention_days = days or config.data_retention_days
    if retention_days < 1 or retention_days > 365:
        raise HTTPException(status_code=400, detail="retention_days must be between 1 and 365")
    result = await handle_endpoint_error_call(
        lambda: state.storage.cleanup_old_data(days=retention_days), "Failed to cleanup old data"
    )
    return {"status": "success", "retention_days": retention_days, **result}


@router.get("/maintenance/stats")
async def get_database_stats():
    """Get database statistics."""
    if not state.storage:
        raise HTTPException(status_code=503, detail="Storage service not initialized")
    return await state.storage.get_database_stats()


@router.get("/search")
async def search(
    q: str = Query(..., min_length=1, max_length=200),
    type: str = Query("all", pattern="^(all|devices|flows|threats)$"),
    limit: int = LimitQuery(50, 200),
):
    """Search across devices, flows, and threats."""
    if not state.storage:
        raise HTTPException(status_code=503, detail=ErrorMessages.STORAGE_NOT_INIT)
    q = validate_string_param(q, "query", min_length=1, max_length=200)
    results: dict = {"query": q, "type": type, "devices": [], "flows": [], "threats": []}
    if type in ["all", "devices"]:
        results["devices"] = await state.storage.search_devices(q, limit)
    if type in ["all", "flows"]:
        results["flows"] = await state.storage.search_flows(q, limit)
    if type in ["all", "threats"]:
        results["threats"] = await handle_endpoint_error_call(
            lambda: state.storage.search_threats(q, limit, active_only=False),
            "Failed to search threats",
        )
    return results


@router.get("/export/flows")
async def export_flows(
    format: str = Query("json", pattern="^(json|csv)$"),
    start_time: int | None = Query(None, ge=0),
    end_time: int | None = Query(None, ge=0),
    device_id: str | None = Query(None, min_length=1, max_length=100),
):
    """Export flows as JSON or CSV."""
    if not state.storage:
        raise HTTPException(status_code=503, detail=ErrorMessages.STORAGE_NOT_INIT)
    start_time, end_time = validate_time_range(start_time, end_time)
    flows = await state.storage.get_flows(
        limit=10000, start_time=start_time, end_time=end_time, device_id=device_id
    )

    if format.lower() == "csv":
        output = StringIO()  # type: ignore
        fieldnames = [
            "id",
            "timestamp",
            "source_ip",
            "source_port",
            "dest_ip",
            "dest_port",
            "protocol",
            "bytes_in",
            "bytes_out",
            "packets_in",
            "packets_out",
            "duration",
            "status",
            "country",
            "city",
            "asn",
            "domain",
            "sni",
            "threat_level",
            "device_id",
            "tcp_flags",
            "ttl",
            "connection_state",
            "rtt",
            "retransmissions",
            "jitter",
            "application",
            "user_agent",
            "http_method",
            "url",
            "dns_query_type",
            "dns_response_code",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for flow in flows:
            writer.writerow(
                {
                    "id": flow.id,
                    "timestamp": flow.timestamp,
                    "source_ip": flow.sourceIp,
                    "source_port": flow.sourcePort,
                    "dest_ip": flow.destIp,
                    "dest_port": flow.destPort,
                    "protocol": flow.protocol,
                    "bytes_in": flow.bytesIn,
                    "bytes_out": flow.bytesOut,
                    "packets_in": flow.packetsIn,
                    "packets_out": flow.packetsOut,
                    "duration": flow.duration,
                    "status": flow.status,
                    "country": flow.country or "",
                    "city": flow.city or "",
                    "asn": flow.asn or "",
                    "domain": flow.domain or "",
                    "sni": flow.sni or "",
                    "threat_level": flow.threatLevel,
                    "device_id": flow.deviceId,
                    "tcp_flags": ",".join(flow.tcpFlags) if flow.tcpFlags else "",
                    "ttl": flow.ttl or "",
                    "connection_state": flow.connectionState or "",
                    "rtt": flow.rtt or "",
                    "retransmissions": flow.retransmissions or "",
                    "jitter": flow.jitter or "",
                    "application": flow.application or "",
                    "user_agent": flow.userAgent or "",
                    "http_method": flow.httpMethod or "",
                    "url": flow.url or "",
                    "dns_query_type": flow.dnsQueryType or "",
                    "dns_response_code": flow.dnsResponseCode or "",
                }
            )
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f"attachment; filename=flows_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            },
        )
    return {
        "export_date": datetime.now().isoformat(),
        "count": len(flows),
        "flows": [flow.dict() for flow in flows],
    }
