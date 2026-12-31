"""Packet capture control endpoints."""

from fastapi import APIRouter, Depends, HTTPException

import state
from utils.auth_dependencies import require_operator_or_admin
from utils.constants import ErrorMessages

router = APIRouter(prefix="/api/capture", tags=["capture"])


@router.post("/start", dependencies=[Depends(require_operator_or_admin)])
async def start_capture():
    """Start packet capture (operator or admin)."""
    if not state.packet_capture:
        raise HTTPException(status_code=503, detail=ErrorMessages.CAPTURE_NOT_INIT)
    if state.packet_capture.is_running():
        return {"status": "already_running"}
    await state.packet_capture.start()
    return {"status": "started"}


@router.post("/stop", dependencies=[Depends(require_operator_or_admin)])
async def stop_capture():
    """Stop packet capture (operator or admin)."""
    if not state.packet_capture:
        raise HTTPException(status_code=503, detail=ErrorMessages.CAPTURE_NOT_INIT)
    try:
        await state.packet_capture.stop()
        return {"status": "stopped"}
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to stop packet capture: {str(e)}"
        ) from e


@router.get("/status")
async def capture_status():
    """Get packet capture status."""
    if not state.packet_capture:
        return {"running": False, "error": "not_initialized"}
    return {
        "running": state.packet_capture.is_running(),
        "interface": state.packet_capture.interface,
        "packets_captured": state.packet_capture.packets_captured,
        "flows_detected": state.packet_capture.flows_detected,
    }
