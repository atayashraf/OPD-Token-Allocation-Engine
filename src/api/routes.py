"""
REST API Routes for OPD Token Allocation System.

This module defines all API endpoints following REST best practices:
- Meaningful resource URLs
- Appropriate HTTP methods
- Consistent response formats
- Proper error handling

API Design Principles:
1. Resource-oriented URLs (/doctors, /slots, /tokens)
2. HTTP methods match operations (POST=create, GET=read, etc.)
3. Consistent error responses with codes
4. Request validation via Pydantic
5. Meaningful HTTP status codes
"""

from fastapi import APIRouter, HTTPException, status
from typing import Optional
from datetime import datetime

from src.models import (
    Doctor,
    TimeSlot,
    Token,
    TokenSource,
    TokenStatus,
    CreateDoctorRequest,
    CreateSlotRequest,
    AllocateTokenRequest,
    MarkDelayRequest,
    TokenResponse,
    SlotStatusResponse,
    DoctorSummaryResponse,
    ErrorResponse,
)
from src.services.data_store import get_data_store
from src.services.token_allocator import TokenAllocator, AllocationError


router = APIRouter()


def get_allocator() -> TokenAllocator:
    """Get TokenAllocator instance with global data store."""
    return TokenAllocator(get_data_store())


# =============================================================================
# ERROR HANDLING
# =============================================================================

def handle_allocation_error(e: AllocationError) -> HTTPException:
    """Convert AllocationError to appropriate HTTPException."""
    status_map = {
        "SLOT_NOT_FOUND": status.HTTP_404_NOT_FOUND,
        "TOKEN_NOT_FOUND": status.HTTP_404_NOT_FOUND,
        "DOCTOR_NOT_FOUND": status.HTTP_404_NOT_FOUND,
        "NO_SLOTS": status.HTTP_404_NOT_FOUND,
        "SLOT_FULL": status.HTTP_409_CONFLICT,
        "INVALID_STATUS": status.HTTP_400_BAD_REQUEST,
        "TOKEN_CREATION_FAILED": status.HTTP_500_INTERNAL_SERVER_ERROR,
    }
    
    return HTTPException(
        status_code=status_map.get(e.code, status.HTTP_400_BAD_REQUEST),
        detail={"error": e.message, "code": e.code}
    )


# =============================================================================
# DOCTOR ENDPOINTS
# =============================================================================

@router.post(
    "/doctors",
    response_model=Doctor,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new doctor",
    responses={
        201: {"description": "Doctor created successfully"},
        422: {"description": "Validation error"}
    }
)
async def create_doctor(request: CreateDoctorRequest):
    """
    Create a new doctor in the system.
    
    - **name**: Doctor's display name
    - **department**: Medical department (e.g., General Medicine, Cardiology)
    
    Returns the created doctor with generated ID.
    """
    store = get_data_store()
    doctor = store.create_doctor(
        name=request.name,
        department=request.department
    )
    return doctor


@router.get(
    "/doctors",
    response_model=list[Doctor],
    summary="List all doctors"
)
async def list_doctors():
    """
    Get a list of all registered doctors.
    
    Returns empty list if no doctors are registered.
    """
    store = get_data_store()
    return store.get_all_doctors()


@router.get(
    "/doctors/{doctor_id}",
    response_model=Doctor,
    summary="Get doctor by ID",
    responses={
        404: {"description": "Doctor not found"}
    }
)
async def get_doctor(doctor_id: str):
    """
    Get a specific doctor by their ID.
    
    - **doctor_id**: Unique doctor identifier (e.g., DOC001)
    """
    store = get_data_store()
    doctor = store.get_doctor(doctor_id)
    
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": f"Doctor {doctor_id} not found", "code": "DOCTOR_NOT_FOUND"}
        )
    
    return doctor


@router.get(
    "/doctors/{doctor_id}/summary",
    response_model=DoctorSummaryResponse,
    summary="Get doctor's OPD summary for a date",
    responses={
        404: {"description": "Doctor or slots not found"}
    }
)
async def get_doctor_summary(doctor_id: str, date: str):
    """
    Get end-of-day OPD summary for a doctor.
    
    - **doctor_id**: Doctor's unique identifier
    - **date**: Date in YYYY-MM-DD format
    
    Returns aggregated metrics including:
    - Total tokens allocated
    - Completed, cancelled, and no-show counts
    - Average slot utilization
    - Per-slot breakdown
    """
    try:
        allocator = get_allocator()
        summary = allocator.get_doctor_summary(doctor_id, date)
        return DoctorSummaryResponse(
            summary=summary,
            message=f"Summary for {summary.doctor.name} on {date}"
        )
    except AllocationError as e:
        raise handle_allocation_error(e)


# =============================================================================
# SLOT ENDPOINTS
# =============================================================================

@router.post(
    "/slots",
    response_model=TimeSlot,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new time slot",
    responses={
        201: {"description": "Slot created successfully"},
        404: {"description": "Doctor not found"},
        422: {"description": "Validation error"}
    }
)
async def create_slot(request: CreateSlotRequest):
    """
    Create a new consultation time slot for a doctor.
    
    - **doctor_id**: Doctor's unique identifier
    - **start_time**: Slot start time in HH:MM format (24-hour)
    - **end_time**: Slot end time in HH:MM format
    - **max_capacity**: Maximum tokens for this slot (1-50)
    - **date**: Date in YYYY-MM-DD format
    
    Example:
    ```json
    {
        "doctor_id": "DOC001",
        "start_time": "09:00",
        "end_time": "10:00",
        "max_capacity": 10,
        "date": "2026-01-28"
    }
    ```
    """
    store = get_data_store()
    slot = store.create_slot(
        doctor_id=request.doctor_id,
        start_time=request.start_time,
        end_time=request.end_time,
        max_capacity=request.max_capacity,
        date=request.date
    )
    
    if not slot:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": f"Doctor {request.doctor_id} not found", "code": "DOCTOR_NOT_FOUND"}
        )
    
    return slot


@router.get(
    "/slots/{slot_id}",
    response_model=SlotStatusResponse,
    summary="Get slot status",
    responses={
        404: {"description": "Slot not found"}
    }
)
async def get_slot_status(slot_id: str):
    """
    Get detailed status of a time slot.
    
    - **slot_id**: Slot's unique identifier (e.g., SLOT001)
    
    Returns:
    - Current capacity and utilization
    - Token counts by status
    - Active queue ordered by priority
    - Delay information if applicable
    """
    try:
        allocator = get_allocator()
        slot_status = allocator.get_slot_status(slot_id)
        return SlotStatusResponse(
            status=slot_status,
            message=f"Status for slot {slot_id}"
        )
    except AllocationError as e:
        raise handle_allocation_error(e)


@router.get(
    "/doctors/{doctor_id}/slots",
    response_model=list[TimeSlot],
    summary="List doctor's slots",
    responses={
        404: {"description": "Doctor not found"}
    }
)
async def list_doctor_slots(doctor_id: str, date: Optional[str] = None):
    """
    Get all time slots for a doctor.
    
    - **doctor_id**: Doctor's unique identifier
    - **date**: Optional filter by date (YYYY-MM-DD)
    
    Returns slots sorted by start time.
    """
    store = get_data_store()
    doctor = store.get_doctor(doctor_id)
    
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": f"Doctor {doctor_id} not found", "code": "DOCTOR_NOT_FOUND"}
        )
    
    return store.get_doctor_slots(doctor_id, date)


@router.post(
    "/slots/{slot_id}/delay",
    response_model=dict,
    summary="Mark slot as delayed",
    responses={
        404: {"description": "Slot not found"}
    }
)
async def mark_slot_delayed(slot_id: str, request: MarkDelayRequest):
    """
    Mark a slot as delayed.
    
    - **slot_id**: Slot's unique identifier
    - **delay_minutes**: How late the slot is running (1-180 minutes)
    
    When delay is significant (≥30 min), the system may automatically
    reallocate some lower-priority tokens to the next available slot.
    
    Returns the updated slot and any reallocated tokens.
    """
    try:
        allocator = get_allocator()
        slot, reallocated = allocator.handle_delay(
            slot_id=slot_id,
            delay_minutes=request.delay_minutes,
            auto_reallocate=True
        )
        
        return {
            "slot": slot,
            "delay_minutes": request.delay_minutes,
            "reallocated_tokens": [t.token_number for t in reallocated],
            "message": f"Slot {slot_id} marked as delayed by {request.delay_minutes} minutes"
        }
    except AllocationError as e:
        raise handle_allocation_error(e)


# =============================================================================
# TOKEN ENDPOINTS
# =============================================================================

@router.post(
    "/tokens",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Allocate a new token",
    responses={
        201: {"description": "Token allocated successfully"},
        404: {"description": "Slot not found"},
        409: {"description": "Slot is at full capacity"}
    }
)
async def allocate_token(request: AllocateTokenRequest):
    """
    Allocate a new consultation token.
    
    - **patient_name**: Patient's name
    - **patient_phone**: Contact number (min 10 digits)
    - **slot_id**: Target slot ID
    - **source**: Token source determining priority:
      - `emergency`: Highest priority (bypasses capacity limits)
      - `paid`: Paid priority access
      - `follow_up`: Returning patients
      - `online`: Pre-booked online
      - `walk_in`: Walk-in at OPD desk
    - **notes**: Optional notes
    
    Returns the token with assigned token number and queue position.
    
    Priority Order: Emergency > Paid > Follow-up > Online > Walk-in
    """
    try:
        allocator = get_allocator()
        token, position = allocator.allocate_token(
            patient_name=request.patient_name,
            patient_phone=request.patient_phone,
            slot_id=request.slot_id,
            source=request.source,
            notes=request.notes
        )
        
        return TokenResponse(
            token=token,
            message=f"Token {token.token_number} allocated successfully",
            queue_position=position
        )
    except AllocationError as e:
        raise handle_allocation_error(e)


@router.get(
    "/tokens/{token_id}",
    response_model=Token,
    summary="Get token details",
    responses={
        404: {"description": "Token not found"}
    }
)
async def get_token(token_id: str):
    """
    Get details of a specific token.
    
    - **token_id**: Token's unique identifier (e.g., TKN0001)
    """
    store = get_data_store()
    token = store.get_token(token_id)
    
    if not token:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": f"Token {token_id} not found", "code": "TOKEN_NOT_FOUND"}
        )
    
    return token


@router.post(
    "/tokens/{token_id}/cancel",
    response_model=TokenResponse,
    summary="Cancel a token",
    responses={
        404: {"description": "Token not found"},
        400: {"description": "Token cannot be cancelled"}
    }
)
async def cancel_token(token_id: str):
    """
    Cancel an existing token.
    
    - **token_id**: Token's unique identifier
    
    Only tokens with status WAITING or CALLED can be cancelled.
    Cancellation frees up the slot capacity.
    """
    try:
        allocator = get_allocator()
        token = allocator.cancel_token(token_id)
        
        return TokenResponse(
            token=token,
            message=f"Token {token.token_number} cancelled successfully"
        )
    except AllocationError as e:
        raise handle_allocation_error(e)


@router.post(
    "/tokens/{token_id}/no-show",
    response_model=TokenResponse,
    summary="Mark token as no-show",
    responses={
        404: {"description": "Token not found"},
        400: {"description": "Token cannot be marked as no-show"}
    }
)
async def mark_no_show(token_id: str):
    """
    Mark a token as no-show.
    
    - **token_id**: Token's unique identifier
    
    Used when a patient doesn't appear when called.
    This frees up the slot capacity.
    """
    try:
        allocator = get_allocator()
        token = allocator.mark_no_show(token_id)
        
        return TokenResponse(
            token=token,
            message=f"Token {token.token_number} marked as no-show"
        )
    except AllocationError as e:
        raise handle_allocation_error(e)


@router.post(
    "/tokens/{token_id}/complete",
    response_model=TokenResponse,
    summary="Mark token as completed",
    responses={
        404: {"description": "Token not found"},
        400: {"description": "Token must be CALLED first"}
    }
)
async def complete_token(token_id: str):
    """
    Mark a token as completed after consultation.
    
    - **token_id**: Token's unique identifier
    
    Token must be in CALLED status to be completed.
    """
    try:
        allocator = get_allocator()
        token = allocator.complete_token(token_id)
        
        return TokenResponse(
            token=token,
            message=f"Token {token.token_number} completed"
        )
    except AllocationError as e:
        raise handle_allocation_error(e)


@router.post(
    "/slots/{slot_id}/call-next",
    response_model=Optional[TokenResponse],
    summary="Call the next token in queue",
    responses={
        404: {"description": "Slot not found"},
        204: {"description": "No tokens waiting"}
    }
)
async def call_next_token(slot_id: str):
    """
    Call the next token in the slot's queue.
    
    - **slot_id**: Slot's unique identifier
    
    Returns the called token (highest priority waiting token).
    Returns 204 No Content if no tokens are waiting.
    
    Priority order is respected: Emergency > Paid > Follow-up > Online > Walk-in
    Within same priority, FIFO order is maintained.
    """
    try:
        allocator = get_allocator()
        token = allocator.call_next_token(slot_id)
        
        if not token:
            raise HTTPException(
                status_code=status.HTTP_204_NO_CONTENT,
                detail=None
            )
        
        return TokenResponse(
            token=token,
            message=f"Called token {token.token_number}"
        )
    except AllocationError as e:
        raise handle_allocation_error(e)


# =============================================================================
# EMERGENCY ENDPOINT
# =============================================================================

@router.post(
    "/slots/{slot_id}/emergency",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    summary="Insert emergency token",
    responses={
        201: {"description": "Emergency token created"},
        404: {"description": "Slot not found"}
    }
)
async def insert_emergency(
    slot_id: str,
    patient_name: str,
    patient_phone: str,
    notes: Optional[str] = None
):
    """
    Insert an emergency token with highest priority.
    
    - **slot_id**: Target slot ID
    - **patient_name**: Patient's name
    - **patient_phone**: Contact number
    - **notes**: Emergency details
    
    Emergency tokens:
    1. Always succeed (bypass capacity limits)
    2. Get highest priority (position 1 in queue)
    3. May bump the lowest-priority waiting token to next slot
    
    Returns the emergency token and any bumped token info.
    """
    try:
        allocator = get_allocator()
        emergency_token, position, bumped = allocator.insert_emergency(
            patient_name=patient_name,
            patient_phone=patient_phone,
            slot_id=slot_id,
            notes=notes
        )
        
        response = {
            "emergency_token": emergency_token,
            "queue_position": position,
            "message": f"Emergency token {emergency_token.token_number} inserted at position {position}"
        }
        
        if bumped:
            response["bumped_token"] = {
                "token_number": bumped.token_number,
                "new_slot": bumped.slot_id,
                "message": f"Token {bumped.token_number} moved to slot {bumped.slot_id}"
            }
        
        return response
    except AllocationError as e:
        raise handle_allocation_error(e)
