"""
Pydantic schemas for the OPD Token Allocation System.

These models define:
- Core domain entities (Doctor, TimeSlot, Token)
- API request/response schemas
- Data transfer objects

All models use Pydantic for validation and serialization.
"""

from datetime import datetime, time
from typing import Optional
from pydantic import BaseModel, Field, field_validator, model_validator
from .enums import TokenSource, TokenStatus, TokenPriority


# =============================================================================
# CORE DOMAIN MODELS
# =============================================================================

class Doctor(BaseModel):
    """
    Represents a doctor in the OPD system.
    
    Each doctor has:
    - Unique identifier
    - Display name
    - Department for routing patients
    - List of available time slots
    """
    id: str = Field(..., description="Unique identifier for the doctor")
    name: str = Field(..., description="Doctor's display name")
    department: str = Field(..., description="Medical department")
    slots: list[str] = Field(default_factory=list, description="List of slot IDs")


class TimeSlot(BaseModel):
    """
    Represents a consultation time slot for a doctor.
    
    Key concepts:
    - max_capacity: Hard limit that cannot be exceeded (except emergency)
    - tokens: List of allocated token IDs
    - is_delayed: Flag for when doctor is running late
    - delay_minutes: How late the slot is running
    
    Trade-off: Emergency tokens CAN exceed max_capacity because
    emergencies must be handled regardless of scheduling constraints.
    """
    id: str = Field(..., description="Unique slot identifier")
    doctor_id: str = Field(..., description="Associated doctor ID")
    start_time: time = Field(..., description="Slot start time")
    end_time: time = Field(..., description="Slot end time")
    max_capacity: int = Field(..., ge=1, description="Maximum tokens for this slot")
    tokens: list[str] = Field(default_factory=list, description="Allocated token IDs")
    is_delayed: bool = Field(default=False, description="Whether slot is delayed")
    delay_minutes: int = Field(default=0, ge=0, description="Delay in minutes")
    date: str = Field(..., description="Date for this slot (YYYY-MM-DD)")


class Token(BaseModel):
    """
    Represents a patient's consultation token.
    
    The token encapsulates:
    - Patient identification
    - Priority and source information
    - Current status
    - Position tracking for queue management
    
    FIFO within priority: sequence_number ensures fairness among
    tokens with the same priority level.
    """
    id: str = Field(..., description="Unique token identifier")
    patient_name: str = Field(..., description="Patient's name")
    patient_phone: str = Field(..., description="Contact number")
    slot_id: str = Field(..., description="Assigned slot ID")
    source: TokenSource = Field(..., description="Token source")
    priority: TokenPriority = Field(..., description="Token priority")
    status: TokenStatus = Field(default=TokenStatus.WAITING, description="Current status")
    sequence_number: int = Field(..., description="Sequence for FIFO ordering")
    token_number: str = Field(..., description="Display token number (e.g., A001)")
    created_at: datetime = Field(default_factory=datetime.now, description="Creation timestamp")
    notes: Optional[str] = Field(default=None, description="Additional notes")


# =============================================================================
# API REQUEST SCHEMAS
# =============================================================================

class CreateDoctorRequest(BaseModel):
    """Request schema for creating a new doctor."""
    name: str = Field(..., min_length=1, description="Doctor's name")
    department: str = Field(..., min_length=1, description="Department name")


class CreateSlotRequest(BaseModel):
    """
    Request schema for creating a time slot.
    
    Times should be in HH:MM format (24-hour).
    """
    doctor_id: str = Field(..., description="Doctor ID")
    start_time: str = Field(..., pattern=r"^\d{2}:\d{2}$", description="Start time (HH:MM)")
    end_time: str = Field(..., pattern=r"^\d{2}:\d{2}$", description="End time (HH:MM)")
    max_capacity: int = Field(..., ge=1, le=50, description="Max tokens (1-50)")
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", description="Date (YYYY-MM-DD)")

    @field_validator("start_time", "end_time")
    @classmethod
    def _valid_time(cls, v: str) -> str:
        # The pattern accepts "25:99"; make sure it is a real clock time.
        datetime.strptime(v, "%H:%M")
        return v

    @field_validator("date")
    @classmethod
    def _valid_date(cls, v: str) -> str:
        datetime.strptime(v, "%Y-%m-%d")
        return v

    @model_validator(mode="after")
    def _end_after_start(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class AllocateTokenRequest(BaseModel):
    """
    Request schema for allocating a new token.
    
    The source determines the default priority.
    """
    patient_name: str = Field(..., min_length=1, description="Patient name")
    patient_phone: str = Field(..., min_length=10, description="Contact number")
    slot_id: str = Field(..., description="Target slot ID")
    source: TokenSource = Field(..., description="Token source")
    notes: Optional[str] = Field(default=None, description="Additional notes")
    waitlist_if_full: bool = Field(
        default=False,
        description="If the slot is full, put the patient on its waitlist instead of rejecting"
    )


class EmergencyRequest(BaseModel):
    """Request schema for inserting an emergency token."""
    patient_name: str = Field(..., min_length=1, description="Patient name")
    patient_phone: str = Field(..., min_length=10, description="Contact number")
    notes: Optional[str] = Field(default=None, description="Emergency details")


class MarkDelayRequest(BaseModel):
    """Request schema for marking a slot as delayed."""
    delay_minutes: int = Field(..., ge=1, le=180, description="Delay in minutes")


# =============================================================================
# API RESPONSE SCHEMAS
# =============================================================================

class TokenResponse(BaseModel):
    """Response schema for token operations."""
    token: Token
    message: str
    queue_position: Optional[int] = None  # Waitlist position if the token is waitlisted
    waitlisted: bool = False
    promoted_from_waitlist: list[str] = Field(
        default_factory=list,
        description="Token numbers moved off the waitlist because this action freed a seat"
    )


class SlotStatus(BaseModel):
    """
    Detailed status of a time slot.
    
    Provides real-time view of:
    - Capacity utilization
    - Queue breakdown by status
    - Active queue ordered by priority
    """
    slot: TimeSlot
    total_tokens: int
    waiting_count: int
    called_count: int = 0
    completed_count: int
    cancelled_count: int
    no_show_count: int
    waitlisted_count: int = 0
    booked_count: int = 0  # waiting + called + completed: what counts against capacity
    available_capacity: int
    utilization_percent: float
    active_queue: list[Token]  # Ordered by priority, then sequence
    waitlist: list[Token] = Field(default_factory=list)  # Ordered by priority, then sequence


class SlotStatusResponse(BaseModel):
    """Response wrapper for slot status."""
    status: SlotStatus
    message: str


class DoctorSummary(BaseModel):
    """
    End-of-day summary for a doctor's OPD.
    
    Aggregates metrics across all slots:
    - Patient counts by category
    - Efficiency metrics
    - Performance indicators
    """
    doctor: Doctor
    date: str
    total_slots: int
    total_tokens_allocated: int
    total_completed: int
    total_cancelled: int
    total_no_shows: int
    total_waiting: int
    emergency_count: int
    average_utilization: float
    slots_summary: list[SlotStatus]


class DoctorSummaryResponse(BaseModel):
    """Response wrapper for doctor summary."""
    summary: DoctorSummary
    message: str


class ErrorResponse(BaseModel):
    """Standard error response schema."""
    error: str
    detail: Optional[str] = None
    code: str


# =============================================================================
# SIMULATION SCHEMAS
# =============================================================================

class SimulationEvent(BaseModel):
    """Record of a simulation event for logging."""
    timestamp: datetime
    event_type: str
    description: str
    token_id: Optional[str] = None
    slot_id: Optional[str] = None


class SimulationResult(BaseModel):
    """
    Complete simulation results.
    
    Provides detailed view of:
    - All events that occurred
    - Token reassignments
    - Final state of all doctors/slots
    - Aggregate statistics
    """
    events: list[SimulationEvent]
    reassignments: list[dict]
    doctor_summaries: list[DoctorSummary]
    total_tokens_allocated: int
    total_emergencies: int
    total_cancellations: int
    total_no_shows: int
    total_delays: int
    average_utilization: float
